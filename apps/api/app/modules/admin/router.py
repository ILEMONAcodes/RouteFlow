from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.admin.schemas import (
    CourierListItem,
    DeliveryListItem,
    DocumentReviewRequest,
    IncidentAlertListItem,
    PayoutRequest,
    PayoutResponse,
    PriceRuleAdminResponse,
)
from app.modules.admin.service import AdminService

router = APIRouter(prefix="/admin", tags=["admin"])


def get_admin_service(db: AsyncSession = Depends(get_db)) -> AdminService:
    return AdminService(db)


def require_admin(token_data=Depends(get_current_user_token)):
    if token_data.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return token_data


@router.get("/couriers", response_model=list[CourierListItem])
async def list_couriers(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.list_couriers(status, limit, offset)


@router.put("/couriers/documents/{document_id}")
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


@router.get("/deliveries", response_model=list[DeliveryListItem])
async def list_deliveries(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.list_deliveries(status, limit, offset)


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


@router.get("/incidents", response_model=list[IncidentAlertListItem])
async def list_incident_alerts(
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.list_incident_alerts(status, limit, offset)


@router.get("/price-rules", response_model=list[PriceRuleAdminResponse])
async def get_price_rules(
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.get_price_rules()