import asyncio
import re
import tempfile
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core.storage import LocalFileStorage
from app.models import (
    CourierDocument,
    CourierProfile,
    CourierStatus,
    CourierVehicle,
    Delivery,
    DeliveryEvent,
    LedgerEntry,
    Payment,
    Payout,
    User,
    UserRole,
)
from app.modules.deliveries.schemas import (
    CancelDeliveryRequest,
    CodeVerifyRequest,
    DeliverRequest,
    DeliveryCreate,
)
from app.modules.deliveries.service import (
    DeliveryConflictError,
    DeliveryForbiddenError,
    DeliveryService,
    PhotoData,
)

WUSE = (9.07, 7.465)
GWARIMPA = (9.109, 7.406)


def run(coro):
    return asyncio.run(coro)


class _Scalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return _Scalars(self._rows)

    def scalar(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return [(row,) for row in self._rows]


class StubSession:
    """In-memory AsyncSession stand-in filtering by compiled query params."""

    def __init__(self):
        self.users: list[User] = []
        self.profiles: list[CourierProfile] = []
        self.documents: list[CourierDocument] = []
        self.vehicles: list[CourierVehicle] = []
        self.deliveries: list[Delivery] = []
        self.events: list[DeliveryEvent] = []
        self.payments: list[Payment] = []
        self.ledger: list[LedgerEntry] = []
        self.payouts: list[Payout] = []

    def _rows_for(self, entity):
        return {
            User: self.users,
            CourierProfile: self.profiles,
            CourierDocument: self.documents,
            CourierVehicle: self.vehicles,
            Delivery: self.deliveries,
            DeliveryEvent: self.events,
            Payment: self.payments,
            LedgerEntry: self.ledger,
            Payout: self.payouts,
        }.get(entity, [])

    async def execute(self, stmt):
        entity = stmt.column_descriptions[0]["entity"]
        if entity is None or "sum(" in str(stmt).lower():
            # Aggregate (ledger balance SUM): filter by user_id param.
            params = stmt.compile().params
            user_id = params.get("user_id_1") or params.get("user_id")
            total = sum(
                entry.amount_kobo
                for entry in self.ledger
                if user_id is None or entry.user_id == user_id
            )
            return _Result([total])
        rows = list(self._rows_for(entity))
        grouped: dict[str, list] = {}
        for key, value in stmt.compile().params.items():
            # IN (...) compiles to one param holding a list; flatten it.
            values = value if isinstance(value, list | tuple) else [value]
            grouped.setdefault(re.sub(r"_\d+$", "", key), []).extend(values)
        for column, values in grouped.items():
            if rows and hasattr(rows[0], column):
                rows = [row for row in rows if getattr(row, column) in values]
        if "requested_at DESC" in str(stmt):
            rows.sort(key=lambda row: row.requested_at, reverse=True)
        if "created_at DESC" in str(stmt):
            rows.sort(
                key=lambda row: row.created_at or datetime.min.replace(tzinfo=UTC),
                reverse=True,
            )
        if "created_at ASC" in str(stmt):
            rows.sort(
                key=lambda row: row.created_at or datetime.min.replace(tzinfo=UTC)
            )
        return _Result(rows)

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None:
            obj.created_at = datetime.now(UTC)
        if getattr(obj, "updated_at", None) is None and hasattr(obj, "updated_at"):
            obj.updated_at = datetime.now(UTC)
        for entity in (
            User,
            CourierDocument,
    CourierProfile,
            CourierVehicle,
            Delivery,
            DeliveryEvent,
            Payment,
            LedgerEntry,
            Payout,
        ):
            if isinstance(obj, entity):
                self._rows_for(entity).append(obj)
                return

    async def commit(self):
        await self.flush()

    async def rollback(self):
        pass

    async def flush(self):
        for rows in (
            self.users,
            self.profiles,
            self.documents,
            self.vehicles,
            self.deliveries,
            self.events,
            self.payments,
            self.ledger,
            self.payouts,
        ):
            for obj in rows:
                if getattr(obj, "id", None) is None:
                    obj.id = uuid.uuid4()
                if getattr(obj, "created_at", None) is None:
                    obj.created_at = datetime.now(UTC)

    async def get(self, model, pk):
        for row in self._rows_for(model):
            if row.id == pk:
                return row
        return None


class FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    async def get(self, key):
        return self.store.get(key)

    async def setex(self, key, ttl, value):
        self.store[key] = value

    async def incr(self, key):
        self.store[key] = str(int(self.store.get(key, "0")) + 1)
        return int(self.store[key])

    async def expire(self, key, ttl):
        return True

    async def delete(self, key):
        self.store.pop(key, None)

    async def georadius(self, *args, **kwargs):
        return []


def make_customer(db: StubSession, name="Adaeze Shop", phone="+2348035550101") -> User:
    user = User(
        id=uuid.uuid4(), phone=phone, full_name=name,
        role=UserRole.CUSTOMER, is_active=True, is_verified=True,
        created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
    )
    db.users.append(user)
    return user


def make_courier(  # noqa: PLR0913 - test factory with keyword options
    db: StubSession,
    *,
    name="Musa Abdullahi",
    phone="+2348035550102",
    status=CourierStatus.APPROVED,
    online=True,
    vehicle_type="bike",
) -> User:
    user = User(
        id=uuid.uuid4(), phone=phone, full_name=name,
        role=UserRole.COURIER, is_active=True, is_verified=True,
        created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
    )
    profile = CourierProfile(
        id=uuid.uuid4(), user_id=user.id, status=status,
        license_number=f"LIC-{phone[-4:]}", license_expiry=date(2030, 1, 1),
        license_class="A", rating=Decimal("4.90"), total_deliveries=12,
        acceptance_rate=Decimal("100"), cancellation_rate=Decimal("0"),
        is_online=online, current_lat=Decimal(str(WUSE[0])),
        current_lng=Decimal(str(WUSE[1])),
        created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
    )
    vehicle = CourierVehicle(
        id=uuid.uuid4(), courier_id=profile.id, plate_number="ABC-123XY",
        make="Honda", model="Ace", year=2022, color="Red",
        vehicle_type=vehicle_type, is_active=True,
        created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
    )
    db.users.append(user)
    db.profiles.append(profile)
    db.vehicles.append(vehicle)
    return user


def booking(**overrides) -> DeliveryCreate:
    data = {
        "pickup_lat": WUSE[0], "pickup_lng": WUSE[1], "pickup_address": "Wuse Market",
        "dropoff_lat": GWARIMPA[0], "dropoff_lng": GWARIMPA[1],
        "dropoff_address": "Gwarimpa Estate gate",
        "vehicle_type": "bike", "speed": "standard", "package_type": "pharmacy",
        "quantity": 1, "fragile": False, "receiver_name": "Aisha Bello",
        "receiver_phone": "08035550142", "gate_instruction": "Blue gate",
        "who_pays": "sender", "payment_method": "cash_on_delivery",
    }
    data.update(overrides)
    return DeliveryCreate(**data)


JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"routeflow-test-photo" + b"\xff\xd9"


def make_service(redis=None):
    db = StubSession()
    service = DeliveryService(
        db,
        redis_client=redis if redis is not None else FakeRedis(),
        storage=LocalFileStorage(tempfile.mkdtemp(prefix="routeflow-test-uploads-")),
    )
    return service, db


def upload(service, delivery_id, user, role, kind):
    return run(
        service.upload_photo(
            uuid.UUID(delivery_id), user.id, role, kind, PhotoData(JPEG_BYTES, "image/jpeg")
        )
    )


def create(service, customer, **overrides):
    return run(service.create_delivery(customer.id, booking(**overrides)))


# --- creation / expiry ----------------------------------------------------


def test_create_stays_requested_when_no_rider_online():
    service, db = make_service()
    customer = make_customer(db)
    delivery = create(service, customer)
    assert delivery.status == "requested"
    assert delivery.pickup_code and len(delivery.pickup_code) == 4
    assert delivery.receiver_code and len(delivery.receiver_code) == 4
    assert delivery.total_kobo == delivery.price_estimate_kobo + delivery.service_fee_kobo
    assert delivery.expires_at > datetime.now(UTC) + timedelta(minutes=10)


def test_lazy_expiry_after_matching_window_then_customer_can_rebook():
    service, db = make_service()
    customer = make_customer(db)
    delivery = create(service, customer)
    db.deliveries[0].expires_at = datetime.now(UTC) - timedelta(minutes=1)

    fetched = run(service.get_delivery(uuid.UUID(delivery.id), customer.id, "customer"))
    assert fetched.status == "expired"
    assert run(service.get_my_active_delivery(customer.id, "customer")) is None
    assert any(e.event_type.value == "expired" for e in db.events)

    again = create(service, customer)
    assert again.status == "requested"
    assert again.id != delivery.id


def test_scheduled_future_not_expired_not_available_not_acceptable():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    scheduled_for = datetime.now(UTC) + timedelta(hours=3)
    delivery = create(service, customer, speed="scheduled", scheduled_for=scheduled_for)
    assert delivery.status == "requested"
    assert delivery.expires_at > scheduled_for

    assert run(service.list_available_deliveries(courier.id)) == []
    with pytest.raises(DeliveryConflictError, match="booked for later"):
        run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))


def test_scheduled_inside_lead_window_is_available():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(
        service, customer, speed="scheduled",
        scheduled_for=datetime.now(UTC) + timedelta(minutes=30),
    )
    available = run(service.list_available_deliveries(courier.id))
    assert [item.id for item in available] == [delivery.id]


def test_second_active_booking_rejected_plainly():
    service, db = make_service()
    customer = make_customer(db)
    create(service, customer)
    with pytest.raises(DeliveryConflictError, match="already have a delivery in progress"):
        create(service, customer)


# --- codes redaction / available privacy ----------------------------------


def test_codes_visible_to_customer_never_to_courier_or_admin():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(service, customer)
    assert delivery.pickup_code and delivery.receiver_code

    accepted = run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    assert accepted.pickup_code is None
    assert accepted.receiver_code is None
    assert accepted.receiver_phone == "08035550142"  # full details after accept
    assert accepted.gate_instruction == "Blue gate"

    courier_view = run(service.get_delivery(uuid.UUID(delivery.id), courier.id, "courier"))
    assert courier_view.pickup_code is None and courier_view.receiver_code is None

    admin_view = run(service.get_delivery(uuid.UUID(delivery.id), uuid.uuid4(), "admin"))
    assert admin_view.pickup_code is None and admin_view.receiver_code is None

    customer_view = run(service.get_delivery(uuid.UUID(delivery.id), customer.id, "customer"))
    assert customer_view.pickup_code == delivery.pickup_code


def test_available_list_hides_phone_gate_and_codes():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(service, customer)
    available = run(service.list_available_deliveries(courier.id))
    assert len(available) == 1
    item = available[0]
    assert item.receiver_first_name == "Aisha"
    assert item.total_kobo == delivery.total_kobo
    dumped = item.model_dump()
    for forbidden in ("receiver_phone", "gate_instruction", "pickup_code", "receiver_code"):
        assert forbidden not in dumped


def test_available_excludes_expired_and_taken():
    service, db = make_service()
    customer = make_customer(db)
    other_customer = make_customer(db, name="Bello Stores", phone="+2348035550103")
    courier = make_courier(db)
    taken = create(service, customer)
    run(service.accept_delivery(uuid.UUID(taken.id), courier.id))
    # Courier now has an active job; a second rider sees only the open one.
    courier2 = make_courier(db, name="Grace Okoro", phone="+2348035550104")
    open_delivery = create(service, other_customer)
    available = run(service.list_available_deliveries(courier2.id))
    assert [item.id for item in available] == [open_delivery.id]

    db.deliveries[-1].expires_at = datetime.now(UTC) - timedelta(minutes=1)
    assert run(service.list_available_deliveries(courier2.id)) == []


# --- accept rules ----------------------------------------------------------


def test_second_accept_rejected_as_no_longer_available():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    courier2 = make_courier(db, name="Grace Okoro", phone="+2348035550104")
    delivery = create(service, customer)
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    with pytest.raises(DeliveryConflictError, match="no longer available") as exc:
        run(service.accept_delivery(uuid.UUID(delivery.id), courier2.id))
    assert exc.value.status_code == 409


def test_unapproved_or_offline_courier_cannot_list_or_accept():
    service, db = make_service()
    customer = make_customer(db)
    pending = make_courier(db, status=CourierStatus.PENDING, phone="+2348035550105")
    offline = make_courier(db, online=False, phone="+2348035550106")
    delivery = create(service, customer)

    with pytest.raises(DeliveryForbiddenError, match="waiting for approval"):
        run(service.list_available_deliveries(pending.id))
    with pytest.raises(DeliveryForbiddenError, match="waiting for approval"):
        run(service.accept_delivery(uuid.UUID(delivery.id), pending.id))
    with pytest.raises(DeliveryConflictError, match="Go online"):
        run(service.list_available_deliveries(offline.id))
    with pytest.raises(DeliveryConflictError, match="Go online"):
        run(service.accept_delivery(uuid.UUID(delivery.id), offline.id))


def test_wrong_vehicle_type_cannot_accept():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db, vehicle_type="bike")
    delivery = create(service, customer, vehicle_type="van")
    assert run(service.list_available_deliveries(courier.id)) == []
    with pytest.raises(DeliveryConflictError, match="needs a van"):
        run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))


# --- lifecycle + codes -----------------------------------------------------


def test_full_lifecycle_with_codes_and_events():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(service, customer)
    delivery_id = uuid.UUID(delivery.id)

    accepted = run(service.accept_delivery(delivery_id, courier.id))
    assert accepted.status == "assigned"
    assert accepted.courier["full_name"] == "Musa Abdullahi"
    assert accepted.vehicle["plate_number"] == "ABC-123XY"

    arrived = run(service.arrive_at_pickup(delivery_id, courier.id))
    assert arrived.arrived_pickup_at is not None
    with_photo = upload(service, delivery.id, courier, "courier", "pickup")
    assert with_photo.pickup_photo_url.startswith("/v1/files/deliveries/")

    wrong = "0000" if delivery.pickup_code != "0000" else "1111"
    with pytest.raises(ValueError, match="does not match.*4 tries left"):
        run(service.pickup_delivery(delivery_id, courier.id, CodeVerifyRequest(code=wrong)))

    picked = run(
        service.pickup_delivery(
            delivery_id, courier.id, CodeVerifyRequest(code=delivery.pickup_code)
        )
    )
    assert picked.status == "picked_up"

    with pytest.raises(DeliveryConflictError, match="on my way"):
        run(
            service.complete_delivery(
                delivery_id, courier.id,
                DeliverRequest(receiver_code=delivery.receiver_code),
            )
        )

    transit = run(service.start_transit(delivery_id, courier.id))
    assert transit.status == "in_transit"
    upload(service, delivery.id, courier, "courier", "proof")

    wrong_receiver = "0000" if delivery.receiver_code != "0000" else "1111"
    with pytest.raises(ValueError, match="does not match"):
        run(
            service.complete_delivery(
                delivery_id, courier.id, DeliverRequest(receiver_code=wrong_receiver)
            )
        )

    done = run(
        service.complete_delivery(
            delivery_id, courier.id,
            DeliverRequest(receiver_code=delivery.receiver_code),
        )
    )
    assert done.status == "delivered"
    assert done.price_final_kobo == done.total_kobo
    assert done.total_kobo == delivery.total_kobo
    assert run(service.get_my_active_delivery(customer.id, "customer")) is None

    event_types = [e.event_type.value for e in db.events]
    for expected in (
        "created", "assigned", "arrived_pickup", "pickup_code_verified",
        "picked_up", "in_transit", "receiver_code_verified", "delivered",
    ):
        assert expected in event_types


def test_pickup_without_arrive_step_still_works():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(service, customer)
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    upload(service, delivery.id, courier, "courier", "pickup")
    picked = run(
        service.pickup_delivery(
            uuid.UUID(delivery.id), courier.id,
            CodeVerifyRequest(code=delivery.pickup_code),
        )
    )
    assert picked.status == "picked_up"


def test_code_lockout_after_five_wrong_tries():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(service, customer)
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    upload(service, delivery.id, courier, "courier", "pickup")
    wrong = "0000" if delivery.pickup_code != "0000" else "1111"
    for _ in range(4):
        with pytest.raises(ValueError, match="does not match"):
            run(
                service.pickup_delivery(
                    uuid.UUID(delivery.id), courier.id, CodeVerifyRequest(code=wrong)
                )
            )
    with pytest.raises(DeliveryConflictError, match="Too many wrong pickup codes"):
        run(
            service.pickup_delivery(
                uuid.UUID(delivery.id), courier.id, CodeVerifyRequest(code=wrong)
            )
        )
    # Even the correct code is refused while locked out.
    with pytest.raises(DeliveryConflictError, match="Too many wrong pickup codes"):
        run(
            service.pickup_delivery(
                uuid.UUID(delivery.id), courier.id,
                CodeVerifyRequest(code=delivery.pickup_code),
            )
        )


# --- cancel / release ------------------------------------------------------


def test_courier_release_returns_to_requested_for_another_rider():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    courier2 = make_courier(db, name="Grace Okoro", phone="+2348035550104")
    delivery = create(service, customer)
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))

    released = run(
        service.cancel_delivery(
            uuid.UUID(delivery.id), courier.id, "courier",
            CancelDeliveryRequest(reason="Bike broke down"),
        )
    )
    assert released.status == "requested"
    assert released.courier is None
    assert any(e.event_type.value == "released" for e in db.events)

    available = run(service.list_available_deliveries(courier2.id))
    assert [item.id for item in available] == [delivery.id]
    accepted = run(service.accept_delivery(uuid.UUID(delivery.id), courier2.id))
    assert accepted.status == "assigned"
    assert accepted.courier["full_name"] == "Grace Okoro"


def test_customer_cancel_and_courier_cannot_cancel_after_pickup():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(service, customer)
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    upload(service, delivery.id, courier, "courier", "pickup")
    run(
        service.pickup_delivery(
            uuid.UUID(delivery.id), courier.id,
            CodeVerifyRequest(code=delivery.pickup_code),
        )
    )
    with pytest.raises(DeliveryConflictError, match="only drop this job before pickup"):
        run(
            service.cancel_delivery(
                uuid.UUID(delivery.id), courier.id, "courier",
                CancelDeliveryRequest(reason="Changed my mind"),
            )
        )

    other = make_customer(db, name="Bello Stores", phone="+2348035550103")
    second = create(service, other)
    cancelled = run(
        service.cancel_delivery(
            uuid.UUID(second.id), other.id, "customer",
            CancelDeliveryRequest(reason="Receiver travelled"),
        )
    )
    assert cancelled.status == "cancelled"
    assert cancelled.pickup_code == second.pickup_code


# --- idempotency / mine ----------------------------------------------------


def test_idempotency_replay_same_customer_same_delivery():
    service, db = make_service()
    customer = make_customer(db)
    first = run(service.create_delivery(customer.id, booking(), "attempt-1"))
    replay = run(service.create_delivery(customer.id, booking(), "attempt-1"))
    assert replay.id == first.id
    assert len(db.deliveries) == 1


def test_idempotency_key_scoped_per_customer():
    service, db = make_service()
    customer = make_customer(db)
    other = make_customer(db, name="Bello Stores", phone="+2348035550103")
    first = run(service.create_delivery(customer.id, booking(), "shared-key"))
    second = run(service.create_delivery(other.id, booking(), "shared-key"))
    assert second.id != first.id
    assert second.pickup_code != first.pickup_code or second.id != first.id


def test_create_without_redis_still_blocks_duplicate_active():
    db = StubSession()
    service = DeliveryService(db)  # no Redis client configured in tests
    customer = make_customer(db)
    run(service.create_delivery(customer.id, booking(), "attempt-1"))
    with pytest.raises(DeliveryConflictError, match="already have a delivery"):
        run(service.create_delivery(customer.id, booking(), "attempt-1"))


def test_my_active_for_customer_and_courier():
    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    assert run(service.get_my_active_delivery(customer.id, "customer")) is None
    delivery = create(service, customer)
    mine = run(service.get_my_active_delivery(customer.id, "customer"))
    assert mine.id == delivery.id and mine.pickup_code == delivery.pickup_code
    assert run(service.get_my_active_delivery(courier.id, "courier")) is None
    run(service.accept_delivery(uuid.UUID(delivery.id), courier.id))
    rider_mine = run(service.get_my_active_delivery(courier.id, "courier"))
    assert rider_mine.id == delivery.id
    assert rider_mine.pickup_code is None


def test_other_customer_cannot_view_delivery():
    service, db = make_service()
    customer = make_customer(db)
    other = make_customer(db, name="Bello Stores", phone="+2348035550103")
    delivery = create(service, customer)
    with pytest.raises(ValueError, match="could not find") as exc:
        run(service.get_delivery(uuid.UUID(delivery.id), other.id, "customer"))
    assert exc.value.status_code == 404


# --- HTTP routing ----------------------------------------------------------


def test_http_available_and_mine_routes_not_parsed_as_delivery_id():
    from fastapi.testclient import TestClient

    from app.core.security import get_current_user_token
    from app.main import app
    from app.modules.deliveries.router import get_delivery_service

    service, db = make_service()
    customer = make_customer(db)
    courier = make_courier(db)
    delivery = create(service, customer)

    app.dependency_overrides[get_delivery_service] = lambda: service
    try:
        app.dependency_overrides[get_current_user_token] = lambda: SimpleNamespace(
            sub=courier.id, role="courier"
        )
        # No context manager: lifespan would try to reach Postgres/Redis.
        client = TestClient(app, raise_server_exceptions=False)
        available = client.get("/v1/deliveries/available")
        assert available.status_code == 200, available.text
        assert [item["id"] for item in available.json()] == [delivery.id]
        assert "receiver_phone" not in available.json()[0]
        assert "pickup_code" not in available.json()[0]

        mine = client.get("/v1/deliveries/mine/active")
        assert mine.status_code == 200, mine.text
        assert mine.json() is None

        accepted = client.post(f"/v1/deliveries/{delivery.id}/accept")
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["pickup_code"] is None
        assert accepted.json()["total_kobo"] == delivery.total_kobo

        again = client.post(f"/v1/deliveries/{delivery.id}/accept")
        assert again.status_code == 409, again.text
    finally:
        app.dependency_overrides.clear()
