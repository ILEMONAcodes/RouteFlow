from datetime import date, datetime, timedelta, timezone
from uuid import UUID
from decimal import Decimal
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    User,
    UserRole,
    DriverProfile,
    DriverStatus,
    Vehicle,
    DriverDocument,
    DocumentType,
    DocumentStatus,
    Trip,
    TripStatus,
    LedgerEntry,
    DriverLocation,
)
from app.modules.drivers.schemas import (
    DriverOnboardingRequest,
    DriverProfileResponse,
    VehicleCreate,
    VehicleResponse,
    DriverDocumentUpload,
    DriverDocumentResponse,
    AvailabilityUpdate,
    EarningsResponse,
)

settings = get_settings()


class DriverService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def onboard_driver(self, user_id: UUID, data: DriverOnboardingRequest) -> DriverProfileResponse:
        user = await self.db.get(User, user_id)
        if not user or user.role != UserRole.DRIVER:
            raise ValueError("Driver user not found")

        existing = await self.db.execute(
            select(DriverProfile).where(DriverProfile.user_id == user_id)
        )
        if existing.scalars().first():
            raise ValueError("Driver profile already exists")

        license_expiry = data.license_expiry
        if license_expiry < date.today():
            raise ValueError("License has already expired")

        profile = DriverProfile(
            user_id=user_id,
            license_number=data.license_number,
            license_expiry=license_expiry,
            license_class=data.license_class,
            status=DriverStatus.PENDING,
        )
        self.db.add(profile)
        await self.db.flush()

        vehicle = Vehicle(
            driver_id=profile.id,
            plate_number=data.vehicle.plate_number.upper(),
            make=data.vehicle.make,
            model=data.vehicle.model,
            year=data.vehicle.year,
            color=data.vehicle.color,
            category=data.vehicle.category,
        )
        self.db.add(vehicle)
        await self.db.flush()

        return await self.get_profile(user_id)

    async def get_profile(self, user_id: UUID) -> DriverProfileResponse:
        result = await self.db.execute(
            select(DriverProfile).where(DriverProfile.user_id == user_id)
        )
        profile = result.scalars().first()
        if not profile:
            raise ValueError("Driver profile not found")

        vehicles_result = await self.db.execute(
            select(Vehicle).where(Vehicle.driver_id == profile.id, Vehicle.is_active == True)
        )
        vehicles = vehicles_result.scalars().all()

        docs_result = await self.db.execute(
            select(DriverDocument).where(DriverDocument.driver_id == profile.id)
        )
        documents = docs_result.scalars().all()

        return DriverProfileResponse(
            id=str(profile.id),
            user_id=str(profile.user_id),
            status=profile.status.value,
            license_number=profile.license_number,
            license_expiry=profile.license_expiry,
            license_class=profile.license_class,
            rating=float(profile.rating),
            total_trips=profile.total_trips,
            acceptance_rate=float(profile.acceptance_rate),
            cancellation_rate=float(profile.cancellation_rate),
            is_online=profile.is_online,
            current_lat=float(profile.current_lat) if profile.current_lat else None,
            current_lng=float(profile.current_lng) if profile.current_lng else None,
            vehicles=[VehicleResponse.model_validate(v) for v in vehicles],
            documents=[DriverDocumentResponse.model_validate(d) for d in documents],
        )

    async def upload_document(self, user_id: UUID, data: DriverDocumentUpload) -> DriverDocumentResponse:
        profile = await self._get_profile_by_user(user_id)
        doc = DriverDocument(
            driver_id=profile.id,
            document_type=DocumentType(data.document_type),
            file_path=data.file_path,
            expiry_date=data.expiry_date,
            status=DocumentStatus.PENDING,
        )
        self.db.add(doc)
        await self.db.flush()
        return DriverDocumentResponse.model_validate(doc)

    async def update_availability(self, user_id: UUID, data: AvailabilityUpdate) -> DriverProfileResponse:
        profile = await self._get_profile_by_user(user_id)

        if data.is_online:
            if profile.status != DriverStatus.APPROVED:
                raise ValueError("Driver must be approved to go online")
            if not await self._has_valid_documents(profile.id):
                raise ValueError("All required documents must be approved and not expired")
            if data.lat is None or data.lng is None:
                raise ValueError("Location required when going online")

        profile.is_online = data.is_online
        if data.lat is not None:
            profile.current_lat = Decimal(str(data.lat))
        if data.lng is not None:
            profile.current_lng = Decimal(str(data.lng))
        profile.last_location_update = datetime.now(timezone.utc)

        if data.is_online:
            loc = DriverLocation(
                driver_id=user_id,
                lat=Decimal(str(data.lat)),
                lng=Decimal(str(data.lng)),
                heading=Decimal(str(data.heading)) if data.heading else None,
                speed_kmh=Decimal(str(data.speed_kmh)) if data.speed_kmh else None,
                is_online=True,
            )
            self.db.add(loc)
        else:
            await self._update_redis_location(user_id, None, None, False)

        await self.db.flush()
        return await self.get_profile(user_id)

    async def get_earnings(self, user_id: UUID) -> EarningsResponse:
        profile = await self._get_profile_by_user(user_id)
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = today_start - timedelta(days=today_start.weekday())
        month_start = today_start.replace(day=1)

        today_result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0))
            .where(
                LedgerEntry.user_id == user_id,
                LedgerEntry.created_at >= today_start,
                LedgerEntry.amount_kobo > 0,
            )
        )
        today_kobo = today_result.scalar() or 0

        week_result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0))
            .where(
                LedgerEntry.user_id == user_id,
                LedgerEntry.created_at >= week_start,
                LedgerEntry.amount_kobo > 0,
            )
        )
        week_kobo = week_result.scalar() or 0

        month_result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0))
            .where(
                LedgerEntry.user_id == user_id,
                LedgerEntry.created_at >= month_start,
                LedgerEntry.amount_kobo > 0,
            )
        )
        month_kobo = month_result.scalar() or 0

        pending_result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0))
            .where(
                LedgerEntry.user_id == user_id,
                LedgerEntry.amount_kobo > 0,
                LedgerEntry.entry_type == "trip_payout_pending",
            )
        )
        pending_payout_kobo = pending_result.scalar() or 0

        debt_result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0))
            .where(
                LedgerEntry.user_id == user_id,
                LedgerEntry.amount_kobo < 0,
                LedgerEntry.entry_type.in_(["commission_debit", "debt_settlement"]),
            )
        )
        debt_kobo = abs(debt_result.scalar() or 0)

        return EarningsResponse(
            today_kobo=today_kobo,
            this_week_kobo=week_kobo,
            this_month_kobo=month_kobo,
            pending_payout_kobo=pending_payout_kobo,
            debt_kobo=debt_kobo,
        )

    async def _get_profile_by_user(self, user_id: UUID) -> DriverProfile:
        result = await self.db.execute(
            select(DriverProfile).where(DriverProfile.user_id == user_id)
        )
        profile = result.scalars().first()
        if not profile:
            raise ValueError("Driver profile not found")
        return profile

    async def _has_valid_documents(self, driver_id: UUID) -> bool:
        required_types = [
            DocumentType.HACKNEY_PERMIT,
            DocumentType.EHAILING_PLATE,
            DocumentType.DRIVERS_LICENSE,
            DocumentType.VEHICLE_INSURANCE,
            DocumentType.VEHICLE_INSPECTION,
            DocumentType.PROFILE_PHOTO,
        ]
        result = await self.db.execute(
            select(DriverDocument).where(DriverDocument.driver_id == driver_id)
        )
        docs = {d.document_type: d for d in result.scalars().all()}

        for req_type in required_types:
            doc = docs.get(req_type)
            if not doc or doc.status != DocumentStatus.APPROVED:
                return False
            if doc.expiry_date and doc.expiry_date < date.today():
                return False
        return True

    async def _update_redis_location(self, user_id: UUID, lat: float | None, lng: float | None, is_online: bool):
        from app.core.redis import get_redis_client
        redis = get_redis_client()
        if not redis:
            return

        key = f"driver:location:{user_id}"
        if lat is not None and lng is not None and is_online:
            import json
            await redis.geoadd("drivers:online", (lng, lat, str(user_id)))
            await redis.hset(key, mapping={
                "lat": str(lat),
                "lng": str(lng),
                "is_online": "1",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            await redis.expire(key, 300)
        else:
            await redis.zrem("drivers:online", str(user_id))
            await redis.delete(key)