from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Delivery, IncidentAlert, IncidentStatus
from app.modules.safety.schemas import (
    IncidentAlertResponse,
    IncidentReportRequest,
    ShareDeliveryResponse,
)

settings = get_settings()


class SafetyService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def report_incident(self, user_id: UUID, user_role: str, data: IncidentReportRequest) -> IncidentAlertResponse:
        delivery_id = None
        if data.delivery_id:
            delivery = await self.db.get(Delivery, data.delivery_id)
            if delivery and (delivery.customer_id == user_id or delivery.courier_id == user_id):
                delivery_id = delivery.id

        alert = IncidentAlert(
            delivery_id=delivery_id,
            user_id=user_id,
            user_role=user_role,
            lat=data.lat,
            lng=data.lng,
            address=data.address,
            notes=data.notes,
            status=IncidentStatus.ACTIVE,
        )
        self.db.add(alert)
        await self.db.flush()

        await self._notify_admin(alert)
        await self._call_emergency_services(alert)

        return IncidentAlertResponse.model_validate(alert)

    async def get_alert(self, alert_id: UUID, user_id: UUID, user_role: str) -> IncidentAlertResponse:
        alert = await self.db.get(IncidentAlert, alert_id)
        if not alert:
            raise ValueError("Alert not found")

        if user_role != "admin" and alert.user_id != user_id:
            raise ValueError("Not authorized")

        return IncidentAlertResponse.model_validate(alert)

    async def create_share_link(self, delivery_id: UUID, user_id: UUID, user_role: str) -> ShareDeliveryResponse:
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery:
            raise ValueError("Delivery not found")

        if user_role == "customer" and delivery.customer_id != user_id:
            raise ValueError("Not authorized")
        if user_role == "courier" and delivery.courier_id != user_id:
            raise ValueError("Not authorized")

        expires_at = datetime.now(UTC) + timedelta(hours=24)
        share_token = f"share-{delivery.id}-{int(expires_at.timestamp())}"
        share_url = f"{settings.app_name.lower()}://delivery/{share_token}"

        return ShareDeliveryResponse(share_url=share_url, expires_at=expires_at)

    async def _notify_admin(self, alert: IncidentAlert):
        pass

    async def _call_emergency_services(self, alert: IncidentAlert):
        pass