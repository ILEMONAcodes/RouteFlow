import enum
from decimal import Decimal
from sqlalchemy import String, Enum, ForeignKey, Numeric, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, uuid_pk, created_at, updated_at


class VehicleCategory(str, enum.Enum):
    ECONOMY = "economy"
    COMFORT = "comfort"
    PREMIUM = "premium"


class FareRule(Base):
    __tablename__ = "fare_rules"

    id: Mapped[uuid_pk]
    category: Mapped[VehicleCategory] = mapped_column(Enum(VehicleCategory), nullable=False, unique=True)
    base_kobo: Mapped[int] = mapped_column(nullable=False)
    per_km_kobo: Mapped[int] = mapped_column(nullable=False)
    per_min_kobo: Mapped[int] = mapped_column(nullable=False)
    booking_fee_kobo: Mapped[int] = mapped_column(nullable=False)
    minimum_kobo: Mapped[int] = mapped_column(nullable=False)
    rounding_increment_kobo: Mapped[int] = mapped_column(nullable=False, default=50)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    __table_args__ = (
        UniqueConstraint("category", name="uq_fare_rules_category"),
    )


class ServiceArea(Base):
    __tablename__ = "service_area"

    id: Mapped[uuid_pk]
    name: Mapped[str] = mapped_column(String(100), nullable=False, default="FCT")
    boundary: Mapped[str] = mapped_column(
        __import__("geoalchemy2").Geometry("POLYGON", srid=4326, from_text="ST_GeomFromEWKT", name="geometry"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]


class Landmark(Base):
    __tablename__ = "landmarks"

    id: Mapped[uuid_pk]
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    lat: Mapped[float] = mapped_column(Numeric(10, 8), nullable=False)
    lng: Mapped[float] = mapped_column(Numeric(11, 8), nullable=False)
    area_name: Mapped[str] = mapped_column(String(100), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(__import__("sqlalchemy").JSON, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    __table_args__ = (
        Index("ix_landmarks_area", "area_name"),
        Index("ix_landmarks_location", "lat", "lng"),
    )