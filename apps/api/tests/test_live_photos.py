"""Phase 5: WebSocket live tracking, courier location, photo proof.

Everything runs against the stub DB session, an in-process event bus,
a fake Redis, and local/fake storage — no real Postgres, Redis, S3,
GPS, or camera. Those paths are documented as not exercised here.
"""

import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from image_fixtures import PNG_BYTES, WEBP_BYTES  # noqa: E402
from starlette.websockets import WebSocketDisconnect
from test_deliveries import (
    JPEG_BYTES,
    FakeRedis,
    StubSession,
    booking,
    create,
    make_courier,
    make_customer,
    run,
    upload,
)

from app.core.config import Settings
from app.core.events import DeliveryEventBus
from app.core.security import create_access_token, create_refresh_token
from app.core.storage import (
    LocalFileStorage,
    S3FileStorage,
    StorageError,
    get_storage,
)
from app.models import CourierStatus
from app.modules.deliveries.schemas import CodeVerifyRequest, DeliverRequest
from app.modules.deliveries.service import (
    DeliveryConflictError,
    DeliveryError,
    DeliveryNotFoundError,
    DeliveryService,
    PhotoData,
)
from app.modules.live import router as live_router
from app.modules.live.schemas import LocationUpdate
from app.modules.live.service import (
    CourierLocationService,
    LiveConflictError,
    LiveForbiddenError,
    reset_location_throttles,
)


class FakeRedisLive(FakeRedis):
    def __init__(self):
        super().__init__()
        self.hashes: dict[str, dict[str, str]] = {}
        self.geo: list[tuple] = []
        self.published: list[tuple[str, str]] = []

    async def geoadd(self, key, member):
        self.geo.append((key, member))
        return 1

    async def hset(self, key, mapping=None):
        self.hashes.setdefault(key, {}).update(mapping or {})
        return len(mapping or {})

    async def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    async def publish(self, channel, message):
        self.published.append((channel, message))
        return 1


@pytest.fixture(autouse=True)
def _reset_throttles():
    reset_location_throttles()
    yield
    reset_location_throttles()


def make_world(tmp_path):
    """Customer + approved online courier + fresh bus/fake Redis/storage."""
    db = StubSession()
    redis = FakeRedisLive()
    bus = DeliveryEventBus(redis_provider=lambda: redis)
    service = DeliveryService(
        db,
        redis_client=redis,
        storage=LocalFileStorage(tmp_path),
        bus=bus,
    )
    customer = make_customer(db)
    courier = make_courier(db)
    return service, db, redis, bus, customer, courier


def accepted_world(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    delivery = create(service, customer)
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    return service, db, redis, bus, customer, courier, delivery


def advance_to_in_transit(service, courier, delivery):
    upload(service, delivery.id, courier, "courier", "pickup")
    run(
        service.pickup_delivery(
            uuid.UUID(delivery.id), courier.id,
            CodeVerifyRequest(code=delivery.pickup_code),
        )
    )
    run(service.start_transit(uuid.UUID(delivery.id), courier.id))


def token_for(user) -> str:
    return create_access_token({"sub": str(user.id), "role": user.role.value})


def ws_client(db, bus, monkeypatch) -> TestClient:
    from app.main import app

    @asynccontextmanager
    async def factory():
        yield db

    monkeypatch.setattr(live_router, "get_event_bus", lambda: bus)
    app.dependency_overrides[live_router.get_session_factory] = lambda: factory
    return TestClient(app, raise_server_exceptions=False)


def ws_auth(websocket, user) -> dict:
    websocket.send_json({"type": "auth", "access_token": token_for(user)})
    return websocket.receive_json()


# --- WebSocket auth --------------------------------------------------------


def test_ws_auth_success_ping_and_subscribe_snapshot(tmp_path, monkeypatch):
    service, db, redis, bus, customer, courier, delivery = accepted_world(tmp_path)
    client = ws_client(db, bus, monkeypatch)
    try:
        with client.websocket_connect("/v1/ws") as ws:
            assert ws_auth(ws, customer) == {"type": "auth_ok", "role": "customer"}
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
            ws.send_json({"type": "subscribe_delivery", "delivery_id": delivery.id})
            snapshot = ws.receive_json()
            assert snapshot["type"] == "delivery_status"
            assert snapshot["status"] == "assigned"
            assert snapshot["snapshot"] is True
            ws.send_json({"type": "nonsense"})
            error = ws.receive_json()
            assert error["type"] == "error" and error["code"] == "bad_message"
            ws.send_text("not json")
            assert ws.receive_json()["code"] == "bad_message"
    finally:
        from app.main import app

        app.dependency_overrides.clear()


def test_ws_auth_rejects_bad_refresh_and_query_tokens(tmp_path, monkeypatch):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    client = ws_client(db, bus, monkeypatch)
    try:
        # Garbage token.
        with client.websocket_connect("/v1/ws") as ws:
            ws.send_json({"type": "auth", "access_token": "not-a-token"})
            assert ws.receive_json()["code"] == "unauthorized"
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 4401
        # Refresh token is not an access token.
        refresh = create_refresh_token(
            {"sub": str(customer.id), "role": "customer"}
        )
        with client.websocket_connect("/v1/ws") as ws:
            ws.send_json({"type": "auth", "access_token": refresh})
            assert ws.receive_json()["code"] == "unauthorized"
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 4401
        # Token in the query string is never accepted (URLs get logged).
        with client.websocket_connect(f"/v1/ws?access_token={token_for(customer)}") as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["code"] == "unauthorized"
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 4401
    finally:
        from app.main import app

        app.dependency_overrides.clear()


def test_ws_auth_timeout_closes_4401(tmp_path, monkeypatch):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    monkeypatch.setattr(live_router, "AUTH_TIMEOUT_SECONDS", 0.05)
    client = ws_client(db, bus, monkeypatch)
    try:
        with client.websocket_connect("/v1/ws") as ws:
            assert ws.receive_json()["code"] == "unauthorized"
            with pytest.raises(WebSocketDisconnect) as exc:
                ws.receive_json()
            assert exc.value.code == 4401
    finally:
        from app.main import app

        app.dependency_overrides.clear()


def test_ws_subscribe_ownership_denied(tmp_path, monkeypatch):
    service, db, redis, bus, customer, courier, delivery = accepted_world(tmp_path)
    stranger = make_customer(db, name="Bello Stores", phone="+2348035550103")
    client = ws_client(db, bus, monkeypatch)
    try:
        with client.websocket_connect("/v1/ws") as ws:
            assert ws_auth(ws, stranger)["type"] == "auth_ok"
            ws.send_json({"type": "subscribe_delivery", "delivery_id": delivery.id})
            error = ws.receive_json()
            assert error["type"] == "error" and error["code"] == "not_found"
            assert bus.subscriber_count(delivery.id) == 0
            # Socket stays usable after a denied subscribe.
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
    finally:
        from app.main import app

        app.dependency_overrides.clear()


def test_ws_courier_location_reaches_subscribed_customer(tmp_path, monkeypatch):
    service, db, redis, bus, customer, courier, delivery = accepted_world(tmp_path)
    client = ws_client(db, bus, monkeypatch)
    try:
        with client.websocket_connect("/v1/ws") as customer_ws:
            assert ws_auth(customer_ws, customer)["type"] == "auth_ok"
            customer_ws.send_json(
                {"type": "subscribe_delivery", "delivery_id": delivery.id}
            )
            assert customer_ws.receive_json()["snapshot"] is True

            # A second TestClient: nesting two sockets on one client
            # deadlocks its single portal.
            courier_client = ws_client(db, bus, monkeypatch)
            with courier_client.websocket_connect("/v1/ws") as courier_ws:
                assert ws_auth(courier_ws, courier)["role"] == "courier"
                courier_ws.send_json(
                    {"type": "location", "lat": 9.08, "lng": 7.47, "heading": 90}
                )
                ack = courier_ws.receive_json()
                assert ack["type"] == "location_ack"
                assert ack["delivery_id"] == delivery.id
                # Immediate second update is throttled: dropped silently,
                # so the next thing back is the pong.
                courier_ws.send_json({"type": "location", "lat": 9.081, "lng": 7.471})
                courier_ws.send_json({"type": "ping"})
                assert courier_ws.receive_json()["type"] == "pong"

            event = customer_ws.receive_json()
            assert event["type"] == "courier_location"
            assert event["delivery_id"] == delivery.id
            assert event["lat"] == 9.08 and event["lng"] == 7.47
            assert event["heading"] == 90
    finally:
        from app.main import app

        app.dependency_overrides.clear()


# --- location service / REST fallback --------------------------------------


def test_location_rejected_for_unapproved_offline_and_outside_fct(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    pending = make_courier(db, status=CourierStatus.PENDING, phone="+2348035550105")
    offline = make_courier(db, online=False, phone="+2348035550106")
    location = CourierLocationService(db, redis_client=redis, bus=bus)
    update = LocationUpdate(lat=9.08, lng=7.47)

    with pytest.raises(LiveForbiddenError, match="waiting for approval"):
        run(location.update_location(pending.id, update))
    with pytest.raises(LiveConflictError, match="Go online"):
        run(location.update_location(offline.id, update))
    with pytest.raises(LiveForbiddenError, match="Sign in as a rider"):
        run(location.update_location(customer.id, update))
    with pytest.raises(ValueError, match="outside Abuja"):
        run(location.update_location(courier.id, LocationUpdate(lat=6.52, lng=3.37)))


def test_rest_location_fallback_and_throttle(tmp_path):
    from app.core.db import get_db
    from app.core.security import get_current_user_token
    from app.main import app
    from app.modules.couriers import router as couriers_router

    service, db, redis, bus, customer, courier, delivery = accepted_world(tmp_path)

    async def fake_db():
        yield db

    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[get_current_user_token] = lambda: SimpleNamespace(
        sub=courier.id, role="courier"
    )
    # The REST path builds its own service; point its bus at the test bus
    # via the global so the publish is observable.
    import app.core.events as events_module
    import app.core.redis as redis_module

    original_bus = events_module._bus
    original_redis = redis_module._redis_client
    events_module._bus = bus
    redis_module._redis_client = redis
    queue = bus.subscribe(delivery.id)
    try:
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/v1/couriers/location", json={"lat": 9.08, "lng": 7.47, "heading": 45}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["accepted"] is True and body["throttled"] is False
        assert body["delivery_id"] == delivery.id
        assert body["location"]["lat"] == 9.08

        again = client.post("/v1/couriers/location", json={"lat": 9.081, "lng": 7.471})
        assert again.status_code == 200, again.text
        assert again.json()["accepted"] is False
        assert again.json()["throttled"] is True

        event = queue.get_nowait()
        assert event["type"] == "courier_location" and event["lat"] == 9.08
        assert queue.empty()
        assert redis.geo and redis.geo[0][0] == "couriers:online"
        assert redis.hashes[f"courier:location:{courier.id}"]["lat"] == "9.08"
        assert redis.published and redis.published[0][0] == "routeflow:delivery-events"
    finally:
        events_module._bus = original_bus
        redis_module._redis_client = original_redis
        bus.unsubscribe(delivery.id, queue)
        app.dependency_overrides.clear()
    _ = couriers_router


def test_location_not_published_after_delivery_ends(tmp_path):
    service, db, redis, bus, customer, courier, delivery = accepted_world(tmp_path)
    advance_to_in_transit(service, courier, delivery)
    upload(service, delivery.id, courier, "courier", "proof")
    run(
        service.complete_delivery(
            uuid.UUID(delivery.id), courier.id,
            DeliverRequest(receiver_code=delivery.receiver_code),
        )
    )
    queue = bus.subscribe(delivery.id)
    reset_location_throttles()
    location = CourierLocationService(db, redis_client=redis, bus=bus)
    result = run(location.update_location(courier.id, LocationUpdate(lat=9.09, lng=7.48)))
    assert result.accepted is True
    assert result.delivery_id is None
    assert queue.empty()
    bus.unsubscribe(delivery.id, queue)

    # Polling fallback also stops exposing the position once delivered.
    fetched = run(service.get_delivery(uuid.UUID(delivery.id), customer.id, "customer"))
    assert fetched.courier_location is None


def test_courier_location_in_delivery_response_while_active(tmp_path):
    service, db, redis, bus, customer, courier, delivery = accepted_world(tmp_path)
    before = run(service.get_delivery(uuid.UUID(delivery.id), customer.id, "customer"))
    # Profile position from going online is the fallback until live updates.
    assert before.courier_location is None  # no fresh timestamp on the stub profile

    location = CourierLocationService(db, redis_client=redis, bus=bus)
    run(location.update_location(courier.id, LocationUpdate(lat=9.085, lng=7.472)))
    fetched = run(service.get_delivery(uuid.UUID(delivery.id), customer.id, "customer"))
    assert fetched.courier_location is not None
    assert fetched.courier_location.lat == 9.085
    assert fetched.courier_location.lng == 7.472


def test_status_transitions_publish_events(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    delivery = create(service, customer)
    queue = bus.subscribe(delivery.id)
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    run(service.arrive_at_pickup(uuid.UUID(delivery.id), courier.id))
    upload(service, delivery.id, courier, "courier", "pickup")
    run(
        service.pickup_delivery(
            uuid.UUID(delivery.id), courier.id,
            CodeVerifyRequest(code=delivery.pickup_code),
        )
    )
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    statuses = [(e["status"], e.get("event")) for e in events]
    assert ("assigned", "assigned") in statuses
    assert ("assigned", "arrived_pickup") in statuses
    assert ("assigned", "photo_uploaded") in statuses
    assert ("picked_up", "picked_up") in statuses
    bus.unsubscribe(delivery.id, queue)


# --- photo upload rules ------------------------------------------------------


def test_photo_happy_paths_and_receipt_urls(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    delivery = create(service, customer)
    parcel = upload(service, delivery.id, customer, "customer", "parcel")
    assert parcel.pickup_photo_url.startswith(
        f"/v1/files/deliveries/{delivery.id}/parcel/"
    )

    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    pickup = upload(service, delivery.id, courier, "courier", "pickup")
    # Rider pickup photo replaces the parcel photo as pickup proof.
    assert f"/deliveries/{delivery.id}/pickup/" in pickup.pickup_photo_url

    advance = run(
        service.pickup_delivery(
            uuid.UUID(delivery.id), courier.id,
            CodeVerifyRequest(code=delivery.pickup_code),
        )
    )
    assert advance.status == "picked_up"
    run(service.start_transit(uuid.UUID(delivery.id), courier.id))
    proof = run(
        service.upload_photo(
            uuid.UUID(delivery.id), courier.id, "courier", "proof",
            PhotoData(PNG_BYTES, "image/png"),
        )
    )
    assert proof.proof_photo_url.endswith(".jpg")  # opaque PNG re-encoded as JPEG
    webp = run(
        service.upload_photo(
            uuid.UUID(delivery.id), courier.id, "courier", "proof",
            PhotoData(WEBP_BYTES, "image/webp"),
        )
    )
    assert webp.proof_photo_url.endswith(".jpg")  # opaque WebP re-encoded as JPEG

    done = run(
        service.complete_delivery(
            uuid.UUID(delivery.id), courier.id,
            DeliverRequest(receiver_code=delivery.receiver_code),
        )
    )
    assert done.status == "delivered"
    assert done.pickup_photo_url and done.proof_photo_url
    kinds = [
        e.event_metadata["kind"]
        for e in db.events
        if e.event_type.value == "photo_uploaded"
    ]
    assert kinds == ["parcel", "pickup", "proof", "proof"]


def test_photo_wrong_role_owner_and_status_rejected(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    other_customer = make_customer(db, name="Bello Stores", phone="+2348035550103")
    delivery = create(service, customer)
    delivery_id = uuid.UUID(delivery.id)

    def attempt(user, role, kind):
        return run(
            service.upload_photo(
                delivery_id, user.id, role, kind, PhotoData(JPEG_BYTES, "image/jpeg")
            )
        )

    with pytest.raises(DeliveryNotFoundError):
        attempt(courier, "courier", "parcel")  # rider cannot add parcel photo
    with pytest.raises(DeliveryNotFoundError):
        attempt(other_customer, "customer", "parcel")  # not their delivery
    with pytest.raises(DeliveryNotFoundError):
        attempt(customer, "customer", "pickup")  # customer cannot add pickup
    with pytest.raises(DeliveryNotFoundError):
        attempt(courier, "courier", "pickup")  # not assigned yet

    run(service.accept_delivery(delivery_id, courier.id))
    with pytest.raises(DeliveryConflictError, match="delivery photo when you arrive"):
        attempt(courier, "courier", "proof")  # proof only in transit

    advance_to_in_transit(service, courier, delivery)
    with pytest.raises(DeliveryConflictError, match="already been picked up"):
        attempt(customer, "customer", "parcel")
    with pytest.raises(DeliveryConflictError, match="before confirming pickup"):
        attempt(courier, "courier", "pickup")


def test_photo_validation_size_type_and_magic(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    delivery = create(service, customer)
    delivery_id = uuid.UUID(delivery.id)

    def attempt(data, content_type):
        return run(
            service.upload_photo(
                delivery_id, customer.id, "customer", "parcel", PhotoData(data, content_type)
            )
        )

    with pytest.raises(DeliveryError, match="empty"):
        attempt(b"", "image/jpeg")
    with pytest.raises(DeliveryError, match="too large"):
        attempt(JPEG_BYTES + b"x" * (5 * 1024 * 1024), "image/jpeg")
    with pytest.raises(DeliveryError, match="JPEG, PNG, or WebP"):
        attempt(b"GIF89a" + b"x" * 20, "image/gif")
    with pytest.raises(DeliveryError, match="does not look like"):
        attempt(PNG_BYTES, "image/jpeg")  # declared type disagrees with bytes
    with pytest.raises(DeliveryError, match="does not look like"):
        attempt(b"not an image at all", "image/png")


def test_pickup_and_complete_blocked_without_photos(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    delivery = create(service, customer)
    delivery_id = uuid.UUID(delivery.id)
    # A customer parcel photo must not satisfy the rider pickup gate.
    upload(service, delivery.id, customer, "customer", "parcel")
    run(service.accept_delivery(delivery_id, courier.id))
    with pytest.raises(DeliveryConflictError, match="Take a pickup photo first"):
        run(
            service.pickup_delivery(
                delivery_id, courier.id, CodeVerifyRequest(code=delivery.pickup_code)
            )
        )

    advance_to_in_transit(service, courier, delivery)
    with pytest.raises(DeliveryConflictError, match="Take a delivery photo"):
        run(
            service.complete_delivery(
                delivery_id, courier.id,
                DeliverRequest(receiver_code=delivery.receiver_code),
            )
        )
    # A client-supplied proof URL is ignored, never trusted.
    sneaky = DeliverRequest(
        receiver_code=delivery.receiver_code,
        proof_photo_url="https://example.com/fake.jpg",  # type: ignore[call-arg]
    )
    with pytest.raises(DeliveryConflictError, match="Take a delivery photo"):
        run(service.complete_delivery(delivery_id, courier.id, sneaky))

    upload(service, delivery.id, courier, "courier", "proof")
    done = run(service.complete_delivery(delivery_id, courier.id, sneaky))
    assert done.status == "delivered"
    assert "example.com" not in (done.proof_photo_url or "")


def test_create_ignores_client_supplied_photo_url(tmp_path):
    service, db, redis, bus, customer, courier = make_world(tmp_path)
    data = booking(pickup_photo_url="https://example.com/fake.jpg")
    delivery = run(service.create_delivery(customer.id, data))
    assert delivery.pickup_photo_url is None


# --- file serving + storage --------------------------------------------------


def test_local_photo_serving_auth_ownership_and_traversal(tmp_path):
    service, db, redis, bus, customer, courier, delivery = accepted_world(tmp_path)
    uploaded = upload(service, delivery.id, courier, "courier", "pickup")
    key = uploaded.pickup_photo_url.removeprefix("/v1/files/")

    data, content_type = run(service.get_photo_file(key, customer.id, "customer"))
    assert data[:3] == b"\xff\xd8\xff" and content_type == "image/jpeg"
    data, _ = run(service.get_photo_file(key, courier.id, "courier"))
    assert data[:3] == b"\xff\xd8\xff"
    data, _ = run(service.get_photo_file(key, uuid.uuid4(), "admin"))
    assert data[:3] == b"\xff\xd8\xff"

    stranger = make_customer(db, name="Bello Stores", phone="+2348035550103")
    with pytest.raises(DeliveryNotFoundError):
        run(service.get_photo_file(key, stranger.id, "customer"))
    for bad_key in (
        "../secret.jpg",
        f"deliveries/{delivery.id}/pickup/../../etc/passwd",
        "deliveries/not-a-uuid/pickup/" + "a" * 32 + ".jpg",
        f"deliveries/{delivery.id}/documents/" + "a" * 32 + ".jpg",
        "https://example.com/fake.jpg",
    ):
        with pytest.raises(DeliveryNotFoundError):
            run(service.get_photo_file(bad_key, customer.id, "customer"))


def test_http_photo_upload_and_file_serving(tmp_path):
    from app.core.security import get_current_user_token
    from app.main import app
    from app.modules.deliveries.router import get_delivery_service
    from app.modules.files.router import get_delivery_service as get_file_service

    service, db, redis, bus, customer, courier = make_world(tmp_path)
    delivery = create(service, customer)
    app.dependency_overrides[get_delivery_service] = lambda: service
    app.dependency_overrides[get_file_service] = lambda: service
    try:
        client = TestClient(app, raise_server_exceptions=False)
        app.dependency_overrides[get_current_user_token] = lambda: SimpleNamespace(
            sub=customer.id, role="customer"
        )
        uploaded = client.post(
            f"/v1/deliveries/{delivery.id}/photos",
            data={"kind": "parcel"},
            files={"file": ("parcel.jpg", JPEG_BYTES, "image/jpeg")},
        )
        assert uploaded.status_code == 200, uploaded.text
        photo_url = uploaded.json()["pickup_photo_url"]
        assert photo_url.startswith("/v1/files/deliveries/")

        fetched = client.get(photo_url)
        assert fetched.status_code == 200, fetched.text
        assert fetched.content[:3] == b"\xff\xd8\xff"  # sanitized re-encode
        assert fetched.headers["content-type"].startswith("image/jpeg")
        assert "no-store" in fetched.headers["cache-control"]

        bad = client.post(
            f"/v1/deliveries/{delivery.id}/photos",
            data={"kind": "parcel"},
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad.status_code == 400, bad.text
        assert "JPEG, PNG, or WebP" in bad.json()["detail"]

        stranger = make_customer(db, name="Bello Stores", phone="+2348035550103")
        app.dependency_overrides[get_current_user_token] = lambda: SimpleNamespace(
            sub=stranger.id, role="customer"
        )
        denied = client.get(photo_url)
        assert denied.status_code == 404, denied.text
    finally:
        app.dependency_overrides.clear()


class FakeS3Client:
    def __init__(self):
        self.objects: dict[tuple[str, str], dict] = {}
        self.deleted: list[tuple[str, str]] = []

    def put_object(self, Bucket, Key, Body, ContentType):  # noqa: N803 - boto3 API
        self.objects[(Bucket, Key)] = {"Body": Body, "ContentType": ContentType}
        return {}

    def delete_object(self, Bucket, Key):  # noqa: N803 - boto3 API
        self.deleted.append((Bucket, Key))
        self.objects.pop((Bucket, Key), None)
        return {}

    def generate_presigned_url(self, operation, Params, ExpiresIn):  # noqa: N803
        assert operation == "get_object"
        assert ExpiresIn == 15 * 60
        return f"https://s3.example/{Params['Bucket']}/{Params['Key']}?signed=1"


def _settings(**overrides) -> Settings:
    values = {
        "secret_key": "test-only-secret-key-at-least-32-chars",
        "database_url": "postgresql+asyncpg://u:p@localhost/db",
        "redis_url": "redis://localhost:6379/0",
    }
    values.update(overrides)
    return Settings(**values)


def test_s3_storage_put_presign_delete_with_fake_client(tmp_path):
    fake = FakeS3Client()
    settings = _settings(
        environment="production",
        s3_access_key="access",
        s3_secret_key="secret",
        s3_bucket="routeflow-private",
    )
    storage = get_storage(settings, client=fake)
    assert isinstance(storage, S3FileStorage)
    key = f"deliveries/{uuid.uuid4()}/proof/{uuid.uuid4().hex}.jpg"
    storage.put(key, JPEG_BYTES, "image/jpeg")
    assert fake.objects[("routeflow-private", key)]["Body"] == JPEG_BYTES
    url = storage.url_for(key)
    assert url.startswith("https://s3.example/routeflow-private/")
    assert storage.url_for("https://example.com/fake.jpg") is None
    storage.delete(key)
    assert fake.deleted == [("routeflow-private", key)]


def test_storage_config_rules(tmp_path):
    # Production without S3 fails loudly, never local disk.
    with pytest.raises(StorageError, match="File storage is not set up"):
        get_storage(_settings(environment="production"))
    # Half-configured S3 is an error in any environment.
    with pytest.raises(StorageError, match="not set up correctly"):
        get_storage(_settings(s3_access_key="only-access"))
    # Development without S3 uses local storage under UPLOAD_DIR.
    local = get_storage(_settings(upload_dir=str(tmp_path)))
    assert isinstance(local, LocalFileStorage)
    assert local.is_local is True


def test_event_bus_redis_publish_and_local_delivery(tmp_path):
    redis = FakeRedisLive()
    bus = DeliveryEventBus(redis_provider=lambda: redis)
    delivery_id = str(uuid.uuid4())
    queue = bus.subscribe(delivery_id)
    run(bus.publish_status(delivery_id, "assigned", "assigned"))
    event = queue.get_nowait()
    assert event["type"] == "delivery_status" and event["status"] == "assigned"
    assert redis.published[0][0] == "routeflow:delivery-events"
    bus.unsubscribe(delivery_id, queue)
    assert bus.subscriber_count(delivery_id) == 0
    # No subscribers / no Redis must not raise.
    run(DeliveryEventBus(redis_provider=lambda: None).publish_status(delivery_id, "delivered"))
    _ = asyncio  # keep import used if helpers change
