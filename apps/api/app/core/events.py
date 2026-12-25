"""Delivery live-event bus.

Events fan out to WebSocket subscribers of one delivery. With Redis
available they are also published on a Redis channel so subscribers on
other API instances receive them; without Redis the bus is in-process
only, which is fine for single-instance development but not for a
multi-instance deployment (run Redis in production).

Publishing happens from the service layer after a transition is flushed
but before the request transaction commits (the DB dependency commits
after the endpoint returns). A subscriber that immediately refetches may
therefore briefly see the previous status; clients keep a safety poll
and the next event/refetch settles it. The database stays the source of
truth — events are hints, never the record.
"""

import asyncio
import contextlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

REDIS_CHANNEL = "routeflow:delivery-events"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class DeliveryEventBus:
    def __init__(self, redis_provider: Any = None):
        # queue -> the event loop that owns it (None outside async code).
        # Publishing may happen on another loop/thread (tests, sync
        # bridges); delivery then hops via call_soon_threadsafe because
        # asyncio.Queue is not thread-safe.
        self._subscribers: dict[str, dict[asyncio.Queue, Any]] = {}
        self._origin = uuid.uuid4().hex
        self._redis_provider = redis_provider
        self._listener_task: asyncio.Task | None = None

    # -- subscription ----------------------------------------------------

    def subscribe(self, delivery_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        try:
            loop: Any = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        self._subscribers.setdefault(str(delivery_id), {})[queue] = loop
        return queue

    def unsubscribe(self, delivery_id: str, queue: asyncio.Queue) -> None:
        queues = self._subscribers.get(str(delivery_id))
        if queues:
            queues.pop(queue, None)
            if not queues:
                self._subscribers.pop(str(delivery_id), None)

    def subscriber_count(self, delivery_id: str) -> int:
        return len(self._subscribers.get(str(delivery_id), {}))

    # -- publishing --------------------------------------------------------

    def _redis(self) -> Any:
        if self._redis_provider is not None:
            provider = self._redis_provider
            return provider() if callable(provider) else provider
        from app.core.redis import get_redis_client

        return get_redis_client()

    @staticmethod
    def _enqueue(queue: asyncio.Queue, event: dict) -> None:
        # A slow/dead subscriber must not block publishers; drop its
        # oldest event rather than growing memory without bound.
        if queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                queue.get_nowait()
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(event)

    def _deliver_local(self, event: dict) -> None:
        delivery_id = str(event.get("delivery_id", ""))
        try:
            current_loop: Any = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        for queue, loop in list(self._subscribers.get(delivery_id, {}).items()):
            if loop is not None and loop is not current_loop and loop.is_running():
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(self._enqueue, queue, event)
            else:
                self._enqueue(queue, event)

    async def publish(self, event: dict) -> None:
        event = {**event, "at": event.get("at") or _now_iso()}
        self._deliver_local(event)
        redis = self._redis()
        if redis is None:
            return
        with contextlib.suppress(Exception):
            await redis.publish(
                REDIS_CHANNEL, json.dumps({**event, "_origin": self._origin})
            )

    async def publish_status(
        self, delivery_id: Any, status: str, event: str | None = None
    ) -> None:
        payload: dict[str, Any] = {
            "type": "delivery_status",
            "delivery_id": str(delivery_id),
            "status": status,
        }
        if event:
            payload["event"] = event
        await self.publish(payload)

    async def publish_location(
        self,
        delivery_id: Any,
        lat: float,
        lng: float,
        heading: float | None = None,
        accuracy: float | None = None,
    ) -> None:
        await self.publish(
            {
                "type": "courier_location",
                "delivery_id": str(delivery_id),
                "lat": lat,
                "lng": lng,
                "heading": heading,
                "accuracy": accuracy,
            }
        )

    # -- Redis fan-in ------------------------------------------------------

    def ensure_redis_listener(self) -> None:
        """Start forwarding Redis-published events to local subscribers."""
        if self._listener_task is not None and not self._listener_task.done():
            return
        redis = self._redis()
        if redis is None or not hasattr(redis, "pubsub"):
            return
        with contextlib.suppress(RuntimeError):
            self._listener_task = asyncio.create_task(self._listen(redis))

    async def _listen(self, redis: Any) -> None:
        pubsub = None
        try:
            pubsub = redis.pubsub()
            await pubsub.subscribe(REDIS_CHANNEL)
            while True:
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=30.0
                )
                if not message or message.get("type") != "message":
                    continue
                data = message.get("data")
                if isinstance(data, bytes):
                    data = data.decode("utf-8", "ignore")
                try:
                    event = json.loads(data)
                except (TypeError, ValueError):
                    continue
                if event.pop("_origin", None) == self._origin:
                    continue  # already delivered locally by publish()
                if isinstance(event, dict) and event.get("delivery_id"):
                    self._deliver_local(event)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Redis went away: local delivery keeps working; the next
            # ensure_redis_listener() call can restart fan-in.
            self._listener_task = None
        finally:
            if pubsub is not None:
                with contextlib.suppress(Exception):
                    await pubsub.unsubscribe(REDIS_CHANNEL)
                    await pubsub.close()


_bus = DeliveryEventBus()


def get_event_bus() -> DeliveryEventBus:
    return _bus
