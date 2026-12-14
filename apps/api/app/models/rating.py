from sqlalchemy import ForeignKey, Index, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at, uuid_pk


class Rating(Base):
    __tablename__ = "ratings"

    id: Mapped[uuid_pk]
    trip_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    rater_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    ratee_id: Mapped[__import__("uuid").UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    rater_role: Mapped[str] = mapped_column(nullable=False)
    ratee_role: Mapped[str] = mapped_column(nullable=False)
    score: Mapped[int] = mapped_column(Numeric(1, 0), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(__import__("sqlalchemy").JSON, default=list, nullable=False)
    created_at: Mapped[created_at]

    trip: Mapped["Trip"] = relationship(back_populates="rating")

    __table_args__ = (
        Index("ix_ratings_ratee_role", "ratee_id", "ratee_role"),
        Index("ix_ratings_trip", "trip_id"),
    )