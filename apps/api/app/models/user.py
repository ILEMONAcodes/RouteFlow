import enum
from sqlalchemy import String, Enum, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, uuid_pk, created_at, updated_at


class UserRole(str, enum.Enum):
    RIDER = "rider"
    DRIVER = "driver"
    ADMIN = "admin"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid_pk]
    phone: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), nullable=False, default=UserRole.RIDER)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(default=False, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    driver_profile: Mapped["DriverProfile"] = relationship(back_populates="user", uselist=False)
    rider_trips: Mapped[list["Trip"]] = relationship(back_populates="rider", foreign_keys="Trip.rider_id")
    driver_trips: Mapped[list["Trip"]] = relationship(back_populates="driver", foreign_keys="Trip.driver_id")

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