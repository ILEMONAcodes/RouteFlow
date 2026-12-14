import enum
from decimal import Decimal
from sqlalchemy import String, Enum, ForeignKey, Numeric, Index, JSON, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, uuid_pk, created_at, updated_at


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    REFUNDED = "refunded"


class PaymentProvider(str, enum.Enum):
    PAYSTACK = "paystack"
    CASH = "cash"


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid_pk]
    trip_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    provider: Mapped[PaymentProvider] = mapped_column(Enum(PaymentProvider), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(Enum(PaymentStatus), nullable=False, default=PaymentStatus.PENDING)
    amount_kobo: Mapped[int] = mapped_column(nullable=False)
    commission_kobo: Mapped[int] = mapped_column(nullable=False)
    net_to_driver_kobo: Mapped[int] = mapped_column(nullable=False)
    reference: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    paid_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    trip: Mapped["Trip"] = relationship(back_populates="payment")

    __table_args__ = (
        Index("ix_payments_reference", "reference"),
        Index("ix_payments_trip_status", "trip_id", "status"),
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    id: Mapped[uuid_pk]
    user_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    trip_id: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("trips.id", ondelete="SET NULL"), nullable=True
    )
    entry_type: Mapped[str] = mapped_column(String(30), nullable=False)
    amount_kobo: Mapped[int] = mapped_column(nullable=False)
    balance_after_kobo: Mapped[int] = mapped_column(nullable=False)
    reference: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[created_at]

    __table_args__ = (
        Index("ix_ledger_user_created", "user_id", "created_at"),
        Index("ix_ledger_trip", "trip_id"),
    )