"""Authenticated WebSocket for delivery status + rider location.

Protocol (JSON messages):
  client -> {"type": "auth", "access_token": "..."}   (first, within 5s)
  server -> {"type": "auth_ok", "role": "customer"}   or close 4401
  client -> {"type": "subscribe_delivery", "delivery_id": "..."}
  server -> {"type": "delivery_status", ..., "snapshot": true}
            then live delivery_status / courier_location events
  client -> {"type": "location", "lat": ..., "lng": ..., "heading": ...}
            (approved, online couriers only; throttled server-side)
  client -> {"type": "ping"}  server -> {"type": "pong"}
  server -> {"type": "error", "code": "...", "message": "plain words"}

The token travels in the first message, never the query string, because
URLs end up in logs. Clients reconnect with backoff and refetch the
delivery over REST; the database is the source of truth.
"""

import asyncio
import contextlib
import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.core.db import async_session_maker
from app.core.events import DeliveryEventBus, get_event_bus
from app.core.security import decode_token
from app.models import User
from app.modules.live.schemas import LocationUpdate
from app.modules.live.service import (
    ACTIVE_LOCATION_STATUSES,
    CourierLocationService,
    LiveError,
    get_courier_location,
    get_delivery_for_subscriber,
)

router = APIRouter(tags=["live"])

AUTH_TIMEOUT_SECONDS = 5.0
WS_UNAUTHORIZED = 4401

BAD_MESSAGE = {
    "type": "error",
    "code": "bad_message",
    "message": "We could not understand that message.",
}


# A factory producing an async-context-manager database session.
# Typed loosely so tests can substitute a stub session factory.
SessionFactory = Callable[[], AbstractAsyncContextManager[Any]]


def get_session_factory() -> SessionFactory:
    """Dependency seam so tests can substitute a stub session factory."""
    return async_session_maker  # type: ignore[return-value]


async def _authenticate(
    websocket: WebSocket, session_factory: SessionFactory
) -> tuple[UUID, str] | None:
    """Read and validate the first auth message. None means: close 4401.

    Access tokens only (a refresh token must never open a socket), and
    the database role is authoritative, not the token claim.
    """
    result: tuple[UUID, str] | None = None
    try:
        raw = await asyncio.wait_for(
            websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS
        )
        message = json.loads(raw)
    except (TimeoutError, WebSocketDisconnect, TypeError, ValueError):
        message = None
    token = (
        message.get("access_token")
        if isinstance(message, dict) and message.get("type") == "auth"
        else None
    )
    if isinstance(token, str) and token:
        try:
            token_data = decode_token(token)
        except HTTPException:
            token_data = None
        if token_data is not None and token_data.type == "access":
            async with session_factory() as db:
                user = await db.get(User, token_data.sub)
            if user and user.is_active:
                result = (user.id, user.role.value)
    return result


class _LiveConnection:
    """One authenticated socket: subscriptions, forwarding, dispatch."""

    def __init__(
        self,
        websocket: WebSocket,
        session_factory: SessionFactory,
        bus: DeliveryEventBus,
        user_id: UUID,
        role: str,
    ) -> None:
        self.websocket = websocket
        self.session_factory = session_factory
        self.bus = bus
        self.user_id = user_id
        self.role = role
        self._send_lock = asyncio.Lock()
        self._subscriptions: dict[str, tuple[asyncio.Queue, asyncio.Task]] = {}

    async def send(self, payload: dict) -> None:
        # Forwarding tasks and the message loop share the socket; the
        # lock keeps frames from interleaving.
        async with self._send_lock:
            await self.websocket.send_json(payload)

    async def _forward(self, queue: asyncio.Queue) -> None:
        while True:
            await self.send(await queue.get())

    async def subscribe(self, delivery_id_raw: object) -> None:
        try:
            delivery_id = UUID(str(delivery_id_raw))
        except (ValueError, TypeError):
            await self.send(BAD_MESSAGE)
            return
        async with self.session_factory() as db:
            try:
                delivery = await get_delivery_for_subscriber(
                    db, delivery_id, self.user_id, self.role
                )
            except LiveError as error:
                await self.send(
                    {"type": "error", "code": "not_found", "message": str(error)}
                )
                return
            snapshot = {
                "type": "delivery_status",
                "delivery_id": str(delivery.id),
                "status": delivery.status.value,
                "snapshot": True,
                "at": datetime.now(UTC).isoformat(),
            }
            location = None
            if delivery.courier_id and delivery.status in ACTIVE_LOCATION_STATUSES:
                location = await get_courier_location(db, None, delivery.courier_id)
        key = str(delivery_id)
        if key not in self._subscriptions:
            queue = self.bus.subscribe(key)
            task = asyncio.create_task(self._forward(queue))
            self._subscriptions[key] = (queue, task)
        await self.send(snapshot)
        if location is not None:
            await self.send(
                {
                    "type": "courier_location",
                    "delivery_id": key,
                    "lat": location.lat,
                    "lng": location.lng,
                    "heading": location.heading,
                    "accuracy": location.accuracy,
                    "at": location.updated_at.isoformat(),
                }
            )

    def unsubscribe(self, delivery_id_raw: object) -> None:
        key = str(delivery_id_raw)
        entry = self._subscriptions.pop(key, None)
        if entry:
            queue, task = entry
            task.cancel()
            self.bus.unsubscribe(key, queue)

    async def handle_location(self, message: dict) -> None:
        if self.role != "courier":
            await self.send(
                {
                    "type": "error",
                    "code": "forbidden",
                    "message": "Only riders share their location.",
                }
            )
            return
        try:
            # Pydantic validates the untrusted JSON values; missing or
            # wrong-typed coordinates raise ValidationError below.
            update = LocationUpdate.model_validate(
                {
                    "lat": message.get("lat"),
                    "lng": message.get("lng"),
                    "heading": message.get("heading"),
                    "accuracy": message.get("accuracy"),
                }
            )
        except ValidationError:
            await self.send(
                {
                    "type": "error",
                    "code": "bad_location",
                    "message": "That location did not look right. Check your GPS.",
                }
            )
            return
        try:
            async with self.session_factory() as db:
                service = CourierLocationService(db, bus=self.bus)
                result = await service.update_location(self.user_id, update)
                await db.commit()
        except LiveError as error:
            await self.send(
                {"type": "error", "code": "location", "message": str(error)}
            )
            return
        if not result.throttled:
            await self.send(
                {
                    "type": "location_ack",
                    "accepted": result.accepted,
                    "delivery_id": result.delivery_id,
                }
            )
        # Throttled updates are dropped silently by design.

    async def handle(self, message: object) -> None:
        if not isinstance(message, dict) or "type" not in message:
            await self.send(BAD_MESSAGE)
            return
        kind = message.get("type")
        if kind == "ping":
            await self.send({"type": "pong", "at": datetime.now(UTC).isoformat()})
        elif kind == "subscribe_delivery":
            await self.subscribe(message.get("delivery_id"))
        elif kind == "unsubscribe_delivery":
            self.unsubscribe(message.get("delivery_id"))
        elif kind == "location":
            await self.handle_location(message)
        else:
            await self.send(BAD_MESSAGE)

    async def run(self) -> None:
        try:
            while True:
                raw = await self.websocket.receive_text()
                try:
                    message = json.loads(raw)
                except (TypeError, ValueError):
                    message = None
                await self.handle(message)
        except WebSocketDisconnect:
            pass
        finally:
            for key, (queue, task) in list(self._subscriptions.items()):
                task.cancel()
                self.bus.unsubscribe(key, queue)
            self._subscriptions.clear()


@router.websocket("/ws")
async def live_websocket(
    websocket: WebSocket,
    session_factory: SessionFactory = Depends(get_session_factory),
) -> None:
    await websocket.accept()
    auth = await _authenticate(websocket, session_factory)
    if auth is None:
        with contextlib.suppress(Exception):
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "unauthorized",
                    "message": "Please sign in again to see live updates.",
                }
            )
            await websocket.close(code=WS_UNAUTHORIZED)
        return
    user_id, role = auth
    bus = get_event_bus()
    bus.ensure_redis_listener()
    connection = _LiveConnection(websocket, session_factory, bus, user_id, role)
    await connection.send({"type": "auth_ok", "role": role})
    await connection.run()
