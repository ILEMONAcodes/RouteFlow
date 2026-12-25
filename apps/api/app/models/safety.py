import enum

from sqlalchemy import Enum, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk


class IncidentStatus(str, enum.Enum):
    ACTIVE = "active"
    RESPONDING = "responding"
    RESOLVED = "resolved"
    FALSE_ALARM = "false_alarm"


class IncidentAlert(Base):
    __tablename__ = "incident_alerts"

    id: Mapped[uuid_pk]
    delivery_id: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("deliveries.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    user_role: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[IncidentStatus] = mapped_column(Enum(IncidentStatus), nullable=False, default=IncidentStatus.ACTIVE)
    lat: Mapped[float] = mapped_column(Numeric(10, 8), nullable=False)
    lng: Mapped[float] = mapped_column(Numeric(11, 8), nullable=False)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    responded_by: Mapped[__import__("uuid").UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    resolved_at: Mapped[__import__("datetime").datetime | None] = mapped_column(
        __import__("sqlalchemy").DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]

    __table_args__ = (
        Index("ix_incident_status_created", "status", "created_at"),
        Index("ix_incident_user", "user_id"),
    )


class CourierLocation(Base):
    __tablename__ = "courier_locations"

    id: Mapped[uuid_pk]
    courier_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    lat: Mapped[float] = mapped_column(Numeric(10, 8), nullable=False)
    lng: Mapped[float] = mapped_column(Numeric(11, 8), nullable=False)
    heading: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    speed_kmh: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    accuracy_m: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True)
    is_online: Mapped[bool] = mapped_column(default=False, nullable=False)
    updated_at: Mapped[updated_at]

    __table_args__ = (
        Index("ix_courier_locations_online", "is_online"),
    )