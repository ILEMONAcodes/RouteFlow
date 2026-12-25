from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.couriers.schemas import (
    AvailabilityUpdate,
    CourierDocumentResponse,
    CourierDocumentUpload,
    CourierOnboardingRequest,
    CourierProfileResponse,
    EarningsResponse,
)
from app.modules.couriers.service import CourierService
from app.modules.live.schemas import LocationUpdate, LocationUpdateResponse
from app.modules.payments.paystack import PaymentError
from app.modules.live.service import CourierLocationService, LiveError

router = APIRouter(prefix="/couriers", tags=["couriers"])


def get_courier_service(db: AsyncSession = Depends(get_db)) -> CourierService:
    return CourierService(db)


@router.post("/onboard", response_model=CourierProfileResponse, status_code=status.HTTP_201_CREATED)
async def onboard_courier(
    data: CourierOnboardingRequest,
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.onboard_courier(token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.get("/me", response_model=CourierProfileResponse)
async def get_profile(
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.get_profile(token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.post("/documents", response_model=CourierDocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    data: CourierDocumentUpload,
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.upload_document(token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.put("/availability", response_model=CourierProfileResponse)
async def update_availability(
    data: AvailabilityUpdate,
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.update_availability(token_data.sub, data)
    except PaymentError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.get("/earnings", response_model=EarningsResponse)
async def get_earnings(
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.get_earnings(token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.post("/location", response_model=LocationUpdateResponse)
async def update_location(
    data: LocationUpdate,
    token_data=Depends(get_current_user_token),
    db: AsyncSession = Depends(get_db),
):
    """REST fallback for live location when the WebSocket is down.

    Same validation, throttle, and publish path as the socket message.
    """
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await CourierLocationService(db).update_location(token_data.sub, data)
    except LiveError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e
