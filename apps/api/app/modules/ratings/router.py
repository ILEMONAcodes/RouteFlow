from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.ratings.schemas import RatingCreate, RatingResponse
from app.modules.ratings.service import RatingService

router = APIRouter(prefix="/ratings", tags=["ratings"])


def get_rating_service(db: AsyncSession = Depends(get_db)) -> RatingService:
    return RatingService(db)


@router.post("/trips/{trip_id}", response_model=RatingResponse, status_code=status.HTTP_201_CREATED)
async def rate_trip(
    trip_id: str,
    data: RatingCreate,
    token_data=Depends(get_current_user_token),
    service: RatingService = Depends(get_rating_service),
):
    try:
        return await service.create_rating(token_data.sub, token_data.role, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/trips/{trip_id}", response_model=RatingResponse | None)
async def get_trip_rating(
    trip_id: str,
    token_data=Depends(get_current_user_token),
    service: RatingService = Depends(get_rating_service),
):
    try:
        return await service.get_trip_rating(token_data.sub, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))