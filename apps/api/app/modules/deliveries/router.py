from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.deliveries.schemas import (
    AvailableDeliveryResponse,
    CancelDeliveryRequest,
    CodeVerifyRequest,
    DeliverRequest,
    DeliveryCreate,
    DeliveryResponse,
    FailDeliveryRequest,
)
from app.modules.deliveries.service import (
    MAX_PHOTO_BYTES,
    DeliveryError,
    DeliveryService,
    PhotoData,
)
from app.modules.payments.paystack import PaymentError

router = APIRouter(prefix="/deliveries", tags=["deliveries"])


def get_delivery_service(db: AsyncSession = Depends(get_db)) -> DeliveryService:
    return DeliveryService(db)


def _require_role(token_data, role: str) -> None:
    if token_data.role != role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Sign in as a customer to book a delivery."
                if role == "customer"
                else "Sign in as a rider to see delivery requests."
            ),
        )


def _http_error(error: Exception) -> HTTPException:
    if isinstance(error, DeliveryError | PaymentError):
        return HTTPException(status_code=error.status_code, detail=str(error))
    # Pricing/service-area validation raises plain ValueError with a
    # customer-ready message (for example the FCT boundary message).
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))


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
        raise _http_error(e) from e


# Registered before /{delivery_id} so "available" and "mine" are not
# parsed as delivery ids.
@router.get("/available", response_model=list[AvailableDeliveryResponse])
async def list_available_deliveries(
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    _require_role(token_data, "courier")
    try:
        return await service.list_available_deliveries(token_data.sub)
    except ValueError as e:
        raise _http_error(e) from e


@router.get("/mine/active", response_model=DeliveryResponse | None)
async def get_my_active_delivery(
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    """The caller's active delivery, or JSON null when there is none."""
    try:
        return await service.get_my_active_delivery(token_data.sub, token_data.role)
    except ValueError as e:
        raise _http_error(e) from e


@router.get("/{delivery_id}", response_model=DeliveryResponse)
async def get_delivery(
    delivery_id: UUID,
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    try:
        return await service.get_delivery(delivery_id, token_data.sub, token_data.role)
    except ValueError as e:
        raise _http_error(e) from e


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
        raise _http_error(e) from e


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
        raise _http_error(e) from e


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
        raise _http_error(e) from e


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
        raise _http_error(e) from e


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
        raise _http_error(e) from e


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
        raise _http_error(e) from e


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
        raise _http_error(e) from e


@router.post("/{delivery_id}/photos", response_model=DeliveryResponse)
async def upload_delivery_photo(
    delivery_id: UUID,
    kind: str = Form(...),
    file: UploadFile = File(...),
    token_data=Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
):
    """Upload a parcel (customer), pickup, or proof (rider) photo.

    Pickup and proof photos are required gates: the rider cannot confirm
    pickup or complete delivery until the matching photo is uploaded.
    """
    # Read one byte past the limit so oversize is a plain 400 from the
    # service, not a memory problem here.
    data = await file.read(MAX_PHOTO_BYTES + 1)
    try:
        return await service.upload_photo(
            delivery_id,
            token_data.sub,
            token_data.role,
            kind,
            PhotoData(data, file.content_type),
        )
    except ValueError as e:
        raise _http_error(e) from e
