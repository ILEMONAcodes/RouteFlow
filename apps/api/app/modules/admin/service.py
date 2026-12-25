from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    CourierDocument,
    CourierProfile,
    CourierStatus,
    Delivery,
    DeliveryStatus,
    DocumentStatus,
    IncidentAlert,
    IncidentStatus,
    LedgerEntry,
    PriceRule,
    User,
    UserRole,
)
from app.modules.admin.schemas import (
    CourierListItem,
    DeliveryListItem,
    DocumentReviewRequest,
    IncidentAlertListItem,
    PayoutRequest,
    PayoutResponse,
    PriceRuleAdminResponse,
)


class AdminService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_couriers(self, status: str | None = None, limit: int = 50, offset: int = 0) -> list[CourierListItem]:
        query = (
            select(CourierProfile, User)
            .join(User, CourierProfile.user_id == User.id)
            .order_by(desc(CourierProfile.created_at))
            .limit(limit)
            .offset(offset)
        )
        if status:
            query = query.where(CourierProfile.status == CourierStatus(status))

        result = await self.db.execute(query)
        return [
            CourierListItem(
                id=str(profile.id),
                user_id=str(user.id),
                full_name=user.full_name,
                phone=user.phone,
                status=profile.status.value,
                license_number=profile.license_number,
                license_expiry=profile.license_expiry,
                rating=float(profile.rating),
                total_deliveries=profile.total_deliveries,
                is_online=profile.is_online,
                created_at=profile.created_at,
            )
            for profile, user in result.all()
        ]

    async def review_document(self, document_id: UUID, data: DocumentReviewRequest) -> CourierDocument:
        document = await self.db.get(CourierDocument, document_id)
        if not document:
            raise ValueError("Document not found")

        if data.action == "approve":
            document.status = DocumentStatus.APPROVED
        elif data.action == "reject":
            document.status = DocumentStatus.REJECTED
            document.rejection_reason = data.rejection_reason

        document.reviewed_at = datetime.now(UTC)
        await self.db.flush()
        return document

    async def list_deliveries(self, status: str | None = None, limit: int = 50, offset: int = 0) -> list[DeliveryListItem]:
        customer = aliased(User)
        courier = aliased(User)
        query = (
            select(Delivery, customer, courier)
            .join(customer, Delivery.customer_id == customer.id)
            .outerjoin(courier, Delivery.courier_id == courier.id)
            .order_by(desc(Delivery.created_at))
            .limit(limit)
            .offset(offset)
        )
        if status:
            query = query.where(Delivery.status == DeliveryStatus(status))

        result = await self.db.execute(query)
        return [
            DeliveryListItem(
                id=str(delivery.id),
                status=delivery.status.value,
                customer_name=customer_user.full_name or "",
                courier_name=courier_user.full_name if courier_user else None,
                pickup_address=delivery.pickup_address,
                dropoff_address=delivery.dropoff_address,
                price_final_kobo=delivery.price_final_kobo,
                requested_at=delivery.requested_at,
            )
            for delivery, customer_user, courier_user in result.all()
        ]

    async def process_payout(self, data: PayoutRequest) -> PayoutResponse:
        courier = await self.db.get(User, data.courier_id)
        if not courier or courier.role != UserRole.COURIER:
            raise ValueError("Courier not found")

        balance_result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(LedgerEntry.user_id == courier.id)
        )
        balance = balance_result.scalar() or 0

        if balance < data.amount_kobo:
            raise ValueError("Insufficient balance")

        entry = LedgerEntry(
            user_id=courier.id,
            entry_type="payout",
            amount_kobo=-data.amount_kobo,
            balance_after_kobo=balance - data.amount_kobo,
            reference=data.reference,
            description=f"Admin payout to courier {courier.id}",
        )
        self.db.add(entry)
        await self.db.flush()

        return PayoutResponse(
            id=str(entry.id),
            courier_id=str(courier.id),
            amount_kobo=data.amount_kobo,
            reference=data.reference,
            status="completed",
            created_at=entry.created_at,
        )

    async def list_incident_alerts(self, status: str | None = None, limit: int = 50, offset: int = 0) -> list[IncidentAlertListItem]:
        query = (
            select(IncidentAlert, User)
            .join(User, IncidentAlert.user_id == User.id)
            .order_by(desc(IncidentAlert.created_at))
            .limit(limit)
            .offset(offset)
        )
        if status:
            query = query.where(IncidentAlert.status == IncidentStatus(status))

        result = await self.db.execute(query)
        return [
            IncidentAlertListItem(
                id=str(alert.id),
                user_id=str(user.id),
                user_name=user.full_name,
                user_role=alert.user_role,
                status=alert.status.value,
                lat=float(alert.lat),
                lng=float(alert.lng),
                address=alert.address,
                created_at=alert.created_at,
            )
            for alert, user in result.all()
        ]

    async def get_price_rules(self) -> list[PriceRuleAdminResponse]:
        result = await self.db.execute(select(PriceRule).order_by(PriceRule.vehicle_type))
        return [PriceRuleAdminResponse.model_validate(r) for r in result.scalars().all()]