from datetime import datetime, timedelta, timezone
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Trip, TripStatus, Offer, User, UserRole, DriverProfile, DriverStatus
from app.modules.offers.schemas import OfferCreate, OfferResponse

settings = get_settings()


class OfferService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_offer(self, trip_id: UUID, driver_id: UUID, data: OfferCreate) -> OfferResponse:
        trip = await self.db.get(Trip, trip_id)
        if not trip:
            raise ValueError("Trip not found")

        if trip.status != TripStatus.OFFERED or not trip.is_offer_mode:
            raise ValueError("Trip is not in offer mode")

        if trip.expires_at and trip.expires_at < datetime.now(timezone.utc):
            raise ValueError("Trip has expired")

        driver = await self.db.get(User, driver_id)
        if not driver or driver.role != UserRole.DRIVER:
            raise ValueError("Driver not found")

        profile = await self.db.get(DriverProfile, driver_id)
        if not profile or profile.status != DriverStatus.APPROVED or not profile.is_online:
            raise ValueError("Driver not available")

        active_trip = await self._get_active_trip_for_driver(driver_id)
        if active_trip:
            raise ValueError("Driver already has an active trip")

        min_offer = int(trip.fare_estimate_kobo * settings.offer_mode_min_percentage_of_estimate / 100)
        if data.amount_kobo < min_offer:
            raise ValueError(f"Offer must be at least ₦{min_offer / 100:.0f}")

        existing = await self.db.execute(
            select(Offer).where(Offer.trip_id == trip_id, Offer.driver_id == driver_id, Offer.status == "pending")
        )
        if existing.scalars().first():
            raise ValueError("Already made an offer for this trip")

        offer = Offer(
            trip_id=trip_id,
            driver_id=driver_id,
            amount_kobo=data.amount_kobo,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings.offer_mode_expiry_seconds),
        )
        self.db.add(offer)
        await self.db.flush()
        return OfferResponse.model_validate(offer)

    async def accept_offer(self, offer_id: UUID, rider_id: UUID) -> OfferResponse:
        offer = await self.db.get(Offer, offer_id)
        if not offer:
            raise ValueError("Offer not found")

        trip = await self.db.get(Trip, offer.trip_id)
        if not trip or trip.rider_id != rider_id:
            raise ValueError("Not authorized")

        if trip.status != TripStatus.OFFERED:
            raise ValueError("Trip is no longer in offer mode")

        if offer.status != "pending":
            raise ValueError("Offer is no longer valid")

        if offer.expires_at < datetime.now(timezone.utc):
            raise ValueError("Offer has expired")

        offer.status = "accepted"
        trip.driver_id = offer.driver_id
        trip.fare_final_kobo = offer.amount_kobo
        trip.status = TripStatus.ACCEPTED
        trip.accepted_at = datetime.now(timezone.utc)

        await self._cancel_other_offers(trip.id, offer.id)

        return OfferResponse.model_validate(offer)

    async def get_offers_for_trip(self, trip_id: UUID, rider_id: UUID) -> list[OfferResponse]:
        trip = await self.db.get(Trip, trip_id)
        if not trip or trip.rider_id != rider_id:
            raise ValueError("Not authorized")

        result = await self.db.execute(
            select(Offer).where(Offer.trip_id == trip_id).order_by(Offer.created_at)
        )
        return [OfferResponse.model_validate(o) for o in result.scalars().all()]

    async def _get_active_trip_for_driver(self, driver_id: UUID):
        result = await self.db.execute(
            select(Trip).where(
                Trip.driver_id == driver_id,
                Trip.status.in_([TripStatus.OFFERED, TripStatus.ACCEPTED, TripStatus.ARRIVED, TripStatus.IN_PROGRESS]),
            )
        )
        return result.scalars().first()

    async def _cancel_other_offers(self, trip_id: UUID, accepted_offer_id: UUID):
        result = await self.db.execute(
            select(Offer).where(Offer.trip_id == trip_id, Offer.id != accepted_offer_id, Offer.status == "pending")
        )
        for offer in result.scalars().all():
            offer.status = "rejected"