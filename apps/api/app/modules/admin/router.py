from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.admin.schemas import (
    DriverListItem,
    DocumentReviewRequest,
    TripListItem,
    PayoutRequest,
    PayoutResponse,
    SOSAlertListItem,
    FareRuleAdminResponse,
)
from app.modules.admin.service import AdminService

router = APIRouter(prefix="/admin", tags=["admin"])


def get_admin_service(db: AsyncSession = Depends(get_db)) -> AdminService:
    return AdminService(db)


def require_admin(token_data=Depends(get_current_user_token)):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return token_data


@router.get("/drivers", response_model=list[DriverListItem])
async def list_drivers(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.list_drivers(status, limit, offset)


@router.put("/drivers/documents/{document_id}")
async def review_document(
    document_id: str,
    data: DocumentReviewRequest,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.review_document(document_id, data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/trips", response_model=list[TripListItem])
async def list_trips(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.list_trips(status, limit, offset)


@router.post("/payouts", response_model=PayoutResponse)
async def process_payout(
    data: PayoutRequest,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.process_payout(data)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/sos", response_model=list[SOSAlertListItem])
async def list_sos_alerts(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.list_sos_alerts(status, limit, offset)


@router.get("/fare-rules", response_model=list[FareRuleAdminResponse])
async def get_fare_rules(
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.get_fare_rules()