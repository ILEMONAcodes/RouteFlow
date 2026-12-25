"""Render staging deployment prep: cross-site refresh cookie, hosted
DATABASE_URL normalization, bootstrap admin, startup FCT seed, staging
environment coherence, and the render.yaml blueprint shape.

Everything runs against stub sessions — no real Postgres, Redis, or
Render. The blueprint itself is only checked as text here; it has not
been run through Render's live validator.
"""

import logging
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import Response
from pydantic import ValidationError
from test_deliveries import run

from app.core.bootstrap import (
    ensure_bootstrap_admin,
    mask_phone,
    run_startup_tasks,
)
from app.core.config import (
    Settings,
    normalize_database_url,
    parse_cors_origins,
    production_config_problems,
    startup_summary,
)
from app.core.security import (
    clear_refresh_token_cookie,
    refresh_cookie_attributes,
    set_refresh_token_cookie,
)
from app.core.storage import LocalFileStorage, StorageError, get_storage
from app.models import ServiceArea, User, UserRole
from app.modules.auth.sms import DevSmsSender, UnconfiguredSmsSender, get_sms_sender
from app.modules.pricing.calc import fct_polygon_wkt

STRONG_SECRET = "staging-test-secret-key-at-least-32-chars"
REPO_ROOT = Path(__file__).resolve().parents[3]


def make_settings(**overrides) -> Settings:
    values = {
        "secret_key": STRONG_SECRET,
        "database_url": "postgresql+asyncpg://routeflow:routeflow@localhost:5432/routeflow",
        "redis_url": "redis://localhost:6379/0",
        "environment": "development",
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


# --- refresh cookie -----------------------------------------------------------


@pytest.mark.parametrize(
    ("environment", "samesite", "secure"),
    [
        ("development", "lax", False),
        ("development", "strict", False),
        ("development", "none", True),  # browsers require Secure with None
        ("staging", "lax", True),
        ("staging", "none", True),  # the Render cross-site case
        ("staging", "strict", True),
        ("production", "lax", True),
        ("production", "none", True),
    ],
)
def test_refresh_cookie_attributes(environment, samesite, secure):
    settings = make_settings(environment=environment, cookie_samesite=samesite)
    assert refresh_cookie_attributes(settings) == {
        "secure": secure,
        "samesite": samesite,
    }


def test_set_and_clear_cookie_attributes_match():
    settings = make_settings(environment="staging", cookie_samesite="none")
    response = Response()
    set_refresh_token_cookie(response, "refresh-value", settings)
    set_header = response.headers["set-cookie"].lower()
    assert "samesite=none" in set_header
    assert "secure" in set_header
    assert "httponly" in set_header

    cleared = Response()
    clear_refresh_token_cookie(cleared, settings)
    clear_header = cleared.headers["set-cookie"].lower()
    assert "samesite=none" in clear_header
    assert "secure" in clear_header


def test_local_dev_cookie_unchanged():
    response = Response()
    set_refresh_token_cookie(response, "refresh-value", make_settings())
    header = response.headers["set-cookie"].lower()
    assert "samesite=lax" in header
    assert "secure" not in header


def test_cookie_samesite_validated_and_normalized():
    assert make_settings(cookie_samesite="NONE").cookie_samesite == "none"
    assert make_settings(cookie_samesite=" Lax ").cookie_samesite == "lax"
    with pytest.raises(ValidationError):
        make_settings(cookie_samesite="sometimes")


# --- DATABASE_URL normalization ----------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "postgres://routeflow:pw@dpg-abc-a.frankfurt-postgres.render.com/routeflow",
            "postgresql+asyncpg://routeflow:pw@dpg-abc-a.frankfurt-postgres.render.com/routeflow",
        ),
        (
            "postgresql://routeflow:pw@host:5432/routeflow",
            "postgresql+asyncpg://routeflow:pw@host:5432/routeflow",
        ),
        (
            "postgresql://routeflow:pw@host/routeflow?sslmode=require",
            "postgresql+asyncpg://routeflow:pw@host/routeflow?ssl=require",
        ),
        (
            "postgresql://routeflow:pw@host/routeflow?sslmode=prefer&application_name=rf",
            "postgresql+asyncpg://routeflow:pw@host/routeflow?ssl=prefer&application_name=rf",
        ),
        (
            "postgresql://routeflow:pw@host/routeflow?connect_timeout=10&sslmode=verify-full",
            "postgresql+asyncpg://routeflow:pw@host/routeflow?connect_timeout=10&ssl=verify-full",
        ),
        # Already asyncpg: untouched apart from sslmode translation.
        (
            "postgresql+asyncpg://routeflow:pw@host/routeflow",
            "postgresql+asyncpg://routeflow:pw@host/routeflow",
        ),
        (
            "postgresql+asyncpg://routeflow:pw@host/routeflow?sslmode=require",
            "postgresql+asyncpg://routeflow:pw@host/routeflow?ssl=require",
        ),
        # Percent-encoded password survives exactly.
        (
            "postgres://routeflow:p%40ss%25word@host/routeflow",
            "postgresql+asyncpg://routeflow:p%40ss%25word@host/routeflow",
        ),
        # Non-Postgres URLs pass through.
        ("sqlite+aiosqlite:///./dev.db", "sqlite+aiosqlite:///./dev.db"),
        ("", ""),
    ],
)
def test_normalize_database_url(raw, expected):
    assert normalize_database_url(raw) == expected


def test_settings_normalizes_render_database_url():
    settings = make_settings(
        database_url="postgres://routeflow:pw@host/routeflow?sslmode=require"
    )
    assert settings.database_url == (
        "postgresql+asyncpg://routeflow:pw@host/routeflow?ssl=require"
    )


def test_blank_optional_env_values_are_unset():
    # Render sync:false prompts left blank arrive as empty strings.
    settings = make_settings(
        termii_api_key="",
        paystack_secret_key="  ",
        s3_access_key="",
        s3_secret_key="",
        bootstrap_admin_phone="",
        cors_origins="",
        termii_sender_id="",
        public_web_url="",
        s3_bucket="",
        s3_region="",
    )
    assert settings.termii_api_key is None
    assert settings.paystack_secret_key is None
    assert settings.bootstrap_admin_phone is None
    assert settings.cors_origins is None
    assert settings.termii_sender_id == "RouteFlow"
    assert settings.public_web_url == "http://localhost:3000"
    assert settings.s3_bucket == "routeflow"
    assert settings.s3_region == "us-east-1"


# --- bootstrap admin ----------------------------------------------------------


class _ScalarResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class StubSession:
    """Answers every execute() with the same row set; records adds."""

    def __init__(self, rows=None, fail=False):
        self.rows = list(rows or [])
        self.added = []
        self.fail = fail
        self.committed = False

    async def execute(self, _statement):
        if self.fail:
            raise RuntimeError("database is down")
        return _ScalarResult(self.rows)

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()
        self.rows.append(row)
        self.added.append(row)

    async def flush(self):
        pass

    async def commit(self):
        self.committed = True

    async def rollback(self):
        pass


def make_user(role, phone="+2348035550142", is_active=True):
    return User(
        id=uuid.uuid4(),
        phone=phone,
        full_name="Existing Person",
        role=role,
        is_active=is_active,
        is_verified=True,
    )


def test_mask_phone_never_shows_full_number():
    assert mask_phone("+2348035550142") == "+234******0142"
    assert "803555" not in mask_phone("+2348035550142")


def test_bootstrap_admin_created_when_absent(caplog):
    session = StubSession()
    settings = make_settings(
        bootstrap_admin_phone="0803 555 0142",
        bootstrap_admin_name="Ops Lead",
    )
    with caplog.at_level(logging.INFO, logger="app.core.bootstrap"):
        outcome = run(ensure_bootstrap_admin(session, settings))
    assert outcome == "created"
    assert len(session.added) == 1
    admin = session.added[0]
    assert admin.phone == "+2348035550142"
    assert admin.full_name == "Ops Lead"
    assert admin.role == UserRole.ADMIN
    assert admin.is_active is True
    assert "+2348035550142" not in caplog.text
    assert "+234******0142" in caplog.text


def test_bootstrap_admin_existing_admin_is_noop():
    existing = make_user(UserRole.ADMIN)
    session = StubSession([existing])
    settings = make_settings(bootstrap_admin_phone="08035550142")
    outcome = run(ensure_bootstrap_admin(session, settings))
    assert outcome == "exists-admin"
    assert session.added == []


@pytest.mark.parametrize("role", [UserRole.CUSTOMER, UserRole.COURIER])
def test_bootstrap_admin_never_promotes_existing_user(role, caplog):
    existing = make_user(role)
    session = StubSession([existing])
    settings = make_settings(bootstrap_admin_phone="+2348035550142")
    with caplog.at_level(logging.WARNING, logger="app.core.bootstrap"):
        outcome = run(ensure_bootstrap_admin(session, settings))
    assert outcome == "exists-non-admin"
    assert existing.role == role  # not promoted
    assert session.added == []
    assert "+2348035550142" not in caplog.text


def test_bootstrap_admin_unset_and_invalid_phone(caplog):
    session = StubSession()
    assert run(ensure_bootstrap_admin(session, make_settings())) == "unset"
    assert (
        run(ensure_bootstrap_admin(session, make_settings(bootstrap_admin_phone="")))
        == "unset"
    )
    with caplog.at_level(logging.WARNING, logger="app.core.bootstrap"):
        outcome = run(
            ensure_bootstrap_admin(
                session, make_settings(bootstrap_admin_phone="not-a-number")
            )
        )
    assert outcome == "invalid-phone"  # warns, never crash-loops boot
    assert session.added == []
    assert "not-a-number" not in caplog.text


# --- startup tasks: FCT seed ---------------------------------------------------


def session_factory_for(session):
    @asynccontextmanager
    async def factory():
        yield session

    return factory


def test_startup_seed_fct_idempotent():
    session = StubSession()
    settings = make_settings(environment="staging", seed_fct_polygon=True)
    run(run_startup_tasks(settings, session_factory_for(session)))
    run(run_startup_tasks(settings, session_factory_for(session)))
    fct_rows = [row for row in session.rows if isinstance(row, ServiceArea)]
    assert len(fct_rows) == 1
    assert fct_rows[0].name == "FCT"
    assert fct_rows[0].is_active is True
    assert fct_rows[0].boundary == fct_polygon_wkt()
    assert session.committed is True


def test_startup_tasks_disabled_by_default():
    session = StubSession()
    run(run_startup_tasks(make_settings(), session_factory_for(session)))
    assert session.added == []
    assert session.committed is False


def test_startup_task_failure_logs_and_continues(caplog):
    session = StubSession(fail=True)
    settings = make_settings(
        environment="staging",
        seed_fct_polygon=True,
        bootstrap_admin_phone="08035550142",
    )
    with caplog.at_level(logging.ERROR, logger="app.core.bootstrap"):
        run(run_startup_tasks(settings, session_factory_for(session)))
    # Both tasks attempted, both failed, boot would continue.
    assert "seed_fct_polygon failed" in caplog.text
    assert "bootstrap_admin failed" in caplog.text


# --- staging coherence ---------------------------------------------------------


def test_staging_sms_dev_log_and_storage_local():
    staging = make_settings(environment="staging")
    assert isinstance(get_sms_sender(staging), DevSmsSender)
    assert isinstance(get_storage(staging), LocalFileStorage)


@pytest.mark.parametrize("environment", ["production", "prod", "live"])
def test_unknown_or_production_env_fails_safe(environment):
    settings = make_settings(environment=environment)
    assert isinstance(get_sms_sender(settings), UnconfiguredSmsSender)
    with pytest.raises(StorageError):
        get_storage(settings)


def test_staging_requires_explicit_cors():
    errors, _warnings = production_config_problems(
        make_settings(environment="staging")
    )
    assert any("CORS_ORIGINS is not set" in error for error in errors)
    assert parse_cors_origins(make_settings(environment="staging")) == []

    ok = make_settings(
        environment="staging",
        cors_origins="https://routeflow-web.onrender.com",
    )
    errors, warnings = production_config_problems(ok)
    assert errors == []
    assert parse_cors_origins(ok) == ["https://routeflow-web.onrender.com"]
    # Staging conveniences are warned about, not hidden.
    assert any("OTP codes are printed" in warning for warning in warnings)
    assert any("lost on restart" in warning for warning in warnings)


def test_development_cors_defaults_unchanged():
    assert parse_cors_origins(make_settings()) == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


def test_startup_summary_has_modes_and_no_secrets():
    settings = make_settings(
        environment="staging",
        cookie_samesite="none",
        paystack_secret_key="sk_test_should_never_be_logged",
    )
    summary = startup_summary(settings)
    assert "environment=staging" in summary
    assert "sms=dev-log" in summary
    assert "storage=local-ephemeral" in summary
    assert "paystack=configured" in summary
    assert "cookie_samesite=none" in summary
    assert "sk_test" not in summary
    assert STRONG_SECRET not in summary


# --- render.yaml blueprint shape ------------------------------------------------


def test_render_blueprint_shape():
    text = (REPO_ROOT / "render.yaml").read_text()
    for expected in (
        "name: routeflow-db",
        "name: routeflow-redis",
        "name: routeflow-api",
        "name: routeflow-web",
        "type: keyvalue",
        "region: frankfurt",
        "plan: free",
        "healthCheckPath: /health",
        "alembic upgrade head",
        "uvicorn app.main:app --host 0.0.0.0 --port $PORT",
        "generateValue: true",
        "fromDatabase:",
        "fromService:",
        "property: connectionString",
        "key: COOKIE_SAMESITE",
        "key: BOOTSTRAP_ADMIN_PHONE",
        "key: SEED_FCT_POLYGON",
        "key: NEXT_PUBLIC_API_URL",
        "key: CORS_ORIGINS",
        "sync: false",
    ):
        assert expected in text, f"render.yaml is missing {expected!r}"
    # No real secret values committed in the blueprint (the comment
    # placeholder "sk_test_..." is fine; a key-shaped token is not).
    assert not re.search(r"sk_(test|live)_[A-Za-z0-9]{10,}", text)
