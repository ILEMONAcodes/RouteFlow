from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.pricing.schemas import (
    FareRuleCreate,
    FareRuleResponse,
    FareRuleUpdate,
    QuoteRequest,
    QuoteResponse,
)
from app.modules.pricing.service import PricingService

router = APIRouter(prefix="/pricing", tags=["pricing"])


def get_pricing_service(db: AsyncSession = Depends(get_db)) -> PricingService:
    return PricingService(db)


@router.post("/quotes", response_model=QuoteResponse)
async def get_quote(
    data: QuoteRequest,
    service: PricingService = Depends(get_pricing_service),
):
    try:
        return await service.get_quote(data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/fare-rules", response_model=list[FareRuleResponse])
async def get_fare_rules(
    token_data=Depends(get_current_user_token),
    service: PricingService = Depends(get_pricing_service),
):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return await service.get_fare_rules()


@router.post("/fare-rules", response_model=FareRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_fare_rule(
    data: FareRuleCreate,
    token_data=Depends(get_current_user_token),
    service: PricingService = Depends(get_pricing_service),
):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    try:
        return await service.create_fare_rule(data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.put("/fare-rules/{category}", response_model=FareRuleResponse)
async def update_fare_rule(
    category: str,
    data: FareRuleUpdate,
    token_data=Depends(get_current_user_token),
    service: PricingService = Depends(get_pricing_service),
):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    try:
        return await service.update_fare_rule(category, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))