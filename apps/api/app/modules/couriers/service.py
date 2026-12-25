from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    CourierDocument,
    CourierLocation,
    CourierProfile,
    CourierStatus,
    CourierVehicle,
    DocumentStatus,
    DocumentType,
    LedgerEntry,
    User,
    UserRole,
)
from app.modules.couriers.schemas import (
    AvailabilityUpdate,
    CourierDocumentResponse,
    CourierDocumentUpload,
    CourierOnboardingRequest,
    CourierProfileResponse,
    CourierVehicleResponse,
    EarningsResponse,
)

settings = get_settings()


class CourierService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def onboard_courier(self, user_id: UUID, data: CourierOnboardingRequest) -> CourierProfileResponse:
        user = await self.db.get(User, user_id)
        if not user or user.role != UserRole.COURIER:
            raise ValueError("Courier user not found")

        existing = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == user_id)
        )
        if existing.scalars().first():
            raise ValueError("Courier profile already exists")

        if data.full_name:
            user.full_name = data.full_name

        license_expiry = data.license_expiry
        if license_expiry < date.today():
            raise ValueError("License has already expired")

        profile = CourierProfile(
            user_id=user_id,
            license_number=data.license_number,
            license_expiry=license_expiry,
            license_class=data.license_class,
            status=CourierStatus.PENDING,
        )
        self.db.add(profile)
        await self.db.flush()

        vehicle = CourierVehicle(
            courier_id=profile.id,
            plate_number=data.vehicle.plate_number.upper(),
            make=data.vehicle.make,
            model=data.vehicle.model,
            year=data.vehicle.year,
            color=data.vehicle.color,
            vehicle_type=data.vehicle.vehicle_type,
        )
        self.db.add(vehicle)
        await self.db.flush()

        return await self.get_profile(user_id)

    async def get_profile(self, user_id: UUID) -> CourierProfileResponse:
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == user_id)
        )
        profile = result.scalars().first()
        if not profile:
            raise ValueError("Rider profile not found")

        vehicles_result = await self.db.execute(
            select(CourierVehicle).where(CourierVehicle.courier_id == profile.id, CourierVehicle.is_active == True)
        )
        vehicles = vehicles_result.scalars().all()

        docs_result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.courier_id == profile.id)
        )
        documents = docs_result.scalars().all()

        return CourierProfileResponse(
            id=str(profile.id),
            user_id=str(profile.user_id),
            status=profile.status.value,
            license_number=profile.license_number,
            license_expiry=profile.license_expiry,
            license_class=profile.license_class,
            rating=float(profile.rating),
            total_deliveries=profile.total_deliveries,
            acceptance_rate=float(profile.acceptance_rate),
            cancellation_rate=float(profile.cancellation_rate),
            is_online=profile.is_online,
            current_lat=float(profile.current_lat) if profile.current_lat else None,
            current_lng=float(profile.current_lng) if profile.current_lng else None,
            vehicles=[CourierVehicleResponse.model_validate(v) for v in vehicles],
            documents=[CourierDocumentResponse.model_validate(d) for d in documents],
        )

    async def upload_document(self, user_id: UUID, data: CourierDocumentUpload) -> CourierDocumentResponse:
        profile = await self._get_profile_by_user(user_id)
        doc = CourierDocument(
            courier_id=profile.id,
            document_type=DocumentType(data.document_type),
            file_path=data.file_path,
            expiry_date=data.expiry_date,
            status=DocumentStatus.PENDING,
        )
        self.db.add(doc)
        await self.db.flush()
        return CourierDocumentResponse.model_validate(doc)

    async def update_availability(self, user_id: UUID, data: AvailabilityUpdate) -> CourierProfileResponse:
        profile = await self._get_profile_by_user(user_id)

        if data.is_online:
            if profile.status != CourierStatus.APPROVED:
                raise ValueError(
                    "You cannot go online yet. Your rider account is still waiting for approval."
                )
            if not await self._has_valid_documents(profile.id):
                raise ValueError(
                    "You cannot go online yet. Your documents must be approved and not expired."
                )
            if data.lat is None or data.lng is None:
                raise ValueError("Turn on location so we can send you nearby requests.")

        profile.is_online = data.is_online
        if data.lat is not None:
            profile.current_lat = Decimal(str(data.lat))
        if data.lng is not None:
            profile.current_lng = Decimal(str(data.lng))
        profile.last_location_update = datetime.now(UTC)

        if data.is_online:
            loc = CourierLocation(
                courier_id=user_id,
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
        await self._get_profile_by_user(user_id)  # 404 if no courier profile
        now = datetime.now(UTC)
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
                LedgerEntry.entry_type == "delivery_payout_pending",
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

    async def _get_profile_by_user(self, user_id: UUID) -> CourierProfile:
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == user_id)
        )
        profile = result.scalars().first()
        if not profile:
            raise ValueError("Rider profile not found")
        return profile

    async def _has_valid_documents(self, courier_id: UUID) -> bool:
        required_types = [
            DocumentType.OPERATING_PERMIT,
            DocumentType.COURIER_ID,
            DocumentType.RIDING_LICENSE,
            DocumentType.VEHICLE_INSURANCE,
            DocumentType.VEHICLE_INSPECTION,
            DocumentType.PROFILE_PHOTO,
        ]
        result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.courier_id == courier_id)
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

        key = f"courier:location:{user_id}"
        if lat is not None and lng is not None and is_online:
            await redis.geoadd("couriers:online", (lng, lat, str(user_id)))
            await redis.hset(key, mapping={
                "lat": str(lat),
                "lng": str(lng),
                "is_online": "1",
                "updated_at": datetime.now(UTC).isoformat(),
            })
            await redis.expire(key, 300)
        else:
            await redis.zrem("couriers:online", str(user_id))
            await redis.delete(key)