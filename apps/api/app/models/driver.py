import enum
from datetime import date

from sqlalchemy import Date, Enum, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at, updated_at, uuid_pk


class DriverStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUSPENDED = "suspended"


class DocumentType(str, enum.Enum):
    HACKNEY_PERMIT = "hackney_permit"
    EHAILING_PLATE = "ehailing_plate"
    DRIVERS_LICENSE = "drivers_license"
    VEHICLE_INSURANCE = "vehicle_insurance"
    VEHICLE_INSPECTION = "vehicle_inspection"
    PROFILE_PHOTO = "profile_photo"
    VEHICLE_PHOTO = "vehicle_photo"
    OTHER = "other"


class DocumentStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class DriverProfile(Base):
    __tablename__ = "driver_profiles"

    id: Mapped[uuid_pk]
    user_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    status: Mapped[DriverStatus] = mapped_column(Enum(DriverStatus), nullable=False, default=DriverStatus.PENDING)
    license_number: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    license_expiry: Mapped[date] = mapped_column(Date, nullable=False)
    license_class: Mapped[str] = mapped_column(String(10), nullable=False)
    rating: Mapped[float] = mapped_column(Numeric(3, 2), default=5.0, nullable=False)
    total_trips: Mapped[int] = mapped_column(default=0, nullable=False)
    acceptance_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=100.0, nullable=False)
    cancellation_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=0.0, nullable=False)
    is_online: Mapped[bool] = mapped_column(default=False, nullable=False)
    current_lat: Mapped[float | None] = mapped_column(Numeric(10, 8), nullable=True)
    current_lng: Mapped[float | None] = mapped_column(Numeric(11, 8), nullable=True)
    last_location_update: Mapped[__import__("datetime").datetime | None] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    user: Mapped["User"] = relationship(back_populates="driver_profile")
    vehicles: Mapped[list["Vehicle"]] = relationship(back_populates="driver")
    documents: Mapped[list["DriverDocument"]] = relationship(back_populates="driver")

    __table_args__ = (
        Index("ix_driver_profiles_status_online", "status", "is_online"),
    )


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[uuid_pk]
    driver_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("driver_profiles.id", ondelete="CASCADE"), nullable=False
    )
    plate_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    make: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(50), nullable=False)
    year: Mapped[int] = mapped_column(nullable=False)
    color: Mapped[str] = mapped_column(String(30), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="economy")
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    driver: Mapped["DriverProfile"] = relationship(back_populates="vehicles")


class DriverDocument(Base):
    __tablename__ = "driver_documents"

    id: Mapped[uuid_pk]
    driver_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("driver_profiles.id", ondelete="CASCADE"), nullable=False
    )
    document_type: Mapped[DocumentType] = mapped_column(Enum(DocumentType), nullable=False)
    status: Mapped[DocumentStatus] = mapped_column(Enum(DocumentStatus), nullable=False, default=DocumentStatus.PENDING)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    driver: Mapped["DriverProfile"] = relationship(back_populates="documents")

    __table_args__ = (
        Index("ix_driver_documents_driver_type", "driver_id", "document_type"),
        Index("ix_driver_documents_expiry", "expiry_date"),
    )