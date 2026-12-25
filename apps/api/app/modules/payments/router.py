
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token
from app.modules.payments.paystack import PaymentError
from app.modules.payments.schemas import (
    PaymentInitializeRequest,
    PaymentInitializeResponse,
    PaymentVerifyResponse,
    PayoutCreateRequest,
    PayoutResponse,
    RemittanceInitializeRequest,
    WalletEntryResponse,
    WalletResponse,
)
from app.modules.payments.service import PaymentService

router = APIRouter(prefix="/payments", tags=["payments"])


def get_payment_service(db: AsyncSession = Depends(get_db)) -> PaymentService:
    return PaymentService(db)


def _raise(error: PaymentError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=str(error))


@router.post("/initialize", response_model=PaymentInitializeResponse)
async def initialize_payment(
    data: PaymentInitializeRequest,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    token_data=Depends(get_current_user_token),
    service: PaymentService = Depends(get_payment_service),
):
    if token_data.role != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Customer access required"
        )
    try:
        return await service.initialize_payment(
            token_data.sub, data, idempotency_key
        )
    except PaymentError as e:
        raise _raise(e) from e


@router.post("/remittance/initialize", response_model=PaymentInitializeResponse)
async def initialize_remittance(
    data: RemittanceInitializeRequest,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    token_data=Depends(get_current_user_token),
    service: PaymentService = Depends(get_payment_service),
):
    if token_data.role != "courier":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required"
        )
    try:
        return await service.initialize_remittance(
            token_data.sub, data, idempotency_key
        )
    except PaymentError as e:
        raise _raise(e) from e


@router.get("/verify/{reference}", response_model=PaymentVerifyResponse)
async def verify_payment(
    reference: str,
    token_data=Depends(get_current_user_token),
    service: PaymentService = Depends(get_payment_service),
):
    try:
        return await service.verify_payment(
            reference, token_data.sub, token_data.role
        )
    except PaymentError as e:
        raise _raise(e) from e


@router.get("/wallet", response_model=WalletResponse)
async def get_wallet(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    token_data=Depends(get_current_user_token),
    service: PaymentService = Depends(get_payment_service),
):
    return await service.wallet(token_data.sub, limit=limit, offset=offset)


@router.get("/wallet/entries", response_model=list[WalletEntryResponse])
async def get_wallet_entries(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    token_data=Depends(get_current_user_token),
    service: PaymentService = Depends(get_payment_service),
):
    wallet = await service.wallet(token_data.sub, limit=limit, offset=offset)
    return wallet.entries


@router.post(
    "/payouts", response_model=PayoutResponse, status_code=status.HTTP_201_CREATED
)
async def request_payout(
    data: PayoutCreateRequest,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    token_data=Depends(get_current_user_token),
    service: PaymentService = Depends(get_payment_service),
):
    if token_data.role != "courier":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required"
        )
    try:
        return await service.request_payout(token_data.sub, data, idempotency_key)
    except PaymentError as e:
        raise _raise(e) from e


@router.get("/payouts", response_model=list[PayoutResponse])
async def list_my_payouts(
    token_data=Depends(get_current_user_token),
    service: PaymentService = Depends(get_payment_service),
):
    if token_data.role != "courier":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Rider access required"
        )
    return await service.list_my_payouts(token_data.sub)


@router.post("/webhooks/paystack")
async def paystack_webhook(
    request: Request,
    x_paystack_signature: str | None = Header(None),
    service: PaymentService = Depends(get_payment_service),
):
    # Paystack signs the raw body; never re-serialize parsed JSON here.
    raw_body = await request.body()
    try:
        await service.handle_webhook(raw_body, x_paystack_signature)
    except PaymentError as e:
        raise _raise(e) from e
    return {"status": "ok"}
