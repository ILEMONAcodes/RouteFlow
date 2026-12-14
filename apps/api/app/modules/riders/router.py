from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.riders.schemas import RiderProfileUpdate, RiderProfileResponse, TripHistoryItem
from app.modules.riders.service import RiderService

router = APIRouter(prefix="/riders", tags=["riders"])


def get_rider_service(db: AsyncSession = Depends(get_db)) -> RiderService:
    return RiderService(db)


@router.get("/me", response_model=RiderProfileResponse)
async def get_profile(
    token_data=Depends(get_current_user_token),
    service: RiderService = Depends(get_rider_service),
):
    if token_data.role != "rider":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required")
    return await service.get_profile(token_data.sub)


@router.put("/me", response_model=RiderProfileResponse)
async def update_profile(
    data: RiderProfileUpdate,
    token_data=Depends(get_current_user_token),
    service: RiderService = Depends(get_rider_service),
):
    if token_data.role != "rider":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required")
    return await service.update_profile(token_data.sub, data)


@router.get("/me/trips", response_model=list[TripHistoryItem])
async def get_trip_history(
    limit: int = 20,
    offset: int = 0,
    token_data=Depends(get_current_user_token),
    service: RiderService = Depends(get_rider_service),
):
    if token_data.role != "rider":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required")
    return await service.get_trip_history(token_data.sub, limit, offset)