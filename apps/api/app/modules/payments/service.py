import hashlib
import hmac
from datetime import UTC, datetime
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    CourierProfile,
    Delivery,
    DeliveryStatus,
    LedgerEntry,
    Payment,
    PaymentProvider,
    PaymentStatus,
)
from app.modules.payments.schemas import (
    PaymentInitializeRequest,
    PaymentInitializeResponse,
    PaymentVerifyResponse,
    WebhookEvent,
)

settings = get_settings()


class PaymentService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def initialize_payment(self, customer_id: UUID, data: PaymentInitializeRequest) -> PaymentInitializeResponse:
        delivery = await self.db.get(Delivery, data.delivery_id)
        if not delivery or delivery.customer_id != customer_id:
            raise ValueError("Delivery not found")

        if delivery.payment_method.value not in ("card", "transfer"):
            raise ValueError("Delivery is not a card or transfer payment")

        if delivery.status in (
            DeliveryStatus.DELIVERED,
            DeliveryStatus.CANCELLED,
            DeliveryStatus.EXPIRED,
            DeliveryStatus.FAILED,
        ):
            raise ValueError("Delivery can no longer be paid for")

        existing = await self.db.execute(select(Payment).where(Payment.delivery_id == delivery.id))
        if existing.scalars().first():
            raise ValueError("Payment already initialized for this delivery")

        reference = f"RF-{delivery.id}-{int(datetime.now(UTC).timestamp())}"
        amount_kobo = delivery.price_final_kobo or (
            delivery.price_estimate_kobo + delivery.service_fee_kobo
        )
        commission_kobo = int(amount_kobo * settings.commission_percentage)
        net_to_courier_kobo = amount_kobo - commission_kobo

        if settings.paystack_secret_key:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.paystack.co/transaction/initialize",
                    headers={"Authorization": f"Bearer {settings.paystack_secret_key}", "Content-Type": "application/json"},
                    json={
                        "email": data.email,
                        "amount": amount_kobo,
                        "reference": reference,
                        "callback_url": f"{settings.app_name.lower()}://payment/callback",
                        "metadata": {"delivery_id": str(delivery.id), "customer_id": str(customer_id)},
                    },
                    timeout=30.0,
                )
                result = response.json()
                if not result.get("status"):
                    raise ValueError(f"Payment initialization failed: {result.get('message')}")

                payment = Payment(
                    delivery_id=delivery.id,
                    provider=PaymentProvider.PAYSTACK,
                    status=PaymentStatus.PROCESSING,
                    amount_kobo=amount_kobo,
                    commission_kobo=commission_kobo,
                    net_to_courier_kobo=net_to_courier_kobo,
                    reference=reference,
                    provider_reference=result["data"]["access_code"],
                )
                self.db.add(payment)
                await self.db.flush()

                return PaymentInitializeResponse(
                    authorization_url=result["data"]["authorization_url"],
                    reference=reference,
                    access_code=result["data"]["access_code"],
                )
        else:
            payment = Payment(
                delivery_id=delivery.id,
                provider=PaymentProvider.PAYSTACK,
                status=PaymentStatus.PROCESSING,
                amount_kobo=amount_kobo,
                commission_kobo=commission_kobo,
                net_to_courier_kobo=net_to_courier_kobo,
                reference=reference,
            )
            self.db.add(payment)
            await self.db.flush()

            return PaymentInitializeResponse(
                authorization_url=f"https://checkout.paystack.com/{reference}",
                reference=reference,
                access_code="test_access_code",
            )

    async def verify_payment(self, reference: str) -> PaymentVerifyResponse:
        payment_result = await self.db.execute(select(Payment).where(Payment.reference == reference))
        payment = payment_result.scalars().first()
        if not payment:
            raise ValueError("Payment not found")

        if settings.paystack_secret_key:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"https://api.paystack.co/transaction/verify/{reference}",
                    headers={"Authorization": f"Bearer {settings.paystack_secret_key}"},
                    timeout=30.0,
                )
                result = response.json()
                if not result.get("status"):
                    payment.status = PaymentStatus.FAILED
                    payment.failure_reason = result.get("message", "Verification failed")
                    await self.db.flush()
                    raise ValueError(f"Payment verification failed: {result.get('message')}")

                if result["data"]["status"] == "success":
                    await self._process_successful_payment(payment, result["data"])

        return PaymentVerifyResponse.model_validate(payment)

    async def handle_webhook(self, event: WebhookEvent, signature: str) -> bool:
        if not settings.paystack_webhook_secret:
            return True

        expected_signature = hmac.new(
            settings.paystack_webhook_secret.encode(),
            event.model_dump_json().encode(),
            hashlib.sha512,
        ).hexdigest()

        if not hmac.compare_digest(expected_signature, signature):
            raise ValueError("Invalid webhook signature")

        if event.event == "charge.success":
            reference = event.data.get("reference")
            if reference:
                payment_result = await self.db.execute(select(Payment).where(Payment.reference == reference))
                payment = payment_result.scalars().first()
                if payment and payment.status != PaymentStatus.SUCCESS:
                    await self._process_successful_payment(payment, event.data)

        return True

    async def _process_successful_payment(self, payment: Payment, paystack_data: dict):
        payment.status = PaymentStatus.SUCCESS
        payment.provider_reference = paystack_data.get("id") or paystack_data.get("reference")
        payment.paid_at = datetime.now(UTC)

        delivery = await self.db.get(Delivery, payment.delivery_id)
        if delivery:
            delivery.price_final_kobo = payment.amount_kobo
            delivery.commission_kobo = payment.commission_kobo

            await self._credit_courier_wallet(payment)
            await self._debit_commission(payment)

    async def _credit_courier_wallet(self, payment: Payment):
        entry = LedgerEntry(
            user_id=payment.delivery.courier_id,
            delivery_id=payment.delivery_id,
            entry_type="delivery_payout",
            amount_kobo=payment.net_to_courier_kobo,
            balance_after_kobo=await self._get_balance(payment.delivery.courier_id) + payment.net_to_courier_kobo,
            reference=payment.reference,
            description=f"Delivery payout for delivery {payment.delivery_id}",
        )
        self.db.add(entry)

    async def _debit_commission(self, payment: Payment):
        entry = LedgerEntry(
            user_id=payment.delivery.courier_id,
            delivery_id=payment.delivery_id,
            entry_type="commission_debit",
            amount_kobo=-payment.commission_kobo,
            balance_after_kobo=await self._get_balance(payment.delivery.courier_id) - payment.commission_kobo,
            reference=payment.reference,
            description=f"Commission for delivery {payment.delivery_id}",
        )
        self.db.add(entry)

    async def _get_balance(self, user_id: UUID) -> int:
        result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(LedgerEntry.user_id == user_id)
        )
        return result.scalar() or 0

    async def process_cash_delivery_completion(self, delivery_id: UUID):
        delivery = await self.db.get(Delivery, delivery_id)
        if not delivery or delivery.payment_method.value not in ("cash", "cash_on_delivery"):
            return
        if not delivery.courier_id:
            return

        amount_kobo = delivery.price_final_kobo or (
            delivery.price_estimate_kobo + delivery.service_fee_kobo
        )
        commission_kobo = int(amount_kobo * settings.commission_percentage)
        net_to_courier_kobo = amount_kobo - commission_kobo

        payment = Payment(
            delivery_id=delivery.id,
            provider=PaymentProvider.CASH,
            status=PaymentStatus.SUCCESS,
            amount_kobo=amount_kobo,
            commission_kobo=commission_kobo,
            net_to_courier_kobo=net_to_courier_kobo,
            reference=f"CASH-{delivery.id}",
            paid_at=datetime.now(UTC),
        )
        self.db.add(payment)

        await self._credit_courier_wallet(payment)
        await self._debit_commission(payment)

        profile_result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == delivery.courier_id)
        )
        courier_profile = profile_result.scalars().first()
        if courier_profile:
            debt_result = await self.db.execute(
                select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0))
                .where(
                    LedgerEntry.user_id == delivery.courier_id,
                    LedgerEntry.amount_kobo < 0,
                    LedgerEntry.entry_type.in_(["commission_debit", "debt_settlement"]),
                )
            )
            debt = abs(debt_result.scalar() or 0)
            if debt > settings.courier_debt_limit_kobo:
                courier_profile.is_online = False