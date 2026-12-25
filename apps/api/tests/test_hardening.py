"""Phase 8 launch hardening: EXIF, rate limits, CORS/config, FCT polygon,
refund retry.

Everything runs against stub sessions, a fake Redis, and Pillow-generated
images — no real Redis, PostGIS, S3, or Paystack. Those live paths are
documented as not exercised here.
"""

import base64
import json
import struct
import uuid
import zlib
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from image_fixtures import JPEG_BYTES, PNG_BYTES, make_image_bytes
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from test_admin_documents import PDF, AdminStubSession
from test_admin_documents import make_world as make_document_world
from test_admin_documents import upload as upload_document
from test_deliveries import make_customer, run
from test_payments import FakePaystack
from test_payments import make_settings as make_payment_settings

from app.core.config import (
    Settings,
    get_settings,
    parse_cors_origins,
    production_config_problems,
)
from app.core.images import ImageSanitizationError, sanitize_image
from app.core.rate_limit import (
    RateLimiter,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)
from app.models import (
    Payment,
    PaymentProvider,
    PaymentPurpose,
    PaymentStatus,
    ServiceArea,
)
from app.modules.payments.paystack import (
    PaymentConflictError,
    PaymentError,
    PaymentProviderError,
)
from app.modules.payments.service import PaymentService
from app.modules.pricing.calc import (
    FCT_POLYGON,
    OUTSIDE_FCT_MESSAGE,
    ensure_within_fct,
    fct_polygon_wkt,
    is_within_fct,
)

STRONG_SECRET = "k7Q2mZ9xR4vN8pL3sT6wY1bC5dF0hJ2a"  # test value, not a real secret


def make_settings(**overrides) -> Settings:
    values = {
        "secret_key": STRONG_SECRET,
        "database_url": "postgresql+asyncpg://routeflow:strong-test-pass@db/routeflow",
        "redis_url": "redis://localhost:6379/0",
        "environment": "development",
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


# --- image sanitization -------------------------------------------------------


def test_jpeg_exif_gps_stripped_and_orientation_applied():
    image = Image.new("RGB", (40, 20), (0, 107, 116))
    exif = Image.Exif()
    exif[274] = 6  # orientation: rotate 90 degrees
    exif[271] = "TestPhone"  # make
    gps = exif.get_ifd(0x8825)
    gps[1] = "N"
    gps[2] = (9.0, 4.0, 30.0)
    gps[3] = "E"
    gps[4] = (7.0, 24.0, 0.0)
    buffer = BytesIO()
    image.save(buffer, format="JPEG", exif=exif.tobytes())
    original = buffer.getvalue()
    assert Image.open(BytesIO(original)).getexif()  # metadata really present

    cleaned = sanitize_image(original, "jpg")

    assert cleaned.extension == "jpg"
    assert cleaned.content_type == "image/jpeg"
    with Image.open(BytesIO(cleaned.data)) as stored:
        assert stored.size == (20, 40)  # orientation applied to pixels
        assert not dict(stored.getexif())
        assert not stored.info.get("exif")
        assert not stored.info.get("icc_profile")


def test_png_text_chunk_stripped_and_alpha_kept_as_png():
    image = Image.new("RGBA", (30, 30), (0, 107, 116, 128))
    text = PngInfo()
    text.add_text("Comment", "rider home address, do not keep")
    buffer = BytesIO()
    image.save(buffer, format="PNG", pnginfo=text)

    cleaned = sanitize_image(buffer.getvalue(), "png")

    assert cleaned.extension == "png"
    assert b"rider home address" not in cleaned.data
    with Image.open(BytesIO(cleaned.data)) as stored:
        assert stored.mode == "RGBA"
        assert not stored.info


def test_opaque_png_and_webp_become_jpeg():
    for data, extension in ((PNG_BYTES, "png"), (make_image_bytes("WEBP"), "webp")):
        cleaned = sanitize_image(data, extension)
        assert cleaned.extension == "jpg"
        assert cleaned.data[:3] == b"\xff\xd8\xff"


def test_oversize_dimensions_downscaled_preserving_aspect():
    cleaned = sanitize_image(make_image_bytes("JPEG", size=(3000, 1000)), "jpg")
    assert cleaned.width == 2048
    assert 680 <= cleaned.height <= 686


def _png_header_only(width: int, height: int) -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


def test_pixel_bomb_rejected_from_header():
    # 10000 x 5000 = 50MP declared in a tiny file: rejected before decode.
    with pytest.raises(ImageSanitizationError, match="too large"):
        sanitize_image(_png_header_only(10_000, 5_000), "png")


def test_corrupt_truncated_and_mismatched_images_rejected():
    with pytest.raises(ImageSanitizationError, match="could not be read"):
        sanitize_image(b"\xff\xd8\xff\xe0" + b"not a real jpeg" + b"\xff\xd9", "jpg")
    with pytest.raises(ImageSanitizationError, match="could not be read"):
        sanitize_image(JPEG_BYTES[: len(JPEG_BYTES) // 2], "jpg")
    with pytest.raises(ImageSanitizationError, match="could not be read"):
        sanitize_image(PNG_BYTES, "jpg")  # decoded format disagrees with magic


def test_animated_webp_keeps_first_frame_as_still():
    first = Image.new("RGB", (24, 24), (255, 0, 0))
    second = Image.new("RGB", (24, 24), (0, 0, 255))
    buffer = BytesIO()
    first.save(
        buffer, format="WEBP", save_all=True, append_images=[second], duration=100
    )

    cleaned = sanitize_image(buffer.getvalue(), "webp")

    assert cleaned.extension == "jpg"
    with Image.open(BytesIO(cleaned.data)) as stored:
        assert getattr(stored, "n_frames", 1) == 1
        red, _green, blue = stored.convert("RGB").getpixel((12, 12))
        assert red > 150 and blue < 100  # first frame, not the second


def test_pdf_document_passes_through_unchanged():
    # PDF metadata stripping is a documented TODO; bytes must not change.
    _db, _storage, _admin, courier, couriers, _deliveries, _admin_service = (
        make_document_world()
    )
    result = upload_document(couriers, courier, data=PDF, content_type="application/pdf")
    key = result.file_url.removeprefix("/v1/files/")
    data, content_type = run(couriers.get_document_file(key, courier.id, "courier"))
    assert data == PDF
    assert content_type == "application/pdf"


# --- rate limiting ------------------------------------------------------------


class FakeRedisLimiter:
    def __init__(self):
        self.counts: dict[str, int] = {}
        self.expiries: dict[str, int] = {}

    async def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key, ttl):
        self.expiries[key] = ttl
        return True

    async def ttl(self, key):
        return self.expiries.get(key, 60)


class BrokenRedis:
    async def incr(self, key):
        raise ConnectionError("redis down")


def make_limited_app(settings=None, limiter=None) -> FastAPI:
    app = FastAPI()

    @app.post("/v1/pricing/quotes")
    async def quote():
        return {"ok": True}

    @app.post("/v1/auth/otp/request")
    async def otp_request():
        return {"ok": True}

    @app.post("/v1/payments/initialize")
    async def payment_initialize():
        return {"ok": True}

    @app.post("/v1/payments/webhooks/paystack")
    async def webhook():
        return {"ok": True}

    @app.post("/v1/admin/thing")
    async def admin_thing():
        return {"ok": True}

    @app.get("/v1/admin/thing")
    async def admin_read():
        return {"ok": True}

    @app.get("/health")
    async def health():
        return {"ok": True}

    app.add_middleware(
        RateLimitMiddleware,
        settings=settings or make_settings(),
        limiter=limiter or RateLimiter(redis_provider=lambda: None),
    )
    app.add_middleware(SecurityHeadersMiddleware, settings=settings or make_settings())
    return app


class _ClientIP:
    """Set the ASGI client address (TestClient cannot) for IP-limit tests."""

    def __init__(self, app, ip):
        self.app = app
        self.ip = ip

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            scope = {**scope, "client": (self.ip, 12345)}
        await self.app(scope, receive, send)


def make_client(app, ip="1.2.3.4"):
    return TestClient(_ClientIP(app, ip))


def test_rate_limit_429_shape_retry_after_and_per_ip_isolation():
    settings = make_settings(rate_limit_quote_per_minute=3)
    app = make_limited_app(settings)
    client = make_client(app)
    for _ in range(3):
        assert client.post("/v1/pricing/quotes").status_code == 200
    blocked = client.post("/v1/pricing/quotes")
    assert blocked.status_code == 429
    assert blocked.json() == {
        "code": "rate_limited",
        "message": "Too many requests. Wait a bit and try again.",
        "details": {},
    }
    assert int(blocked.headers["retry-after"]) >= 1
    # A different IP has its own bucket.
    other = make_client(app, "5.6.7.8")
    assert other.post("/v1/pricing/quotes").status_code == 200


def test_rate_limit_window_resets():
    now = [1_700_000_040.0]  # inside a minute bucket
    limiter = RateLimiter(redis_provider=lambda: None, clock=lambda: now[0])
    assert run(limiter.check("quote:1.2.3.4", 2, 60)) is None
    assert run(limiter.check("quote:1.2.3.4", 2, 60)) is None
    assert run(limiter.check("quote:1.2.3.4", 2, 60)) is not None
    now[0] += 61  # next window
    assert run(limiter.check("quote:1.2.3.4", 2, 60)) is None


def test_rate_limit_redis_backed_and_redis_down_fallback():
    fake = FakeRedisLimiter()
    limiter = RateLimiter(redis_provider=lambda: fake)
    assert run(limiter.check("otp_request:1.2.3.4", 1, 3600)) is None
    assert run(limiter.check("otp_request:1.2.3.4", 1, 3600)) is not None
    assert any(key.startswith("ratelimit:otp_request:") for key in fake.counts)
    assert fake.expiries  # EXPIRE set so windows clean themselves up

    broken = RateLimiter(redis_provider=lambda: BrokenRedis())
    assert run(broken.check("quote:1.2.3.4", 1, 60)) is None
    assert run(broken.check("quote:1.2.3.4", 1, 60)) is not None


def test_forwarded_for_ignored_unless_trust_proxy():
    settings = make_settings(rate_limit_quote_per_minute=1, trust_proxy=False)
    client = make_client(make_limited_app(settings))
    assert client.post("/v1/pricing/quotes").status_code == 200
    spoofed = client.post(
        "/v1/pricing/quotes", headers={"X-Forwarded-For": "9.9.9.9"}
    )
    assert spoofed.status_code == 429  # spoofed header does not shed the limit

    trusted = make_settings(rate_limit_quote_per_minute=1, trust_proxy=True)
    proxy_client = make_client(make_limited_app(trusted), "10.0.0.1")
    first = proxy_client.post(
        "/v1/pricing/quotes", headers={"X-Forwarded-For": "9.9.9.9, 10.0.0.1"}
    )
    assert first.status_code == 200
    assert (
        proxy_client.post(
            "/v1/pricing/quotes", headers={"X-Forwarded-For": "9.9.9.9"}
        ).status_code
        == 429
    )
    assert (
        proxy_client.post(
            "/v1/pricing/quotes", headers={"X-Forwarded-For": "8.8.8.8"}
        ).status_code
        == 200
    )


def _bearer(subject: str) -> dict[str, str]:
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": subject}).encode()
    ).rstrip(b"=").decode()
    return {"Authorization": f"Bearer header.{payload}.signature"}


def test_payment_limit_is_per_user_and_ip():
    settings = make_settings(rate_limit_payment_initialize_per_hour=1)
    client = make_client(make_limited_app(settings))
    assert (
        client.post("/v1/payments/initialize", headers=_bearer("user-a")).status_code
        == 200
    )
    assert (
        client.post("/v1/payments/initialize", headers=_bearer("user-a")).status_code
        == 429
    )
    assert (
        client.post("/v1/payments/initialize", headers=_bearer("user-b")).status_code
        == 200
    )


def test_webhook_high_cap_and_admin_mutations_only():
    settings = make_settings(
        rate_limit_webhook_per_minute=3,
        rate_limit_admin_mutation_per_minute=2,
    )
    client = make_client(make_limited_app(settings))
    # Normal Paystack replay volume passes; only a flood is capped.
    for _ in range(3):
        assert client.post("/v1/payments/webhooks/paystack").status_code == 200
    assert client.post("/v1/payments/webhooks/paystack").status_code == 429
    # Admin reads are not limited, mutations are.
    for _ in range(5):
        assert client.get("/v1/admin/thing").status_code == 200
    assert client.post("/v1/admin/thing").status_code == 200
    assert client.post("/v1/admin/thing").status_code == 200
    assert client.post("/v1/admin/thing").status_code == 429
    # Defaults stay at the documented launch values.
    defaults = make_settings()
    assert defaults.rate_limit_otp_request_per_hour == 10
    assert defaults.rate_limit_otp_verify_per_hour == 30
    assert defaults.rate_limit_quote_per_minute == 60
    assert defaults.rate_limit_payment_initialize_per_hour == 20
    assert defaults.rate_limit_upload_per_hour == 30
    assert defaults.rate_limit_webhook_per_minute == 600
    assert defaults.rate_limit_admin_mutation_per_minute == 120


# --- CORS + production config + headers ---------------------------------------


def test_cors_origins_parsing():
    assert parse_cors_origins(make_settings()) == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    explicit = make_settings(
        cors_origins="https://app.example.com/, https://app.example.com, "
        "https://admin.example.com"
    )
    assert parse_cors_origins(explicit) == [
        "https://app.example.com",
        "https://admin.example.com",
    ]
    for bad in ("*", "https://app.example.com/path", "ftp://app.example.com",
                "app.example.com", "https://user:pass@app.example.com"):
        with pytest.raises(ValueError):
            parse_cors_origins(make_settings(cors_origins=bad))
    production = make_settings(environment="production")
    assert parse_cors_origins(production) == []


def test_production_config_refusals_and_warnings():
    good = make_settings(
        environment="production",
        cors_origins="https://app.example.com",
        public_web_url="https://app.example.com",
        termii_api_key="termii-test",
        paystack_secret_key="sk_test_x",
        s3_access_key="access",
        s3_secret_key="secret",
    )
    errors, warnings = production_config_problems(good)
    assert errors == [] and warnings == []

    weak = make_settings(environment="production", secret_key="short")
    errors, _ = production_config_problems(weak)
    assert any("SECRET_KEY" in error for error in errors)
    assert any("CORS_ORIGINS" in error for error in errors)

    placeholder = make_settings(
        environment="production",
        secret_key="your-super-secret-key-change-me-please-123456",
        cors_origins="*",
        database_url="postgresql+asyncpg://routeflow:routeflow@db/routeflow",
    )
    errors, warnings = production_config_problems(placeholder)
    joined = " ".join(errors)
    assert "placeholder" in joined
    assert "explicit origins" in joined
    assert "default/example password" in joined
    assert "your-super-secret" not in joined  # never echo secret values
    # Missing providers warn instead of refusing: features fail loudly alone.
    assert any("TERMII" in warning for warning in warnings)
    assert any("PAYSTACK" in warning for warning in warnings)
    assert any("S3" in warning for warning in warnings)


def test_get_settings_refuses_unsafe_production_boot(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "short")
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="Refusing to start"):
            get_settings()
    finally:
        get_settings.cache_clear()


def test_cors_preflight_allowed_and_denied():
    settings = make_settings(cors_origins="https://app.example.com")
    app = make_limited_app(settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=parse_cors_origins(settings),
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    client = TestClient(app)
    allowed = client.options(
        "/v1/pricing/quotes",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
    assert allowed.headers["access-control-allow-credentials"] == "true"
    denied = client.options(
        "/v1/pricing/quotes",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in denied.headers


def test_security_headers_and_no_store_paths():
    client = TestClient(make_limited_app())
    health = client.get("/health")
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" not in health.headers  # dev/http
    otp = client.post("/v1/auth/otp/request")
    assert otp.headers["cache-control"] == "no-store"

    production = make_settings(
        environment="production", public_web_url="https://app.example.com"
    )
    prod_client = TestClient(make_limited_app(production))
    assert "max-age=31536000" in prod_client.get("/health").headers[
        "strict-transport-security"
    ]


# --- FCT polygon ----------------------------------------------------------------


@pytest.mark.parametrize(
    "name,lat,lng",
    [
        ("Wuse", 9.0765, 7.3986),
        ("Gwarimpa", 9.11, 7.41),
        ("Lugbe", 8.98, 7.37),
        ("Kubwa", 9.15, 7.33),
        ("Airport road", 9.006, 7.263),
        ("Bwari", 9.28, 7.38),
        ("Karshi", 8.92, 7.65),
        ("Abaji", 8.47, 6.95),
        ("Gwagwalada", 8.94, 7.08),
        ("Zuba", 9.08, 7.22),
    ],
)
def test_fct_polygon_inside(name, lat, lng):
    assert is_within_fct(lat, lng), name


@pytest.mark.parametrize(
    "name,lat,lng",
    [
        ("Lagos", 6.52, 3.37),
        ("Kaduna", 10.52, 7.44),
        ("Lokoja", 7.80, 6.74),
        ("Keffi", 8.84, 7.87),
        ("Suleja", 9.18, 7.18),
        ("just east of Karshi edge", 8.92, 7.72),
        ("just north of Bwari edge", 9.40, 7.40),
    ],
)
def test_fct_polygon_outside(name, lat, lng):
    assert not is_within_fct(lat, lng), name
    with pytest.raises(ValueError, match=r"We only operate within Abuja \(FCT\)\."):
        ensure_within_fct(lat, lng)
    assert OUTSIDE_FCT_MESSAGE == "We only operate within Abuja (FCT)."


def test_fct_polygon_boundary_counts_as_inside():
    lng, lat = FCT_POLYGON[0]
    assert is_within_fct(lat, lng)  # vertex
    (lng_a, lat_a), (lng_b, lat_b) = FCT_POLYGON[3], FCT_POLYGON[4]
    assert is_within_fct((lat_a + lat_b) / 2, (lng_a + lng_b) / 2)  # edge midpoint
    wkt = fct_polygon_wkt()
    assert wkt.startswith("SRID=4326;POLYGON((")
    assert wkt.endswith("))")
    first = f"{FCT_POLYGON[0][0]} {FCT_POLYGON[0][1]}"
    assert wkt.count(first) == 2  # ring closed


class _SeedResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)


class _SeedSession:
    def __init__(self):
        self.rows: list[ServiceArea] = []

    async def execute(self, _statement):
        return _SeedResult(self.rows)

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        self.rows.append(row)

    async def flush(self):
        pass


def test_seed_service_area_idempotent_with_stub_db():
    from scripts.seed_service_area import seed_service_area

    session = _SeedSession()
    other = ServiceArea(
        id=uuid.uuid4(), name="Old area", boundary="SRID=4326;POLYGON((0 0,1 0,1 1,0 0))",
        is_active=True, created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
    )
    session.rows.append(other)

    first = run(seed_service_area(session))
    second = run(seed_service_area(session))

    assert first.startswith("Created")
    assert second.startswith("Updated")
    fct_rows = [row for row in session.rows if row.name == "FCT"]
    assert len(fct_rows) == 1
    assert fct_rows[0].is_active is True
    assert fct_rows[0].boundary == fct_polygon_wkt()
    assert other.is_active is False  # one unambiguous active area


# --- refund retry ---------------------------------------------------------------


def make_refund_world(status=PaymentStatus.REFUND_PENDING, **payment_overrides):
    db = AdminStubSession()
    fake = FakePaystack()
    payments = PaymentService(db, paystack=fake, settings=make_payment_settings())
    customer = make_customer(db)
    admin_id = uuid.uuid4()
    values = {
        "id": uuid.uuid4(),
        "delivery_id": uuid.uuid4(),
        "user_id": customer.id,
        "purpose": PaymentPurpose.DELIVERY,
        "provider": PaymentProvider.PAYSTACK,
        "status": status,
        "method": "card",
        "amount_kobo": 250_000,
        "reference": "rf_test_refund_1",
        "refund_reference": None,
        "failure_reason": "Refund is being processed. Ops note: provider down",
        "created_at": datetime.now(UTC),
        "updated_at": datetime.now(UTC),
    }
    values.update(payment_overrides)
    payment = Payment(**values)
    db.payments.append(payment)
    return db, fake, payments, customer, admin_id, payment


def test_retry_refund_success_then_idempotent_and_audited():
    db, fake, payments, _customer, admin_id, payment = make_refund_world()

    retried = run(payments.retry_refund(payment.id, admin_id))

    assert fake.refund_calls == [("rf_test_refund_1", 250_000)]
    assert retried.status == "refund_pending"  # Paystack accepted, webhook settles
    assert retried.refund_reference == "refund_test_1"
    assert retried.failure_reason is None
    assert retried.customer_name == "Adaeze Shop"
    assert [row.action for row in db.audits] == ["payment.refund_retry"]

    again = run(payments.retry_refund(payment.id, admin_id))
    assert again.refund_reference == "refund_test_1"
    assert len(fake.refund_calls) == 1  # accepted refund is not re-requested

    payment.status = PaymentStatus.REFUNDED
    done = run(payments.retry_refund(payment.id, admin_id))
    assert done.status == "refunded"
    assert len(fake.refund_calls) == 1


def test_retry_refund_provider_failure_stays_pending_and_audited():
    db, fake, payments, _customer, admin_id, payment = make_refund_world()
    fake.refund_error = PaymentProviderError("provider still down")

    with pytest.raises(PaymentProviderError, match="provider still down"):
        run(payments.retry_refund(payment.id, admin_id))

    assert payment.status == PaymentStatus.REFUND_PENDING
    assert "Ops note" in (payment.failure_reason or "")
    assert [row.action for row in db.audits] == ["payment.refund_retry_failed"]


def test_retry_refund_wrong_status_and_list_filter():
    _db, fake, payments, _customer, admin_id, payment = make_refund_world(
        status=PaymentStatus.SUCCESS, failure_reason=None
    )
    with pytest.raises(PaymentConflictError, match="no pending refund"):
        run(payments.retry_refund(payment.id, admin_id))
    assert fake.refund_calls == []

    pending = run(payments.list_admin_payments("refund_pending"))
    assert pending == []
    everything = run(payments.list_admin_payments())
    assert [row.reference for row in everything] == ["rf_test_refund_1"]
    with pytest.raises(PaymentError, match="payment status"):
        run(payments.list_admin_payments("nonsense"))


def test_admin_refund_endpoints_require_admin():
    from app.core.security import get_current_user_token
    from app.main import app
    from app.modules.payments.router import get_payment_service

    _db, fake, payments, _customer, admin_id, payment = make_refund_world()
    app.dependency_overrides[get_payment_service] = lambda: payments
    try:
        client = TestClient(app, raise_server_exceptions=False)
        app.dependency_overrides[get_current_user_token] = lambda: SimpleNamespace(
            sub=uuid.uuid4(), role="customer"
        )
        assert client.get("/v1/admin/payments?status=refund_pending").status_code == 403
        assert (
            client.post(f"/v1/admin/payments/{payment.id}/retry-refund").status_code
            == 403
        )
        assert fake.refund_calls == []

        app.dependency_overrides[get_current_user_token] = lambda: SimpleNamespace(
            sub=admin_id, role="admin"
        )
        listed = client.get("/v1/admin/payments?status=refund_pending")
        assert listed.status_code == 200, listed.text
        assert [row["reference"] for row in listed.json()] == ["rf_test_refund_1"]
        retried = client.post(f"/v1/admin/payments/{payment.id}/retry-refund")
        assert retried.status_code == 200, retried.text
        assert retried.json()["refund_reference"] == "refund_test_1"
        assert len(fake.refund_calls) == 1
    finally:
        app.dependency_overrides.clear()
