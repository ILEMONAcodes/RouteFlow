from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.safety.schemas import (
    IncidentAlertResponse,
    IncidentReportRequest,
    ShareDeliveryRequest,
    ShareDeliveryResponse,
)
from app.modules.safety.service import SafetyService

router = APIRouter(prefix="/safety", tags=["safety"])


def get_safety_service(db: AsyncSession = Depends(get_db)) -> SafetyService:
    return SafetyService(db)


@router.post("/incidents", response_model=IncidentAlertResponse, status_code=status.HTTP_201_CREATED)
async def report_incident(
    data: IncidentReportRequest,
    token_data=Depends(get_current_user_token),
    service: SafetyService = Depends(get_safety_service),
):
    try:
        return await service.report_incident(token_data.sub, token_data.role, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/incidents/{alert_id}", response_model=IncidentAlertResponse)
async def get_incident_alert(
    alert_id: UUID,
    token_data=Depends(get_current_user_token),
    service: SafetyService = Depends(get_safety_service),
):
    try:
        return await service.get_alert(alert_id, token_data.sub, token_data.role)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post("/share-delivery", response_model=ShareDeliveryResponse)
async def share_delivery(
    data: ShareDeliveryRequest,
    token_data=Depends(get_current_user_token),
    service: SafetyService = Depends(get_safety_service),
):
    try:
        return await service.create_share_link(UUID(data.delivery_id), token_data.sub, token_data.role)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))