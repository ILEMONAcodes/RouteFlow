import enum
from decimal import Decimal

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at, updated_at, uuid_pk


class TripStatus(str, enum.Enum):
    REQUESTED = "requested"
    OFFERED = "offered"
    ACCEPTED = "accepted"
    ARRIVED = "arrived"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class TripEventType(str, enum.Enum):
    CREATED = "created"
    OFFERED = "offered"
    ACCEPTED = "accepted"
    ARRIVED = "arrived"
    STARTED = "started"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    PIN_VERIFIED = "pin_verified"
    OFFER_RECEIVED = "offer_received"
    OFFER_ACCEPTED = "offer_accepted"
    OFFER_COUNTERED = "offer_countered"


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    CARD = "card"


class Trip(Base):
    __tablename__ = "trips"

    id: Mapped[uuid_pk]
    rider_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    driver_id: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[TripStatus] = mapped_column(Enum(TripStatus), nullable=False, default=TripStatus.REQUESTED)
    payment_method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod), nullable=False, default=PaymentMethod.CASH)
    is_offer_mode: Mapped[bool] = mapped_column(default=False, nullable=False)

    pickup_lat: Mapped[float] = mapped_column(Numeric(10, 8), nullable=False)
    pickup_lng: Mapped[float] = mapped_column(Numeric(11, 8), nullable=False)
    pickup_address: Mapped[str] = mapped_column(String(500), nullable=False)

    dropoff_lat: Mapped[float] = mapped_column(Numeric(10, 8), nullable=False)
    dropoff_lng: Mapped[float] = mapped_column(Numeric(11, 8), nullable=False)
    dropoff_address: Mapped[str] = mapped_column(String(500), nullable=False)

    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    duration_min: Mapped[int | None] = mapped_column(nullable=True)

    fare_estimate_kobo: Mapped[int] = mapped_column(nullable=False)
    fare_final_kobo: Mapped[int | None] = mapped_column(nullable=True)
    commission_kobo: Mapped[int | None] = mapped_column(nullable=True)
    booking_fee_kobo: Mapped[int] = mapped_column(nullable=False)

    rider_offer_kobo: Mapped[int | None] = mapped_column(nullable=True)
    driver_counter_kobo: Mapped[int | None] = mapped_column(nullable=True)

    trip_pin: Mapped[str | None] = mapped_column(String(4), nullable=True)
    pin_verified_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    requested_at: Mapped[__import__("datetime").datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    offered_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    arrived_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[__import__("datetime").datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_by_role: Mapped[str | None] = mapped_column(String(20), nullable=True)

    route_geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    rider: Mapped["User"] = relationship(back_populates="rider_trips", foreign_keys=[rider_id])
    driver: Mapped["User"] = relationship(back_populates="driver_trips", foreign_keys=[driver_id])
    events: Mapped[list["TripEvent"]] = relationship(back_populates="trip", order_by="TripEvent.created_at")
    offers: Mapped[list["Offer"]] = relationship(back_populates="trip")
    rating: Mapped["Rating | None"] = relationship(back_populates="trip", uselist=False)
    payment: Mapped["Payment | None"] = relationship(back_populates="trip", uselist=False)

    __table_args__ = (
        Index("ix_trips_rider_status", "rider_id", "status"),
        Index("ix_trips_driver_status", "driver_id", "status"),
        Index("ix_trips_status_created", "status", "created_at"),
        Index("ix_trips_expires", "expires_at"),
    )


class TripEvent(Base):
    __tablename__ = "trip_events"

    id: Mapped[uuid_pk]
    trip_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[TripEventType] = mapped_column(Enum(TripEventType), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[__import__("uuid").UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    event_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[created_at]

    trip: Mapped["Trip"] = relationship(back_populates="events")

    __table_args__ = (
        Index("ix_trip_events_trip_created", "trip_id", "created_at"),
    )


class Offer(Base):
    __tablename__ = "offers"

    id: Mapped[uuid_pk]
    trip_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), nullable=False
    )
    driver_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    amount_kobo: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    expires_at: Mapped[__import__("datetime").datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[created_at]

    trip: Mapped["Trip"] = relationship(back_populates="offers")
    driver: Mapped["User"] = relationship()

    __table_args__ = (
        Index("ix_offers_trip_status", "trip_id", "status"),
        Index("ix_offers_driver_status", "driver_id", "status"),
        Index("ix_offers_expires", "expires_at"),
    )