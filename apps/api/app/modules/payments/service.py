import hmac
import hashlib
from datetime import datetime, timezone
from uuid import UUID
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from app.core.config import get_settings
from app.models import (
    Trip,
    TripStatus,
    Payment,
    PaymentStatus,
    PaymentProvider,
    LedgerEntry,
    DriverProfile,
)
from app.modules.payments.schemas import PaymentInitializeRequest, PaymentInitializeResponse, PaymentVerifyResponse, WebhookEvent

settings = get_settings()


class PaymentService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def initialize_payment(self, rider_id: UUID, data: PaymentInitializeRequest) -> PaymentInitializeResponse:
        trip = await self.db.get(Trip, data.trip_id)
        if not trip or trip.rider_id != rider_id:
            raise ValueError("Trip not found")

        if trip.payment_method.value != "card":
            raise ValueError("Trip is not a card payment")

        if trip.status != TripStatus.ACCEPTED and trip.status != TripStatus.ARRIVED:
            raise ValueError("Trip must be accepted or arrived")

        existing = await self.db.execute(select(Payment).where(Payment.trip_id == trip.id))
        if existing.scalars().first():
            raise ValueError("Payment already initialized for this trip")

        reference = f"RF-{trip.id}-{int(datetime.now(timezone.utc).timestamp())}"
        amount_kobo = trip.fare_final_kobo or trip.fare_estimate_kobo
        commission_kobo = int(amount_kobo * settings.commission_percentage)
        net_to_driver_kobo = amount_kobo - commission_kobo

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
                        "metadata": {"trip_id": str(trip.id), "rider_id": str(rider_id)},
                    },
                    timeout=30.0,
                )
                result = response.json()
                if not result.get("status"):
                    raise ValueError(f"Payment initialization failed: {result.get('message')}")

                payment = Payment(
                    trip_id=trip.id,
                    provider=PaymentProvider.PAYSTACK,
                    status=PaymentStatus.PROCESSING,
                    amount_kobo=amount_kobo,
                    commission_kobo=commission_kobo,
                    net_to_driver_kobo=net_to_driver_kobo,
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
                trip_id=trip.id,
                provider=PaymentProvider.PAYSTACK,
                status=PaymentStatus.PROCESSING,
                amount_kobo=amount_kobo,
                commission_kobo=commission_kobo,
                net_to_driver_kobo=net_to_driver_kobo,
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
        payment.paid_at = datetime.now(timezone.utc)

        trip = await self.db.get(Trip, payment.trip_id)
        if trip:
            trip.fare_final_kobo = payment.amount_kobo
            trip.commission_kobo = payment.commission_kobo

            driver_profile = await self.db.get(DriverProfile, trip.driver_id)
            if driver_profile:
                driver_profile.total_trips += 1

            await self._credit_driver_wallet(payment)
            await self._debit_commission(payment)

    async def _credit_driver_wallet(self, payment: Payment):
        entry = LedgerEntry(
            user_id=payment.trip.driver_id,
            trip_id=payment.trip_id,
            entry_type="trip_payout",
            amount_kobo=payment.net_to_driver_kobo,
            balance_after_kobo=await self._get_balance(payment.trip.driver_id) + payment.net_to_driver_kobo,
            reference=payment.reference,
            description=f"Trip payout for trip {payment.trip_id}",
        )
        self.db.add(entry)

    async def _debit_commission(self, payment: Payment):
        entry = LedgerEntry(
            user_id=payment.trip.driver_id,
            trip_id=payment.trip_id,
            entry_type="commission_debit",
            amount_kobo=-payment.commission_kobo,
            balance_after_kobo=await self._get_balance(payment.trip.driver_id) - payment.commission_kobo,
            reference=payment.reference,
            description=f"Commission for trip {payment.trip_id}",
        )
        self.db.add(entry)

    async def _get_balance(self, user_id: UUID) -> int:
        result = await self.db.execute(
            select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(LedgerEntry.user_id == user_id)
        )
        return result.scalar() or 0

    async def process_cash_trip_completion(self, trip_id: UUID):
        trip = await self.db.get(Trip, trip_id)
        if not trip or trip.payment_method.value != "cash":
            return

        commission_kobo = int(trip.fare_final_kobo * settings.commission_percentage)
        net_to_driver_kobo = trip.fare_final_kobo - commission_kobo

        payment = Payment(
            trip_id=trip.id,
            provider=PaymentProvider.CASH,
            status=PaymentStatus.SUCCESS,
            amount_kobo=trip.fare_final_kobo,
            commission_kobo=commission_kobo,
            net_to_driver_kobo=net_to_driver_kobo,
            reference=f"CASH-{trip.id}",
            paid_at=datetime.now(timezone.utc),
        )
        self.db.add(payment)

        await self._credit_driver_wallet(payment)
        await self._debit_commission(payment)

        driver_profile = await self.db.get(DriverProfile, trip.driver_id)
        if driver_profile:
            debt_result = await self.db.execute(
                select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0))
                .where(
                    LedgerEntry.user_id == trip.driver_id,
                    LedgerEntry.amount_kobo < 0,
                    LedgerEntry.entry_type.in_(["commission_debit", "debt_settlement"]),
                )
            )
            debt = abs(debt_result.scalar() or 0)
            if debt > settings.driver_debt_limit_kobo:
                driver_profile.is_online = False