from datetime import datetime, timezone
from uuid import UUID
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Trip, TripStatus, Rating, User, DriverProfile
from app.modules.ratings.schemas import RatingCreate, RatingResponse


class RatingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_rating(self, trip_id: UUID, rater_id: UUID, rater_role: str, data: RatingCreate) -> RatingResponse:
        trip = await self.db.get(Trip, trip_id)
        if not trip:
            raise ValueError("Trip not found")

        if trip.status != TripStatus.COMPLETED:
            raise ValueError("Can only rate completed trips")

        if rater_role == "rider":
            if trip.rider_id != rater_id:
                raise ValueError("Not authorized")
            ratee_id = trip.driver_id
            ratee_role = "driver"
        elif rater_role == "driver":
            if trip.driver_id != rater_id:
                raise ValueError("Not authorized")
            ratee_id = trip.rider_id
            ratee_role = "rider"
        else:
            raise ValueError("Invalid role")

        if not ratee_id:
            raise ValueError("No ratee for this trip")

        existing = await self.db.execute(select(Rating).where(Rating.trip_id == trip_id))
        if existing.scalars().first():
            raise ValueError("Trip already rated")

        rating = Rating(
            trip_id=trip_id,
            rater_id=rater_id,
            ratee_id=ratee_id,
            rater_role=rater_role,
            ratee_role=ratee_role,
            score=data.score,
            comment=data.comment,
            tags=data.tags,
        )
        self.db.add(rating)

        if ratee_role == "driver":
            await self._update_driver_rating(ratee_id)

        await self.db.flush()
        return RatingResponse.model_validate(rating)

    async def get_trip_rating(self, trip_id: UUID, user_id: UUID) -> RatingResponse | None:
        trip = await self.db.get(Trip, trip_id)
        if not trip or (trip.rider_id != user_id and trip.driver_id != user_id):
            raise ValueError("Not authorized")

        result = await self.db.execute(select(Rating).where(Rating.trip_id == trip_id))
        rating = result.scalars().first()
        if not rating:
            return None
        return RatingResponse.model_validate(rating)

    async def _update_driver_rating(self, driver_id: UUID):
        result = await self.db.execute(
            select(func.avg(Rating.score)).where(Rating.ratee_id == driver_id, Rating.ratee_role == "driver")
        )
        avg_score = result.scalar()
        if avg_score:
            profile = await self.db.get(DriverProfile, driver_id)
            if profile:
                profile.rating = round(float(avg_score), 2)