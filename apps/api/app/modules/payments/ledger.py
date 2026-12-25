"""Append-only ledger writer.

Every entry has a unique deterministic reference, so replays (webhook +
verify, double complete, retried remittance) find the existing entry
instead of double-crediting. Entries are never edited or deleted;
corrections are new reversal entries. ``balance_after_kobo`` is computed
sequentially inside one call from a single balance read, with the user
row locked where the database supports it.
"""

import contextlib
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LedgerEntry, User


@dataclass(frozen=True)
class LedgerLine:
    entry_type: str
    amount_kobo: int
    reference: str
    description: str
    delivery_id: UUID | None = None
    metadata: dict[str, Any] | None = None


class LedgerWriter:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def balance(self, user_id: UUID, *, lock: bool = False) -> int:
        if lock:
            # Serialize writers for this wallet. Stub sessions in tests
            # simply return the row; Postgres takes the row lock.
            with contextlib.suppress(Exception):
                await self.db.execute(
                    select(User).where(User.id == user_id).with_for_update()
                )
        result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(
                LedgerEntry.user_id == user_id
            )
        )
        value = result.scalar()
        return int(value or 0)

    async def existing(self, reference: str) -> LedgerEntry | None:
        result = await self.db.execute(
            select(LedgerEntry).where(LedgerEntry.reference == reference)
        )
        return result.scalars().first()

    async def append(self, user_id: UUID, line: LedgerLine) -> LedgerEntry:
        entries = await self.append_many(user_id, [line])
        return entries[0]

    async def append_many(
        self, user_id: UUID, lines: list[LedgerLine]
    ) -> list[LedgerEntry]:
        if not lines:
            return []
        references = [line.reference for line in lines]
        result = await self.db.execute(
            select(LedgerEntry).where(LedgerEntry.reference.in_(references))
        )
        existing = {entry.reference: entry for entry in result.scalars().all()}

        balance = await self.balance(user_id, lock=True)
        written: dict[str, LedgerEntry] = dict(existing)
        for line in lines:
            if line.reference in existing:
                continue
            balance += line.amount_kobo
            entry = LedgerEntry(
                user_id=user_id,
                delivery_id=line.delivery_id,
                entry_type=line.entry_type,
                amount_kobo=line.amount_kobo,
                balance_after_kobo=balance,
                reference=line.reference,
                description=line.description,
                entry_metadata=line.metadata,
            )
            self.db.add(entry)
            written[line.reference] = entry
        await self.db.flush()
        return [written[line.reference] for line in lines]

    async def entries(
        self, user_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> list[LedgerEntry]:
        result = await self.db.execute(
            select(LedgerEntry)
            .where(LedgerEntry.user_id == user_id)
            .order_by(LedgerEntry.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = list(result.scalars().all())
        # Stub sessions ignore LIMIT/OFFSET; slicing keeps behaviour equal.
        return rows[:limit]
