import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.redis import get_redis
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
    ServiceArea,
    User,
    UserRole,
    VehicleType,
    WhoPays,
)
from app.modules.deliveries.schemas import (
    CancelDeliveryRequest,
    CodeVerifyRequest,
    DeliverRequest,
    DeliveryCreate,
    DeliveryResponse,
    FailDeliveryRequest,
)
from app.modules.pricing.service import PricingService

settings = get_settings()

VALID_TRANSITIONS = {
    DeliveryStatus.REQUESTED: [
        DeliveryStatus.ASSIGNED,
        DeliveryStatus.CANCELLED,
        DeliveryStatus.EXPIRED,
        DeliveryStatus.FAILED,
    ],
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


def _new_code() -> str:
    return f"{secrets.randbelow(10000):04d}"


class DeliveryService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.pricing = PricingService(db)

    async def create_delivery(
        self, customer_id: UUID, data: DeliveryCreate, idempotency_key: str | None = None
    ) -> DeliveryResponse:
        if idempotency_key:
            existing = await self._check_idempotency(idempotency_key)
            if existing:
                return await self._build_response(existing)

        await self._validate_service_area(data.pickup_lat, data.pickup_lng)
        await self._validate_service_area(data.dropoff_lat, data.dropoff_lng)

        customer = await self.db.get(User, customer_id)
        if not customer or customer.role != UserRole.CUSTOMER:
            raise ValueError("Customer not found")

        if await self._get_active_delivery_for_customer(customer_id):
            raise ValueError("Customer already has an active delivery")

        distance_km, duration_min, route_geometry = await self._get_route(
            data.pickup_lat, data.pickup_lng, data.dropoff_lat, data.dropoff_lng
        )
        vehicle_type = VehicleType(data.vehicle_type)
        price_estimate = await self.pricing.calculate_price(
            vehicle_type, distance_km, duration_min
        )
        service_fee = await self.pricing.get_service_fee(vehicle_type)

        delivery = Delivery(
            customer_id=customer_id,
            status=DeliveryStatus.REQUESTED,
            vehicle_type=vehicle_type,
            speed=DeliverySpeed(data.speed),
            scheduled_for=data.scheduled_for,
            package_type=PackageType(data.package_type),
            quantity=data.quantity,
            fragile=data.fragile,
            receiver_name=data.receiver_name,
            receiver_phone=data.receiver_phone,
            gate_instruction=data.gate_instruction,
            pickup_photo_url=data.pickup_photo_url,
            who_pays=WhoPays(data.who_pays),
            payment_method=PaymentMethod(data.payment_method),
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
            requested_at=datetime.now(UTC),
            expires_at=datetime.now(UTC)
            + timedelta(minutes=settings.matching_delivery_expiry_minutes),
            route_geometry=route_geometry,
        )
        self.db.add(delivery)
        await self.db.flush()
        await self._log_event(delivery.id, DeliveryEventType.CREATED, "customer", customer_id)

        if idempotency_key:
            await self._store_idempotency(idempotency_key, delivery.id)

        await self._start_matching(delivery)
        return await self._build_response(delivery)

    async def get_delivery(
        self, delivery_id: UUID, user_id: UUID, user_role: str
    ) -> DeliveryResponse:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise ValueError("Delivery not found")
        if user_role == "customer" and delivery.customer_id != user_id:
            raise ValueError("Not authorized")
        if user_role == "courier" and delivery.courier_id != user_id:
            raise ValueError("Not authorized")
        return await self._build_response(delivery)

    async def cancel_delivery(
        self, delivery_id: UUID, user_id: UUID, user_role: str, data: CancelDeliveryRequest
    ) -> DeliveryResponse:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise ValueError("Delivery not found")
        if user_role == "customer" and delivery.customer_id != user_id:
            raise ValueError("Not authorized")
        if user_role == "courier" and delivery.courier_id != user_id:
            raise ValueError("Not authorized")
        if delivery.status not in [DeliveryStatus.REQUESTED, DeliveryStatus.ASSIGNED]:
            raise ValueError(f"Cannot cancel delivery in {delivery.status.value} status")

        await self._transition_status(
            delivery, DeliveryStatus.CANCELLED, user_role, user_id, {"reason": data.reason}
        )
        delivery.cancellation_reason = data.reason
        delivery.cancelled_by_role = user_role
        delivery.cancelled_at = datetime.now(UTC)
        return await self._build_response(delivery)

    async def accept_delivery(self, delivery_id: UUID, courier_id: UUID) -> DeliveryResponse:
        # Conditional row lock keeps accept atomic: two couriers cannot win one delivery.
        result = await self.db.execute(
            select(Delivery)
            .where(Delivery.id == delivery_id, Delivery.status == DeliveryStatus.REQUESTED)
            .with_for_update(nowait=True)
        )
        delivery = result.scalars().first()
        if not delivery:
            raise ValueError("Delivery not found or no longer available")

        courier = await self.db.get(User, courier_id)
        if not courier or courier.role != UserRole.COURIER:
            raise ValueError("Courier not found")

        profile = await self._get_courier_profile(courier_id)
        if not profile or profile.status != CourierStatus.APPROVED or not profile.is_online:
            raise ValueError("Courier not available")
        if await self._get_active_delivery_for_courier(courier_id):
            raise ValueError("Courier already has an active delivery")

        delivery.courier_id = courier_id
        await self._transition_status(delivery, DeliveryStatus.ASSIGNED, "courier", courier_id)
        delivery.assigned_at = datetime.now(UTC)
        return await self._build_response(delivery)

    async def arrive_at_pickup(self, delivery_id: UUID, courier_id: UUID) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status != DeliveryStatus.ASSIGNED:
            raise ValueError(f"Delivery must be assigned, current: {delivery.status.value}")
        delivery.arrived_pickup_at = datetime.now(UTC)
        await self._log_event(
            delivery.id, DeliveryEventType.ARRIVED_PICKUP, "courier", courier_id
        )
        return await self._build_response(delivery)

    async def pickup_delivery(
        self, delivery_id: UUID, courier_id: UUID, data: CodeVerifyRequest
    ) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status != DeliveryStatus.ASSIGNED:
            raise ValueError(f"Delivery must be assigned, current: {delivery.status.value}")
        if not delivery.pickup_code or delivery.pickup_code != data.code:
            raise ValueError("Invalid pickup code")

        delivery.pickup_code_verified_at = datetime.now(UTC)
        await self._log_event(
            delivery.id, DeliveryEventType.PICKUP_CODE_VERIFIED, "courier", courier_id
        )
        await self._transition_status(delivery, DeliveryStatus.PICKED_UP, "courier", courier_id)
        delivery.picked_up_at = datetime.now(UTC)
        return await self._build_response(delivery)

    async def start_transit(self, delivery_id: UUID, courier_id: UUID) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status != DeliveryStatus.PICKED_UP:
            raise ValueError(f"Delivery must be picked up, current: {delivery.status.value}")
        await self._transition_status(delivery, DeliveryStatus.IN_TRANSIT, "courier", courier_id)
        delivery.in_transit_at = datetime.now(UTC)
        return await self._build_response(delivery)

    async def complete_delivery(
        self, delivery_id: UUID, courier_id: UUID, data: DeliverRequest
    ) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status != DeliveryStatus.IN_TRANSIT:
            raise ValueError(f"Delivery must be in transit, current: {delivery.status.value}")
        if not delivery.receiver_code or delivery.receiver_code != data.receiver_code:
            raise ValueError("Invalid receiver code")

        delivery.receiver_code_verified_at = datetime.now(UTC)
        if data.proof_photo_url:
            delivery.proof_photo_url = data.proof_photo_url
        await self._log_event(
            delivery.id, DeliveryEventType.RECEIVER_CODE_VERIFIED, "courier", courier_id
        )
        await self._transition_status(delivery, DeliveryStatus.DELIVERED, "courier", courier_id)
        delivery.delivered_at = datetime.now(UTC)
        delivery.price_final_kobo = delivery.price_estimate_kobo + delivery.service_fee_kobo

        profile = await self._get_courier_profile(courier_id)
        if profile:
            profile.total_deliveries += 1
        return await self._build_response(delivery)

    async def fail_delivery(
        self, delivery_id: UUID, courier_id: UUID, data: FailDeliveryRequest
    ) -> DeliveryResponse:
        delivery = await self._get_delivery_for_courier(delivery_id, courier_id)
        if delivery.status not in [
            DeliveryStatus.ASSIGNED,
            DeliveryStatus.PICKED_UP,
            DeliveryStatus.IN_TRANSIT,
        ]:
            raise ValueError(f"Cannot fail delivery in {delivery.status.value} status")
        await self._transition_status(
            delivery, DeliveryStatus.FAILED, "courier", courier_id, {"reason": data.reason}
        )
        delivery.failure_reason = data.reason
        delivery.failed_at = datetime.now(UTC)
        return await self._build_response(delivery)

    async def _start_matching(self, delivery: Delivery):
        # Matching only notifies nearby couriers; the delivery stays REQUESTED
        # until one courier accepts atomically.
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
        await self._expire_delivery(delivery)

    async def _get_nearby_couriers(
        self, lat: Decimal, lng: Decimal, radius_km: float
    ) -> list[UUID]:
        redis = await get_redis()
        nearby = await redis.georadius(
            "couriers:online", float(lng), float(lat), radius_km, unit="km", withdist=True
        )
        courier_ids = []
        for member in nearby:
            courier_id = UUID(member[0])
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
        # Push/WebSocket notification lands with the live-ops phase.
        return None

    async def _expire_delivery(self, delivery: Delivery):
        await self._transition_status(
            delivery, DeliveryStatus.EXPIRED, "system", delivery.customer_id
        )
        delivery.expires_at = datetime.now(UTC)

    async def _get_courier_profile(self, courier_user_id: UUID) -> CourierProfile | None:
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == courier_user_id)
        )
        return result.scalars().first()

    async def _get_active_delivery_for_customer(self, customer_id: UUID) -> Delivery | None:
        result = await self.db.execute(
            select(Delivery).where(
                Delivery.customer_id == customer_id, Delivery.status.in_(ACTIVE_STATUSES)
            )
        )
        return result.scalars().first()

    async def _get_active_delivery_for_courier(self, courier_id: UUID) -> Delivery | None:
        result = await self.db.execute(
            select(Delivery).where(
                Delivery.courier_id == courier_id, Delivery.status.in_(ACTIVE_STATUSES)
            )
        )
        return result.scalars().first()

    async def _get_delivery_for_courier(self, delivery_id: UUID, courier_id: UUID) -> Delivery:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery or delivery.courier_id != courier_id:
            raise ValueError("Delivery not found or not assigned to this courier")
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
            raise ValueError(
                f"Invalid transition from {delivery.status.value} to {new_status.value}"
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

    async def _check_idempotency(self, key: str) -> Delivery | None:
        redis = await get_redis()
        delivery_id_str = await redis.get(f"idempotency:{key}")
        if delivery_id_str:
            return await self.db.get(Delivery, UUID(delivery_id_str))
        return None

    async def _store_idempotency(self, key: str, delivery_id: UUID):
        redis = await get_redis()
        await redis.setex(f"idempotency:{key}", 3600, str(delivery_id))

    async def _validate_service_area(self, lat: float, lng: float):
        result = await self.db.execute(
            select(ServiceArea).where(ServiceArea.is_active == True).limit(1)  # noqa: E712
        )
        area = result.scalars().first()
        if not area:
            return
        from geoalchemy2.functions import ST_Contains, ST_MakePoint, ST_SetSRID

        contains = await self.db.execute(
            select(ST_Contains(area.boundary, ST_SetSRID(ST_MakePoint(lng, lat), 4326)))
        )
        if not contains.scalar():
            raise ValueError("We only operate within Abuja (FCT).")

    async def _get_route(
        self, pickup_lat: float, pickup_lng: float, dropoff_lat: float, dropoff_lng: float
    ) -> tuple[float, int, dict]:
        return 5.0, 15, {
            "type": "LineString",
            "coordinates": [[pickup_lng, pickup_lat], [dropoff_lng, dropoff_lat]],
        }

    async def _build_response(self, delivery: Delivery) -> DeliveryResponse:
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
                }
            if profile:
                vehicle_result = await self.db.execute(
                    select(CourierVehicle)
                    .where(
                        CourierVehicle.courier_id == profile.id,
                        CourierVehicle.is_active == True,  # noqa: E712
                    )
                    .limit(1)
                )
                vehicle = vehicle_result.scalars().first()
                if vehicle:
                    vehicle_info = {
                        "plate_number": vehicle.plate_number,
                        "make": vehicle.make,
                        "model": vehicle.model,
                        "color": vehicle.color,
                        "vehicle_type": vehicle.vehicle_type,
                    }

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
            pickup_photo_url=delivery.pickup_photo_url,
            proof_photo_url=delivery.proof_photo_url,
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
            price_final_kobo=delivery.price_final_kobo,
            commission_kobo=delivery.commission_kobo,
            service_fee_kobo=delivery.service_fee_kobo,
            pickup_code=delivery.pickup_code,
            receiver_code=delivery.receiver_code,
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
        )
