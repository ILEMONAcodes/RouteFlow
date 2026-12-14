from uuid import UUID
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, Trip, TripStatus
from app.modules.riders.schemas import RiderProfileUpdate, RiderProfileResponse, SavedPlaceCreate, SavedPlaceResponse, TripHistoryItem


class RiderService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_profile(self, user_id: UUID) -> RiderProfileResponse:
        user = await self.db.get(User, user_id)
        if not user or user.role.value != "rider":
            raise ValueError("Rider not found")
        return RiderProfileResponse(
            id=str(user.id),
            phone=user.phone,
            email=user.email,
            full_name=user.full_name,
            role=user.role.value,
            is_verified=user.is_verified,
            created_at=user.created_at,
        )

    async def update_profile(self, user_id: UUID, data: RiderProfileUpdate) -> RiderProfileResponse:
        user = await self.db.get(User, user_id)
        if not user or user.role.value != "rider":
            raise ValueError("Rider not found")

        user.full_name = data.full_name
        if data.email is not None:
            user.email = data.email
        await self.db.flush()
        return await self.get_profile(user_id)

    async def get_trip_history(self, user_id: UUID, limit: int = 20, offset: int = 0) -> list[TripHistoryItem]:
        result = await self.db.execute(
            select(Trip)
            .where(Trip.rider_id == user_id)
            .order_by(desc(Trip.created_at))
            .limit(limit)
            .offset(offset)
        )
        trips = result.scalars().all()
        return [
            TripHistoryItem(
                id=str(t.id),
                status=t.status.value,
                pickup_address=t.pickup_address,
                dropoff_address=t.dropoff_address,
                fare_final_kobo=t.fare_final_kobo,
                distance_km=float(t.distance_km) if t.distance_km else None,
                duration_min=t.duration_min,
                requested_at=t.requested_at,
                completed_at=t.completed_at,
            )
            for t in trips
        ]