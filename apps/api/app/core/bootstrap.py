"""First-boot tasks for hosted deployments with no shell access.

Free-tier hosts (Render staging) give no shell, so two operator jobs
that are normally scripts can run from environment variables instead:

- ``BOOTSTRAP_ADMIN_PHONE``/``BOOTSTRAP_ADMIN_NAME``: create the first
  admin if no user has that phone. An existing customer/courier is
  never promoted — that stays a deliberate operator action
  (``scripts/create_admin.py``). Remove the variables after the first
  successful admin sign-in.
- ``SEED_FCT_POLYGON=true``: seed the bundled approximate FCT polygon
  into PostGIS, idempotently (same logic as
  ``scripts/seed_service_area.py``). The same polygon is checked in
  code until a row exists, so a seed failure must not stop boot.

Each task runs in its own session/transaction. A failure is logged
clearly and boot continues: a bad bootstrap phone number or a missing
PostGIS extension should not crash-loop the whole API. Phone numbers
are only ever logged masked.
"""

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from sqlalchemy import select

from app.core.config import Settings
from app.models import ServiceArea, User, UserRole
from app.modules.auth.phone import normalize_phone
from app.modules.pricing.calc import fct_polygon_wkt

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[Any]]


_MASK_VISIBLE_CHARS = 8  # 4 prefix + 4 suffix stay visible


def mask_phone(phone: str) -> str:
    """+2348035550142 -> +234******0142. Never log a full number."""
    if len(phone) <= _MASK_VISIBLE_CHARS:
        return "***"
    stars = "*" * (len(phone) - _MASK_VISIBLE_CHARS)
    return f"{phone[:4]}{stars}{phone[-4:]}"


async def ensure_bootstrap_admin(session: Any, settings: Settings) -> str:
    """Create the bootstrap admin if absent. Returns an outcome word:
    unset / invalid-phone / created / exists-admin / exists-non-admin.
    The caller owns the transaction (commit/rollback).
    """
    raw_phone = (settings.bootstrap_admin_phone or "").strip()
    if not raw_phone:
        return "unset"
    try:
        phone = normalize_phone(raw_phone)
    except ValueError:
        # Do not log the raw value: it is operator-supplied PII/garbage.
        logger.warning(
            "bootstrap admin: BOOTSTRAP_ADMIN_PHONE is not a valid "
            "Nigerian phone number; skipping. Fix it (for example "
            "08035550142) and redeploy, or remove the variable."
        )
        return "invalid-phone"

    result = await session.execute(select(User).where(User.phone == phone))
    user = result.scalars().first()
    if user is not None:
        if user.role == UserRole.ADMIN:
            if not user.is_active:
                logger.warning(
                    "bootstrap admin: %s is an inactive admin; leaving "
                    "it unchanged. Reactivate it deliberately, then "
                    "remove BOOTSTRAP_ADMIN_PHONE/BOOTSTRAP_ADMIN_NAME.",
                    mask_phone(phone),
                )
            else:
                logger.info(
                    "bootstrap admin: %s is already an admin; nothing "
                    "to do. Remove BOOTSTRAP_ADMIN_PHONE/"
                    "BOOTSTRAP_ADMIN_NAME from the environment.",
                    mask_phone(phone),
                )
            return "exists-admin"
        logger.warning(
            "bootstrap admin: %s already belongs to a %s account; "
            "refusing to promote it. Use a different number for the "
            "admin, or promote deliberately with "
            "scripts/create_admin.py where a shell exists.",
            mask_phone(phone),
            user.role.value,
        )
        return "exists-non-admin"

    name = (settings.bootstrap_admin_name or "").strip() or "Admin"
    session.add(
        User(
            phone=phone,
            full_name=name,
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        )
    )
    await session.flush()
    logger.info(
        "bootstrap admin: created admin %s. Sign in at /dashboard, "
        "then remove BOOTSTRAP_ADMIN_PHONE/BOOTSTRAP_ADMIN_NAME from "
        "the environment.",
        mask_phone(phone),
    )
    return "created"


async def seed_service_area(session: Any) -> str:
    """Insert or update the FCT row. Returns a plain summary line.

    Shared by scripts/seed_service_area.py and startup seeding.
    Idempotent: one active "FCT" row, other rows deactivated so the
    quote check is unambiguous.
    """
    result = await session.execute(select(ServiceArea))
    rows = list(result.scalars().all())
    boundary = fct_polygon_wkt()
    target = next((row for row in rows if row.name == "FCT"), None)
    if target is None:
        target = ServiceArea(name="FCT", boundary=boundary, is_active=True)
        session.add(target)
        action = "Created"
    else:
        target.boundary = boundary
        target.is_active = True
        action = "Updated"
    for row in rows:
        if row is not target and row.is_active:
            row.is_active = False
    await session.flush()
    return (
        f"{action} active FCT service area from the bundled approximate "
        "polygon. Replace it with the authoritative boundary before launch."
    )


async def _run_task(
    name: str,
    session_factory: SessionFactory,
    task: Callable[[Any], Any],
) -> None:
    try:
        async with session_factory() as session:
            await task(session)
            await session.commit()
    except Exception:
        # Boot must continue: quotes fall back to the bundled polygon
        # and admin creation can be fixed by correcting the variable
        # and redeploying. The log line is the operator's signal.
        logger.exception(
            "startup task %s failed; continuing boot. Check the "
            "database/PostGIS and the related environment variables.",
            name,
        )


async def run_startup_tasks(
    settings: Settings,
    session_factory: SessionFactory,
) -> None:
    """Run env-driven first-boot tasks. Never raises."""
    if settings.seed_fct_polygon:

        async def _seed(session: Any) -> None:
            summary = await seed_service_area(session)
            logger.info("startup seed: %s", summary)

        await _run_task("seed_fct_polygon", session_factory, _seed)
    if (settings.bootstrap_admin_phone or "").strip():

        async def _bootstrap(session: Any) -> None:
            await ensure_bootstrap_admin(session, settings)

        await _run_task("bootstrap_admin", session_factory, _bootstrap)

