from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.customers.schemas import (
    CustomerProfileResponse,
    CustomerProfileUpdate,
    DeliveryHistoryItem,
)
from app.modules.customers.service import CustomerService

router = APIRouter(prefix="/customers", tags=["customers"])


def get_customer_service(db: AsyncSession = Depends(get_db)) -> CustomerService:
    return CustomerService(db)


@router.get("/me", response_model=CustomerProfileResponse)
async def get_profile(
    token_data=Depends(get_current_user_token),
    service: CustomerService = Depends(get_customer_service),
):
    if token_data.role != "customer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer access required")
    try:
        return await service.get_profile(token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.put("/me", response_model=CustomerProfileResponse)
async def update_profile(
    data: CustomerProfileUpdate,
    token_data=Depends(get_current_user_token),
    service: CustomerService = Depends(get_customer_service),
):
    if token_data.role != "customer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer access required")
    try:
        return await service.update_profile(token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.get("/me/deliveries", response_model=list[DeliveryHistoryItem])
async def get_delivery_history(
    limit: int = 20,
    offset: int = 0,
    token_data=Depends(get_current_user_token),
    service: CustomerService = Depends(get_customer_service),
):
    if token_data.role != "customer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer access required")
    return await service.get_delivery_history(token_data.sub, limit, offset)