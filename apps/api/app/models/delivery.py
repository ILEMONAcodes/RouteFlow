import enum
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, Enum, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at, updated_at, uuid_pk
from app.models.pricing import VehicleType

if TYPE_CHECKING:
    from app.models.payment import Payment
    from app.models.rating import Rating
    from app.models.user import User


class DeliveryStatus(str, enum.Enum):
    REQUESTED = "requested"
    ASSIGNED = "assigned"
    PICKED_UP = "picked_up"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    FAILED = "failed"


class DeliveryEventType(str, enum.Enum):
    CREATED = "created"
    ASSIGNED = "assigned"
    RELEASED = "released"
    ARRIVED_PICKUP = "arrived_pickup"
    PICKED_UP = "picked_up"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    FAILED = "failed"
    PICKUP_CODE_VERIFIED = "pickup_code_verified"
    RECEIVER_CODE_VERIFIED = "receiver_code_verified"
    PHOTO_UPLOADED = "photo_uploaded"


class PaymentMethod(str, enum.Enum):
    CASH = "cash"
    CARD = "card"
    TRANSFER = "transfer"
    CASH_ON_DELIVERY = "cash_on_delivery"


class WhoPays(str, enum.Enum):
    SENDER = "sender"
    RECEIVER = "receiver"


class PackageType(str, enum.Enum):
    DOCUMENT = "document"
    SMALL_PARCEL = "small_parcel"
    PHARMACY = "pharmacy"
    BOX = "box"
    OTHER = "other"


class DeliverySpeed(str, enum.Enum):
    STANDARD = "standard"
    EXPRESS = "express"
    SCHEDULED = "scheduled"


class Delivery(Base):
    __tablename__ = "deliveries"

    id: Mapped[uuid_pk]
    customer_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    courier_id: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[DeliveryStatus] = mapped_column(
        Enum(DeliveryStatus), nullable=False, default=DeliveryStatus.REQUESTED
    )
    vehicle_type: Mapped[VehicleType] = mapped_column(
        Enum(VehicleType), nullable=False, default=VehicleType.BIKE
    )
    speed: Mapped[DeliverySpeed] = mapped_column(
        Enum(DeliverySpeed), nullable=False, default=DeliverySpeed.STANDARD
    )
    scheduled_for: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    package_type: Mapped[PackageType] = mapped_column(
        Enum(PackageType), nullable=False, default=PackageType.SMALL_PARCEL
    )
    quantity: Mapped[int] = mapped_column(default=1, nullable=False)
    fragile: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    receiver_name: Mapped[str] = mapped_column(String(100), nullable=False)
    receiver_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    gate_instruction: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pickup_photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    proof_photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    who_pays: Mapped[WhoPays] = mapped_column(Enum(WhoPays), nullable=False, default=WhoPays.SENDER)
    payment_method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod), nullable=False, default=PaymentMethod.CASH_ON_DELIVERY
    )
    pickup_lat: Mapped[float] = mapped_column(Numeric(10, 8), nullable=False)
    pickup_lng: Mapped[float] = mapped_column(Numeric(11, 8), nullable=False)
    pickup_address: Mapped[str] = mapped_column(String(500), nullable=False)
    dropoff_lat: Mapped[float] = mapped_column(Numeric(10, 8), nullable=False)
    dropoff_lng: Mapped[float] = mapped_column(Numeric(11, 8), nullable=False)
    dropoff_address: Mapped[str] = mapped_column(String(500), nullable=False)
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)
    duration_min: Mapped[int | None] = mapped_column(nullable=True)
    price_estimate_kobo: Mapped[int] = mapped_column(nullable=False)
    price_final_kobo: Mapped[int | None] = mapped_column(nullable=True)
    commission_kobo: Mapped[int | None] = mapped_column(nullable=True)
    service_fee_kobo: Mapped[int] = mapped_column(nullable=False)
    # Goods cash the rider collects from the receiver for the sender/shop
    # on cash-on-delivery jobs. Separate from the delivery fee total.
    cod_amount_kobo: Mapped[int] = mapped_column(default=0, nullable=False)
    pickup_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    receiver_code: Mapped[str | None] = mapped_column(String(4), nullable=True)
    pickup_code_verified_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    receiver_code_verified_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    requested_at: Mapped[__import__("datetime").datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    assigned_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    arrived_pickup_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    picked_up_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    in_transit_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    delivered_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failed_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_by_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    route_geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    customer: Mapped["User"] = relationship(
        back_populates="customer_deliveries", foreign_keys=[customer_id]
    )
    courier: Mapped["User"] = relationship(
        back_populates="courier_deliveries", foreign_keys=[courier_id]
    )
    events: Mapped[list["DeliveryEvent"]] = relationship(
        back_populates="delivery", order_by="DeliveryEvent.created_at"
    )
    rating: Mapped["Rating | None"] = relationship(back_populates="delivery", uselist=False)
    payments: Mapped[list["Payment"]] = relationship(back_populates="delivery")

    __table_args__ = (
        Index("ix_deliveries_customer_status", "customer_id", "status"),
        Index("ix_deliveries_courier_status", "courier_id", "status"),
        Index("ix_deliveries_status_created", "status", "created_at"),
        Index("ix_deliveries_expires", "expires_at"),
    )


class DeliveryEvent(Base):
    __tablename__ = "delivery_events"

    id: Mapped[uuid_pk]
    delivery_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("deliveries.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[DeliveryEventType] = mapped_column(Enum(DeliveryEventType), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[__import__("uuid").UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    event_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[created_at]

    delivery: Mapped["Delivery"] = relationship(back_populates="events")

    __table_args__ = (Index("ix_delivery_events_delivery_created", "delivery_id", "created_at"),)
