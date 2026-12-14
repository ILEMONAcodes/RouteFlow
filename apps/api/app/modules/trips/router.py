from fastapi import APIRouter, Depends, HTTPException, status, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.trips.schemas import TripCreate, TripResponse, CancelTripRequest, PinVerifyRequest
from app.modules.trips.service import TripService

router = APIRouter(prefix="/trips", tags=["trips"])


def get_trip_service(db: AsyncSession = Depends(get_db)) -> TripService:
    return TripService(db)


@router.post("", response_model=TripResponse, status_code=status.HTTP_201_CREATED)
async def create_trip(
    data: TripCreate,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    if token_data.role != "rider":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required")
    try:
        return await service.create_trip(token_data.sub, data, idempotency_key)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/{trip_id}", response_model=TripResponse)
async def get_trip(
    trip_id: str,
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    try:
        return await service.get_trip(token_data.sub, token_data.role, token_data.role)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.post("/{trip_id}/cancel", response_model=TripResponse)
async def cancel_trip(
    trip_id: str,
    data: CancelTripRequest,
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    try:
        return await service.cancel_trip(token_data.sub, token_data.role, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{trip_id}/accept", response_model=TripResponse)
async def accept_trip(
    trip_id: str,
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.accept_trip(token_data.sub, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{trip_id}/arrive", response_model=TripResponse)
async def arrive_trip(
    trip_id: str,
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.arrive_trip(token_data.sub, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{trip_id}/start", response_model=TripResponse)
async def start_trip(
    trip_id: str,
    data: PinVerifyRequest,
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.start_trip(token_data.sub, token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{trip_id}/complete", response_model=TripResponse)
async def complete_trip(
    trip_id: str,
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.complete_trip(token_data.sub, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{trip_id}/verify-pin", response_model=TripResponse)
async def verify_pin(
    trip_id: str,
    data: PinVerifyRequest,
    token_data=Depends(get_current_user_token),
    service: TripService = Depends(get_trip_service),
):
    if token_data.role != "rider":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required")
    try:
        return await service.verify_pin(token_data.sub, token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))