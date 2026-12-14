from datetime import datetime, timedelta, timezone
from uuid import UUID
from decimal import Decimal
from sqlalchemy import select, func, and_, or_, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import get_settings
from app.core.redis import get_redis
from app.models import (
    User,
    UserRole,
    DriverProfile,
    DriverStatus,
    Vehicle,
    Trip,
    TripStatus,
    TripEvent,
    TripEventType,
    PaymentMethod,
    ServiceArea,
    FareRule,
    VehicleCategory,
    Offer,
)
from app.modules.trips.schemas import TripCreate, TripResponse, CancelTripRequest, PinVerifyRequest
from app.modules.pricing.service import PricingService

settings = get_settings()

VALID_TRANSITIONS = {
    TripStatus.REQUESTED: [TripStatus.OFFERED, TripStatus.CANCELLED, TripStatus.EXPIRED],
    TripStatus.OFFERED: [TripStatus.ACCEPTED, TripStatus.CANCELLED, TripStatus.EXPIRED],
    TripStatus.ACCEPTED: [TripStatus.ARRIVED, TripStatus.CANCELLED],
    TripStatus.ARRIVED: [TripStatus.IN_PROGRESS, TripStatus.CANCELLED],
    TripStatus.IN_PROGRESS: [TripStatus.COMPLETED],
}


class TripService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.pricing = PricingService(db)

    async def create_trip(self, rider_id: UUID, data: TripCreate, idempotency_key: str | None = None) -> TripResponse:
        if idempotency_key:
            existing = await self._check_idempotency(idempotency_key)
            if existing:
                return await self._build_response(existing)

        await self._validate_service_area(data.pickup_lat, data.pickup_lng)
        await self._validate_service_area(data.dropoff_lat, data.dropoff_lng)

        rider = await self.db.get(User, rider_id)
        if not rider or rider.role != UserRole.RIDER:
            raise ValueError("Rider not found")

        active_trip = await self._get_active_trip_for_rider(rider_id)
        if active_trip:
            raise ValueError("Rider already has an active trip")

        distance_km, duration_min, route_geometry = await self._get_route(
            data.pickup_lat, data.pickup_lng, data.dropoff_lat, data.dropoff_lng
        )

        category = VehicleCategory.ECONOMY
        fare_estimate = await self.pricing.calculate_fare(category, distance_km, duration_min)
        booking_fee = await self.pricing.get_booking_fee(category)

        if data.is_offer_mode:
            min_offer = int(fare_estimate * settings.offer_mode_min_percentage_of_estimate / 100)
            if data.rider_offer_kobo is None or data.rider_offer_kobo < min_offer:
                raise ValueError(f"Offer must be at least ₦{min_offer / 100:.0f}")

        trip = Trip(
            rider_id=rider_id,
            status=TripStatus.REQUESTED,
            payment_method=PaymentMethod(data.payment_method),
            is_offer_mode=data.is_offer_mode,
            pickup_lat=Decimal(str(data.pickup_lat)),
            pickup_lng=Decimal(str(data.pickup_lng)),
            pickup_address=data.pickup_address,
            dropoff_lat=Decimal(str(data.dropoff_lat)),
            dropoff_lng=Decimal(str(data.dropoff_lng)),
            dropoff_address=data.dropoff_address,
            distance_km=Decimal(str(distance_km)),
            duration_min=duration_min,
            fare_estimate_kobo=fare_estimate,
            booking_fee_kobo=booking_fee,
            rider_offer_kobo=data.rider_offer_kobo,
            requested_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.matching_trip_expiry_minutes),
            route_geometry=route_geometry,
        )
        self.db.add(trip)
        await self.db.flush()

        await self._log_event(trip.id, TripEventType.CREATED, "rider", rider_id)

        if idempotency_key:
            await self._store_idempotency(idempotency_key, trip.id)

        if data.is_offer_mode:
            await self._start_offer_mode(trip)
        else:
            await self._start_matching(trip)

        return await self._build_response(trip)

    async def get_trip(self, trip_id: UUID, user_id: UUID, user_role: str) -> TripResponse:
        trip = await self.db.get(Trip, trip_id)
        if not trip:
            raise ValueError("Trip not found")

        if user_role == "rider" and trip.rider_id != user_id:
            raise ValueError("Not authorized")
        if user_role == "driver" and trip.driver_id != user_id:
            raise ValueError("Not authorized")

        return await self._build_response(trip)

    async def cancel_trip(self, trip_id: UUID, user_id: UUID, user_role: str, data: CancelTripRequest) -> TripResponse:
        trip = await self.db.get(Trip, trip_id)
        if not trip:
            raise ValueError("Trip not found")

        if user_role == "rider" and trip.rider_id != user_id:
            raise ValueError("Not authorized")
        if user_role == "driver" and trip.driver_id != user_id:
            raise ValueError("Not authorized")

        if trip.status not in [TripStatus.REQUESTED, TripStatus.OFFERED, TripStatus.ACCEPTED, TripStatus.ARRIVED]:
            raise ValueError(f"Cannot cancel trip in {trip.status.value} status")

        await self._transition_status(trip, TripStatus.CANCELLED, user_role, {"reason": data.reason})
        trip.cancellation_reason = data.reason
        trip.cancelled_by_role = user_role
        trip.cancelled_at = datetime.now(timezone.utc)

        if trip.driver_id:
            await self._notify_driver_cancelled(trip.driver_id, trip.id)

        return await self._build_response(trip)

    async def accept_trip(self, trip_id: UUID, driver_id: UUID) -> TripResponse:
        result = await self.db.execute(
            select(Trip)
            .where(Trip.id == trip_id, Trip.status == TripStatus.OFFERED)
            .with_for_update(nowait=True)
        )
        trip = result.scalars().first()
        if not trip:
            raise ValueError("Trip not found or no longer offered")

        driver = await self.db.get(User, driver_id)
        if not driver or driver.role != UserRole.DRIVER:
            raise ValueError("Driver not found")

        profile = await self.db.get(DriverProfile, driver_id)
        if not profile or profile.status != DriverStatus.APPROVED or not profile.is_online:
            raise ValueError("Driver not available")

        active_driver_trip = await self._get_active_trip_for_driver(driver_id)
        if active_driver_trip:
            raise ValueError("Driver already has an active trip")

        trip.driver_id = driver_id
        await self._transition_status(trip, TripStatus.ACCEPTED, "driver")
        trip.accepted_at = datetime.now(timezone.utc)

        await self._cancel_other_offers(trip.id)

        return await self._build_response(trip)

    async def arrive_trip(self, trip_id: UUID, driver_id: UUID) -> TripResponse:
        trip = await self._get_trip_for_driver(trip_id, driver_id)
        if trip.status != TripStatus.ACCEPTED:
            raise ValueError(f"Trip must be accepted, current: {trip.status.value}")

        await self._transition_status(trip, TripStatus.ARRIVED, "driver")
        trip.arrived_at = datetime.now(timezone.utc)
        return await self._build_response(trip)

    async def start_trip(self, trip_id: UUID, driver_id: UUID, data: PinVerifyRequest) -> TripResponse:
        trip = await self._get_trip_for_driver(trip_id, driver_id)
        if trip.status != TripStatus.ARRIVED:
            raise ValueError(f"Trip must be arrived, current: {trip.status.value}")

        if not trip.trip_pin or trip.trip_pin != data.pin:
            raise ValueError("Invalid trip PIN")

        await self._transition_status(trip, TripStatus.IN_PROGRESS, "driver", {"pin_verified": True})
        trip.started_at = datetime.now(timezone.utc)
        trip.pin_verified_at = datetime.now(timezone.utc)
        return await self._build_response(trip)

    async def complete_trip(self, trip_id: UUID, driver_id: UUID) -> TripResponse:
        trip = await self._get_trip_for_driver(trip_id, driver_id)
        if trip.status != TripStatus.IN_PROGRESS:
            raise ValueError(f"Trip must be in progress, current: {trip.status.value}")

        await self._transition_status(trip, TripStatus.COMPLETED, "driver")
        trip.completed_at = datetime.now(timezone.utc)

        profile = await self.db.get(DriverProfile, driver_id)
        if profile:
            profile.total_trips += 1

        return await self._build_response(trip)

    async def verify_pin(self, trip_id: UUID, rider_id: UUID, data: PinVerifyRequest) -> TripResponse:
        trip = await self.db.get(Trip, trip_id)
        if not trip or trip.rider_id != rider_id:
            raise ValueError("Trip not found")

        if trip.status != TripStatus.ARRIVED:
            raise ValueError("Trip not in arrived state")

        if not trip.trip_pin or trip.trip_pin != data.pin:
            raise ValueError("Invalid PIN")

        trip.pin_verified_at = datetime.now(timezone.utc)
        await self._log_event(trip.id, TripEventType.PIN_VERIFIED, "rider", rider_id)
        return await self._build_response(trip)

    async def _start_matching(self, trip: Trip):
        await self._transition_status(trip, TripStatus.OFFERED, "system")
        trip.offered_at = datetime.now(timezone.utc)
        await self._find_drivers(trip)

    async def _start_offer_mode(self, trip: Trip):
        await self._transition_status(trip, TripStatus.OFFERED, "system")
        trip.offered_at = datetime.now(timezone.utc)
        await self._find_drivers_for_offers(trip)

    async def _find_drivers(self, trip: Trip):
        for radius_km in [settings.matching_initial_radius_km, settings.matching_expanded_radius_km, settings.matching_max_radius_km]:
            drivers = await self._get_nearby_drivers(trip.pickup_lat, trip.pickup_lng, radius_km)
            if drivers:
                for driver_id in drivers:
                    await self._offer_to_driver(trip.id, driver_id)
                return
        await self._expire_trip(trip)

    async def _find_drivers_for_offers(self, trip: Trip):
        drivers = await self._get_nearby_drivers(trip.pickup_lat, trip.pickup_lng, settings.matching_max_radius_km)
        for driver_id in drivers:
            await self._offer_to_driver(trip.id, driver_id)

    async def _get_nearby_drivers(self, lat: Decimal, lng: Decimal, radius_km: float) -> list[UUID]:
        redis = await get_redis()
        key = "drivers:online"
        nearby = await redis.georadius(key, float(lng), float(lat), radius_km, unit="km", withdist=True, withcoord=True)
        driver_ids = []
        for member in nearby:
            driver_id = UUID(member[0])
            profile = await self.db.get(DriverProfile, driver_id)
            if profile and profile.status == DriverStatus.APPROVED and profile.is_online:
                active = await self._get_active_trip_for_driver(driver_id)
                if not active:
                    driver_ids.append(driver_id)
        return driver_ids

    async def _offer_to_driver(self, trip_id: UUID, driver_id: UUID):
        trip = await self.db.get(Trip, trip_id)
        if not trip or trip.status != TripStatus.OFFERED:
            return

        offer = Offer(
            trip_id=trip_id,
            driver_id=driver_id,
            amount_kobo=trip.fare_estimate_kobo,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings.matching_request_timeout_seconds),
        )
        self.db.add(offer)
        await self._log_event(trip_id, TripEventType.OFFERED, "system", driver_id, {"driver_id": str(driver_id)})

    async def _cancel_other_offers(self, trip_id: UUID):
        result = await self.db.execute(
            select(Offer).where(Offer.trip_id == trip_id, Offer.status == "pending")
        )
        for offer in result.scalars().all():
            offer.status = "cancelled"

    async def _expire_trip(self, trip: Trip):
        await self._transition_status(trip, TripStatus.EXPIRED, "system")
        trip.expires_at = datetime.now(timezone.utc)

    async def _get_active_trip_for_rider(self, rider_id: UUID) -> Trip | None:
        result = await self.db.execute(
            select(Trip)
            .where(
                Trip.rider_id == rider_id,
                Trip.status.in_([
                    TripStatus.REQUESTED,
                    TripStatus.OFFERED,
                    TripStatus.ACCEPTED,
                    TripStatus.ARRIVED,
                    TripStatus.IN_PROGRESS,
                ]),
            )
        )
        return result.scalars().first()

    async def _get_active_trip_for_driver(self, driver_id: UUID) -> Trip | None:
        result = await self.db.execute(
            select(Trip)
            .where(
                Trip.driver_id == driver_id,
                Trip.status.in_([
                    TripStatus.OFFERED,
                    TripStatus.ACCEPTED,
                    TripStatus.ARRIVED,
                    TripStatus.IN_PROGRESS,
                ]),
            )
        )
        return result.scalars().first()

    async def _get_trip_for_driver(self, trip_id: UUID, driver_id: UUID) -> Trip:
        trip = await self.db.get(Trip, trip_id)
        if not trip or trip.driver_id != driver_id:
            raise ValueError("Trip not found or not assigned to this driver")
        return trip

    async def _transition_status(self, trip: Trip, new_status: TripStatus, actor_role: str, metadata: dict | None = None):
        if new_status not in VALID_TRANSITIONS.get(trip.status, []):
            raise ValueError(f"Invalid transition from {trip.status.value} to {new_status.value}")

        old_status = trip.status
        trip.status = new_status

        event_type_map = {
            TripStatus.OFFERED: TripEventType.OFFERED,
            TripStatus.ACCEPTED: TripEventType.ACCEPTED,
            TripStatus.ARRIVED: TripEventType.ARRIVED,
            TripStatus.IN_PROGRESS: TripEventType.STARTED,
            TripStatus.COMPLETED: TripEventType.COMPLETED,
            TripStatus.CANCELLED: TripEventType.CANCELLED,
            TripStatus.EXPIRED: TripEventType.EXPIRED,
        }
        event_type = event_type_map.get(new_status, TripEventType.CREATED)
        actor_id = metadata.get("driver_id") if metadata and "driver_id" in metadata else trip.rider_id
        if actor_role == "driver" and trip.driver_id:
            actor_id = trip.driver_id

        await self._log_event(trip.id, event_type, actor_role, actor_id, metadata)

    async def _log_event(self, trip_id: UUID, event_type: TripEventType, actor_role: str, actor_id: UUID, metadata: dict | None = None):
        event = TripEvent(
            trip_id=trip_id,
            event_type=event_type,
            actor_role=actor_role,
            actor_id=actor_id,
            metadata=metadata,
        )
        self.db.add(event)

    async def _notify_driver_cancelled(self, driver_id: UUID, trip_id: UUID):
        pass

    async def _check_idempotency(self, key: str) -> Trip | None:
        redis = await get_redis()
        trip_id_str = await redis.get(f"idempotency:{key}")
        if trip_id_str:
            return await self.db.get(Trip, UUID(trip_id_str))
        return None

    async def _store_idempotency(self, key: str, trip_id: UUID):
        redis = await get_redis()
        await redis.setex(f"idempotency:{key}", 3600, str(trip_id))

    async def _validate_service_area(self, lat: float, lng: float):
        result = await self.db.execute(
            select(ServiceArea).where(ServiceArea.is_active == True).limit(1)
        )
        area = result.scalars().first()
        if not area:
            return

        from geoalchemy2.functions import ST_Contains, ST_SetSRID, ST_MakePoint
        contains = await self.db.execute(
            select(ST_Contains(area.boundary, ST_SetSRID(ST_MakePoint(lng, lat), 4326)))
        )
        if not contains.scalar():
            raise ValueError("We only operate within Abuja (FCT).")

    async def _get_route(self, pickup_lat: float, pickup_lng: float, dropoff_lat: float, dropoff_lng: float) -> tuple[float, int, dict]:
        return 5.0, 15, {"type": "LineString", "coordinates": [[pickup_lng, pickup_lat], [dropoff_lng, dropoff_lat]]}

    async def _build_response(self, trip: Trip) -> TripResponse:
        driver_info = None
        vehicle_info = None
        if trip.driver_id:
            driver = await self.db.get(User, trip.driver_id)
            if driver:
                profile = await self.db.get(DriverProfile, trip.driver_id)
                vehicle_result = await self.db.execute(
                    select(Vehicle).where(Vehicle.driver_id == profile.id, Vehicle.is_active == True).limit(1)
                )
                vehicle = vehicle_result.scalars().first()
                driver_info = {
                    "id": str(driver.id),
                    "full_name": driver.full_name,
                    "phone": driver.phone,
                    "rating": float(profile.rating) if profile else 5.0,
                }
                if vehicle:
                    vehicle_info = {
                        "plate_number": vehicle.plate_number,
                        "make": vehicle.make,
                        "model": vehicle.model,
                        "color": vehicle.color,
                    }

        return TripResponse(
            id=str(trip.id),
            status=trip.status.value,
            payment_method=trip.payment_method.value,
            is_offer_mode=trip.is_offer_mode,
            pickup_lat=float(trip.pickup_lat),
            pickup_lng=float(trip.pickup_lng),
            pickup_address=trip.pickup_address,
            dropoff_lat=float(trip.dropoff_lat),
            dropoff_lng=float(trip.dropoff_lng),
            dropoff_address=trip.dropoff_address,
            distance_km=float(trip.distance_km) if trip.distance_km else None,
            duration_min=trip.duration_min,
            fare_estimate_kobo=trip.fare_estimate_kobo,
            fare_final_kobo=trip.fare_final_kobo,
            commission_kobo=trip.commission_kobo,
            booking_fee_kobo=trip.booking_fee_kobo,
            rider_offer_kobo=trip.rider_offer_kobo,
            driver_counter_kobo=trip.driver_counter_kobo,
            trip_pin=trip.trip_pin,
            requested_at=trip.requested_at,
            offered_at=trip.offered_at,
            accepted_at=trip.accepted_at,
            arrived_at=trip.arrived_at,
            started_at=trip.started_at,
            completed_at=trip.completed_at,
            cancelled_at=trip.cancelled_at,
            expires_at=trip.expires_at,
            cancellation_reason=trip.cancellation_reason,
            cancelled_by_role=trip.cancelled_by_role,
            driver=driver_info,
            vehicle=vehicle_info,
        )