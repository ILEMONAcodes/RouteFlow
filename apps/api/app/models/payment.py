import enum
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Enum, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at, updated_at, uuid_pk

if TYPE_CHECKING:
    from app.models.delivery import Delivery
    from app.models.user import User


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    ABANDONED = "abandoned"
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"


class PaymentProvider(str, enum.Enum):
    PAYSTACK = "paystack"
    CASH = "cash"
    MANUAL = "manual"


class PaymentPurpose(str, enum.Enum):
    DELIVERY = "delivery"
    REMITTANCE = "remittance"


class PayoutStatus(str, enum.Enum):
    PENDING = "pending"
    PAID = "paid"
    REJECTED = "rejected"


class Payment(Base):
    """One payment attempt.

    A delivery can have several attempts (failed/abandoned, then retry);
    at most one may succeed, enforced by the payment service. Remittance
    payments have no delivery and record the courier as ``user_id``.
    """

    __tablename__ = "payments"

    id: Mapped[uuid_pk]
    delivery_id: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("deliveries.id", ondelete="CASCADE"), nullable=True
    )
    # Who is paying: the customer for a delivery, the courier for a
    # remittance. Ownership checks for verify/read use this.
    user_id: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    purpose: Mapped[PaymentPurpose] = mapped_column(
        Enum(PaymentPurpose), nullable=False, default=PaymentPurpose.DELIVERY
    )
    provider: Mapped[PaymentProvider] = mapped_column(Enum(PaymentProvider), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus), nullable=False, default=PaymentStatus.PENDING
    )
    # card | transfer for delivery checkout; remittance channel as chosen.
    method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    amount_kobo: Mapped[int] = mapped_column(nullable=False)
    commission_kobo: Mapped[int] = mapped_column(default=0, nullable=False)
    net_to_courier_kobo: Mapped[int] = mapped_column(default=0, nullable=False)
    reference: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    authorization_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    access_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    refund_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payment_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    paid_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=True
    )
    refunded_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    delivery: Mapped["Delivery | None"] = relationship(back_populates="payments")
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])

    __table_args__ = (
        Index("ix_payments_reference", "reference"),
        Index("ix_payments_delivery_status", "delivery_id", "status"),
        Index("ix_payments_user_created", "user_id", "created_at"),
    )


class LedgerEntry(Base):
    """Append-only wallet ledger. Corrections are reversal entries.

    ``reference`` is unique and deterministic for settlements, remittances,
    and payouts, which is what makes replays idempotent. Balance is the
    sum of amounts: positive means the platform owes the user, negative
    means the user (a COD rider) owes the platform/shop.
    """

    __tablename__ = "ledger_entries"

    id: Mapped[uuid_pk]
    user_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    delivery_id: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("deliveries.id", ondelete="SET NULL"), nullable=True
    )
    entry_type: Mapped[str] = mapped_column(String(40), nullable=False)
    amount_kobo: Mapped[int] = mapped_column(nullable=False)
    balance_after_kobo: Mapped[int] = mapped_column(nullable=False)
    reference: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    entry_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[created_at]

    __table_args__ = (
        Index("ix_ledger_user_created", "user_id", "created_at"),
        Index("ix_ledger_delivery", "delivery_id"),
    )


class Payout(Base):
    """A courier withdrawal request.

    Requesting places a ledger hold immediately. Ops pay by manual bank
    transfer (no Paystack Transfers in v1) and mark it paid, or reject it
    and the hold is reversed with a new ledger entry.
    """

    __tablename__ = "payouts"

    id: Mapped[uuid_pk]
    courier_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    amount_kobo: Mapped[int] = mapped_column(nullable=False)
    bank_name: Mapped[str] = mapped_column(String(100), nullable=False)
    account_number: Mapped[str] = mapped_column(String(10), nullable=False)
    account_name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[PayoutStatus] = mapped_column(
        Enum(PayoutStatus), nullable=False, default=PayoutStatus.PENDING
    )
    reference: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    __table_args__ = (
        Index("ix_payouts_courier_created", "courier_id", "created_at"),
        Index("ix_payouts_status_created", "status", "created_at"),
    )
