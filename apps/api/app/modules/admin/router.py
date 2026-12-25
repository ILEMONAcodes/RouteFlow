from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.admin.schemas import (
    AdminCancelRequest,
    AdminDeliveryDetail,
    AdminOverview,
    CourierActionRequest,
    CourierDetail,
    CourierListItem,
    DeliveryListItem,
    DocumentReviewRequest,
    IncidentAlertListItem,
    PriceRuleAdminResponse,
)
from app.modules.admin.service import AdminError, AdminService
from app.modules.couriers.schemas import CourierDocumentResponse
from app.modules.deliveries.service import DeliveryError
from app.modules.payments.paystack import PaymentError
from app.modules.payments.router import get_payment_service
from app.modules.payments.schemas import (
    AdminPaymentResponse,
    ManualRemittanceRequest,
    ManualRemittanceResponse,
    PayoutResponse,
    PayoutReviewRequest,
)
from app.modules.payments.service import PaymentService
from app.modules.pricing.schemas import PriceRuleUpdate
from app.modules.pricing.service import PricingService

router = APIRouter(prefix="/admin", tags=["admin"])


def get_admin_service(db: AsyncSession = Depends(get_db)) -> AdminService:
    return AdminService(db)


def require_admin(token_data=Depends(get_current_user_token)):
    if token_data.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This dashboard is for RouteFlow admin accounts.",
        )
    return token_data


def _raise(error: Exception) -> None:
    if isinstance(error, AdminError | DeliveryError | PaymentError):
        raise HTTPException(
            status_code=error.status_code, detail=str(error)
        ) from error
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
    ) from error


@router.get("/overview", response_model=AdminOverview)
async def overview(
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    return await service.overview()


@router.get("/couriers", response_model=list[CourierListItem])
async def list_couriers(
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.list_couriers(status_filter, search, limit, offset)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.get("/couriers/{courier_id}", response_model=CourierDetail)
async def get_courier(
    courier_id: UUID,
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.get_courier(courier_id)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.post("/couriers/{courier_id}/approve", response_model=CourierDetail)
async def approve_courier(
    courier_id: UUID,
    admin=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.approve_courier(admin.sub, courier_id)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.post("/couriers/{courier_id}/reject", response_model=CourierDetail)
async def reject_courier(
    courier_id: UUID,
    data: CourierActionRequest,
    admin=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.reject_courier(admin.sub, courier_id, data)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.post("/couriers/{courier_id}/suspend", response_model=CourierDetail)
async def suspend_courier(
    courier_id: UUID,
    data: CourierActionRequest,
    admin=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.suspend_courier(admin.sub, courier_id, data)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.post("/couriers/{courier_id}/reinstate", response_model=CourierDetail)
async def reinstate_courier(
    courier_id: UUID,
    admin=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.reinstate_courier(admin.sub, courier_id)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.put(
    "/couriers/documents/{document_id}", response_model=CourierDocumentResponse
)
async def review_document(
    document_id: UUID,
    data: DocumentReviewRequest,
    admin=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.review_document(admin.sub, document_id, data)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.get("/deliveries", response_model=list[DeliveryListItem])
async def list_deliveries(
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.list_deliveries(status_filter, search, limit, offset)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.get("/deliveries/{delivery_id}", response_model=AdminDeliveryDetail)
async def get_delivery(
    delivery_id: UUID,
    admin=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.get_delivery_detail(admin.sub, delivery_id)
    except (AdminError, DeliveryError, ValueError) as error:
        _raise(error)


@router.post(
    "/deliveries/{delivery_id}/cancel", response_model=AdminDeliveryDetail
)
async def cancel_delivery(
    delivery_id: UUID,
    data: AdminCancelRequest,
    admin=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.cancel_delivery(admin.sub, delivery_id, data.reason)
    except (AdminError, DeliveryError, ValueError) as error:
        _raise(error)


@router.get("/payments", response_model=list[AdminPaymentResponse])
async def list_payments(
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=200),
    _=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Payments for ops, e.g. ?status=refund_pending for the refund queue."""
    try:
        return await service.list_admin_payments(status_filter, limit)
    except PaymentError as error:
        _raise(error)


@router.post(
    "/payments/{payment_id}/retry-refund", response_model=AdminPaymentResponse
)
async def retry_refund(
    payment_id: UUID,
    admin=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Ask Paystack again for a pending refund. Safe to repeat."""
    try:
        return await service.retry_refund(payment_id, admin.sub)
    except PaymentError as error:
        _raise(error)


@router.get("/payouts", response_model=list[PayoutResponse])
async def list_payouts(
    status_filter: str | None = Query(None, alias="status"),
    _=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Payout requests awaiting manual bank transfer by ops."""
    try:
        return await service.list_payouts(status_filter)
    except PaymentError as error:
        _raise(error)


@router.post("/payouts/{payout_id}/approve", response_model=PayoutResponse)
async def approve_payout(
    payout_id: UUID,
    data: PayoutReviewRequest,
    admin=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Mark paid after ops make the manual bank transfer."""
    try:
        return await service.review_payout(
            payout_id, admin.sub, approve=True, note=data.note
        )
    except (PaymentError, ValueError) as error:
        _raise(error)


@router.post("/payouts/{payout_id}/reject", response_model=PayoutResponse)
async def reject_payout(
    payout_id: UUID,
    data: PayoutReviewRequest,
    admin=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Reject and reverse the payout hold back to the rider wallet."""
    try:
        return await service.review_payout(
            payout_id, admin.sub, approve=False, note=data.note
        )
    except (PaymentError, ValueError) as error:
        _raise(error)


@router.post("/remittances", response_model=ManualRemittanceResponse)
async def record_manual_remittance(
    data: ManualRemittanceRequest,
    admin=Depends(require_admin),
    service: PaymentService = Depends(get_payment_service),
):
    """Record cash a rider handed to the office. Reference is idempotent."""
    try:
        return await service.record_manual_remittance(admin.sub, data)
    except PaymentError as error:
        _raise(error)


@router.get("/incidents", response_model=list[IncidentAlertListItem])
async def list_incident_alerts(
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    try:
        return await service.list_incident_alerts(status_filter, limit, offset)
    except (AdminError, ValueError) as error:
        _raise(error)


@router.get("/price-rules", response_model=list[PriceRuleAdminResponse])
async def get_price_rules(
    _=Depends(require_admin),
    service: AdminService = Depends(get_admin_service),
):
    """Effective bike/car/van rules; placeholder defaults are flagged."""
    return await service.get_price_rules()


@router.put("/price-rules/{vehicle_type}", response_model=PriceRuleAdminResponse)
async def update_price_rule(
    vehicle_type: str,
    data: PriceRuleUpdate,
    admin=Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Create-or-update a vehicle price rule (owner sets real rates)."""
    try:
        return await PricingService(db).update_price_rule(
            vehicle_type, data, admin_id=admin.sub
        )
    except ValueError as error:
        _raise(error)
