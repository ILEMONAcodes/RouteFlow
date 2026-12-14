from datetime import datetime, date, timezone
from uuid import UUID
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    User,
    UserRole,
    DriverProfile,
    DriverStatus,
    DriverDocument,
    DocumentStatus,
    Trip,
    TripStatus,
    SOSAlert,
    SOSStatus,
    LedgerEntry,
    FareRule,
    VehicleCategory,
)
from app.modules.admin.schemas import (
    DriverListItem,
    DocumentReviewRequest,
    TripListItem,
    PayoutRequest,
    PayoutResponse,
    SOSAlertListItem,
    FareRuleAdminResponse,
)


class AdminService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_drivers(self, status: str | None = None, limit: int = 50, offset: int = 0) -> list[DriverListItem]:
        query = (
            select(DriverProfile, User)
            .join(User, DriverProfile.user_id == User.id)
            .order_by(desc(DriverProfile.created_at))
            .limit(limit)
            .offset(offset)
        )
        if status:
            query = query.where(DriverProfile.status == DriverStatus(status))

        result = await self.db.execute(query)
        return [
            DriverListItem(
                id=str(profile.id),
                user_id=str(user.id),
                full_name=user.full_name,
                phone=user.phone,
                status=profile.status.value,
                license_number=profile.license_number,
                license_expiry=profile.license_expiry,
                rating=float(profile.rating),
                total_trips=profile.total_trips,
                is_online=profile.is_online,
                created_at=profile.created_at,
            )
            for profile, user in result.all()
        ]

    async def review_document(self, document_id: UUID, data: DocumentReviewRequest) -> DriverDocument:
        document = await self.db.get(DriverDocument, document_id)
        if not document:
            raise ValueError("Document not found")

        if data.action == "approve":
            document.status = DocumentStatus.APPROVED
        elif data.action == "reject":
            document.status = DocumentStatus.REJECTED
            document.rejection_reason = data.rejection_reason

        document.reviewed_at = datetime.now(timezone.utc)
        await self.db.flush()
        return document

    async def list_trips(self, status: str | None = None, limit: int = 50, offset: int = 0) -> list[TripListItem]:
        query = (
            select(Trip, User)
            .outerjoin(User, Trip.driver_id == User.id)
            .order_by(desc(Trip.created_at))
            .limit(limit)
            .offset(offset)
        )
        if status:
            query = query.where(Trip.status == TripStatus(status))

        result = await self.db.execute(query)
        return [
            TripListItem(
                id=str(trip.id),
                status=trip.status.value,
                rider_name="",  # Would need rider join
                driver_name=user.full_name if user else None,
                pickup_address=trip.pickup_address,
                dropoff_address=trip.dropoff_address,
                fare_final_kobo=trip.fare_final_kobo,
                requested_at=trip.requested_at,
            )
            for trip, user in result.all()
        ]

    async def process_payout(self, data: PayoutRequest) -> PayoutResponse:
        driver = await self.db.get(User, data.driver_id)
        if not driver or driver.role != UserRole.DRIVER:
            raise ValueError("Driver not found")

        balance_result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(LedgerEntry.user_id == driver.id)
        )
        balance = balance_result.scalar() or 0

        if balance < data.amount_kobo:
            raise ValueError("Insufficient balance")

        entry = LedgerEntry(
            user_id=driver.id,
            entry_type="payout",
            amount_kobo=-data.amount_kobo,
            balance_after_kobo=balance - data.amount_kobo,
            reference=data.reference,
            description=f"Admin payout to driver {driver.id}",
        )
        self.db.add(entry)
        await self.db.flush()

        return PayoutResponse(
            id=str(entry.id),
            driver_id=str(driver.id),
            amount_kobo=data.amount_kobo,
            reference=data.reference,
            status="completed",
            created_at=entry.created_at,
        )

    async def list_sos_alerts(self, status: str | None = None, limit: int = 50, offset: int = 0) -> list[SOSAlertListItem]:
        query = (
            select(SOSAlert, User)
            .join(User, SOSAlert.user_id == User.id)
            .order_by(desc(SOSAlert.created_at))
            .limit(limit)
            .offset(offset)
        )
        if status:
            query = query.where(SOSAlert.status == SOSStatus(status))

        result = await self.db.execute(query)
        return [
            SOSAlertListItem(
                id=str(alert.id),
                user_id=str(user.id),
                user_name=user.full_name,
                user_role=alert.user_role,
                status=alert.status.value,
                lat=float(alert.lat),
                lng=float(alert.lng),
                address=alert.address,
                created_at=alert.created_at,
            )
            for alert, user in result.all()
        ]

    async def get_fare_rules(self) -> list[FareRuleAdminResponse]:
        result = await self.db.execute(select(FareRule).order_by(FareRule.category))
        return [FareRuleAdminResponse.model_validate(r) for r in result.scalars().all()]