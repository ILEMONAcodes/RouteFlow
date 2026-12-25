from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.deliveries.schemas import (
    CancelDeliveryRequest,
    CodeVerifyRequest,
    DeliverRequest,
    DeliveryCreate,
    DeliveryResponse,
    FailDeliveryRequest,
)
from app.modules.deliveries.service import DeliveryService

router = APIRouter(prefix="/deliveries", tags=["deliveries"])


def get_delivery_service(db: AsyncSession = Depends(get_db)) -> DeliveryService:
    return DeliveryService(db)


def _require_role(token_data, role: str) -> None:
    if token_data.role != role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=f"{role.capitalize()} access required"
        )


@router.post("", response_model=DeliveryResponse, status_code=status.HTTP_201_CREATED)
async def create_delivery(
    data: DeliveryCreate,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "customer")
    try:
        return await service.create_delivery(token_data.sub, data, idempotency_key)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.get("/{delivery_id}", response_model=DeliveryResponse)
async def get_delivery(
    delivery_id: UUID,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    try:
        return await service.get_delivery(delivery_id, token_data.sub, token_data.role)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.post("/{delivery_id}/cancel", response_model=DeliveryResponse)
async def cancel_delivery(
    delivery_id: UUID,
    data: CancelDeliveryRequest,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    try:
        return await service.cancel_delivery(delivery_id, token_data.sub, token_data.role, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/{delivery_id}/accept", response_model=DeliveryResponse)
async def accept_delivery(
    delivery_id: UUID,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "courier")
    try:
        return await service.accept_delivery(delivery_id, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/{delivery_id}/arrive", response_model=DeliveryResponse)
async def arrive_at_pickup(
    delivery_id: UUID,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "courier")
    try:
        return await service.arrive_at_pickup(delivery_id, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/{delivery_id}/pickup", response_model=DeliveryResponse)
async def pickup_delivery(
    delivery_id: UUID,
    data: CodeVerifyRequest,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "courier")
    try:
        return await service.pickup_delivery(delivery_id, token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/{delivery_id}/in-transit", response_model=DeliveryResponse)
async def start_transit(
    delivery_id: UUID,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "courier")
    try:
        return await service.start_transit(delivery_id, token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/{delivery_id}/complete", response_model=DeliveryResponse)
async def complete_delivery(
    delivery_id: UUID,
    data: DeliverRequest,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "courier")
    try:
        return await service.complete_delivery(delivery_id, token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post("/{delivery_id}/fail", response_model=DeliveryResponse)
async def fail_delivery(
    delivery_id: UUID,
    data: FailDeliveryRequest,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "courier")
    try:
        return await service.fail_delivery(delivery_id, token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
