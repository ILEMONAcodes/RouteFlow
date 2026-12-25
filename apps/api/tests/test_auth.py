import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException, Response
from pydantic import ValidationError

from app.core.security import create_access_token, create_refresh_token, get_current_user_token
from app.models import OTPCode, User, UserRole
from app.modules.auth.phone import normalize_phone
from app.modules.auth.schemas import OTPRequest, OTPVerify
from app.modules.auth.service import AuthError, AuthService
from app.modules.auth.sms import (
    DevSmsSender,
    SmsSendError,
    TermiiSmsSender,
    UnconfiguredSmsSender,
    get_sms_sender,
)

PHONE = "08035550142"
NORMALIZED = "+2348035550142"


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


class StubSession:
    """In-memory stand-in for AsyncSession covering the auth service queries."""

    def __init__(self):
        self.users: list[User] = []
        self.otps: list[OTPCode] = []

    async def execute(self, stmt):
        entity = stmt.column_descriptions[0]["entity"]
        rows = self.users if entity is User else self.otps
        params = stmt.compile().params
        phones = [v for v in params.values() if isinstance(v, str) and v.startswith("+234")]
        if phones:
            rows = [r for r in rows if r.phone == phones[0]]
        return _Result(rows)

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if getattr(obj, "created_at", None) is None:
            obj.created_at = datetime.now(UTC)
        (self.users if isinstance(obj, User) else self.otps).append(obj)

    async def delete(self, obj):
        rows = self.users if isinstance(obj, User) else self.otps
        if obj in rows:
            rows.remove(obj)

    async def flush(self):
        for obj in [*self.users, *self.otps]:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            if getattr(obj, "created_at", None) is None:
                obj.created_at = datetime.now(UTC)

    async def get(self, model, pk):
        for user in self.users:
            if user.id == pk:
                return user
        return None


class FakeSender:
    def __init__(self, fail: bool = False):
        self.sent: list[tuple[str, str]] = []
        self.fail = fail

    async def send_otp(self, phone: str, code: str) -> None:
        if self.fail:
            raise SmsSendError("We could not send the code. Try again.")
        self.sent.append((phone, code))


class FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def exists(self, key):
        return 1 if key in self.store else 0


def make_service(sender=None, redis=None):
    db = StubSession()
    sender = sender or FakeSender()
    return AuthService(db, sms_sender=sender, redis_client=redis), db, sender


def request_code(service, sender, phone=PHONE, role="customer") -> str:
    run(service.request_otp(OTPRequest(phone=phone, role=role)))
    return sender.sent[-1][1]


def verify(service, code, phone=PHONE, role="customer", response=None):
    return run(
        service.verify_otp(
            OTPVerify(phone=phone, code=code, role=role), response or Response()
        )
    )


def refresh_cookie(response: Response) -> str:
    header = response.headers["set-cookie"]
    return header.split("refresh_token=")[1].split(";")[0]


# --- phone normalization -------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "08035550142",
        "0803 555 0142",
        "0803-555-0142",
        "+2348035550142",
        "+234 803 555 0142",
        "2348035550142",
        "09051234567",
        "07061234567",
    ],
)
def test_normalize_phone_accepts_nigerian_formats(raw):
    assert normalize_phone(raw).startswith("+234")
    assert len(normalize_phone(raw)) == 14


def test_normalize_phone_local_and_international_agree():
    assert normalize_phone("0803 555 0142") == NORMALIZED
    assert normalize_phone("+2348035550142") == NORMALIZED
    assert normalize_phone("2348035550142") == NORMALIZED


@pytest.mark.parametrize(
    "raw", ["", "12345", "0803555014", "080355501420", "+14155550142", "abcdefghijk", "02035550142"]
)
def test_normalize_phone_rejects_junk(raw):
    with pytest.raises(ValueError, match="valid Nigerian phone number"):
        normalize_phone(raw)


def test_admin_role_accepted_by_schema_but_service_gated():
    # Schema accepts role=admin so seeded admins can sign in; the
    # service only ever issues a code/session to an existing active
    # admin (covered in test_admin_documents.py) and never creates one.
    assert OTPRequest(phone=PHONE, role="admin").role == "admin"
    assert OTPVerify(phone=PHONE, code="123456", role="admin").role == "admin"
    with pytest.raises(ValidationError):
        OTPRequest(phone=PHONE, role="superadmin")


# --- OTP lifecycle --------------------------------------------------------


def test_request_and_verify_happy_path_new_then_existing_user():
    service, db, sender = make_service()
    code = request_code(service, sender)
    assert sender.sent[0][0] == NORMALIZED
    # Stored hashed, never as the plain code.
    assert db.otps[0].code_hash != code
    assert len(db.otps[0].code_hash) == 64

    response = Response()
    tokens = verify(service, code, response=response)
    assert tokens.is_new_user is True
    assert tokens.role == "customer"
    assert tokens.access_token
    assert "refresh_token=" in response.headers["set-cookie"]
    assert "httponly" in response.headers["set-cookie"].lower()
    assert db.otps == []  # single-use: consumed on success
    assert db.users[0].phone == NORMALIZED

    code2 = request_code(service, sender)
    tokens2 = verify(service, code2)
    assert tokens2.is_new_user is False
    assert tokens2.user_id == tokens.user_id


def test_used_code_cannot_be_reused():
    service, _db, sender = make_service()
    code = request_code(service, sender)
    verify(service, code)
    with pytest.raises(AuthError, match="No code found"):
        verify(service, code)


def test_wrong_code_attempts_decrement_and_lock_at_five():
    service, _db, sender = make_service()
    code = request_code(service, sender)
    wrong = "000000" if code != "000000" else "111111"
    for remaining in (4, 3, 2, 1):
        with pytest.raises(AuthError, match=f"{remaining} tr"):
            verify(service, wrong)
    with pytest.raises(AuthError, match="Too many wrong tries"):
        verify(service, wrong)
    # Even the correct code is dead after lockout.
    with pytest.raises(AuthError, match="Too many wrong tries"):
        verify(service, code)


def test_expired_code_rejected():
    service, db, sender = make_service()
    code = request_code(service, sender)
    db.otps[0].expires_at = datetime.now(UTC) - timedelta(minutes=1)
    with pytest.raises(AuthError, match="expired"):
        verify(service, code)


def test_resend_cooldown_and_hourly_cap():
    service, db, sender = make_service()
    request_code(service, sender)
    with pytest.raises(AuthError, match="wait .* seconds") as exc:
        run(service.request_otp(OTPRequest(phone=PHONE, role="customer")))
    assert exc.value.status_code == 429

    # Five requests in the last hour (latest over a minute ago) hits the cap.
    service2, db2, _sender2 = make_service()
    now = datetime.now(UTC)
    for minutes_ago in (50, 40, 30, 20, 10):
        db2.otps.append(
            OTPCode(
                id=uuid.uuid4(),
                phone=NORMALIZED,
                code_hash="x" * 64,
                attempts=0,
                expires_at=now - timedelta(minutes=minutes_ago - 5),
                created_at=now - timedelta(minutes=minutes_ago),
            )
        )
    with pytest.raises(AuthError, match="Too many codes") as exc2:
        run(service2.request_otp(OTPRequest(phone=PHONE, role="customer")))
    assert exc2.value.status_code == 429


def test_role_mismatch_rejected():
    service, db, sender = make_service()
    code = request_code(service, sender, role="customer")
    verify(service, code, role="customer")
    with pytest.raises(AuthError, match="registered as a customer"):
        run(service.request_otp(OTPRequest(phone=PHONE, role="courier")))

    # Code issued for courier cannot create/sign in a customer account.
    service2, db2, sender2 = make_service()
    db2.users.append(
        User(
            id=uuid.uuid4(),
            phone=NORMALIZED,
            full_name="Rider",
            role=UserRole.COURIER,
            is_active=True,
            is_verified=True,
            created_at=datetime.now(UTC),
        )
    )
    code2 = request_code(service2, sender2, role="courier")
    with pytest.raises(AuthError, match="registered as a rider"):
        verify(service2, code2, role="customer")


def test_send_failure_leaves_no_usable_otp():
    service, db, _sender = make_service(sender=FakeSender(fail=True))
    with pytest.raises(SmsSendError, match="could not send"):
        run(service.request_otp(OTPRequest(phone=PHONE, role="customer")))
    assert db.otps == []


# --- SMS sender selection ---------------------------------------------------


def _settings(**overrides):
    base = {
        "termii_api_key": None,
        "termii_sender_id": "RouteFlow",
        "app_name": "RouteFlow",
        "environment": "development",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_production_without_termii_fails_and_never_prints_code(capsys):
    sender = get_sms_sender(_settings(environment="production"))
    assert isinstance(sender, UnconfiguredSmsSender)
    service, db, _ = make_service(sender=sender)
    with pytest.raises(SmsSendError):
        run(service.request_otp(OTPRequest(phone=PHONE, role="customer")))
    assert db.otps == []
    assert "[DEV]" not in capsys.readouterr().out


def test_dev_sender_only_outside_production(capsys):
    sender = get_sms_sender(_settings(environment="development"))
    assert isinstance(sender, DevSmsSender)
    run(sender.send_otp(NORMALIZED, "123456"))
    assert "123456" in capsys.readouterr().out


def test_termii_failure_surfaces_and_success_sends():
    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"message": "nope"})

    sender = TermiiSmsSender(
        "key", "RouteFlow", "RouteFlow", transport=httpx.MockTransport(failing)
    )
    service, db, _ = make_service(sender=sender)
    with pytest.raises(SmsSendError, match="could not send"):
        run(service.request_otp(OTPRequest(phone=PHONE, role="customer")))
    assert db.otps == []

    def body_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": "error", "message": "invalid sender"})

    sender2 = TermiiSmsSender(
        "key", "RouteFlow", "RouteFlow", transport=httpx.MockTransport(body_error)
    )
    with pytest.raises(SmsSendError):
        run(sender2.send_otp(NORMALIZED, "123456"))

    seen = {}

    def ok(request: httpx.Request) -> httpx.Response:
        import json

        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"code": "ok", "message_id": "abc"})

    sender3 = TermiiSmsSender("key", "RouteFlow", "RouteFlow", transport=httpx.MockTransport(ok))
    run(sender3.send_otp(NORMALIZED, "123456"))
    assert seen["to"] == "2348035550142"
    assert "123456" in seen["sms"]


# --- tokens -----------------------------------------------------------------


def test_refresh_rejects_access_token_and_access_dependency_rejects_refresh():
    service, _db, sender = make_service()
    code = request_code(service, sender)
    response = Response()
    tokens = verify(service, code, response=response)
    cookie = refresh_cookie(response)

    with pytest.raises(AuthError) as exc:
        run(service.refresh_token(tokens.access_token, Response()))
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc2:
        run(get_current_user_token(cookie))
    assert exc2.value.status_code == 401

    token_data = run(get_current_user_token(tokens.access_token))
    assert str(token_data.sub) == tokens.user_id
    assert token_data.type == "access"


def test_refresh_rotation_revokes_old_token_when_redis_available():
    redis = FakeRedis()
    service, _db, sender = make_service(redis=redis)
    code = request_code(service, sender)
    response = Response()
    verify(service, code, response=response)
    old_cookie = refresh_cookie(response)

    response2 = Response()
    tokens = run(service.refresh_token(old_cookie, response2))
    assert tokens.access_token
    new_cookie = refresh_cookie(response2)
    assert new_cookie != old_cookie

    with pytest.raises(AuthError) as exc:
        run(service.refresh_token(old_cookie, Response()))
    assert exc.value.status_code == 401

    # Logout revokes the current refresh token too.
    run(service.logout(Response(), new_cookie))
    with pytest.raises(AuthError):
        run(service.refresh_token(new_cookie, Response()))


def test_token_helpers_round_trip():
    user_id = str(uuid.uuid4())
    access = create_access_token({"sub": user_id, "role": "courier"})
    refresh = create_refresh_token({"sub": user_id, "role": "courier"})
    assert run(get_current_user_token(access)).role == "courier"
    with pytest.raises(HTTPException):
        run(get_current_user_token(refresh))


# --- HTTP layer through the real router ------------------------------------


def test_auth_http_flow_with_stub_db():
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.auth.router import get_auth_repo, get_auth_service

    redis = FakeRedis()
    service, db, sender = make_service(redis=redis)

    class RepoStub:
        async def get_user_by_id(self, user_id):
            return await db.get(User, user_id)

    app.dependency_overrides[get_auth_service] = lambda: service
    app.dependency_overrides[get_auth_repo] = lambda: RepoStub()
    try:
        client = TestClient(app, raise_server_exceptions=False)

        # Admin cannot self-register: a non-admin phone gets the same
        # generic 204 as a real admin request, but no SMS is sent and no
        # usable OTP exists (no account enumeration).
        assert (
            client.post(
                "/v1/auth/otp/request", json={"phone": PHONE, "role": "admin"}
            ).status_code
            == 204
        )
        assert sender.sent == []
        assert db.otps == []
        # Local format accepted.
        assert (
            client.post(
                "/v1/auth/otp/request", json={"phone": "0803 555 0142", "role": "customer"}
            ).status_code
            == 204
        )
        code = sender.sent[-1][1]
        wrong = "000000" if code != "000000" else "111111"
        bad = client.post(
            "/v1/auth/otp/verify", json={"phone": PHONE, "code": wrong, "role": "customer"}
        )
        assert bad.status_code == 400
        assert "not correct" in bad.json()["detail"]

        ok = client.post(
            "/v1/auth/otp/verify", json={"phone": PHONE, "code": code, "role": "customer"}
        )
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["is_new_user"] is True
        assert "refresh_token=" in ok.headers["set-cookie"]
        access = body["access_token"]
        refresh = ok.cookies["refresh_token"]

        me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
        assert me.status_code == 200
        assert me.json()["phone"] == NORMALIZED

        # A refresh token is not an access token.
        assert (
            client.get(
                "/v1/auth/me", headers={"Authorization": f"Bearer {refresh}"}
            ).status_code
            == 401
        )

        refreshed = client.post("/v1/auth/refresh")
        assert refreshed.status_code == 200
        assert refreshed.json()["is_new_user"] is False

        assert client.post("/v1/auth/logout").status_code == 204
        # Logout revoked the refresh token server-side (Redis fake).
        assert client.post("/v1/auth/refresh").status_code == 401
    finally:
        app.dependency_overrides.clear()
