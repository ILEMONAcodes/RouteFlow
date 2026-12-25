from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Delivery, User
from app.modules.customers.schemas import (
    CustomerProfileResponse,
    CustomerProfileUpdate,
    DeliveryHistoryItem,
)


class CustomerService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_profile(self, user_id: UUID) -> CustomerProfileResponse:
        user = await self.db.get(User, user_id)
        if not user or user.role.value != "customer":
            raise ValueError("Customer not found")
        return CustomerProfileResponse(
            id=str(user.id),
            phone=user.phone,
            email=user.email,
            full_name=user.full_name,
            role=user.role.value,
            is_verified=user.is_verified,
            created_at=user.created_at,
        )

    async def update_profile(self, user_id: UUID, data: CustomerProfileUpdate) -> CustomerProfileResponse:
        user = await self.db.get(User, user_id)
        if not user or user.role.value != "customer":
            raise ValueError("Customer not found")

        user.full_name = data.full_name
        if data.email is not None:
            user.email = data.email
        await self.db.flush()
        return await self.get_profile(user_id)

    async def get_delivery_history(self, user_id: UUID, limit: int = 20, offset: int = 0) -> list[DeliveryHistoryItem]:
        result = await self.db.execute(
            select(Delivery)
            .where(Delivery.customer_id == user_id)
            .order_by(desc(Delivery.created_at))
            .limit(limit)
            .offset(offset)
        )
        deliveries = result.scalars().all()
        return [
            DeliveryHistoryItem(
                id=str(t.id),
                status=t.status.value,
                pickup_address=t.pickup_address,
                dropoff_address=t.dropoff_address,
                price_final_kobo=t.price_final_kobo,
                distance_km=float(t.distance_km) if t.distance_km else None,
                duration_min=t.duration_min,
                requested_at=t.requested_at,
                delivered_at=t.delivered_at,
            )
            for t in deliveries
        ]