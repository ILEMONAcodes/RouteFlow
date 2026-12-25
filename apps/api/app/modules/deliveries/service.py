import contextlib
import hmac
import math
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, NamedTuple
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.events import DeliveryEventBus, get_event_bus
from app.core.images import ImageSanitizationError, SanitizedImage, sanitize_image
from app.core.storage import (
    FileStorage,
    LocalFileStorage,
    StorageError,
    get_storage,
    is_photo_key,
    photo_kind_of,
)
from app.models import (
    CourierProfile,
    CourierStatus,
    CourierVehicle,
    Delivery,
    DeliveryEvent,
    DeliveryEventType,
    DeliverySpeed,
    DeliveryStatus,
    PackageType,
    PaymentMethod,
    User,
    UserRole,
    VehicleType,
    WhoPays,
)
from app.modules.deliveries.schemas import (
    AvailableDeliveryResponse,
    CancelDeliveryRequest,
    CodeVerifyRequest,
    DeliverRequest,
    DeliveryCreate,
    DeliveryResponse,
    FailDeliveryRequest,
)
from app.modules.live.service import ACTIVE_LOCATION_STATUSES, get_courier_location
from app.modules.payments.money import cash_to_collect_kobo, settlement_for
from app.modules.payments.service import PaymentService
from app.modules.pricing.service import PricingService

settings = get_settings()

VALID_TRANSITIONS = {
    DeliveryStatus.REQUESTED: [
        DeliveryStatus.ASSIGNED,
        DeliveryStatus.CANCELLED,
        DeliveryStatus.EXPIRED,
        DeliveryStatus.FAILED,
    ],
    # ASSIGNED -> REQUESTED (courier release) is deliberately not a general
    # transition; only cancel_delivery's courier path may do it.
    DeliveryStatus.ASSIGNED: [
        DeliveryStatus.PICKED_UP,
        DeliveryStatus.CANCELLED,
        DeliveryStatus.FAILED,
    ],
    DeliveryStatus.PICKED_UP: [DeliveryStatus.IN_TRANSIT, DeliveryStatus.FAILED],
    DeliveryStatus.IN_TRANSIT: [DeliveryStatus.DELIVERED, DeliveryStatus.FAILED],
}

ACTIVE_STATUSES = [
    DeliveryStatus.REQUESTED,
    DeliveryStatus.ASSIGNED,
    DeliveryStatus.PICKED_UP,
    DeliveryStatus.IN_TRANSIT,
]

CODE_MAX_ATTEMPTS = 5
CODE_ATTEMPT_WINDOW_SECONDS = 3600

MAX_PHOTO_BYTES = 5 * 1024 * 1024


class PhotoData(NamedTuple):
    """One uploaded photo: raw bytes plus the declared content type.

    Both are validated against each other before anything is stored.
    """

    data: bytes
    content_type: str | None
PHOTO_KINDS = ("parcel", "pickup", "proof")
_WEBP_HEADER_BYTES = 12  # "RIFF" + size + "WEBP"

# Content type -> (extension, magic-byte check). Both the declared type
# and the actual bytes must agree; a renamed file is rejected.
_IMAGE_TYPES = {
    "image/jpeg": ("jpg", lambda b: b[:3] == b"\xff\xd8\xff"),
    "image/jpg": ("jpg", lambda b: b[:3] == b"\xff\xd8\xff"),
    "image/png": ("png", lambda b: b[:8] == b"\x89PNG\r\n\x1a\n"),
    "image/webp": (
        "webp",
        lambda b: len(b) >= _WEBP_HEADER_BYTES
        and b[:4] == b"RIFF"
        and b[8:_WEBP_HEADER_BYTES] == b"WEBP",
    ),
}


class DeliveryError(ValueError):
    """Delivery rule violation with the HTTP status the router should use.

    Messages are plain sentences: the frontend shows them directly.
    """

    status_code = 400


class DeliveryNotFoundError(DeliveryError):
    status_code = 404


class DeliveryForbiddenError(DeliveryError):
    status_code = 403


class DeliveryConflictError(DeliveryError):
    status_code = 409


def _new_code() -> str:
    return f"{secrets.randbelow(10000):04d}"


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _total_kobo(delivery: Delivery) -> int:
    if delivery.price_final_kobo is not None:
        return delivery.price_final_kobo
    return delivery.price_estimate_kobo + delivery.service_fee_kobo


class DeliveryService:
    def __init__(
        self,
        db: AsyncSession,
        redis_client: Any = None,
        storage: FileStorage | None = None,
        bus: DeliveryEventBus | None = None,
        payment_service: PaymentService | None = None,
    ):
        self.db = db
        self.pricing = PricingService(db)
        self.payments = payment_service or PaymentService(db)
        self._redis_client = redis_client
        self._storage = storage
        self.bus = bus or get_event_bus()

    @property
    def storage(self) -> FileStorage:
        if self._storage is None:
            self._storage = get_storage()
        return self._storage

    async def _publish_status(
        self, delivery: Delivery, event: str | None = None
    ) -> None:
        # Live events are hints; a bus/Redis failure must never fail the
        # delivery transition itself. Clients also safety-poll.
        with contextlib.suppress(Exception):
            await self.bus.publish_status(delivery.id, delivery.status.value, event)

    def _redis(self) -> Any:
        if self._redis_client is not None:
            return self._redis_client
        from app.core.redis import get_redis_client

        return get_redis_client()

    # -- create ----------------------------------------------------------

    async def create_delivery(
        self, customer_id: UUID, data: DeliveryCreate, idempotency_key: str | None = None
    ) -> DeliveryResponse:
        if idempotency_key:
            existing = await self._check_idempotency(customer_id, idempotency_key)
            if existing:
                return await self._build_response(existing, "customer", customer_id)

        customer = await self.db.get(User, customer_id)
        if not customer or customer.role != UserRole.CUSTOMER:
            raise DeliveryForbiddenError("Sign in as a customer to book a delivery.")

        scheduled_for = _aware(data.scheduled_for)
        speed = DeliverySpeed(data.speed)
        if speed == DeliverySpeed.SCHEDULED and scheduled_for is None:
            raise DeliveryError("Choose a day and time for this scheduled delivery.")
        if scheduled_for is not None:
            speed = DeliverySpeed.SCHEDULED
            if scheduled_for <= datetime.now(UTC):
                raise DeliveryError("Choose a pickup time in the future.")

        payment_method = (
            PaymentMethod.CASH_ON_DELIVERY
            if data.payment_method == "cash"
            else PaymentMethod(data.payment_method)
        )
        who_pays = WhoPays(data.who_pays)
        if who_pays == WhoPays.RECEIVER and payment_method in (
            PaymentMethod.CARD,
            PaymentMethod.TRANSFER,
        ):
            raise DeliveryError(
                "Receiver-pays card payment is not available yet. "
                "Choose cash on delivery when the receiver pays."
            )
        if data.cod_amount_kobo > 0 and payment_method != PaymentMethod.CASH_ON_DELIVERY:
            raise DeliveryError(
                "Cash to collect for the shop only applies to cash on "
                "delivery. Remove it or choose cash on delivery."
            )

        await self.pricing.validate_service_area(data.pickup_lat, data.pickup_lng)
        await self.pricing.validate_service_area(data.dropoff_lat, data.dropoff_lng)

        if await self._get_active_delivery_for_customer(customer_id):
            raise DeliveryConflictError(
                "You already have a delivery in progress. "
                "Finish or cancel it before booking another."
            )

        distance_km, duration_min, route_geometry = await self.pricing.get_route(
            data.pickup_lat, data.pickup_lng, data.dropoff_lat, data.dropoff_lng
        )
        vehicle_type = VehicleType(data.vehicle_type)
        breakdown = await self.pricing.calculate_breakdown(
            vehicle_type, distance_km, duration_min
        )
        # Stored separately; estimate + service fee is the quoted total.
        price_estimate = breakdown.total_kobo - breakdown.service_fee_kobo
        service_fee = breakdown.service_fee_kobo

        now = datetime.now(UTC)
        window = timedelta(minutes=settings.matching_delivery_expiry_minutes)
        # A scheduled delivery only starts expiring after its pickup time;
        # an instant one gets the matching window from now. Matching never
        # expires a delivery early just because no rider is online yet.
        expires_at = (scheduled_for + window) if scheduled_for else (now + window)

        delivery = Delivery(
            customer_id=customer_id,
            status=DeliveryStatus.REQUESTED,
            vehicle_type=vehicle_type,
            speed=speed,
            scheduled_for=scheduled_for,
            package_type=PackageType(data.package_type),
            quantity=data.quantity,
            fragile=data.fragile,
            receiver_name=data.receiver_name,
            receiver_phone=data.receiver_phone,
            gate_instruction=data.gate_instruction,
            pickup_photo_url=None,
            who_pays=who_pays,
            payment_method=payment_method,
            cod_amount_kobo=data.cod_amount_kobo,
            pickup_lat=Decimal(str(data.pickup_lat)),
            pickup_lng=Decimal(str(data.pickup_lng)),
            pickup_address=data.pickup_address,
            dropoff_lat=Decimal(str(data.dropoff_lat)),
            dropoff_lng=Decimal(str(data.dropoff_lng)),
            dropoff_address=data.dropoff_address,
            distance_km=Decimal(str(distance_km)),
            duration_min=duration_min,
            price_estimate_kobo=price_estimate,
            service_fee_kobo=service_fee,
            pickup_code=_new_code(),
            receiver_code=_new_code(),
            requested_at=now,
            expires_at=expires_at,
            route_geometry=route_geometry,
        )
        self.db.add(delivery)
        await self.db.flush()
        await self._log_event(delivery.id, DeliveryEventType.CREATED, "customer", customer_id)

        if idempotency_key:
            await self._store_idempotency(customer_id, idempotency_key, delivery.id)

        await self._start_matching(delivery)
        await self._publish_status(delivery, "created")
        return await self._build_response(delivery, "customer", customer_id)

    # -- read ------------------------------------------------------------

    async def get_delivery(
        self, delivery_id: UUID, user_id: UUID, user_role: str
    ) -> DeliveryResponse:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise DeliveryNotFoundError("We could not find that delivery.")
        self._check_viewer(delivery, user_id, user_role)
        await self._maybe_expire(delivery)
        return await self._build_response(delivery, user_role, user_id)

    async def get_my_active_delivery(
        self, user_id: UUID, user_role: str
    ) -> DeliveryResponse | None:
        """The caller's current active delivery, or None (router returns null)."""
        if user_role == "customer":
            delivery = await self._get_active_delivery_for_customer(user_id)
        elif user_role == "courier":
            delivery = await self._get_active_delivery_for_courier(user_id)
        else:
            raise DeliveryForbiddenError("Sign in to see your delivery.")
        if not delivery:
            return None
        return await self._build_response(delivery, user_role, user_id)

    async def list_available_deliveries(
        self, courier_id: UUID
    ) -> list[AvailableDeliveryResponse]:
        profile = await self._require_available_courier(courier_id)
        vehicle = await self._get_active_vehicle(profile.id)

        result = await self.db.execute(
            select(Delivery)
            .where(Delivery.status == DeliveryStatus.REQUESTED)
            .order_by(Delivery.requested_at.desc())
            .limit(50)
        )
        now = datetime.now(UTC)
        lead = timedelta(minutes=settings.matching_scheduled_lead_minutes)
        available: list[Delivery] = []
        for delivery in result.scalars().all():
            if await self._maybe_expire(delivery, now):
                continue
            scheduled_for = _aware(delivery.scheduled_for)
            if scheduled_for and scheduled_for > now + lead:
                # Too early to send a rider; it appears inside the lead window.
                continue
            if vehicle and vehicle.vehicle_type != delivery.vehicle_type.value:
                continue
            if not await self.payments.is_delivery_paid(delivery):
                # Unpaid card/transfer jobs are not rider work yet; COD
                # jobs are available immediately.
                continue
            available.append(delivery)

        if profile.current_lat is not None and profile.current_lng is not None:
            lat, lng = float(profile.current_lat), float(profile.current_lng)
            available.sort(
                key=lambda d: (
                    self._distance_km(lat, lng, float(d.pickup_lat), float(d.pickup_lng)),
                    -d.requested_at.timestamp(),
                )
            )
        return [self._build_available(delivery) for delivery in available]

    # -- lifecycle -------------------------------------------------------

    async def cancel_delivery(
        self, delivery_id: UUID, user_id: UUID, user_role: str, data: CancelDeliveryRequest
    ) -> DeliveryResponse:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise DeliveryNotFoundError("We could not find that delivery.")
        self._check_viewer(delivery, user_id, user_role)
        await self._maybe_expire(delivery)

        if user_role == "courier":
            # A rider backing out before pickup must not kill the customer's
            # booking: release it back to REQUESTED for another rider.
            if delivery.status != DeliveryStatus.ASSIGNED:
                raise DeliveryConflictError(
                    "You can only drop this job before pickup. "
                    "If something is wrong after pickup, report a problem instead."
                )
            await self._release_delivery(delivery, user_id, data.reason)
            return await self._build_response(delivery, user_role, user_id)

        if delivery.status not in [DeliveryStatus.REQUESTED, DeliveryStatus.ASSIGNED]:
            raise DeliveryConflictError(
                "This delivery can no longer be cancelled. "
                "Contact support if you need help."
            )
        await self._transition_status(
            delivery, DeliveryStatus.CANCELLED, user_role, user_id, {"reason": data.reason}
        )
        delivery.cancellation_reason = data.reason
        delivery.cancelled_by_role = user_role
        delivery.cancelled_at = datetime.now(UTC)
        # Paid card/transfer -> refund_pending + Paystack refund attempt;
        # unpaid attempts are abandoned. Never blocks the cancel itself.
        await self.payments.refund_for_cancelled_delivery(delivery)
        return await self._build_response(delivery, user_role, user_id)

    async def accept_delivery(self, delivery_id: UUID, courier_id: UUID) -> DeliveryResponse:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise DeliveryNotFoundError("We could not find that delivery.")
        await self._maybe_expire(delivery)
        if delivery.status == DeliveryStatus.EXPIRED:
            raise DeliveryConflictError(
                "This request has expired. The customer will need to book again."
            )
        if delivery.status != DeliveryStatus.REQUESTED:
            raise DeliveryConflictError(
                "This delivery is no longer available. Another rider may have accepted it."
            )
        scheduled_for = _aware(delivery.scheduled_for)
        lead = timedelta(minutes=settings.matching_scheduled_lead_minutes)
        if scheduled_for and scheduled_for > datetime.now(UTC) + lead:
            raise DeliveryConflictError(
                "This delivery is booked for later. It will open for riders "
                "closer to the pickup time."
            )

        await self.payments.assert_delivery_paid_for_accept(delivery)
        profile = await self._require_available_courier(courier_id)
        vehicle = await self._get_active_vehicle(profile.id)
        if vehicle and vehicle.vehicle_type != delivery.vehicle_type.value:
            raise DeliveryConflictError(
                f"This delivery needs a {delivery.vehicle_type.value}. "
                "Your registered vehicle cannot take it."
            )
        if await self._get_active_delivery_for_courier(courier_id):
            raise DeliveryConflictError(
                "Finish your current delivery before accepting another one."
            )

        # Conditional row lock keeps accept atomic: two couriers cannot win
        # one delivery. Re-check status under the lock.
        try:
            result = await self.db.execute(
                select(Delivery)
                .where(Delivery.id == delivery_id, Delivery.status == DeliveryStatus.REQUESTED)
                .with_for_update(nowait=True)
            )
        except DBAPIError as exc:
            raise DeliveryConflictError(
                "This delivery is no longer available. Another rider may have accepted it."
            ) from exc
        locked = result.scalars().first()
        if not locked:
            raise DeliveryConflictError(
                "This delivery is no longer available. Another rider may have accepted it."
            )

        delivery.courier_id = courier_id
        await self._transition_status(delivery, DeliveryStatus.ASSIGNED, "courier", courier_id)
        delivery.assigned_at = datetime.now(UTC)
        return await self._build_response(delivery, "courier", courier_id)

    async def arrive_at_pickup(self, delivery_id: UUID, courier_id: UUID) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status != DeliveryStatus.ASSIGNED:
            raise DeliveryConflictError("This delivery is not waiting for pickup any more.")
        if delivery.arrived_pickup_at is None:
            delivery.arrived_pickup_at = datetime.now(UTC)
            await self._log_event(
                delivery.id, DeliveryEventType.ARRIVED_PICKUP, "courier", courier_id
            )
            await self._publish_status(delivery, "arrived_pickup")
        return await self._build_response(delivery, "courier", courier_id)

    async def pickup_delivery(
        self, delivery_id: UUID, courier_id: UUID, data: CodeVerifyRequest
    ) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status != DeliveryStatus.ASSIGNED:
            raise DeliveryConflictError("This delivery is not waiting for pickup any more.")
        # Arrive is its own step in the UI, but pickup is not hard-blocked
        # when a rider forgets to tap it; the code is the real gate.
        if photo_kind_of(delivery.pickup_photo_url) != "pickup":
            raise DeliveryConflictError(
                "Take a pickup photo first, then enter the pickup code."
            )
        await self._verify_code(delivery, "pickup", delivery.pickup_code, data.code)
        delivery.pickup_code_verified_at = datetime.now(UTC)
        await self._log_event(
            delivery.id, DeliveryEventType.PICKUP_CODE_VERIFIED, "courier", courier_id
        )
        await self._transition_status(delivery, DeliveryStatus.PICKED_UP, "courier", courier_id)
        delivery.picked_up_at = datetime.now(UTC)
        return await self._build_response(delivery, "courier", courier_id)

    async def start_transit(self, delivery_id: UUID, courier_id: UUID) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status != DeliveryStatus.PICKED_UP:
            raise DeliveryConflictError("Confirm pickup with the pickup code first.")
        await self._transition_status(delivery, DeliveryStatus.IN_TRANSIT, "courier", courier_id)
        delivery.in_transit_at = datetime.now(UTC)
        return await self._build_response(delivery, "courier", courier_id)

    async def complete_delivery(
        self, delivery_id: UUID, courier_id: UUID, data: DeliverRequest
    ) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status == DeliveryStatus.PICKED_UP:
            raise DeliveryConflictError("Tap “I am on my way” before completing this delivery.")
        if delivery.status != DeliveryStatus.IN_TRANSIT:
            raise DeliveryConflictError("This delivery is not on its way any more.")
        if photo_kind_of(delivery.proof_photo_url) != "proof":
            raise DeliveryConflictError(
                "Take a delivery photo before completing."
            )
        # Check before consuming a code attempt: an unpaid card job can
        # never settle, so completion must not proceed.
        await self.payments.assert_settleable(delivery)
        await self._verify_code(delivery, "receiver", delivery.receiver_code, data.receiver_code)
        delivery.receiver_code_verified_at = datetime.now(UTC)
        await self._log_event(
            delivery.id, DeliveryEventType.RECEIVER_CODE_VERIFIED, "courier", courier_id
        )
        await self._transition_status(delivery, DeliveryStatus.DELIVERED, "courier", courier_id)
        delivery.delivered_at = datetime.now(UTC)
        # Settlement is in the same transaction: delivered status and
        # ledger entries commit or roll back together, exactly once via
        # deterministic ledger references.
        await self.payments.settle_delivery(delivery)

        profile = await self._get_courier_profile(courier_id)
        if profile:
            profile.total_deliveries += 1
        return await self._build_response(delivery, "courier", courier_id)

    async def fail_delivery(
        self, delivery_id: UUID, courier_id: UUID, data: FailDeliveryRequest
    ) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status not in [
            DeliveryStatus.ASSIGNED,
            DeliveryStatus.PICKED_UP,
            DeliveryStatus.IN_TRANSIT,
        ]:
            raise DeliveryConflictError("This delivery can no longer be marked as failed.")
        await self._transition_status(
            delivery, DeliveryStatus.FAILED, "courier", courier_id, {"reason": data.reason}
        )
        delivery.failure_reason = data.reason
        delivery.failed_at = datetime.now(UTC)
        return await self._build_response(delivery, "courier", courier_id)


    # -- photos ----------------------------------------------------------

    @staticmethod
    def _check_photo_permission(
        delivery: Delivery, user_id: UUID, user_role: str, kind: str
    ) -> None:
        """Who may upload which photo, and when. Wrong owner reads as
        not-found so delivery ids cannot be probed."""
        if kind == "parcel":
            if user_role != "customer" or delivery.customer_id != user_id:
                raise DeliveryNotFoundError("We could not find that delivery.")
            if delivery.status not in (
                DeliveryStatus.REQUESTED,
                DeliveryStatus.ASSIGNED,
            ):
                raise DeliveryConflictError(
                    "The parcel has already been picked up, "
                    "so its photo can no longer be changed."
                )
            return
        if user_role != "courier" or delivery.courier_id != user_id:
            raise DeliveryNotFoundError(
                "We could not find that delivery on your account."
            )
        if kind == "pickup" and delivery.status != DeliveryStatus.ASSIGNED:
            raise DeliveryConflictError(
                "Take the pickup photo when you arrive, before confirming pickup."
            )
        if kind == "proof" and delivery.status != DeliveryStatus.IN_TRANSIT:
            raise DeliveryConflictError(
                "Take the delivery photo when you arrive, "
                "before entering the receiver code."
            )

    async def upload_photo(
        self,
        delivery_id: UUID,
        user_id: UUID,
        user_role: str,
        kind: str,
        photo: PhotoData,
    ) -> DeliveryResponse:
        """Store a parcel / pickup / proof photo for a delivery.

        - parcel: customer owner, before pickup (optional, helps rider).
        - pickup: assigned courier, while assigned. Required to pick up.
        - proof: assigned courier, while in transit. Required to complete.
        """
        if kind not in PHOTO_KINDS:
            raise DeliveryError("Choose a parcel, pickup, or delivery photo.")
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise DeliveryNotFoundError("We could not find that delivery.")
        await self._maybe_expire(delivery)

        self._check_photo_permission(delivery, user_id, user_role, kind)

        sanitized = self._validate_image(photo.data, photo.content_type)
        key = f"deliveries/{delivery.id}/{kind}/{uuid4().hex}.{sanitized.extension}"
        try:
            self.storage.put(key, sanitized.data, sanitized.content_type)
        except StorageError as error:
            raise DeliveryError(str(error)) from error

        if kind == "proof":
            old_key = delivery.proof_photo_url
            delivery.proof_photo_url = key
        else:
            # Parcel and pickup photos share the pickup column; the
            # rider's pickup photo replaces the customer's parcel photo
            # as the receipt's pickup proof.
            old_key = delivery.pickup_photo_url
            delivery.pickup_photo_url = key
        if old_key and old_key != key and is_photo_key(old_key):
            with contextlib.suppress(Exception):
                self.storage.delete(old_key)
        await self.db.flush()
        await self._log_event(
            delivery.id,
            DeliveryEventType.PHOTO_UPLOADED,
            user_role,
            user_id,
            {"kind": kind},
        )
        await self._publish_status(delivery, "photo_uploaded")
        return await self._build_response(delivery, user_role, user_id)

    @staticmethod
    def _validate_image(data: bytes, content_type: str | None) -> SanitizedImage:
        """Magic-byte check, then decode/re-encode with metadata stripped."""
        if not data:
            raise DeliveryError("That photo was empty. Take it again and retry.")
        if len(data) > MAX_PHOTO_BYTES:
            raise DeliveryError(
                "That photo is too large. Keep it under 5 MB and try again."
            )
        declared = (content_type or "").split(";")[0].strip().lower()
        entry = _IMAGE_TYPES.get(declared)
        if entry is None:
            raise DeliveryError("Use a JPEG, PNG, or WebP photo.")
        extension, magic_matches = entry
        if not magic_matches(data):
            raise DeliveryError(
                "That file does not look like the photo it claims to be. "
                "Take the photo again and retry."
            )
        try:
            return sanitize_image(data, extension)
        except ImageSanitizationError as error:
            raise DeliveryError(str(error)) from error

    async def get_photo_file(
        self, key: str, user_id: UUID, user_role: str
    ) -> tuple[bytes, str]:
        """Read a locally stored photo after an ownership check.

        With S3 configured, responses carry presigned URLs instead and
        this endpoint has nothing to serve.
        """
        if not is_photo_key(key):
            raise DeliveryNotFoundError("We could not find that photo.")
        delivery = None
        for column in (Delivery.pickup_photo_url, Delivery.proof_photo_url):
            result = await self.db.execute(select(Delivery).where(column == key))
            delivery = result.scalars().first()
            if delivery:
                break
        if not delivery:
            raise DeliveryNotFoundError("We could not find that photo.")
        self._check_viewer(delivery, user_id, user_role)
        storage = self.storage
        if not isinstance(storage, LocalFileStorage):
            raise DeliveryNotFoundError("We could not find that photo.")
        try:
            return storage.read(key)
        except StorageError as error:
            raise DeliveryNotFoundError("We could not find that photo.") from error

    # -- matching / expiry -----------------------------------------------

    async def _start_matching(self, delivery: Delivery):
        # Matching only notifies nearby couriers. The delivery stays
        # REQUESTED until a courier accepts or the matching window ends;
        # having no rider online right now must not expire the booking.
        with contextlib.suppress(Exception):
            for radius_km in [
                settings.matching_initial_radius_km,
                settings.matching_expanded_radius_km,
                settings.matching_max_radius_km,
            ]:
                couriers = await self._get_nearby_couriers(
                    delivery.pickup_lat, delivery.pickup_lng, radius_km
                )
                if couriers:
                    for courier_id in couriers:
                        await self._notify_courier_request(delivery.id, courier_id)
                    return

    async def _maybe_expire(self, delivery: Delivery, now: datetime | None = None) -> bool:
        """Lazy expiry: an unaccepted request past its window becomes EXPIRED.

        Scheduled deliveries never expire before their pickup time; their
        expires_at is already scheduled_for + matching window.
        """
        if delivery.status != DeliveryStatus.REQUESTED:
            return False
        expires_at = _aware(delivery.expires_at)
        if expires_at is None:
            return False
        now = now or datetime.now(UTC)
        scheduled_for = _aware(delivery.scheduled_for)
        if scheduled_for and now <= scheduled_for:
            return False
        if now <= expires_at:
            return False
        await self._transition_status(
            delivery, DeliveryStatus.EXPIRED, "system", delivery.customer_id
        )
        return True

    async def _release_delivery(self, delivery: Delivery, courier_id: UUID, reason: str):
        delivery.status = DeliveryStatus.REQUESTED
        delivery.courier_id = None
        delivery.assigned_at = None
        delivery.arrived_pickup_at = None
        now = datetime.now(UTC)
        window = timedelta(minutes=settings.matching_delivery_expiry_minutes)
        scheduled_for = _aware(delivery.scheduled_for)
        if scheduled_for and scheduled_for > now:
            fresh_expiry = scheduled_for + window
        else:
            fresh_expiry = now + window
        if _aware(delivery.expires_at) is None or _aware(delivery.expires_at) < fresh_expiry:
            delivery.expires_at = fresh_expiry
        await self._log_event(
            delivery.id,
            DeliveryEventType.RELEASED,
            "courier",
            courier_id,
            {"reason": reason},
        )
        await self._publish_status(delivery, "released")

    async def _get_nearby_couriers(
        self, lat: Decimal, lng: Decimal, radius_km: float
    ) -> list[UUID]:
        redis = self._redis()
        if redis is None:
            return []
        try:
            nearby = await redis.georadius(
                "couriers:online", float(lng), float(lat), radius_km, unit="km", withdist=True
            )
        except Exception:
            return []
        courier_ids = []
        for member in nearby or []:
            try:
                courier_id = UUID(member[0])
            except (ValueError, IndexError, TypeError):
                continue
            profile = await self._get_courier_profile(courier_id)
            if (
                profile
                and profile.status == CourierStatus.APPROVED
                and profile.is_online
                and not await self._get_active_delivery_for_courier(courier_id)
            ):
                courier_ids.append(courier_id)
        return courier_ids

    async def _notify_courier_request(self, delivery_id: UUID, courier_id: UUID):
        # Push/WebSocket notification lands with the live-ops phase. Riders
        # poll GET /deliveries/available until then.
        return None

    # -- codes -----------------------------------------------------------

    async def _verify_code(
        self, delivery: Delivery, kind: str, expected: str | None, provided: str
    ) -> None:
        """Constant-time code check with a Redis attempt limit.

        Without Redis there is no attempt counter, so wrong codes are only
        rejected, not locked out — run Redis in production.
        """
        label = "pickup" if kind == "pickup" else "receiver"
        redis = self._redis()
        key = f"delivery:code-attempts:{delivery.id}:{kind}"
        attempts = 0
        if redis is not None:
            with contextlib.suppress(Exception):
                attempts = int(await redis.get(key) or 0)
            if attempts >= CODE_MAX_ATTEMPTS:
                raise DeliveryConflictError(
                    f"Too many wrong {label} codes. Wait a while, then ask "
                    f"the {'sender' if kind == 'pickup' else 'receiver'} to "
                    "read the code again, or contact support."
                )
        if expected and hmac.compare_digest(expected, provided):
            if redis is not None:
                with contextlib.suppress(Exception):
                    await redis.delete(key)
            return
        if redis is not None:
            with contextlib.suppress(Exception):
                attempts = int(await redis.incr(key))
                await redis.expire(key, CODE_ATTEMPT_WINDOW_SECONDS)
            left = max(0, CODE_MAX_ATTEMPTS - attempts)
            if left == 0:
                raise DeliveryConflictError(
                    f"Too many wrong {label} codes. Wait a while, then ask "
                    f"the {'sender' if kind == 'pickup' else 'receiver'} to "
                    "read the code again, or contact support."
                )
            raise DeliveryError(
                f"That {label} code does not match. Check it and try again. "
                f"{left} {'try' if left == 1 else 'tries'} left."
            )
        raise DeliveryError(f"That {label} code does not match. Check it and try again.")

    # -- helpers ---------------------------------------------------------

    def _check_viewer(self, delivery: Delivery, user_id: UUID, user_role: str) -> None:
        if user_role == "admin":
            return
        if user_role == "customer" and delivery.customer_id == user_id:
            return
        if user_role == "courier" and delivery.courier_id == user_id:
            return
        # 404, not 403: do not confirm another customer's delivery exists.
        raise DeliveryNotFoundError("We could not find that delivery.")

    async def _require_available_courier(self, courier_id: UUID) -> CourierProfile:
        courier = await self.db.get(User, courier_id)
        if not courier or courier.role != UserRole.COURIER:
            raise DeliveryForbiddenError("Sign in as a rider to see delivery requests.")
        profile = await self._get_courier_profile(courier_id)
        if not profile or profile.status != CourierStatus.APPROVED:
            raise DeliveryForbiddenError(
                "Your rider account is still waiting for approval, "
                "so you cannot take deliveries yet."
            )
        if not profile.is_online:
            raise DeliveryConflictError("Go online to see and accept delivery requests.")
        await self.payments.assert_courier_can_work(courier_id)
        return profile

    async def _get_courier_profile(self, courier_user_id: UUID) -> CourierProfile | None:
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == courier_user_id)
        )
        return result.scalars().first()

    async def _get_active_vehicle(self, profile_id: UUID) -> CourierVehicle | None:
        result = await self.db.execute(
            select(CourierVehicle)
            .where(
                CourierVehicle.courier_id == profile_id,
                CourierVehicle.is_active == True,  # noqa: E712
            )
            .limit(1)
        )
        return result.scalars().first()

    async def _get_active_delivery_for_customer(self, customer_id: UUID) -> Delivery | None:
        result = await self.db.execute(
            select(Delivery)
            .where(
                Delivery.customer_id == customer_id, Delivery.status.in_(ACTIVE_STATUSES)
            )
            .order_by(Delivery.requested_at.desc())
        )
        for delivery in result.scalars().all():
            if await self._maybe_expire(delivery):
                continue
            return delivery
        return None

    async def _get_active_delivery_for_courier(self, courier_id: UUID) -> Delivery | None:
        result = await self.db.execute(
            select(Delivery)
            .where(
                Delivery.courier_id == courier_id, Delivery.status.in_(ACTIVE_STATUSES)
            )
            .order_by(Delivery.requested_at.desc())
        )
        return result.scalars().first()

    async def _get_delivery_for_courier(self, delivery_id: UUID, courier_id: UUID) -> Delivery:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery or delivery.courier_id != courier_id:
            raise DeliveryNotFoundError("We could not find that delivery on your account.")
        return delivery

    async def _transition_status(
        self,
        delivery: Delivery,
        new_status: DeliveryStatus,
        actor_role: str,
        actor_id: UUID,
        metadata: dict | None = None,
    ):
        if new_status not in VALID_TRANSITIONS.get(delivery.status, []):
            raise DeliveryConflictError(
                "This delivery has moved on, so that step is no longer available. "
                "Refresh to see where it is now."
            )
        delivery.status = new_status
        event_type = {
            DeliveryStatus.ASSIGNED: DeliveryEventType.ASSIGNED,
            DeliveryStatus.PICKED_UP: DeliveryEventType.PICKED_UP,
            DeliveryStatus.IN_TRANSIT: DeliveryEventType.IN_TRANSIT,
            DeliveryStatus.DELIVERED: DeliveryEventType.DELIVERED,
            DeliveryStatus.CANCELLED: DeliveryEventType.CANCELLED,
            DeliveryStatus.EXPIRED: DeliveryEventType.EXPIRED,
            DeliveryStatus.FAILED: DeliveryEventType.FAILED,
        }.get(new_status, DeliveryEventType.CREATED)
        await self._log_event(delivery.id, event_type, actor_role, actor_id, metadata)
        await self._publish_status(delivery, event_type.value)

    async def _log_event(
        self,
        delivery_id: UUID,
        event_type: DeliveryEventType,
        actor_role: str,
        actor_id: UUID,
        metadata: dict | None = None,
    ):
        self.db.add(
            DeliveryEvent(
                delivery_id=delivery_id,
                event_type=event_type,
                actor_role=actor_role,
                actor_id=actor_id,
                event_metadata=metadata,
            )
        )

    async def _check_idempotency(self, customer_id: UUID, key: str) -> Delivery | None:
        # Scoped to the customer: another customer reusing the same key must
        # never receive this delivery (codes included). Without Redis the
        # active-delivery check below still prevents a duplicate booking.
        redis = self._redis()
        if redis is None:
            return None
        try:
            delivery_id_str = await redis.get(f"idempotency:delivery:{customer_id}:{key}")
        except Exception:
            return None
        if delivery_id_str:
            delivery = await self.db.get(Delivery, UUID(delivery_id_str))
            if delivery and delivery.customer_id == customer_id:
                await self._maybe_expire(delivery)
                return delivery
        return None

    async def _store_idempotency(self, customer_id: UUID, key: str, delivery_id: UUID):
        redis = self._redis()
        if redis is None:
            return
        with contextlib.suppress(Exception):
            await redis.setex(f"idempotency:delivery:{customer_id}:{key}", 3600, str(delivery_id))

    @staticmethod
    def _distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        radius = 6371.0
        dlat = math.radians(lat2 - lat1)
        dlng = math.radians(lng2 - lng1)
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
        )
        return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    def _build_available(self, delivery: Delivery) -> AvailableDeliveryResponse:
        return AvailableDeliveryResponse(
            id=str(delivery.id),
            pickup_address=delivery.pickup_address,
            dropoff_address=delivery.dropoff_address,
            package_type=delivery.package_type.value,
            quantity=delivery.quantity,
            fragile=delivery.fragile,
            vehicle_type=delivery.vehicle_type.value,
            speed=delivery.speed.value,
            scheduled_for=delivery.scheduled_for,
            distance_km=float(delivery.distance_km) if delivery.distance_km else None,
            duration_min=delivery.duration_min,
            total_kobo=_total_kobo(delivery),
            cod_amount_kobo=delivery.cod_amount_kobo or 0,
            cash_to_collect_kobo=cash_to_collect_kobo(delivery),
            payment_status=(
                "cod_due"
                if delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY
                else "paid"
            ),
            who_pays=delivery.who_pays.value,
            payment_method=delivery.payment_method.value,
            receiver_first_name=(delivery.receiver_name or "").split(" ")[0],
            requested_at=delivery.requested_at,
            expires_at=delivery.expires_at,
        )

    async def _build_response(
        self, delivery: Delivery, viewer_role: str, viewer_id: UUID
    ) -> DeliveryResponse:
        courier_info = None
        vehicle_info = None
        if delivery.courier_id:
            courier = await self.db.get(User, delivery.courier_id)
            profile = await self._get_courier_profile(delivery.courier_id)
            if courier:
                courier_info = {
                    "id": str(courier.id),
                    "full_name": courier.full_name,
                    "phone": courier.phone,
                    "rating": float(profile.rating) if profile else 5.0,
                    "total_deliveries": profile.total_deliveries if profile else 0,
                }
            if profile:
                vehicle = await self._get_active_vehicle(profile.id)
                if vehicle:
                    vehicle_info = {
                        "plate_number": vehicle.plate_number,
                        "make": vehicle.make,
                        "model": vehicle.model,
                        "color": vehicle.color,
                        "vehicle_type": vehicle.vehicle_type,
                    }

        # Codes belong to the customer only. The rider must ask for them in
        # person; the API never hands them to a courier or an admin.
        show_codes = viewer_role == "customer" and delivery.customer_id == viewer_id

        # Photo columns hold storage keys, never public URLs. Hand out a
        # short-lived signed URL (S3) or the authenticated local file
        # path. Anything that is not one of our keys is not exposed.
        def photo_url(key: str | None) -> str | None:
            if not is_photo_key(key):
                return None
            try:
                return self.storage.url_for(key)  # type: ignore[arg-type]
            except StorageError:
                return None

        # Live rider position only while the job is active, and only to
        # viewers who already passed the ownership check for this
        # delivery (customer owner, assigned courier, admin).
        courier_location = None
        if delivery.courier_id and delivery.status in ACTIVE_LOCATION_STATUSES:
            courier_location = await get_courier_location(
                self.db, self._redis(), delivery.courier_id
            )

        return DeliveryResponse(
            id=str(delivery.id),
            status=delivery.status.value,
            vehicle_type=delivery.vehicle_type.value,
            speed=delivery.speed.value,
            scheduled_for=delivery.scheduled_for,
            package_type=delivery.package_type.value,
            quantity=delivery.quantity,
            fragile=delivery.fragile,
            receiver_name=delivery.receiver_name,
            receiver_phone=delivery.receiver_phone,
            gate_instruction=delivery.gate_instruction,
            pickup_photo_url=photo_url(delivery.pickup_photo_url),
            proof_photo_url=photo_url(delivery.proof_photo_url),
            who_pays=delivery.who_pays.value,
            payment_method=delivery.payment_method.value,
            pickup_lat=float(delivery.pickup_lat),
            pickup_lng=float(delivery.pickup_lng),
            pickup_address=delivery.pickup_address,
            dropoff_lat=float(delivery.dropoff_lat),
            dropoff_lng=float(delivery.dropoff_lng),
            dropoff_address=delivery.dropoff_address,
            distance_km=float(delivery.distance_km) if delivery.distance_km else None,
            duration_min=delivery.duration_min,
            price_estimate_kobo=delivery.price_estimate_kobo,
            total_kobo=_total_kobo(delivery),
            price_final_kobo=delivery.price_final_kobo,
            commission_kobo=delivery.commission_kobo,
            service_fee_kobo=delivery.service_fee_kobo,
            cod_amount_kobo=delivery.cod_amount_kobo or 0,
            cash_to_collect_kobo=cash_to_collect_kobo(delivery),
            payment_status=await self.payments.delivery_payment_status(delivery),
            courier_earning_kobo=(
                settlement_for(delivery, settings.commission_bps).earning_kobo
                if viewer_role in ("courier", "admin")
                else None
            ),
            pickup_code=delivery.pickup_code if show_codes else None,
            receiver_code=delivery.receiver_code if show_codes else None,
            requested_at=delivery.requested_at,
            assigned_at=delivery.assigned_at,
            arrived_pickup_at=delivery.arrived_pickup_at,
            picked_up_at=delivery.picked_up_at,
            in_transit_at=delivery.in_transit_at,
            delivered_at=delivery.delivered_at,
            cancelled_at=delivery.cancelled_at,
            failed_at=delivery.failed_at,
            expires_at=delivery.expires_at,
            cancellation_reason=delivery.cancellation_reason,
            failure_reason=delivery.failure_reason,
            cancelled_by_role=delivery.cancelled_by_role,
            courier=courier_info,
            vehicle=vehicle_info,
            courier_location=courier_location,
        )
