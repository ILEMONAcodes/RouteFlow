from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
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
from app.modules.drivers.service import DriverService

router = APIRouter(prefix="/drivers", tags=["drivers"])


def get_driver_service(db: AsyncSession = Depends(get_db)) -> DriverService:
    return DriverService(db)


@router.post("/onboard", response_model=DriverProfileResponse, status_code=status.HTTP_201_CREATED)
async def onboard_driver(
    data: DriverOnboardingRequest,
    token_data=Depends(get_current_user_token),
    service: DriverService = Depends(get_driver_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.onboard_driver(token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/me", response_model=DriverProfileResponse)
async def get_profile(
    token_data=Depends(get_current_user_token),
    service: DriverService = Depends(get_driver_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    return await service.get_profile(token_data.sub)


@router.post("/documents", response_model=DriverDocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    data: DriverDocumentUpload,
    token_data=Depends(get_current_user_token),
    service: DriverService = Depends(get_driver_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.upload_document(token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.put("/availability", response_model=DriverProfileResponse)
async def update_availability(
    data: AvailabilityUpdate,
    token_data=Depends(get_current_user_token),
    service: DriverService = Depends(get_driver_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.update_availability(token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/earnings", response_model=EarningsResponse)
async def get_earnings(
    token_data=Depends(get_current_user_token),
    service: DriverService = Depends(get_driver_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    return await service.get_earnings(token_data.sub)