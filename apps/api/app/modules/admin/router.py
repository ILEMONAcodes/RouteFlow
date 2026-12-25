from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.admin.schemas import (
    CourierListItem,
    DeliveryListItem,
    DocumentReviewRequest,
    IncidentAlertListItem,
    PriceRuleAdminResponse,
)
from app.modules.admin.service import AdminService
from app.modules.payments.paystack import PaymentError
from app.modules.payments.router import get_payment_service
from app.modules.payments.schemas import (
    ManualRemittanceRequest,
    ManualRemittanceResponse,
    PayoutResponse,
    PayoutReviewRequest,
)
from app.modules.payments.service import PaymentService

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


@router.get("/payouts", response_model=list[PayoutResponse])
async def list_payouts(
    status: str | None = None,
    _=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Payout requests awaiting manual bank transfer by ops."""
    try:
        return await service.list_payouts(status)
    except PaymentError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e


@router.post("/payouts/{payout_id}/approve", response_model=PayoutResponse)
async def approve_payout(
    payout_id: str,
    data: PayoutReviewRequest,
    admin=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Mark paid after ops make the manual bank transfer."""
    try:
        return await service.review_payout(
            UUID(payout_id), admin.sub, approve=True, note=data.note
        )
    except (PaymentError, ValueError) as e:
        code = e.status_code if isinstance(e, PaymentError) else 400
        raise HTTPException(status_code=code, detail=str(e)) from e


@router.post("/payouts/{payout_id}/reject", response_model=PayoutResponse)
async def reject_payout(
    payout_id: str,
    data: PayoutReviewRequest,
    admin=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Reject and reverse the payout hold back to the rider wallet."""
    try:
        return await service.review_payout(
            UUID(payout_id), admin.sub, approve=False, note=data.note
        )
    except (PaymentError, ValueError) as e:
        code = e.status_code if isinstance(e, PaymentError) else 400
        raise HTTPException(status_code=code, detail=str(e)) from e


@router.post("/remittances", response_model=ManualRemittanceResponse)
async def record_manual_remittance(
    data: ManualRemittanceRequest,
    admin=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Record cash a rider handed to the office. Reference is idempotent."""
    try:
        return await service.record_manual_remittance(admin.sub, data)
    except PaymentError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e)) from e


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