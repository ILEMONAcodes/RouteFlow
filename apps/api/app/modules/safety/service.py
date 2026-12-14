from datetime import datetime, timedelta, timezone
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import SOSAlert, SOSStatus, Trip, User
from app.modules.safety.schemas import SOSSendRequest, SOSAlertResponse, ShareTripRequest, ShareTripResponse

settings = get_settings()


class SafetyService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def send_sos(self, user_id: UUID, user_role: str, data: SOSSendRequest) -> SOSAlertResponse:
        trip_id = None
        if data.trip_id:
            trip = await self.db.get(Trip, data.trip_id)
            if trip and (trip.rider_id == user_id or trip.driver_id == user_id):
                trip_id = trip.id

        alert = SOSAlert(
            trip_id=trip_id,
            user_id=user_id,
            user_role=user_role,
            lat=data.lat,
            lng=data.lng,
            address=data.address,
            notes=data.notes,
            status=SOSStatus.ACTIVE,
        )
        self.db.add(alert)
        await self.db.flush()

        await self._notify_admin(alert)
        await self._call_emergency_services(alert)

        return SOSAlertResponse.model_validate(alert)

    async def get_alert(self, alert_id: UUID, user_id: UUID, user_role: str) -> SOSAlertResponse:
        alert = await self.db.get(SOSAlert, alert_id)
        if not alert:
            raise ValueError("Alert not found")

        if user_role != "admin" and alert.user_id != user_id:
            raise ValueError("Not authorized")

        return SOSAlertResponse.model_validate(alert)

    async def create_share_link(self, trip_id: UUID, user_id: UUID, user_role: str) -> ShareTripResponse:
        trip = await self.db.get(Trip, trip_id)
        if not trip:
            raise ValueError("Trip not found")

        if user_role == "rider" and trip.rider_id != user_id:
            raise ValueError("Not authorized")
        if user_role == "driver" and trip.driver_id != user_id:
            raise ValueError("Not authorized")

        expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
        share_token = f"share-{trip.id}-{int(expires_at.timestamp())}"
        share_url = f"{settings.app_name.lower()}://trip/{share_token}"

        return ShareTripResponse(share_url=share_url, expires_at=expires_at)

    async def _notify_admin(self, alert: SOSAlert):
        pass

    async def _call_emergency_services(self, alert: SOSAlert):
        pass