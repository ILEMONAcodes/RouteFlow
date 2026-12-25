"""Courier live-location updates shared by the WebSocket and REST paths.

Latest positions live in Redis (GEO + a small hash), per AGENTS.md; the
courier profile row in Postgres is updated at most every 15 seconds as
a fallback for polling clients. Location is published only to the
assigned delivery's subscribers, and only while that delivery is active
(assigned / picked_up / in_transit) — never after it ends, and never to
other customers.
"""

import contextlib
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import DeliveryEventBus, get_event_bus
from app.models import (
    CourierProfile,
    CourierStatus,
    Delivery,
    DeliveryStatus,
    User,
    UserRole,
)
from app.modules.live.schemas import CourierLocation, LocationUpdate, LocationUpdateResponse
from app.modules.pricing.calc import is_within_fct_bbox

# At most one accepted location per courier per this many seconds;
# extras are dropped silently on the socket.
LOCATION_MIN_INTERVAL_SECONDS = 2.0
# Postgres profile writes are throttled harder than Redis/publish.
PROFILE_WRITE_INTERVAL_SECONDS = 15.0
LOCATION_REDIS_TTL_SECONDS = 300

ACTIVE_LOCATION_STATUSES = [
    DeliveryStatus.ASSIGNED,
    DeliveryStatus.PICKED_UP,
    DeliveryStatus.IN_TRANSIT,
]

# Process-local throttle state shared by WS and REST in this instance.
# Multi-instance deployments throttle per instance; the client also
# throttles, so this is a backstop, not the only limit.
_last_accepted_at: dict[str, float] = {}
_last_profile_write_at: dict[str, float] = {}


def reset_location_throttles() -> None:
    """Test helper: clear process-local throttle state."""
    _last_accepted_at.clear()
    _last_profile_write_at.clear()


class LiveError(ValueError):
    status_code = 400


class LiveForbiddenError(LiveError):
    status_code = 403


class LiveConflictError(LiveError):
    status_code = 409


class LiveNotFoundError(LiveError):
    status_code = 404


class CourierLocationService:
    def __init__(
        self,
        db: AsyncSession,
        redis_client: Any = None,
        bus: DeliveryEventBus | None = None,
    ):
        self.db = db
        self._redis_client = redis_client
        self.bus = bus or get_event_bus()

    def _redis(self) -> Any:
        if self._redis_client is not None:
            return self._redis_client
        from app.core.redis import get_redis_client

        return get_redis_client()

    async def update_location(
        self, courier_id: UUID, data: LocationUpdate
    ) -> LocationUpdateResponse:
        courier = await self.db.get(User, courier_id)
        if not courier or courier.role != UserRole.COURIER or not courier.is_active:
            raise LiveForbiddenError("Sign in as a rider to share your location.")
        profile = await self._get_profile(courier_id)
        if not profile or profile.status != CourierStatus.APPROVED:
            raise LiveForbiddenError(
                "Your rider account is still waiting for approval, "
                "so location sharing is not on yet."
            )
        if not profile.is_online:
            raise LiveConflictError("Go online before sharing your location.")
        if not is_within_fct_bbox(data.lat, data.lng):
            raise LiveError(
                "That location looks outside Abuja (FCT). "
                "Check your GPS and try again."
            )

        now_mono = time.monotonic()
        key = str(courier_id)
        last = _last_accepted_at.get(key)
        if last is not None and now_mono - last < LOCATION_MIN_INTERVAL_SECONDS:
            return LocationUpdateResponse(accepted=False, throttled=True)
        _last_accepted_at[key] = now_mono

        now = datetime.now(UTC)
        location = CourierLocation(
            lat=data.lat,
            lng=data.lng,
            heading=data.heading,
            accuracy=data.accuracy,
            updated_at=now,
        )

        redis = self._redis()
        if redis is not None:
            with contextlib.suppress(Exception):
                await redis.geoadd("couriers:online", (data.lng, data.lat, key))
                await redis.hset(
                    f"courier:location:{key}",
                    mapping={
                        "lat": str(data.lat),
                        "lng": str(data.lng),
                        "heading": "" if data.heading is None else str(data.heading),
                        "accuracy": "" if data.accuracy is None else str(data.accuracy),
                        "is_online": "1",
                        "updated_at": now.isoformat(),
                    },
                )
                await redis.expire(f"courier:location:{key}", LOCATION_REDIS_TTL_SECONDS)

        last_write = _last_profile_write_at.get(key)
        if last_write is None or now_mono - last_write >= PROFILE_WRITE_INTERVAL_SECONDS:
            _last_profile_write_at[key] = now_mono
            profile.current_lat = float(data.lat)
            profile.current_lng = float(data.lng)
            profile.last_location_update = now
            await self.db.flush()

        delivery = await self._get_active_delivery(courier_id)
        delivery_id = None
        if delivery is not None:
            delivery_id = str(delivery.id)
            await self.bus.publish_location(
                delivery.id, data.lat, data.lng, data.heading, data.accuracy
            )
        return LocationUpdateResponse(
            accepted=True, delivery_id=delivery_id, location=location
        )

    async def _get_profile(self, courier_id: UUID) -> CourierProfile | None:
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == courier_id)
        )
        return result.scalars().first()

    async def _get_active_delivery(self, courier_id: UUID) -> Delivery | None:
        result = await self.db.execute(
            select(Delivery)
            .where(
                Delivery.courier_id == courier_id,
                Delivery.status.in_(ACTIVE_LOCATION_STATUSES),
            )
            .order_by(Delivery.requested_at.desc())
        )
        return result.scalars().first()


async def get_courier_location(
    db: AsyncSession, redis_client: Any, courier_id: UUID
) -> CourierLocation | None:
    """Latest known rider position: Redis hash first, profile row fallback.

    Stale positions (older than the Redis TTL window) are not returned,
    so polling clients show 'waiting for rider location' instead of a
    marker frozen where the rider was long ago.
    """
    redis = redis_client
    if redis is None:
        from app.core.redis import get_redis_client

        redis = get_redis_client()
    if redis is not None:
        with contextlib.suppress(Exception):
            raw = await redis.hgetall(f"courier:location:{courier_id}")
            if raw:
                updated_at = datetime.fromisoformat(raw["updated_at"])
                if updated_at.tzinfo is None:
                    updated_at = updated_at.replace(tzinfo=UTC)
                if datetime.now(UTC) - updated_at <= timedelta(
                    seconds=LOCATION_REDIS_TTL_SECONDS
                ):
                    return CourierLocation(
                        lat=float(raw["lat"]),
                        lng=float(raw["lng"]),
                        heading=float(raw["heading"]) if raw.get("heading") else None,
                        accuracy=float(raw["accuracy"]) if raw.get("accuracy") else None,
                        updated_at=updated_at,
                    )

    result = await db.execute(
        select(CourierProfile).where(CourierProfile.user_id == courier_id)
    )
    profile = result.scalars().first()
    if (
        profile
        and profile.current_lat is not None
        and profile.current_lng is not None
        and profile.last_location_update is not None
    ):
        updated_at = profile.last_location_update
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=UTC)
        if datetime.now(UTC) - updated_at <= timedelta(
            seconds=LOCATION_REDIS_TTL_SECONDS
        ):
            return CourierLocation(
                lat=float(profile.current_lat),
                lng=float(profile.current_lng),
                updated_at=updated_at,
            )
    return None


async def get_delivery_for_subscriber(
    db: AsyncSession, delivery_id: UUID, user_id: UUID, user_role: str
) -> Delivery:
    """Ownership check for subscribing to a delivery's live events.

    404 rather than 403 for other people's deliveries, matching the
    REST delivery endpoints: do not confirm the delivery exists.
    """
    delivery = await db.get(Delivery, delivery_id)
    if not delivery:
        raise LiveNotFoundError("We could not find that delivery.")
    if user_role == "admin":
        return delivery
    if user_role == "customer" and delivery.customer_id == user_id:
        return delivery
    if user_role == "courier" and delivery.courier_id == user_id:
        return delivery
    raise LiveNotFoundError("We could not find that delivery.")
