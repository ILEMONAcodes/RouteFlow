from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.pricing.schemas import (
    PriceRuleCreate,
    PriceRuleResponse,
    PriceRuleUpdate,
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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
        ) from None


@router.get("/price-rules", response_model=list[PriceRuleResponse])
async def get_price_rules(
    token_data=Depends(get_current_user_token),
    service: PricingService = Depends(get_pricing_service),
):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return await service.get_price_rules()


@router.post("/price-rules", response_model=PriceRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_price_rule(
    data: PriceRuleCreate,
    token_data=Depends(get_current_user_token),
    service: PricingService = Depends(get_pricing_service),
):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    try:
        return await service.create_price_rule(data, admin_id=token_data.sub)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
        ) from None


@router.put("/price-rules/{vehicle_type}", response_model=PriceRuleResponse)
async def update_price_rule(
    vehicle_type: str,
    data: PriceRuleUpdate,
    token_data=Depends(get_current_user_token),
    service: PricingService = Depends(get_pricing_service),
):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    try:
        return await service.update_price_rule(vehicle_type, data, admin_id=token_data.sub)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)
        ) from None