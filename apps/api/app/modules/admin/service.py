"""Admin operations: overview, riders/documents, deliveries, incidents.

All figures come from the real tables (deliveries, courier profiles,
documents, payouts, append-only ledger). Nothing here invents ops data:
empty tables produce honest zeroes/empty lists. Day boundaries are
Africa/Lagos. Every mutating action writes an AuditLog row.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_audit
from app.core.config import get_settings
from app.core.storage import FileStorage, StorageError, get_storage
from app.core.time import aware, in_window, lagos_day_bounds
from app.models import (
    CourierDocument,
    CourierProfile,
    CourierStatus,
    CourierVehicle,
    Delivery,
    DeliveryEvent,
    DeliveryStatus,
    DocumentStatus,
    IncidentAlert,
    IncidentStatus,
    LedgerEntry,
    Payment,
    Payout,
    PayoutStatus,
    User,
)
from app.modules.admin.schemas import (
    AdminDeliveryDetail,
    AdminOverview,
    CourierActionRequest,
    CourierDetail,
    CourierListItem,
    DeliveryEventItem,
    DeliveryListItem,
    DocumentReviewRequest,
    IncidentAlertListItem,
    PriceRuleAdminResponse,
)
from app.modules.couriers.documents import (
    DOCUMENT_LABELS,
    REQUIRED_DOCUMENT_TYPES,
    document_problems,
    document_response,
    latest_by_type,
)
from app.modules.couriers.schemas import CourierDocumentResponse, CourierVehicleResponse
from app.modules.couriers.service import CourierService
from app.modules.deliveries.schemas import CancelDeliveryRequest
from app.modules.deliveries.service import DeliveryService
from app.modules.payments.money import commission_kobo, payment_status_for
from app.modules.pricing.service import PricingService

settings = get_settings()

ACTIVE_STATUSES = (
    DeliveryStatus.REQUESTED,
    DeliveryStatus.ASSIGNED,
    DeliveryStatus.PICKED_UP,
    DeliveryStatus.IN_TRANSIT,
)


class AdminError(ValueError):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _page(limit: int, offset: int) -> tuple[int, int]:
    return max(1, min(limit, 200)), max(0, offset)


def _matches(search: str | None, *values: object) -> bool:
    if not search:
        return True
    needle = search.strip().lower()
    if not needle:
        return True
    # Also match ignoring spaces/hyphens so "ABC-123XY" finds the stored
    # plate "ABC123XY" and "0803 555" finds "+234803555...".
    compact = "".join(char for char in needle if char.isalnum())
    for value in values:
        if not value:
            continue
        text = str(value).lower()
        if needle in text:
            return True
        if compact and compact in "".join(
            char for char in text if char.isalnum()
        ):
            return True
    return False


class AdminService:
    def __init__(
        self,
        db: AsyncSession,
        storage: FileStorage | None = None,
        delivery_service: DeliveryService | None = None,
    ):
        self.db = db
        self._storage = storage
        self._delivery_service = delivery_service

    @property
    def storage(self) -> FileStorage | None:
        if self._storage is None:
            try:
                self._storage = get_storage()
            except StorageError:
                return None
        return self._storage

    @property
    def deliveries(self) -> DeliveryService:
        if self._delivery_service is None:
            self._delivery_service = DeliveryService(
                self.db, storage=self.storage
            )
        return self._delivery_service

    async def _all(self, model: Any) -> list[Any]:
        result = await self.db.execute(select(model))
        return list(result.scalars().all())

    # -- overview ---------------------------------------------------------

    async def overview(self, now: datetime | None = None) -> AdminOverview:
        now = now or datetime.now(UTC)
        day_start, day_end = lagos_day_bounds(now)
        deliveries = await self._all(Delivery)
        profiles = await self._all(CourierProfile)
        documents = await self._all(CourierDocument)
        payouts = await self._all(Payout)
        ledger = await self._all(LedgerEntry)

        requested_today = [
            d for d in deliveries if in_window(d.requested_at, day_start, day_end)
        ]
        delivered_today = [
            d
            for d in deliveries
            if d.status == DeliveryStatus.DELIVERED
            and in_window(d.delivered_at, day_start, day_end)
        ]
        failed_today = [
            d
            for d in deliveries
            if d.status == DeliveryStatus.FAILED
            and in_window(d.failed_at or d.updated_at, day_start, day_end)
        ]
        active_by_status = {
            status.value: sum(1 for d in deliveries if d.status == status)
            for status in ACTIVE_STATUSES
        }
        # Waiting = requested, not expired, and due now (scheduled jobs
        # count once they enter the rider lead window).
        lead = timedelta(minutes=settings.matching_scheduled_lead_minutes)
        waiting = []
        for delivery in deliveries:
            if delivery.status != DeliveryStatus.REQUESTED:
                continue
            expires_at = aware(delivery.expires_at)
            if expires_at is not None and expires_at <= now:
                continue
            scheduled_for = aware(delivery.scheduled_for)
            if scheduled_for is not None and scheduled_for > now + lead:
                continue
            waiting.append(delivery)
        oldest_wait = None
        if waiting:
            oldest = min(
                aware(d.requested_at) or now for d in waiting
            )
            oldest_wait = max(0, int((now - oldest).total_seconds() // 60))

        balances: dict[UUID, int] = defaultdict(int)
        for entry in ledger:
            balances[entry.user_id] += entry.amount_kobo
        courier_user_ids = {profile.user_id for profile in profiles}
        cod_owed = sum(
            -balance
            for user_id, balance in balances.items()
            if balance < 0 and user_id in courier_user_ids
        )

        pending_payouts = [p for p in payouts if p.status == PayoutStatus.PENDING]
        # Latest document row per rider/type, so replaced legacy rows do
        # not inflate the review queue.
        latest_docs: list[CourierDocument] = []
        docs_by_profile: dict[UUID, list[CourierDocument]] = defaultdict(list)
        for document in documents:
            docs_by_profile[document.courier_id].append(document)
        for profile_docs in docs_by_profile.values():
            latest_docs.extend(latest_by_type(profile_docs).values())

        gmv = sum(
            d.price_final_kobo
            if d.price_final_kobo is not None
            else d.price_estimate_kobo + d.service_fee_kobo
            for d in delivered_today
        )
        revenue = sum(
            (
                d.commission_kobo
                if d.commission_kobo is not None
                else commission_kobo(d.price_estimate_kobo, settings.commission_bps)
            )
            + d.service_fee_kobo
            for d in delivered_today
        )
        return AdminOverview(
            deliveries_today=len(requested_today),
            delivered_today=len(delivered_today),
            failed_today=len(failed_today),
            active_by_status=active_by_status,
            unassigned_waiting=len(waiting),
            oldest_wait_minutes=oldest_wait,
            online_couriers=sum(
                1
                for p in profiles
                if p.is_online and p.status == CourierStatus.APPROVED
            ),
            pending_couriers=sum(
                1 for p in profiles if p.status == CourierStatus.PENDING
            ),
            pending_documents=sum(
                1 for d in latest_docs if d.status == DocumentStatus.PENDING
            ),
            pending_payouts=len(pending_payouts),
            pending_payouts_kobo=sum(p.amount_kobo for p in pending_payouts),
            cod_owed_kobo=cod_owed,
            gmv_today_kobo=gmv,
            revenue_today_kobo=revenue,
            generated_at=now,
        )

    # -- couriers ---------------------------------------------------------

    async def _courier_context(
        self,
    ) -> tuple[
        list[CourierProfile],
        dict[UUID, User],
        dict[UUID, list[CourierVehicle]],
        dict[UUID, list[CourierDocument]],
        dict[UUID, int],
    ]:
        profiles = await self._all(CourierProfile)
        users = {user.id: user for user in await self._all(User)}
        vehicles = await self._all(CourierVehicle)
        documents = await self._all(CourierDocument)
        ledger = await self._all(LedgerEntry)
        balances: dict[UUID, int] = defaultdict(int)
        for entry in ledger:
            balances[entry.user_id] += entry.amount_kobo
        vehicles_by_profile: dict[UUID, list[CourierVehicle]] = defaultdict(list)
        for vehicle in vehicles:
            vehicles_by_profile[vehicle.courier_id].append(vehicle)
        docs_by_profile: dict[UUID, list[CourierDocument]] = defaultdict(list)
        for document in documents:
            docs_by_profile[document.courier_id].append(document)
        return profiles, users, vehicles_by_profile, docs_by_profile, balances

    def _courier_item(
        self,
        profile: CourierProfile,
        user: User | None,
        vehicles: list[CourierVehicle],
        documents: list[CourierDocument],
        balance: int,
    ) -> CourierListItem:
        by_type = latest_by_type(documents)
        approved = sum(
            1
            for doc_type in REQUIRED_DOCUMENT_TYPES
            if (doc := by_type.get(doc_type)) is not None
            and doc.status == DocumentStatus.APPROVED
            and (doc.expiry_date is None or doc.expiry_date >= date.today())
        )
        active_vehicle = next((v for v in vehicles if v.is_active), None)
        if active_vehicle is None and vehicles:
            active_vehicle = vehicles[0]
        return CourierListItem(
            id=str(profile.id),
            user_id=str(profile.user_id),
            full_name=user.full_name if user else "",
            phone=user.phone if user else "",
            status=profile.status.value,
            license_number=profile.license_number,
            license_expiry=profile.license_expiry,
            rating=float(profile.rating),
            total_deliveries=profile.total_deliveries,
            is_online=profile.is_online,
            wallet_balance_kobo=balance,
            owed_kobo=max(0, -balance),
            documents_approved=approved,
            documents_required=len(REQUIRED_DOCUMENT_TYPES),
            documents_pending=sum(
                1
                for doc in by_type.values()
                if doc.status == DocumentStatus.PENDING
            ),
            missing_documents=document_problems(profile, documents),
            vehicle_plate=active_vehicle.plate_number if active_vehicle else None,
            vehicle_type=active_vehicle.vehicle_type if active_vehicle else None,
            last_location_update=profile.last_location_update,
            created_at=profile.created_at,
        )

    async def list_couriers(
        self,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CourierListItem]:
        limit, offset = _page(limit, offset)
        profiles, users, vehicles, documents, balances = await self._courier_context()
        if status and status != "online":
            try:
                wanted = CourierStatus(status)
            except ValueError as exc:
                raise AdminError(
                    "Choose pending, approved, rejected, suspended, or online."
                ) from exc
            profiles = [p for p in profiles if p.status == wanted]
        elif status == "online":
            profiles = [
                p
                for p in profiles
                if p.is_online and p.status == CourierStatus.APPROVED
            ]
        items = []
        for profile in profiles:
            user = users.get(profile.user_id)
            profile_vehicles = vehicles.get(profile.id, [])
            if not _matches(
                search,
                user.full_name if user else None,
                user.phone if user else None,
                profile.license_number,
                str(profile.id),
                str(profile.user_id),
                *[v.plate_number for v in profile_vehicles],
            ):
                continue
            items.append(
                self._courier_item(
                    profile,
                    user,
                    profile_vehicles,
                    documents.get(profile.id, []),
                    balances.get(profile.user_id, 0),
                )
            )
        items.sort(
            key=lambda item: item.created_at or datetime.min.replace(tzinfo=UTC),
            reverse=True,
        )
        return items[offset : offset + limit]

    async def _find_profile(self, courier_id: UUID) -> CourierProfile:
        profile = await self.db.get(CourierProfile, courier_id)
        if profile is not None:
            return profile
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == courier_id)
        )
        profile = result.scalars().first()
        if profile is None:
            raise AdminError("We could not find that rider.", 404)
        return profile

    async def get_courier(self, courier_id: UUID) -> CourierDetail:
        profile = await self._find_profile(courier_id)
        user = await self.db.get(User, profile.user_id)
        vehicles_result = await self.db.execute(
            select(CourierVehicle).where(CourierVehicle.courier_id == profile.id)
        )
        vehicles = list(vehicles_result.scalars().all())
        docs_result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.courier_id == profile.id)
        )
        documents = list(docs_result.scalars().all())
        ledger_result = await self.db.execute(
            select(LedgerEntry).where(LedgerEntry.user_id == profile.user_id)
        )
        balance = sum(
            entry.amount_kobo for entry in ledger_result.scalars().all()
        )
        item = self._courier_item(profile, user, vehicles, documents, balance)
        by_type = latest_by_type(documents)
        ordered_docs = [
            by_type[t] for t in REQUIRED_DOCUMENT_TYPES if t in by_type
        ] + [
            doc
            for doc_type, doc in by_type.items()
            if doc_type not in REQUIRED_DOCUMENT_TYPES
        ]
        return CourierDetail(
            **item.model_dump(),
            email=user.email if user else None,
            license_class=profile.license_class,
            acceptance_rate=float(profile.acceptance_rate),
            cancellation_rate=float(profile.cancellation_rate),
            current_lat=float(profile.current_lat) if profile.current_lat else None,
            current_lng=float(profile.current_lng) if profile.current_lng else None,
            vehicles=[CourierVehicleResponse.model_validate(v) for v in vehicles],
            documents=[
                document_response(doc, self.storage) for doc in ordered_docs
            ],
        )

    async def _profile_documents(
        self, profile: CourierProfile
    ) -> list[CourierDocument]:
        result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.courier_id == profile.id)
        )
        return list(result.scalars().all())

    async def _set_courier_status(  # noqa: PLR0912 - one guarded transition table
        self,
        admin_id: UUID,
        courier_id: UUID,
        *,
        action: str,
        reason: str | None = None,
    ) -> CourierDetail:
        profile = await self._find_profile(courier_id)
        documents = await self._profile_documents(profile)
        problems = document_problems(profile, documents)
        before = profile.status.value

        if action == "approve":
            if profile.status == CourierStatus.APPROVED:
                raise AdminError("This rider is already approved.", 409)
            if profile.status == CourierStatus.SUSPENDED:
                raise AdminError(
                    "This rider is suspended. Reinstate them instead.", 409
                )
            if problems:
                raise AdminError(
                    "This rider cannot be approved yet: "
                    + "; ".join(problems)
                    + ".",
                    409,
                )
            profile.status = CourierStatus.APPROVED
        elif action in ("reject", "suspend"):
            if not reason:
                raise AdminError(
                    f"Give a reason to {action} this rider so they know "
                    "what to fix."
                )
            if action == "reject":
                if profile.status == CourierStatus.REJECTED:
                    raise AdminError("This rider is already rejected.", 409)
                profile.status = CourierStatus.REJECTED
            else:
                if profile.status != CourierStatus.APPROVED:
                    raise AdminError(
                        "Only an approved rider can be suspended.", 409
                    )
                profile.status = CourierStatus.SUSPENDED
            await CourierService(self.db, storage=self.storage).force_offline(profile)
        elif action == "reinstate":
            if profile.status != CourierStatus.SUSPENDED:
                raise AdminError("Only a suspended rider can be reinstated.", 409)
            profile.status = (
                CourierStatus.APPROVED if not problems else CourierStatus.PENDING
            )
            if profile.status != CourierStatus.APPROVED:
                await CourierService(
                    self.db, storage=self.storage
                ).force_offline(profile)
        else:  # pragma: no cover - router only passes known actions
            raise AdminError("Unknown rider action.")

        profile.updated_at = datetime.now(UTC)
        add_audit(
            self.db,
            actor_id=admin_id,
            action=f"courier.{action}",
            resource_type="courier_profile",
            resource_id=profile.id,
            changes={
                "user_id": str(profile.user_id),
                "from_status": before,
                "to_status": profile.status.value,
                "reason": reason,
                "problems": problems if action in ("approve", "reinstate") else [],
            },
        )
        await self.db.flush()
        return await self.get_courier(profile.id)

    async def approve_courier(
        self, admin_id: UUID, courier_id: UUID
    ) -> CourierDetail:
        return await self._set_courier_status(admin_id, courier_id, action="approve")

    async def reject_courier(
        self, admin_id: UUID, courier_id: UUID, data: CourierActionRequest
    ) -> CourierDetail:
        return await self._set_courier_status(
            admin_id, courier_id, action="reject", reason=data.reason
        )

    async def suspend_courier(
        self, admin_id: UUID, courier_id: UUID, data: CourierActionRequest
    ) -> CourierDetail:
        return await self._set_courier_status(
            admin_id, courier_id, action="suspend", reason=data.reason
        )

    async def reinstate_courier(
        self, admin_id: UUID, courier_id: UUID
    ) -> CourierDetail:
        return await self._set_courier_status(
            admin_id, courier_id, action="reinstate"
        )

    async def review_document(
        self,
        admin_id: UUID,
        document_id: UUID,
        data: DocumentReviewRequest,
    ) -> CourierDocumentResponse:
        document = await self.db.get(CourierDocument, document_id)
        if document is None:
            raise AdminError("We could not find that document.", 404)
        label = DOCUMENT_LABELS[document.document_type]
        before = document.status.value
        if data.action == "approve":
            if document.expiry_date is not None and document.expiry_date < date.today():
                raise AdminError(
                    f"This {label.lower()} expired on "
                    f"{document.expiry_date.isoformat()}. Ask the rider to "
                    "upload a current one instead of approving it.",
                    409,
                )
            document.status = DocumentStatus.APPROVED
            document.rejection_reason = None
        else:
            if not data.rejection_reason:
                raise AdminError(
                    "Give a rejection reason so the rider knows what to fix."
                )
            document.status = DocumentStatus.REJECTED
            document.rejection_reason = data.rejection_reason
        document.reviewed_by = admin_id
        document.reviewed_at = datetime.now(UTC)
        document.updated_at = document.reviewed_at

        # Rejecting a required document takes an approved rider offline
        # until a replacement is approved.
        profile = await self.db.get(CourierProfile, document.courier_id)
        if (
            data.action == "reject"
            and profile is not None
            and document.document_type in REQUIRED_DOCUMENT_TYPES
        ):
            await CourierService(self.db, storage=self.storage).force_offline(profile)

        add_audit(
            self.db,
            actor_id=admin_id,
            action=f"courier_document.{data.action}",
            resource_type="courier_document",
            resource_id=document.id,
            changes={
                "courier_profile_id": str(document.courier_id),
                "document_type": document.document_type.value,
                "from_status": before,
                "to_status": document.status.value,
                "rejection_reason": document.rejection_reason,
                "expiry_date": (
                    document.expiry_date.isoformat()
                    if document.expiry_date
                    else None
                ),
            },
        )
        await self.db.flush()
        return document_response(document, self.storage)

    # -- deliveries -------------------------------------------------------

    async def list_deliveries(
        self,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DeliveryListItem]:
        limit, offset = _page(limit, offset)
        deliveries = await self._all(Delivery)
        users = {user.id: user for user in await self._all(User)}
        payments_by_delivery: dict[UUID, list[Payment]] = defaultdict(list)
        for payment in await self._all(Payment):
            if payment.delivery_id is not None:
                payments_by_delivery[payment.delivery_id].append(payment)

        if status:
            try:
                wanted = DeliveryStatus(status)
            except ValueError as exc:
                raise AdminError("Choose a delivery status from the list.") from exc
            deliveries = [d for d in deliveries if d.status == wanted]

        items = []
        for delivery in deliveries:
            customer = users.get(delivery.customer_id)
            courier = users.get(delivery.courier_id) if delivery.courier_id else None
            if not _matches(
                search,
                str(delivery.id),
                delivery.receiver_name,
                delivery.receiver_phone,
                delivery.pickup_address,
                delivery.dropoff_address,
                customer.full_name if customer else None,
                customer.phone if customer else None,
                courier.full_name if courier else None,
                courier.phone if courier else None,
            ):
                continue
            items.append(
                DeliveryListItem(
                    id=str(delivery.id),
                    status=delivery.status.value,
                    customer_id=str(delivery.customer_id),
                    customer_name=customer.full_name if customer else "",
                    customer_phone=customer.phone if customer else "",
                    courier_id=(
                        str(delivery.courier_id) if delivery.courier_id else None
                    ),
                    courier_name=courier.full_name if courier else None,
                    courier_phone=courier.phone if courier else None,
                    receiver_name=delivery.receiver_name,
                    receiver_phone=delivery.receiver_phone,
                    pickup_address=delivery.pickup_address,
                    dropoff_address=delivery.dropoff_address,
                    vehicle_type=delivery.vehicle_type.value,
                    package_type=delivery.package_type.value,
                    total_kobo=(
                        delivery.price_final_kobo
                        if delivery.price_final_kobo is not None
                        else delivery.price_estimate_kobo
                        + delivery.service_fee_kobo
                    ),
                    price_final_kobo=delivery.price_final_kobo,
                    payment_method=delivery.payment_method.value,
                    payment_status=payment_status_for(
                        delivery, payments_by_delivery.get(delivery.id, [])
                    ),
                    who_pays=delivery.who_pays.value,
                    cod_amount_kobo=delivery.cod_amount_kobo or 0,
                    requested_at=delivery.requested_at,
                    scheduled_for=delivery.scheduled_for,
                    delivered_at=delivery.delivered_at,
                )
            )
        items.sort(
            key=lambda item: aware(item.requested_at)
            or datetime.min.replace(tzinfo=UTC),
            reverse=True,
        )
        return items[offset : offset + limit]

    async def get_delivery_detail(
        self, admin_id: UUID, delivery_id: UUID
    ) -> AdminDeliveryDetail:
        # DeliveryService enforces the admin viewer check and redacts
        # pickup/receiver codes for admin.
        base = await self.deliveries.get_delivery(delivery_id, admin_id, "admin")
        delivery = await self.db.get(Delivery, delivery_id)
        customer = (
            await self.db.get(User, delivery.customer_id) if delivery else None
        )
        result = await self.db.execute(
            select(DeliveryEvent).where(DeliveryEvent.delivery_id == delivery_id)
        )
        events = sorted(
            result.scalars().all(),
            key=lambda event: aware(event.created_at)
            or datetime.min.replace(tzinfo=UTC),
        )
        return AdminDeliveryDetail(
            **base.model_dump(),
            customer_id=str(delivery.customer_id) if delivery else "",
            customer_name=customer.full_name if customer else "",
            customer_phone=customer.phone if customer else "",
            events=[
                DeliveryEventItem(
                    id=str(event.id),
                    event_type=event.event_type.value,
                    actor_role=event.actor_role,
                    actor_id=str(event.actor_id),
                    metadata=event.event_metadata,
                    created_at=event.created_at,
                )
                for event in events
            ],
        )

    async def cancel_delivery(
        self, admin_id: UUID, delivery_id: UUID, data_reason: str
    ) -> AdminDeliveryDetail:
        delivery = await self.db.get(Delivery, delivery_id)
        if delivery is None:
            raise AdminError("We could not find that delivery.", 404)
        if delivery.status not in (
            DeliveryStatus.REQUESTED,
            DeliveryStatus.ASSIGNED,
        ):
            raise AdminError(
                "Only a requested or assigned delivery can be cancelled "
                "from the dashboard.",
                409,
            )
        before = delivery.status.value
        # Reuse the customer-cancel path: status transition, event, and
        # paid-card refund handling are identical; actor role is admin.
        await self.deliveries.cancel_delivery(
            delivery_id,
            admin_id,
            "admin",
            CancelDeliveryRequest(reason=data_reason),
        )
        add_audit(
            self.db,
            actor_id=admin_id,
            action="delivery.cancel",
            resource_type="delivery",
            resource_id=delivery_id,
            changes={
                "from_status": before,
                "to_status": DeliveryStatus.CANCELLED.value,
                "reason": data_reason,
            },
        )
        await self.db.flush()
        return await self.get_delivery_detail(admin_id, delivery_id)

    # -- incidents / price rules -------------------------------------------

    async def list_incident_alerts(
        self,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[IncidentAlertListItem]:
        limit, offset = _page(limit, offset)
        alerts = await self._all(IncidentAlert)
        users = {user.id: user for user in await self._all(User)}
        if status:
            try:
                wanted = IncidentStatus(status)
            except ValueError as exc:
                raise AdminError("Choose an incident status from the list.") from exc
            alerts = [alert for alert in alerts if alert.status == wanted]
        alerts.sort(
            key=lambda alert: aware(alert.created_at)
            or datetime.min.replace(tzinfo=UTC),
            reverse=True,
        )
        return [
            IncidentAlertListItem(
                id=str(alert.id),
                delivery_id=str(alert.delivery_id) if alert.delivery_id else None,
                user_id=str(alert.user_id),
                user_name=users[alert.user_id].full_name
                if alert.user_id in users
                else "",
                user_phone=users[alert.user_id].phone
                if alert.user_id in users
                else None,
                user_role=alert.user_role,
                status=alert.status.value,
                lat=float(alert.lat),
                lng=float(alert.lng),
                address=alert.address,
                notes=alert.notes,
                resolved_at=alert.resolved_at,
                created_at=alert.created_at,
            )
            for alert in alerts[offset : offset + limit]
        ]

    async def get_price_rules(self) -> list[PriceRuleAdminResponse]:
        return await PricingService(self.db).get_price_rules()
