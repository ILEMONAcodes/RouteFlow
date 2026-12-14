from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.offers.schemas import OfferCreate, OfferResponse, OfferAcceptRequest
from app.modules.offers.service import OfferService

router = APIRouter(prefix="/offers", tags=["offers"])


def get_offer_service(db: AsyncSession = Depends(get_db)) -> OfferService:
    return OfferService(db)


@router.post("/trips/{trip_id}", response_model=OfferResponse, status_code=status.HTTP_201_CREATED)
async def create_offer(
    trip_id: str,
    data: OfferCreate,
    token_data=Depends(get_current_user_token),
    service: OfferService = Depends(get_offer_service),
):
    if token_data.role != "driver":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    try:
        return await service.create_offer(token_data.sub, token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{offer_id}/accept", response_model=OfferResponse)
async def accept_offer(
    offer_id: str,
    token_data=Depends(get_current_user_token),
    service: OfferService = Depends(get_offer_service),
):
    if token_data.role != "rider":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required")
    try:
        return await service.accept_offer(token_data.sub, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/trips/{trip_id}", response_model=list[OfferResponse])
async def get_trip_offers(
    trip_id: str,
    token_data=Depends(get_current_user_token),
    service: OfferService = Depends(get_offer_service),
):
    if token_data.role != "rider":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required")
    try:
        return await service.get_offers_for_trip(token_data.sub, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))