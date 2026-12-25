import enum
from typing import TYPE_CHECKING

from sqlalchemy import Enum, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at, updated_at, uuid_pk

if TYPE_CHECKING:
    from app.models.courier import CourierProfile
    from app.models.delivery import Delivery


class UserRole(str, enum.Enum):
    CUSTOMER = "customer"
    COURIER = "courier"
    ADMIN = "admin"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid_pk]
    phone: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), nullable=False, default=UserRole.CUSTOMER)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    courier_profile: Mapped["CourierProfile"] = relationship(back_populates="user", uselist=False)
    customer_deliveries: Mapped[list["Delivery"]] = relationship(back_populates="customer", foreign_keys="Delivery.customer_id")
    courier_deliveries: Mapped[list["Delivery"]] = relationship(back_populates="courier", foreign_keys="Delivery.courier_id")

    __table_args__ = (
        Index("ix_users_phone_active", "phone", "is_active"),
    )


class OTPCode(Base):
    __tablename__ = "otp_codes"

    id: Mapped[uuid_pk]
    phone: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    expires_at: Mapped[__import__("datetime").datetime] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[created_at]

    __table_args__ = (
        Index("ix_otp_phone_expires", "phone", "expires_at"),
    )