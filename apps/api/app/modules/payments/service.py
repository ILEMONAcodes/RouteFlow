"""Payments, COD settlement, wallet, remittance, and payouts.

Money model (see money.py): T = fee total, C = commission on the
estimate excluding service fee, E = T - C courier earning, G = goods
cash collected for the sender/shop on COD jobs.

- Card/transfer: Paystack collects T from the sender. The courier is
  credited +E only when the delivery completes — never at payment time,
  and unpaid card deliveries are invisible/unacceptable to riders.
- COD: on completion the ledger gets +E and -(T+G), net -(C+G), which
  is exactly what the rider owes. Remittance (Paystack or manual cash
  recorded by admin) credits it back. Positive balance is withdrawable
  via a payout request (manual bank transfer by ops in v1).
- Every ledger reference is deterministic and unique, so webhook +
  verify + double-complete replays cannot double-credit.
"""

import hashlib
import json
import secrets
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import add_audit
from app.core.config import Settings, get_settings
from app.models import (
    Delivery,
    DeliveryStatus,
    LedgerEntry,
    Payment,
    PaymentMethod,
    PaymentProvider,
    PaymentPurpose,
    PaymentStatus,
    Payout,
    PayoutStatus,
    User,
    UserRole,
    WhoPays,
)
from app.modules.auth.phone import normalize_phone
from app.modules.payments.ledger import LedgerLine, LedgerWriter
from app.modules.payments.money import (
    format_naira,
    payment_status_for,
    settlement_for,
)
from app.modules.payments.paystack import (
    HttpPaystackClient,
    PaymentConflictError,
    PaymentError,
    PaymentForbiddenError,
    PaymentNotFoundError,
    PaystackClient,
    verify_webhook_signature,
)
from app.modules.payments.schemas import (
    AdminPaymentResponse,
    ManualRemittanceRequest,
    ManualRemittanceResponse,
    PaymentInitializeRequest,
    PaymentInitializeResponse,
    PaymentVerifyResponse,
    PayoutCreateRequest,
    PayoutResponse,
    RemittanceInitializeRequest,
    WalletEntryResponse,
    WalletPaymentResponse,
    WalletResponse,
)

CARD_UNAVAILABLE = (
    "Card payment is not ready yet. Choose cash on delivery for now."
)
REMITTANCE_UNAVAILABLE = (
    "Online remittance is not ready yet. Pay cash to the office and ask "
    "them to record it, or try again later."
)

ENTRY_LABELS = {
    "delivery_earning": "Delivery earning",
    "cash_collected": "Cash collected",
    "remittance": "Remittance",
    "manual_remittance": "Cash remittance recorded",
    "payout_hold": "Payout requested",
    "payout_reversal": "Payout returned",
    "refund_reversal": "Refund reversal",
}


class PaymentService:
    def __init__(
        self,
        db: AsyncSession,
        paystack: PaystackClient | None = None,
        settings: Settings | None = None,
    ):
        self.db = db
        self.settings = settings or get_settings()
        self.paystack = paystack or HttpPaystackClient(self.settings)
        self.ledger = LedgerWriter(db)

    # -- lookups ---------------------------------------------------------

    async def payments_for_delivery(self, delivery_id: UUID) -> list[Payment]:
        result = await self.db.execute(
            select(Payment)
            .where(Payment.delivery_id == delivery_id)
            .order_by(Payment.created_at.asc())
        )
        return list(result.scalars().all())

    async def _payment_by_reference(self, reference: str) -> Payment | None:
        result = await self.db.execute(
            select(Payment).where(Payment.reference == reference)
        )
        return result.scalars().first()

    @staticmethod
    def _successful(payments: list[Payment]) -> Payment | None:
        for payment in payments:
            if payment.status == PaymentStatus.SUCCESS:
                return payment
        return None

    async def delivery_payment_status(self, delivery: Delivery) -> str:
        return payment_status_for(
            delivery, await self.payments_for_delivery(delivery.id)
        )

    async def assert_delivery_paid_for_accept(self, delivery: Delivery) -> None:
        """Unpaid card/transfer jobs are not rider work yet."""
        if delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY:
            return
        payments = await self.payments_for_delivery(delivery.id)
        if self._successful(payments) is None:
            raise PaymentConflictError(
                "This delivery is waiting for the customer to pay, "
                "so it cannot be accepted yet."
            )

    async def is_delivery_paid(self, delivery: Delivery) -> bool:
        if delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY:
            return True
        return (
            self._successful(await self.payments_for_delivery(delivery.id))
            is not None
        )

    # -- initialize --------------------------------------------------------

    def _callback_url(self) -> str:
        base = (self.settings.public_web_url or "http://localhost:3000").rstrip("/")
        return f"{base}/payment/callback"

    async def _email_for(self, user: User, provided: str | None) -> str:
        email = (provided or user.email or "").strip()
        if not email:
            raise PaymentError(
                "Add an email address for the payment receipt, then try again."
            )
        if provided and not user.email:
            # Remember it so the customer is not asked every time.
            user.email = email
        return email

    @staticmethod
    def _initialize_response(payment: Payment) -> PaymentInitializeResponse:
        return PaymentInitializeResponse(
            authorization_url=payment.authorization_url or "",
            reference=payment.reference,
            access_code=payment.access_code or "",
            amount_kobo=payment.amount_kobo,
            status=payment.status.value,
        )

    async def initialize_payment(
        self,
        customer_id: UUID,
        data: PaymentInitializeRequest,
        idempotency_key: str | None = None,
    ) -> PaymentInitializeResponse:
        delivery = await self.db.get(Delivery, data.delivery_id)
        if not delivery or delivery.customer_id != customer_id:
            raise PaymentNotFoundError("We could not find that delivery.")
        customer = await self.db.get(User, customer_id)
        if not customer or customer.role != UserRole.CUSTOMER:
            raise PaymentForbiddenError("Sign in as a customer to pay.")
        if delivery.payment_method not in (PaymentMethod.CARD, PaymentMethod.TRANSFER):
            raise PaymentError(
                "This delivery is cash on delivery, so there is nothing "
                "to pay online."
            )
        if delivery.who_pays != WhoPays.SENDER:
            raise PaymentError(
                "Receiver-pays card payment is not available yet. "
                "Choose cash on delivery when the receiver pays."
            )
        if data.payment_method and data.payment_method != delivery.payment_method.value:
            raise PaymentError(
                "That payment method does not match this delivery. "
                "Cancel and book again to change how you pay."
            )
        if delivery.status not in (
            DeliveryStatus.REQUESTED,
            DeliveryStatus.ASSIGNED,
        ):
            raise PaymentConflictError("This delivery can no longer be paid for.")

        payments = await self.payments_for_delivery(delivery.id)
        if self._successful(payments) is not None:
            raise PaymentConflictError("This delivery has already been paid for.")
        for payment in payments:
            if payment.status in (PaymentStatus.PENDING, PaymentStatus.PROCESSING):
                if payment.authorization_url:
                    # Replay/retry of the same attempt: same checkout,
                    # never a second chargeable reference.
                    return self._initialize_response(payment)
                payment.status = PaymentStatus.FAILED
                payment.failure_reason = "Checkout was never created."

        email = await self._email_for(customer, data.email)
        settlement = settlement_for(delivery, self.settings.commission_bps)
        reference = f"RF-{delivery.id.hex[:12]}-{secrets.token_hex(4)}"
        channels = (
            ["card"]
            if delivery.payment_method == PaymentMethod.CARD
            else ["bank_transfer"]
        )
        # Call Paystack before writing a row: with no key (or a provider
        # failure) there is no fake checkout and no stuck processing row.
        result = await self.paystack.initialize(
            email=email,
            amount_kobo=settlement.total_kobo,
            reference=reference,
            callback_url=self._callback_url(),
            channels=channels,
            metadata={
                "purpose": "delivery",
                "delivery_id": str(delivery.id),
                "customer_id": str(customer_id),
            },
            unavailable_message=CARD_UNAVAILABLE,
        )
        authorization_url = result.get("authorization_url")
        access_code = result.get("access_code")
        if not authorization_url or not access_code:
            raise PaymentError(
                "The payment provider did not return a checkout page. Try again."
            )
        payment = Payment(
            delivery_id=delivery.id,
            user_id=customer_id,
            purpose=PaymentPurpose.DELIVERY,
            provider=PaymentProvider.PAYSTACK,
            status=PaymentStatus.PROCESSING,
            method=delivery.payment_method.value,
            email=email,
            amount_kobo=settlement.total_kobo,
            commission_kobo=settlement.commission_kobo,
            net_to_courier_kobo=settlement.earning_kobo,
            reference=reference,
            authorization_url=str(authorization_url),
            access_code=str(access_code),
            payment_metadata={"idempotency_key": idempotency_key},
        )
        delivery.commission_kobo = settlement.commission_kobo
        self.db.add(payment)
        await self.db.flush()
        return self._initialize_response(payment)

    async def initialize_remittance(
        self,
        courier_id: UUID,
        data: RemittanceInitializeRequest,
        idempotency_key: str | None = None,
    ) -> PaymentInitializeResponse:
        courier = await self.db.get(User, courier_id)
        if not courier or courier.role != UserRole.COURIER:
            raise PaymentForbiddenError("Sign in as a rider to remit cash.")
        balance = await self.ledger.balance(courier_id, lock=True)
        owed = max(0, -balance)
        if owed == 0:
            raise PaymentConflictError(
                "You do not owe anything right now, so there is nothing to remit."
            )
        amount = data.amount_kobo if data.amount_kobo is not None else owed
        if amount <= 0 or amount > owed:
            raise PaymentError(
                f"You owe {format_naira(owed)}. Remit that amount or less."
            )

        result = await self.db.execute(
            select(Payment).where(
                Payment.user_id == courier_id,
                Payment.purpose == PaymentPurpose.REMITTANCE,
                Payment.status == PaymentStatus.PROCESSING,
            )
        )
        existing = result.scalars().first()
        if existing is not None and existing.authorization_url:
            return self._initialize_response(existing)

        email = await self._email_for(courier, data.email)
        reference = f"RM-{courier_id.hex[:12]}-{secrets.token_hex(4)}"
        result_data = await self.paystack.initialize(
            email=email,
            amount_kobo=amount,
            reference=reference,
            callback_url=self._callback_url(),
            channels=["card", "bank_transfer"],
            metadata={"purpose": "remittance", "courier_id": str(courier_id)},
            unavailable_message=REMITTANCE_UNAVAILABLE,
        )
        authorization_url = result_data.get("authorization_url")
        access_code = result_data.get("access_code")
        if not authorization_url or not access_code:
            raise PaymentError(
                "The payment provider did not return a checkout page. Try again."
            )
        payment = Payment(
            delivery_id=None,
            user_id=courier_id,
            purpose=PaymentPurpose.REMITTANCE,
            provider=PaymentProvider.PAYSTACK,
            status=PaymentStatus.PROCESSING,
            method="card",
            email=email,
            amount_kobo=amount,
            commission_kobo=0,
            net_to_courier_kobo=0,
            reference=reference,
            authorization_url=str(authorization_url),
            access_code=str(access_code),
            payment_metadata={"idempotency_key": idempotency_key},
        )
        self.db.add(payment)
        await self.db.flush()
        return self._initialize_response(payment)

    # -- verify / webhook --------------------------------------------------

    def _check_provider_amount(self, payment: Payment, data: dict[str, Any]) -> None:
        reference = data.get("reference")
        if reference is not None and str(reference) != payment.reference:
            raise PaymentConflictError(
                "That payment confirmation does not match this payment. "
                "Contact support if you were charged."
            )
        currency = data.get("currency")
        if currency is not None and str(currency).upper() != "NGN":
            raise PaymentConflictError(
                "That payment was not in naira, so it cannot settle this "
                "delivery. Contact support if you were charged."
            )
        amount = data.get("amount")
        if amount is None or int(amount) != payment.amount_kobo:
            raise PaymentConflictError(
                "The amount confirmed does not match this delivery total, "
                "so it has not been marked paid. Contact support if you "
                "were charged."
            )

    async def _mark_success(
        self, payment: Payment, data: dict[str, Any]
    ) -> Payment:
        """Idempotent success path shared by verify and webhook.

        Marking a delivery payment successful does NOT credit the courier;
        earning is settled on delivery completion only. A remittance
        credits the rider wallet immediately (deterministic reference).
        """
        self._check_provider_amount(payment, data)
        if payment.status == PaymentStatus.SUCCESS:
            return payment
        if payment.status in (PaymentStatus.REFUND_PENDING, PaymentStatus.REFUNDED):
            return payment
        payment.status = PaymentStatus.SUCCESS
        payment.failure_reason = None
        provider_id = data.get("id")
        if provider_id is not None:
            payment.provider_reference = str(provider_id)
        payment.paid_at = payment.paid_at or datetime.now(UTC)
        await self.db.flush()

        if payment.purpose == PaymentPurpose.REMITTANCE and payment.user_id:
            await self.ledger.append(
                payment.user_id,
                LedgerLine(
                    entry_type="remittance",
                    amount_kobo=payment.amount_kobo,
                    reference=f"remittance:{payment.reference}",
                    description="Cash remittance paid online",
                    metadata={"payment_reference": payment.reference},
                ),
            )
        elif payment.delivery_id:
            delivery = await self.db.get(Delivery, payment.delivery_id)
            if delivery is not None and delivery.status == DeliveryStatus.DELIVERED:
                # Payment confirmed after completion (webhook lag): settle
                # now; deterministic references keep it exactly-once.
                await self.settle_delivery(delivery)
        return payment

    async def _verify_response(self, payment: Payment) -> PaymentVerifyResponse:
        if payment.purpose == PaymentPurpose.REMITTANCE:
            payment_status = {
                PaymentStatus.SUCCESS: "paid",
                PaymentStatus.FAILED: "failed",
                PaymentStatus.ABANDONED: "failed",
            }.get(payment.status, "processing")
        else:
            delivery = (
                await self.db.get(Delivery, payment.delivery_id)
                if payment.delivery_id
                else None
            )
            payment_status = (
                await self.delivery_payment_status(delivery)
                if delivery is not None
                else payment.status.value
            )
        return PaymentVerifyResponse(
            id=str(payment.id),
            delivery_id=str(payment.delivery_id) if payment.delivery_id else None,
            purpose=payment.purpose.value,
            status=payment.status.value,
            payment_status=payment_status,
            amount_kobo=payment.amount_kobo,
            commission_kobo=payment.commission_kobo,
            net_to_courier_kobo=payment.net_to_courier_kobo,
            reference=payment.reference,
            paid_at=payment.paid_at,
        )

    async def verify_payment(
        self, reference: str, user_id: UUID, role: str
    ) -> PaymentVerifyResponse:
        payment = await self._payment_by_reference(reference)
        if payment is None:
            raise PaymentNotFoundError("We could not find that payment.")
        owner_id = payment.user_id
        if owner_id is None and payment.delivery_id:
            delivery = await self.db.get(Delivery, payment.delivery_id)
            owner_id = delivery.customer_id if delivery else None
        if role != "admin" and owner_id != user_id:
            raise PaymentNotFoundError("We could not find that payment.")

        if payment.status in (
            PaymentStatus.SUCCESS,
            PaymentStatus.REFUND_PENDING,
            PaymentStatus.REFUNDED,
        ):
            return await self._verify_response(payment)

        data = await self.paystack.verify(reference)
        provider_status = str(data.get("status") or "").lower()
        if provider_status == "success":
            await self._mark_success(payment, data)
        elif provider_status == "abandoned":
            payment.status = PaymentStatus.ABANDONED
            payment.failure_reason = "Checkout was abandoned before payment."
            await self.db.flush()
        elif provider_status in ("failed", "reversed"):
            payment.status = PaymentStatus.FAILED
            payment.failure_reason = (
                str(data.get("gateway_response") or "Payment failed.")
            )
            await self.db.flush()
        else:
            # pending / ongoing / queued: still processing, never failed
            # just because the money has not landed yet.
            payment.status = PaymentStatus.PROCESSING
            await self.db.flush()
        return await self._verify_response(payment)

    async def handle_webhook(  # noqa: PLR0911, PLR0912 - one branch per Paystack event
        self, raw_body: bytes, signature: str | None
    ) -> bool:
        """Verify the raw-body HMAC, then process idempotently.

        Returns True for a valid signature even when the event is a
        replay or unknown, so Paystack stops retrying. Bad signature or
        missing secret raises (router returns 400/503).
        """
        if not verify_webhook_signature(raw_body, signature, self.settings):
            raise PaymentError("Invalid webhook signature.")
        try:
            event = json.loads(raw_body)
        except (ValueError, UnicodeDecodeError) as exc:
            raise PaymentError("Invalid webhook payload.") from exc
        event_type = str(event.get("event") or "")
        data = event.get("data") or {}
        if not isinstance(data, dict):
            return True

        if event_type == "charge.success":
            reference = data.get("reference")
            if not reference:
                return True
            payment = await self._payment_by_reference(str(reference))
            if payment is None:
                return True
            await self._mark_success(payment, data)
            return True

        if event_type in ("refund.processed", "refund.failed", "refund.pending"):
            reference = (
                data.get("transaction_reference")
                or data.get("reference")
                or (data.get("transaction") or {}).get("reference")
            )
            payment = None
            if reference:
                payment = await self._payment_by_reference(str(reference))
            if payment is None and data.get("refund_reference"):
                result = await self.db.execute(
                    select(Payment).where(
                        Payment.refund_reference == str(data["refund_reference"])
                    )
                )
                payment = result.scalars().first()
            if payment is None:
                return True
            if event_type == "refund.processed":
                payment.status = PaymentStatus.REFUNDED
                payment.refunded_at = datetime.now(UTC)
                payment.failure_reason = None
            elif event_type == "refund.failed":
                payment.status = PaymentStatus.REFUND_PENDING
                payment.failure_reason = (
                    "The refund did not go through automatically. "
                    "Support will process it manually."
                )
            else:
                payment.status = PaymentStatus.REFUND_PENDING
            if data.get("refund_reference"):
                payment.refund_reference = str(data["refund_reference"])
            await self.db.flush()
            return True

        return True

    # -- settlement ----------------------------------------------------------

    async def assert_settleable(self, delivery: Delivery) -> None:
        if delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY:
            return
        payments = await self.payments_for_delivery(delivery.id)
        if self._successful(payments) is None:
            raise PaymentConflictError(
                "This delivery has not been paid for yet, so it cannot be "
                "completed. Ask the customer to finish payment first."
            )

    async def settle_delivery(self, delivery: Delivery) -> list[LedgerEntry]:
        """Credit the courier exactly once, in the completion transaction."""
        if not delivery.courier_id:
            raise PaymentConflictError(
                "This delivery has no rider, so it cannot be settled."
            )
        settlement = settlement_for(delivery, self.settings.commission_bps)
        delivery.commission_kobo = settlement.commission_kobo
        delivery.price_final_kobo = settlement.total_kobo

        lines = [
            LedgerLine(
                entry_type="delivery_earning",
                amount_kobo=settlement.earning_kobo,
                reference=f"delivery:{delivery.id}:earning",
                description=(
                    "Delivery earning "
                    f"(fee {format_naira(settlement.total_kobo)} minus "
                    f"commission {format_naira(settlement.commission_kobo)})"
                ),
                delivery_id=delivery.id,
                metadata={
                    "total_kobo": settlement.total_kobo,
                    "commission_kobo": settlement.commission_kobo,
                    "commission_bps": self.settings.commission_bps,
                },
            )
        ]

        if delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY:
            payments = await self.payments_for_delivery(delivery.id)
            cash_payment = next(
                (
                    p
                    for p in payments
                    if p.provider == PaymentProvider.CASH
                    and p.status == PaymentStatus.SUCCESS
                ),
                None,
            )
            if cash_payment is None:
                cash_payment = Payment(
                    delivery_id=delivery.id,
                    user_id=delivery.customer_id,
                    purpose=PaymentPurpose.DELIVERY,
                    provider=PaymentProvider.CASH,
                    status=PaymentStatus.SUCCESS,
                    method="cash_on_delivery",
                    amount_kobo=settlement.cash_collected_kobo,
                    commission_kobo=settlement.commission_kobo,
                    net_to_courier_kobo=settlement.earning_kobo,
                    reference=f"CASH-{delivery.id}",
                    paid_at=datetime.now(UTC),
                    payment_metadata={
                        "cod_amount_kobo": settlement.cod_amount_kobo,
                        "fee_total_kobo": settlement.total_kobo,
                    },
                )
                self.db.add(cash_payment)
                await self.db.flush()
            lines.append(
                LedgerLine(
                    entry_type="cash_collected",
                    amount_kobo=-settlement.cash_collected_kobo,
                    reference=f"delivery:{delivery.id}:cash_collected",
                    description=(
                        "Cash collected "
                        f"(fee {format_naira(settlement.total_kobo)} + goods "
                        f"{format_naira(settlement.cod_amount_kobo)})"
                    ),
                    delivery_id=delivery.id,
                    metadata={
                        "fee_total_kobo": settlement.total_kobo,
                        "cod_amount_kobo": settlement.cod_amount_kobo,
                    },
                )
            )
        else:
            await self.assert_settleable(delivery)

        return await self.ledger.append_many(delivery.courier_id, lines)

    async def refund_for_cancelled_delivery(self, delivery: Delivery) -> None:
        """Best-effort refund bookkeeping for a customer cancel.

        The cancel itself must succeed even when Paystack is down or not
        configured; the payment is left refund_pending with a plain note
        for ops, and the UI tells the customer a refund is processing.
        """
        if delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY:
            return
        payments = await self.payments_for_delivery(delivery.id)
        for payment in payments:
            if payment.status in (PaymentStatus.PENDING, PaymentStatus.PROCESSING):
                payment.status = PaymentStatus.ABANDONED
                payment.failure_reason = "Delivery was cancelled before payment."
            elif payment.status == PaymentStatus.SUCCESS:
                payment.status = PaymentStatus.REFUND_PENDING
                try:
                    data = await self.paystack.refund(
                        payment.reference, payment.amount_kobo
                    )
                except PaymentError as exc:
                    payment.failure_reason = (
                        "Refund is being processed. "
                        f"Ops note: {exc}"
                    )
                else:
                    refund_ref = data.get("refund_reference") or data.get("id")
                    if refund_ref is not None:
                        payment.refund_reference = str(refund_ref)
                    if str(data.get("status") or "").lower() == "processed":
                        payment.status = PaymentStatus.REFUNDED
                        payment.refunded_at = datetime.now(UTC)
                    payment.failure_reason = None
        await self.db.flush()

    # -- admin payments / refund retry --------------------------------------

    @staticmethod
    def _admin_payment_response(
        payment: Payment, user: User | None = None
    ) -> AdminPaymentResponse:
        return AdminPaymentResponse(
            id=str(payment.id),
            delivery_id=str(payment.delivery_id) if payment.delivery_id else None,
            user_id=str(payment.user_id) if payment.user_id else None,
            customer_name=user.full_name if user else None,
            customer_phone=user.phone if user else None,
            purpose=payment.purpose.value,
            provider=payment.provider.value,
            method=payment.method,
            status=payment.status.value,
            amount_kobo=payment.amount_kobo,
            reference=payment.reference,
            refund_reference=payment.refund_reference,
            failure_reason=payment.failure_reason,
            created_at=payment.created_at,
            paid_at=payment.paid_at,
            refunded_at=payment.refunded_at,
        )

    async def list_admin_payments(
        self, status_filter: str | None = None, limit: int = 100
    ) -> list[AdminPaymentResponse]:
        query = select(Payment).order_by(Payment.created_at.desc())
        if status_filter:
            try:
                query = query.where(Payment.status == PaymentStatus(status_filter))
            except ValueError as exc:
                raise PaymentError(
                    "Choose a payment status from the list."
                ) from exc
        result = await self.db.execute(query.limit(max(1, min(limit, 200))))
        payments = list(result.scalars().all())
        users_result = await self.db.execute(select(User))
        users = {user.id: user for user in users_result.scalars().all()}
        return [
            self._admin_payment_response(payment, users.get(payment.user_id))
            for payment in payments
        ]

    async def retry_refund(
        self, payment_id: UUID, admin_id: UUID
    ) -> AdminPaymentResponse:
        """Re-ask Paystack to refund a refund_pending payment.

        Idempotent: an already-refunded payment returns as-is, and a
        refund Paystack already accepted (reference recorded, no failure
        note) is not requested again. A failed attempt stays
        refund_pending with the provider note for ops.
        """
        payment = await self.db.get(Payment, payment_id)
        if payment is None:
            raise PaymentNotFoundError("We could not find that payment.")
        user = await self.db.get(User, payment.user_id) if payment.user_id else None
        if payment.status == PaymentStatus.REFUNDED:
            return self._admin_payment_response(payment, user)
        if payment.status != PaymentStatus.REFUND_PENDING:
            raise PaymentConflictError(
                f"This payment is {payment.status.value}, so there is no "
                "pending refund to retry."
            )
        if payment.provider != PaymentProvider.PAYSTACK:
            raise PaymentConflictError(
                "Only Paystack card/transfer payments can be refunded online."
            )
        if payment.refund_reference and not payment.failure_reason:
            # Paystack already accepted this refund; the webhook settles
            # the final state. Asking again could double-refund.
            return self._admin_payment_response(payment, user)
        try:
            data = await self.paystack.refund(payment.reference, payment.amount_kobo)
        except PaymentError as exc:
            payment.failure_reason = (
                "Refund is being processed. " f"Ops note: {exc}"
            )
            add_audit(
                self.db,
                actor_id=admin_id,
                action="payment.refund_retry_failed",
                resource_type="payment",
                resource_id=payment.id,
                changes={
                    "reference": payment.reference,
                    "amount_kobo": payment.amount_kobo,
                    "error": str(exc),
                },
            )
            await self.db.flush()
            raise
        refund_ref = data.get("refund_reference") or data.get("id")
        if refund_ref is not None:
            payment.refund_reference = str(refund_ref)
        if str(data.get("status") or "").lower() == "processed":
            payment.status = PaymentStatus.REFUNDED
            payment.refunded_at = datetime.now(UTC)
        payment.failure_reason = None
        add_audit(
            self.db,
            actor_id=admin_id,
            action="payment.refund_retry",
            resource_type="payment",
            resource_id=payment.id,
            changes={
                "reference": payment.reference,
                "refund_reference": payment.refund_reference,
                "amount_kobo": payment.amount_kobo,
                "status": payment.status.value,
            },
        )
        await self.db.flush()
        return self._admin_payment_response(payment, user)

    # -- wallet / debt -------------------------------------------------------

    async def balance(self, user_id: UUID) -> int:
        return await self.ledger.balance(user_id)

    async def assert_courier_can_work(self, courier_id: UUID) -> None:
        balance = await self.ledger.balance(courier_id)
        if balance < -self.settings.courier_debt_limit_kobo:
            owed = -balance
            raise PaymentConflictError(
                f"You owe {format_naira(owed)} in cash collected. "
                "Remit it before going online or accepting new deliveries."
            )

    @staticmethod
    def _entry_response(entry: LedgerEntry) -> WalletEntryResponse:
        return WalletEntryResponse(
            id=str(entry.id),
            entry_type=entry.entry_type,
            label=ENTRY_LABELS.get(entry.entry_type, "Wallet entry"),
            amount_kobo=entry.amount_kobo,
            balance_after_kobo=entry.balance_after_kobo,
            reference=entry.reference,
            description=entry.description,
            delivery_id=str(entry.delivery_id) if entry.delivery_id else None,
            created_at=entry.created_at,
        )

    async def wallet(
        self, user_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> WalletResponse:
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        balance = await self.ledger.balance(user_id)
        entries = await self.ledger.entries(user_id, limit=limit, offset=offset)
        payment_rows = (
            await self.db.execute(
                select(Payment)
                .where(Payment.user_id == user_id)
                .order_by(Payment.created_at.desc())
            )
        ).scalars().all()
        payments = [
            WalletPaymentResponse(
                id=row.id,
                delivery_id=row.delivery_id,
                purpose=row.purpose.value,
                method=row.method or row.provider.value,
                status=row.status.value,
                payment_status=(
                    "paid"
                    if row.status == PaymentStatus.SUCCESS
                    else "refund_pending"
                    if row.status == PaymentStatus.REFUND_PENDING
                    else "refunded"
                    if row.status == PaymentStatus.REFUNDED
                    else "processing"
                    if row.status in (PaymentStatus.PENDING, PaymentStatus.PROCESSING)
                    else "failed"
                ),
                amount_kobo=row.amount_kobo,
                reference=row.reference,
                created_at=row.created_at,
            )
            for row in payment_rows[:limit]
        ]
        return WalletResponse(
            balance_kobo=balance,
            owed_kobo=max(0, -balance),
            withdrawable_kobo=max(0, balance),
            debt_limit_kobo=self.settings.courier_debt_limit_kobo,
            can_work=balance >= -self.settings.courier_debt_limit_kobo,
            entries=[self._entry_response(entry) for entry in entries],
            payments=payments,
        )

    # -- payouts -------------------------------------------------------------

    @staticmethod
    def _payout_response(
        payout: Payout, courier: User | None = None
    ) -> PayoutResponse:
        response = PayoutResponse.model_validate(payout)
        if courier is not None:
            response.courier_name = courier.full_name
            response.courier_phone = courier.phone
        return response

    async def request_payout(
        self,
        courier_id: UUID,
        data: PayoutCreateRequest,
        idempotency_key: str | None = None,
    ) -> PayoutResponse:
        courier = await self.db.get(User, courier_id)
        if not courier or courier.role != UserRole.COURIER:
            raise PaymentForbiddenError("Sign in as a rider to request a payout.")
        if idempotency_key:
            digest = hashlib.sha256(
                f"{courier_id}:{idempotency_key}".encode()
            ).hexdigest()[:32]
            reference = f"payout-request:{digest}"
            result = await self.db.execute(
                select(Payout).where(Payout.reference == reference)
            )
            existing = result.scalars().first()
            if existing is not None:
                if existing.courier_id != courier_id:
                    raise PaymentConflictError(
                        "That payout request reference is already in use."
                    )
                return self._payout_response(existing)
        else:
            reference = f"payout-request:{uuid4().hex}"

        balance = await self.ledger.balance(courier_id, lock=True)
        if data.amount_kobo > balance:
            raise PaymentConflictError(
                f"You can withdraw up to {format_naira(max(0, balance))} "
                "right now."
            )
        payout = Payout(
            id=uuid4(),
            courier_id=courier_id,
            amount_kobo=data.amount_kobo,
            bank_name=data.bank_name,
            account_number=data.account_number,
            account_name=data.account_name,
            status=PayoutStatus.PENDING,
            reference=reference,
        )
        self.db.add(payout)
        await self.db.flush()
        await self.ledger.append(
            courier_id,
            LedgerLine(
                entry_type="payout_hold",
                amount_kobo=-data.amount_kobo,
                reference=f"payout:{payout.id}:hold",
                description=(
                    f"Payout requested to {data.bank_name} "
                    f"account ending {data.account_number[-4:]}"
                ),
                metadata={"payout_id": str(payout.id)},
            ),
        )
        return self._payout_response(payout)

    async def list_my_payouts(self, courier_id: UUID) -> list[PayoutResponse]:
        result = await self.db.execute(
            select(Payout)
            .where(Payout.courier_id == courier_id)
            .order_by(Payout.created_at.desc())
        )
        return [self._payout_response(p) for p in result.scalars().all()]

    async def list_payouts(
        self, status_filter: str | None = None
    ) -> list[PayoutResponse]:
        query = select(Payout).order_by(Payout.created_at.desc())
        if status_filter:
            try:
                query = query.where(Payout.status == PayoutStatus(status_filter))
            except ValueError as exc:
                raise PaymentError("Choose pending, paid, or rejected.") from exc
        result = await self.db.execute(query)
        payouts = list(result.scalars().all())
        users_result = await self.db.execute(select(User))
        users = {user.id: user for user in users_result.scalars().all()}
        return [
            self._payout_response(payout, users.get(payout.courier_id))
            for payout in payouts
        ]

    async def review_payout(
        self,
        payout_id: UUID,
        admin_id: UUID,
        *,
        approve: bool,
        note: str | None = None,
    ) -> PayoutResponse:
        payout = await self.db.get(Payout, payout_id)
        if payout is None:
            raise PaymentNotFoundError("We could not find that payout.")
        if payout.status != PayoutStatus.PENDING:
            raise PaymentConflictError(
                f"This payout is already {payout.status.value}."
            )
        payout.reviewed_by = admin_id
        payout.reviewed_at = datetime.now(UTC)
        payout.admin_note = note
        if approve:
            # Ops have made the manual bank transfer; the hold entry is
            # the debit, so no further ledger movement.
            payout.status = PayoutStatus.PAID
        else:
            payout.status = PayoutStatus.REJECTED
            await self.ledger.append(
                payout.courier_id,
                LedgerLine(
                    entry_type="payout_reversal",
                    amount_kobo=payout.amount_kobo,
                    reference=f"payout:{payout.id}:reversal",
                    description="Payout request rejected; money returned to wallet",
                    metadata={"payout_id": str(payout.id), "note": note},
                ),
            )
        add_audit(
            self.db,
            actor_id=admin_id,
            action="payout.approve" if approve else "payout.reject",
            resource_type="payout",
            resource_id=payout.id,
            changes={
                "courier_id": str(payout.courier_id),
                "amount_kobo": payout.amount_kobo,
                "status": payout.status.value,
                "note": note,
            },
        )
        await self.db.flush()
        courier = await self.db.get(User, payout.courier_id)
        return self._payout_response(payout, courier)

    async def record_manual_remittance(
        self, admin_id: UUID, data: ManualRemittanceRequest
    ) -> ManualRemittanceResponse:
        courier = None
        if data.courier_id is not None:
            courier = await self.db.get(User, data.courier_id)
        elif data.courier_phone:
            try:
                phone = normalize_phone(data.courier_phone)
            except ValueError as exc:
                raise PaymentError(
                    "Enter a valid Nigerian rider phone number."
                ) from exc
            result = await self.db.execute(select(User).where(User.phone == phone))
            courier = result.scalars().first()
        if not courier or courier.role != UserRole.COURIER:
            raise PaymentNotFoundError("We could not find that rider.")
        courier_id = courier.id
        ledger_reference = f"manual-remittance:{data.reference}"
        existing = await self.ledger.existing(ledger_reference)
        if existing is not None:
            if (
                existing.user_id != courier_id
                or existing.amount_kobo != data.amount_kobo
            ):
                raise PaymentConflictError(
                    "That remittance reference was already recorded for a "
                    "different rider or amount."
                )
            balance = await self.ledger.balance(courier_id)
            return ManualRemittanceResponse(
                courier_id=str(courier_id),
                amount_kobo=data.amount_kobo,
                reference=data.reference,
                balance_kobo=balance,
                owed_kobo=max(0, -balance),
            )
        balance = await self.ledger.balance(courier_id, lock=True)
        owed = max(0, -balance)
        if data.amount_kobo > owed:
            raise PaymentError(
                f"This rider owes {format_naira(owed)}. "
                "Record that amount or less."
            )
        payment = Payment(
            delivery_id=None,
            user_id=courier_id,
            purpose=PaymentPurpose.REMITTANCE,
            provider=PaymentProvider.MANUAL,
            status=PaymentStatus.SUCCESS,
            method="cash",
            amount_kobo=data.amount_kobo,
            commission_kobo=0,
            net_to_courier_kobo=0,
            reference=f"MANUAL-{data.reference}",
            paid_at=datetime.now(UTC),
            payment_metadata={"admin_id": str(admin_id), "note": data.note},
        )
        self.db.add(payment)
        await self.db.flush()
        await self.ledger.append(
            courier_id,
            LedgerLine(
                entry_type="manual_remittance",
                amount_kobo=data.amount_kobo,
                reference=ledger_reference,
                description="Cash remittance recorded by the office",
                metadata={"admin_id": str(admin_id), "note": data.note},
            ),
        )
        add_audit(
            self.db,
            actor_id=admin_id,
            action="remittance.manual_record",
            resource_type="ledger_entry",
            resource_id=None,
            changes={
                "courier_id": str(courier_id),
                "amount_kobo": data.amount_kobo,
                "reference": data.reference,
                "note": data.note,
            },
        )
        await self.db.flush()
        new_balance = balance + data.amount_kobo
        return ManualRemittanceResponse(
            courier_id=str(courier_id),
            amount_kobo=data.amount_kobo,
            reference=data.reference,
            balance_kobo=new_balance,
            owed_kobo=max(0, -new_balance),
        )
