from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.safety.schemas import (
    ShareTripRequest,
    ShareTripResponse,
    SOSAlertResponse,
    SOSSendRequest,
)
from app.modules.safety.service import SafetyService

router = APIRouter(prefix="/safety", tags=["safety"])


def get_safety_service(db: AsyncSession = Depends(get_db)) -> SafetyService:
    return SafetyService(db)


@router.post("/sos", response_model=SOSAlertResponse, status_code=status.HTTP_201_CREATED)
async def send_sos(
    data: SOSSendRequest,
    token_data=Depends(get_current_user_token),
    service: SafetyService = Depends(get_safety_service),
):
    try:
        return await service.send_sos(token_data.sub, token_data.role, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/sos/{alert_id}", response_model=SOSAlertResponse)
async def get_sos_alert(
    alert_id: str,
    token_data=Depends(get_current_user_token),
    service: SafetyService = Depends(get_safety_service),
):
    try:
        return await service.get_alert(token_data.sub, token_data.role, token_data.role)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post("/share-trip", response_model=ShareTripResponse)
async def share_trip(
    data: ShareTripRequest,
    token_data=Depends(get_current_user_token),
    service: SafetyService = Depends(get_safety_service),
):
    try:
        return await service.create_share_link(token_data.sub, token_data.role, token_data.role)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))