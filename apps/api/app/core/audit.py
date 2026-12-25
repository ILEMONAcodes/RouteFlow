"""One helper for admin audit rows (app/models/audit.py).

Every admin action that changes rider, document, money, price, or
delivery state records who did it. Changes are small JSON facts (from/to
status, reason, amounts) — never file contents, codes, or secrets.
"""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def add_audit(  # noqa: PLR0913 - keyword-only audit fields
    db: AsyncSession,
    *,
    actor_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: UUID | None,
    changes: dict[str, Any] | None = None,
) -> AuditLog:
    row = AuditLog(
        user_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        changes=changes or {},
    )
    db.add(row)
    return row
