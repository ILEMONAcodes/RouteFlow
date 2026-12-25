from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CourierProfile, Delivery, DeliveryStatus, Rating
from app.modules.ratings.schemas import RatingCreate, RatingResponse


class RatingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_rating(self, delivery_id: UUID, rater_id: UUID, rater_role: str, data: RatingCreate) -> RatingResponse:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise ValueError("Delivery not found")

        if delivery.status != DeliveryStatus.DELIVERED:
            raise ValueError("Can only rate delivered deliveries")

        if rater_role == "customer":
            if delivery.customer_id != rater_id:
                raise ValueError("Not authorized")
            ratee_id = delivery.courier_id
            ratee_role = "courier"
        elif rater_role == "courier":
            if delivery.courier_id != rater_id:
                raise ValueError("Not authorized")
            ratee_id = delivery.customer_id
            ratee_role = "customer"
        else:
            raise ValueError("Invalid role")

        if not ratee_id:
            raise ValueError("No ratee for this delivery")

        existing = await self.db.execute(select(Rating).where(Rating.delivery_id == delivery_id))
        if existing.scalars().first():
            raise ValueError("Delivery already rated")

        rating = Rating(
            delivery_id=delivery_id,
            rater_id=rater_id,
            ratee_id=ratee_id,
            rater_role=rater_role,
            ratee_role=ratee_role,
            score=data.score,
            comment=data.comment,
            tags=data.tags,
        )
        self.db.add(rating)

        if ratee_role == "courier":
            await self._update_courier_rating(ratee_id)

        await self.db.flush()
        return RatingResponse.model_validate(rating)

    async def get_delivery_rating(self, delivery_id: UUID, user_id: UUID) -> RatingResponse | None:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery or (delivery.customer_id != user_id and delivery.courier_id != user_id):
            raise ValueError("Not authorized")

        result = await self.db.execute(select(Rating).where(Rating.delivery_id == delivery_id))
        rating = result.scalars().first()
        if not rating:
            return None
        return RatingResponse.model_validate(rating)

    async def _update_courier_rating(self, courier_id: UUID):
        result = await self.db.execute(
            select(func.avg(Rating.score)).where(Rating.ratee_id == courier_id, Rating.ratee_role == "courier")
        )
        avg_score = result.scalar()
        if avg_score:
            profile_result = await self.db.execute(
                select(CourierProfile).where(CourierProfile.user_id == courier_id)
            )
            profile = profile_result.scalars().first()
            if profile:
                profile.rating = round(float(avg_score), 2)