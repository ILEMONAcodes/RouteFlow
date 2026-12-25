from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.couriers.documents import MAX_DOCUMENT_BYTES, DocumentError
from app.modules.couriers.schemas import (
    AvailabilityUpdate,
    CourierDocumentResponse,
    CourierOnboardingRequest,
    CourierProfileResponse,
    EarningsResponse,
)
from app.modules.couriers.service import CourierService
from app.modules.live.schemas import LocationUpdate, LocationUpdateResponse
from app.modules.live.service import CourierLocationService, LiveError
from app.modules.payments.paystack import PaymentError

router = APIRouter(prefix="/couriers", tags=["couriers"])


def get_courier_service(db: AsyncSession = Depends(get_db)) -> CourierService:
    return CourierService(db)


@router.post("/onboard", response_model=CourierProfileResponse, status_code=status.HTTP_201_CREATED)
async def onboard_courier(
    data: CourierOnboardingRequest,
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.onboard_courier(token_data.sub, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.get("/me", response_model=CourierProfileResponse)
async def get_profile(
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.get_profile(token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.get("/me/documents", response_model=list[CourierDocumentResponse])
async def list_documents(
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.list_documents(token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.post(
    "/documents",
    response_model=CourierDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    document_type: str = Form(...),
    expiry_date: date | None = Form(None),
    file: UploadFile = File(...),
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    """Multipart document upload. The file is validated by magic bytes
    and stored under a server-generated private key; no client path or
    filename is trusted."""
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    # Read one byte past the limit so oversize files are rejected plainly
    # without loading an unbounded upload into memory.
    data = await file.read(MAX_DOCUMENT_BYTES + 1)
    try:
        return await service.upload_document(
            token_data.sub, document_type, expiry_date, data, file.content_type
        )
    except DocumentError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.put("/availability", response_model=CourierProfileResponse)
async def update_availability(
    data: AvailabilityUpdate,
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.update_availability(token_data.sub, data)
    except PaymentError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.get("/earnings", response_model=EarningsResponse)
async def get_earnings(
    token_data=Depends(get_current_user_token),
    service: CourierService = Depends(get_courier_service),
):
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await service.get_earnings(token_data.sub)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e)) from e


@router.post("/location", response_model=LocationUpdateResponse)
async def update_location(
    data: LocationUpdate,
    token_data=Depends(get_current_user_token),
    db: AsyncSession = Depends(get_db),
):
    """REST fallback for live location when the WebSocket is down.

    Same validation, throttle, and publish path as the socket message.
    """
    if token_data.role != "courier":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Courier access required")
    try:
        return await CourierLocationService(db).update_location(token_data.sub, data)
    except LiveError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e
