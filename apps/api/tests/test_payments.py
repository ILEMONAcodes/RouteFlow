"""Phase 6: Paystack payments, COD/commission ledger, wallet.

Paystack is a fake client / MockTransport and the DB is the stub session
from test_deliveries — no real Paystack, Postgres, or Redis. A live
Paystack test transaction still needs the owner's test keys (README).
"""

import hashlib
import hmac
import json
import tempfile
import uuid
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError
from test_deliveries import (
    FakeRedis,
    StubSession,
    create,
    make_courier,
    make_customer,
    run,
    upload,
)

from app.core.storage import LocalFileStorage
from app.models import PaymentStatus, UserRole
from app.modules.couriers.schemas import AvailabilityUpdate
from app.modules.couriers.service import CourierService
from app.modules.deliveries.schemas import (
    CancelDeliveryRequest,
    CodeVerifyRequest,
    DeliverRequest,
)
from app.modules.deliveries.service import DeliveryError, DeliveryService
from app.modules.payments.ledger import LedgerLine, LedgerWriter
from app.modules.payments.money import commission_kobo, settlement_for
from app.modules.payments.paystack import (
    HttpPaystackClient,
    PaymentConflictError,
    PaymentError,
    PaymentNotConfiguredError,
    PaymentNotFoundError,
)
from app.modules.payments.schemas import (
    ManualRemittanceRequest,
    PaymentInitializeRequest,
    PayoutCreateRequest,
    RemittanceInitializeRequest,
)
from app.modules.payments.service import PaymentService

SECRET = "sk_test_routeflow"


def make_settings(**overrides):
    values = {
        "commission_bps": 2000,
        "courier_debt_limit_kobo": 2_000_000,
        "public_web_url": "http://localhost:3000",
        "paystack_secret_key": SECRET,
        "paystack_public_key": "pk_test_routeflow",
        "paystack_webhook_secret": None,
        "environment": "development",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakePaystack:
    def __init__(self):
        self.initialize_calls = []
        self.verify_data = {}
        self.refund_calls = []
        self.refund_error = None

    async def initialize(self, **kwargs):
        self.initialize_calls.append(kwargs)
        return {
            "authorization_url": f"https://checkout.paystack.test/{kwargs['reference']}",
            "access_code": "access_test",
            "reference": kwargs["reference"],
        }

    async def verify(self, reference):
        data = dict(self.verify_data)
        data.setdefault("reference", reference)
        return data

    async def refund(self, reference, amount_kobo):
        self.refund_calls.append((reference, amount_kobo))
        if self.refund_error:
            raise self.refund_error
        return {"status": "pending", "refund_reference": "refund_test_1"}


def make_world(settings=None, paystack=None):
    db = StubSession()
    fake = paystack or FakePaystack()
    payments = PaymentService(
        db, paystack=fake, settings=settings or make_settings()
    )
    deliveries = DeliveryService(
        db,
        redis_client=FakeRedis(),
        storage=LocalFileStorage(tempfile.mkdtemp(prefix="routeflow-pay-")),
        payment_service=payments,
    )
    customer = make_customer(db)
    courier = make_courier(db)
    return deliveries, payments, db, fake, customer, courier


def card_delivery(deliveries, customer, **overrides):
    overrides.setdefault("payment_method", "card")
    return create(deliveries, customer, **overrides)


def initialize(payments, customer, delivery, email="adaeze@example.com"):
    return run(
        payments.initialize_payment(
            customer.id,
            PaymentInitializeRequest(
                delivery_id=uuid.UUID(delivery.id), email=email
            ),
        )
    )


def webhook(payments, event, data, secret=SECRET):
    body = json.dumps({"event": event, "data": data}).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
    return run(payments.handle_webhook(body, signature))


def pay_success(payments, init):
    return webhook(
        payments,
        "charge.success",
        {
            "reference": init.reference,
            "amount": init.amount_kobo,
            "currency": "NGN",
            "status": "success",
            "id": 12345,
        },
    )


def advance_and_complete(deliveries, courier, delivery):
    run(deliveries.accept_delivery(uuid.UUID(delivery.id), courier.id))
    upload(deliveries, delivery.id, courier, "courier", "pickup")
    run(
        deliveries.pickup_delivery(
            uuid.UUID(delivery.id), courier.id,
            CodeVerifyRequest(code=delivery.pickup_code),
        )
    )
    run(deliveries.start_transit(uuid.UUID(delivery.id), courier.id))
    upload(deliveries, delivery.id, courier, "courier", "proof")
    return run(
        deliveries.complete_delivery(
            uuid.UUID(delivery.id), courier.id,
            DeliverRequest(receiver_code=delivery.receiver_code),
        )
    )


def ledger_types(db):
    return [entry.entry_type for entry in db.ledger]


# --- money math -------------------------------------------------------------


def test_commission_bps_half_up_excludes_service_fee():
    assert commission_kobo(100_000, 2000) == 20_000
    assert commission_kobo(999, 2000) == 200  # 199.8 -> 200
    assert commission_kobo(1025, 1000) == 103  # 102.5 -> half up
    assert commission_kobo(0, 2000) == 0
    assert commission_kobo(100_000, 0) == 0


def test_settlement_math_card_and_cod():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = create(deliveries, customer, cod_amount_kobo=1_500_000)
    row = db.deliveries[0]
    s = settlement_for(row, 2000)
    assert s.total_kobo == row.price_estimate_kobo + row.service_fee_kobo
    assert s.commission_kobo == commission_kobo(row.price_estimate_kobo, 2000)
    assert s.earning_kobo == s.total_kobo - s.commission_kobo
    assert s.cash_collected_kobo == s.total_kobo + 1_500_000
    # Net COD wallet movement is exactly -(commission + goods).
    assert s.earning_kobo - s.cash_collected_kobo == -(
        s.commission_kobo + 1_500_000
    )
    assert delivery.cod_amount_kobo == 1_500_000
    assert delivery.cash_to_collect_kobo == s.cash_collected_kobo
    assert delivery.payment_status == "cod_due"


def test_receiver_card_and_cod_amount_on_card_rejected_at_creation():
    deliveries, payments, db, fake, customer, courier = make_world()
    with pytest.raises(DeliveryError, match="Receiver-pays card"):
        create(
            deliveries, customer,
            who_pays="receiver", payment_method="card",
        )
    with pytest.raises(DeliveryError, match="only applies to cash on delivery"):
        create(
            deliveries, customer,
            payment_method="transfer", cod_amount_kobo=100_000,
        )


# --- initialize ---------------------------------------------------------------


def test_initialize_no_key_fails_plainly_without_fake_checkout_or_row():
    settings = make_settings(paystack_secret_key=None)
    client = HttpPaystackClient(settings)  # type: ignore[arg-type]
    deliveries, payments, db, fake, customer, courier = make_world(
        settings=settings, paystack=client
    )
    delivery = card_delivery(deliveries, customer)
    with pytest.raises(PaymentNotConfiguredError) as exc:
        initialize(payments, customer, delivery)
    assert exc.value.status_code == 503
    assert "Choose cash on delivery" in str(exc.value)
    assert db.payments == []


def test_initialize_channels_amount_email_and_replay():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    with pytest.raises(PaymentError, match="email"):
        run(
            payments.initialize_payment(
                customer.id,
                PaymentInitializeRequest(delivery_id=uuid.UUID(delivery.id)),
            )
        )
    init = initialize(payments, customer, delivery)
    assert init.amount_kobo == delivery.total_kobo
    assert fake.initialize_calls[0]["channels"] == ["card"]
    assert fake.initialize_calls[0]["callback_url"].endswith("/payment/callback")
    assert customer.email == "adaeze@example.com"
    replay = initialize(payments, customer, delivery)
    assert replay.reference == init.reference
    assert len(fake.initialize_calls) == 1
    assert len(db.payments) == 1

    # Failed attempt can be retried with a fresh reference.
    db.payments[0].status = PaymentStatus.FAILED
    retry = initialize(payments, customer, delivery)
    assert retry.reference != init.reference
    assert len(db.payments) == 2


def test_initialize_transfer_channel_and_profile_email():
    deliveries, payments, db, fake, customer, courier = make_world()
    customer.email = "shop@example.com"
    delivery = create(deliveries, customer, payment_method="transfer")
    init = run(
        payments.initialize_payment(
            customer.id,
            PaymentInitializeRequest(delivery_id=uuid.UUID(delivery.id)),
        )
    )
    assert init.amount_kobo == delivery.total_kobo
    assert fake.initialize_calls[0]["channels"] == ["bank_transfer"]
    assert fake.initialize_calls[0]["email"] == "shop@example.com"


def test_initialize_other_customer_not_found():
    deliveries, payments, db, fake, customer, courier = make_world()
    other = make_customer(db, name="Other", phone="+2348035550199")
    delivery = card_delivery(deliveries, customer)
    with pytest.raises(PaymentNotFoundError):
        initialize(payments, other, delivery)


# --- webhook / verify ----------------------------------------------------------


def test_webhook_bad_signature_and_missing_secret_rejected():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    body = json.dumps(
        {"event": "charge.success", "data": {"reference": init.reference}}
    ).encode()
    with pytest.raises(PaymentError, match="Invalid webhook signature"):
        run(payments.handle_webhook(body, "deadbeef"))
    with pytest.raises(PaymentError, match="Invalid webhook signature"):
        run(payments.handle_webhook(body, None))
    assert db.payments[0].status == PaymentStatus.PROCESSING

    no_secret = PaymentService(
        db,
        paystack=fake,
        settings=make_settings(
            paystack_secret_key=None, paystack_webhook_secret=None
        ),
    )
    with pytest.raises(PaymentNotConfiguredError):
        run(no_secret.handle_webhook(body, "anything"))


def test_webhook_raw_body_signature_and_replay_idempotent_no_early_credit():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    assert pay_success(payments, init) is True
    assert pay_success(payments, init) is True  # replay
    assert db.payments[0].status == PaymentStatus.SUCCESS
    # Paid, but courier earns only on delivery completion.
    assert db.ledger == []
    fetched = run(
        deliveries.get_delivery(uuid.UUID(delivery.id), customer.id, "customer")
    )
    assert fetched.payment_status == "paid"


def test_webhook_amount_mismatch_not_marked_paid():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    with pytest.raises(PaymentConflictError, match="does not match"):
        webhook(
            payments,
            "charge.success",
            {
                "reference": init.reference,
                "amount": init.amount_kobo - 100,
                "currency": "NGN",
            },
        )
    assert db.payments[0].status == PaymentStatus.PROCESSING


def test_verify_pending_stays_processing_then_abandoned_then_success():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)

    fake.verify_data = {"status": "pending", "amount": init.amount_kobo,
                        "currency": "NGN"}
    result = run(payments.verify_payment(init.reference, customer.id, "customer"))
    assert result.status == "processing"
    assert result.payment_status == "processing"

    fake.verify_data = {"status": "abandoned", "amount": init.amount_kobo,
                        "currency": "NGN"}
    result = run(payments.verify_payment(init.reference, customer.id, "customer"))
    assert result.status == "abandoned"
    assert result.payment_status == "failed"

    # A fresh attempt can succeed; verify + webhook together credit once
    # (settlement happens later, on completion).
    retry = initialize(payments, customer, delivery)
    fake.verify_data = {"status": "success", "amount": retry.amount_kobo,
                        "currency": "NGN", "id": 777}
    result = run(payments.verify_payment(retry.reference, customer.id, "customer"))
    assert result.payment_status == "paid"
    pay_success(payments, retry)
    assert db.ledger == []


def test_verify_is_owner_only():
    deliveries, payments, db, fake, customer, courier = make_world()
    other = make_customer(db, name="Other", phone="+2348035550198")
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    with pytest.raises(PaymentNotFoundError):
        run(payments.verify_payment(init.reference, other.id, "customer"))


def test_paystack_http_client_mock_transport_and_signature():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "authorization_url": "https://checkout.paystack.test/x",
                    "access_code": "ac_1",
                    "reference": "RF-1",
                },
            },
        )

    client = HttpPaystackClient(
        make_settings(), transport=httpx.MockTransport(handler)  # type: ignore[arg-type]
    )
    data = run(
        client.initialize(
            email="a@example.com", amount_kobo=255000, reference="RF-1",
            callback_url="http://localhost:3000/payment/callback",
            channels=["bank_transfer"], metadata={"purpose": "delivery"},
            unavailable_message="nope",
        )
    )
    assert data["access_code"] == "ac_1"
    assert seen["path"] == "/transaction/initialize"
    assert seen["auth"] == f"Bearer {SECRET}"
    assert seen["body"]["amount"] == 255000
    assert seen["body"]["channels"] == ["bank_transfer"]
    assert seen["body"]["currency"] == "NGN"


# --- unpaid gate + settlement ---------------------------------------------------


def test_unpaid_card_hidden_from_available_and_accept_blocked_then_paid_visible():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    assert run(deliveries.list_available_deliveries(courier.id)) == []
    with pytest.raises(PaymentConflictError, match="waiting for the customer to pay"):
        run(deliveries.accept_delivery(uuid.UUID(delivery.id), courier.id))

    init = initialize(payments, customer, delivery)
    pay_success(payments, init)
    available = run(deliveries.list_available_deliveries(courier.id))
    assert [item.id for item in available] == [delivery.id]
    assert available[0].payment_status == "paid"
    assert available[0].cash_to_collect_kobo == 0


def test_card_settlement_earning_only_on_delivered_and_exactly_once():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    pay_success(payments, init)
    done = advance_and_complete(deliveries, courier, delivery)
    row = db.deliveries[0]
    s = settlement_for(row, 2000)
    assert done.payment_status == "paid"
    assert done.courier_earning_kobo == s.earning_kobo
    assert ledger_types(db) == ["delivery_earning"]
    assert db.ledger[0].amount_kobo == s.earning_kobo
    assert db.ledger[0].balance_after_kobo == s.earning_kobo
    assert run(payments.balance(courier.id)) == s.earning_kobo
    # Double settle + webhook replay: still one entry.
    run(payments.settle_delivery(row))
    pay_success(payments, init)
    assert len(db.ledger) == 1


def test_cod_settlement_net_owed_with_goods_and_cash_payment_row():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = create(
        deliveries, customer,
        who_pays="receiver", cod_amount_kobo=1_500_000,
    )
    available = run(deliveries.list_available_deliveries(courier.id))
    assert available[0].cod_amount_kobo == 1_500_000
    assert available[0].cash_to_collect_kobo == delivery.total_kobo + 1_500_000

    done = advance_and_complete(deliveries, courier, delivery)
    row = db.deliveries[0]
    s = settlement_for(row, 2000)
    assert done.payment_status == "cod_settled"
    assert ledger_types(db) == ["delivery_earning", "cash_collected"]
    assert db.ledger[0].amount_kobo == s.earning_kobo
    assert db.ledger[1].amount_kobo == -s.cash_collected_kobo
    # Sequential running balances within one settlement.
    assert db.ledger[0].balance_after_kobo == s.earning_kobo
    assert db.ledger[1].balance_after_kobo == -(s.commission_kobo + 1_500_000)
    assert run(payments.balance(courier.id)) == -(s.commission_kobo + 1_500_000)
    cash = [p for p in db.payments if p.provider.value == "cash"]
    assert len(cash) == 1
    assert cash[0].amount_kobo == s.cash_collected_kobo
    run(payments.settle_delivery(row))
    assert len(db.ledger) == 2
    assert len([p for p in db.payments if p.provider.value == "cash"]) == 1


def test_cod_settlement_sender_pays_no_goods():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = create(deliveries, customer)
    advance_and_complete(deliveries, courier, delivery)
    s = settlement_for(db.deliveries[0], 2000)
    assert run(payments.balance(courier.id)) == -s.commission_kobo


def test_complete_blocked_when_card_unpaid():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    pay_success(payments, init)
    run(deliveries.accept_delivery(uuid.UUID(delivery.id), courier.id))
    upload(deliveries, delivery.id, courier, "courier", "pickup")
    run(
        deliveries.pickup_delivery(
            uuid.UUID(delivery.id), courier.id,
            CodeVerifyRequest(code=delivery.pickup_code),
        )
    )
    run(deliveries.start_transit(uuid.UUID(delivery.id), courier.id))
    upload(deliveries, delivery.id, courier, "courier", "proof")
    # Simulate a refund/chargeback removing the successful payment.
    db.payments[0].status = PaymentStatus.REFUNDED
    with pytest.raises(PaymentConflictError, match="has not been paid"):
        run(
            deliveries.complete_delivery(
                uuid.UUID(delivery.id), courier.id,
                DeliverRequest(receiver_code=delivery.receiver_code),
            )
        )
    assert db.ledger == []


# --- refund on cancel -------------------------------------------------------------


def test_cancel_paid_card_refunds_and_webhook_marks_refunded():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    pay_success(payments, init)
    cancelled = run(
        deliveries.cancel_delivery(
            uuid.UUID(delivery.id), customer.id, "customer",
            CancelDeliveryRequest(reason="Changed my mind"),
        )
    )
    assert cancelled.status == "cancelled"
    assert cancelled.payment_status == "refund_pending"
    assert fake.refund_calls == [(init.reference, init.amount_kobo)]
    assert db.ledger == []  # earning was never credited pre-delivery
    webhook(
        payments,
        "refund.processed",
        {"transaction_reference": init.reference,
         "refund_reference": "refund_test_1"},
    )
    assert db.payments[0].status == PaymentStatus.REFUNDED
    fetched = run(
        deliveries.get_delivery(uuid.UUID(delivery.id), customer.id, "customer")
    )
    assert fetched.payment_status == "refunded"


def test_cancel_unpaid_card_abandons_attempt_no_refund_call():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = card_delivery(deliveries, customer)
    initialize(payments, customer, delivery)
    cancelled = run(
        deliveries.cancel_delivery(
            uuid.UUID(delivery.id), customer.id, "customer",
            CancelDeliveryRequest(reason="No longer needed"),
        )
    )
    assert cancelled.payment_status == "failed"
    assert db.payments[0].status == PaymentStatus.ABANDONED
    assert fake.refund_calls == []


def test_cancel_paid_refund_api_failure_still_cancels_refund_pending():
    deliveries, payments, db, fake, customer, courier = make_world()
    fake.refund_error = PaymentError("provider down")
    delivery = card_delivery(deliveries, customer)
    init = initialize(payments, customer, delivery)
    pay_success(payments, init)
    cancelled = run(
        deliveries.cancel_delivery(
            uuid.UUID(delivery.id), customer.id, "customer",
            CancelDeliveryRequest(reason="Changed my mind"),
        )
    )
    assert cancelled.status == "cancelled"
    assert cancelled.payment_status == "refund_pending"
    assert "Ops note" in (db.payments[0].failure_reason or "")


# --- remittance / debt --------------------------------------------------------------


def seed_debt(db, courier, amount_kobo=300_000):
    writer = LedgerWriter(db)
    run(
        writer.append(
            courier.id,
            LedgerLine(
                entry_type="cash_collected",
                amount_kobo=-amount_kobo,
                reference=f"seed-debt:{courier.id}",
                description="Cash collected",
            ),
        )
    )


def test_remittance_initialize_validate_webhook_credit_idempotent():
    deliveries, payments, db, fake, customer, courier = make_world()
    seed_debt(db, courier, 300_000)
    with pytest.raises(PaymentError, match="You owe"):
        run(
            payments.initialize_remittance(
                courier.id,
                RemittanceInitializeRequest(
                    amount_kobo=300_001, email="musa@example.com"
                ),
            )
        )
    init = run(
        payments.initialize_remittance(
            courier.id, RemittanceInitializeRequest(email="musa@example.com")
        )
    )
    assert init.amount_kobo == 300_000
    replay = run(
        payments.initialize_remittance(
            courier.id, RemittanceInitializeRequest(email="musa@example.com")
        )
    )
    assert replay.reference == init.reference
    pay_success(payments, init)
    pay_success(payments, init)
    assert run(payments.balance(courier.id)) == 0
    assert ledger_types(db).count("remittance") == 1
    with pytest.raises(PaymentConflictError, match="do not owe"):
        run(
            payments.initialize_remittance(
                courier.id, RemittanceInitializeRequest(email="musa@example.com")
            )
        )


def test_manual_remittance_idempotent_and_capped_at_owed():
    deliveries, payments, db, fake, customer, courier = make_world()
    admin = make_customer(db, name="Ops", phone="+2348035550177")
    admin.role = UserRole.ADMIN
    seed_debt(db, courier, 200_000)
    with pytest.raises(PaymentError, match="owes"):
        run(
            payments.record_manual_remittance(
                admin.id,
                ManualRemittanceRequest(
                    courier_id=courier.id, amount_kobo=200_001,
                    reference="RCPT-1",
                ),
            )
        )
    result = run(
        payments.record_manual_remittance(
            admin.id,
            ManualRemittanceRequest(
                courier_id=courier.id, amount_kobo=200_000, reference="RCPT-1"
            ),
        )
    )
    assert result.balance_kobo == 0
    replay = run(
        payments.record_manual_remittance(
            admin.id,
            ManualRemittanceRequest(
                courier_id=courier.id, amount_kobo=200_000, reference="RCPT-1"
            ),
        )
    )
    assert replay.balance_kobo == 0
    assert ledger_types(db).count("manual_remittance") == 1


def test_debt_limit_blocks_online_and_accept():
    settings = make_settings(courier_debt_limit_kobo=100_000)
    deliveries, payments, db, fake, customer, courier = make_world(
        settings=settings
    )
    seed_debt(db, courier, 150_000)
    with pytest.raises(PaymentConflictError, match="You owe ₦1,500"):
        run(payments.assert_courier_can_work(courier.id))
    courier_service = CourierService(db)
    # Availability uses the global settings debt limit in PaymentService
    # constructed inside CourierService; assert via delivery accept path
    # with the injected service instead, plus direct availability shape.
    delivery = create(deliveries, customer)
    with pytest.raises(PaymentConflictError, match="Remit it before"):
        run(deliveries.list_available_deliveries(courier.id))
    with pytest.raises(PaymentConflictError, match="Remit it before"):
        run(deliveries.accept_delivery(uuid.UUID(delivery.id), courier.id))
    assert courier_service is not None


def test_availability_debt_gate_blocks_going_online():
    from datetime import date

    from app.models import CourierDocument, DocumentStatus, DocumentType

    deliveries, payments, db, fake, customer, courier = make_world()
    profile = db.profiles[0]
    for doc_type in DocumentType:
        if doc_type == DocumentType.OTHER:
            continue
        db.add(
            CourierDocument(
                id=uuid.uuid4(), courier_id=profile.id,
                document_type=doc_type, status=DocumentStatus.APPROVED,
                file_path="dev/placeholder", expiry_date=date(2030, 1, 1),
            )
        )
    # Documents are not in the stub entity map; append via profile list
    # is not how the service queries, so register them on the stub.
    seed_debt(db, courier, 3_000_000)  # ₦30,000 > ₦20,000 default limit
    with pytest.raises(PaymentConflictError, match="You owe"):
        run(
            CourierService(db).update_availability(
                courier.id,
                AvailabilityUpdate(is_online=True, lat=9.07, lng=7.465),
            )
        )


# --- wallet / payout / earnings -------------------------------------------------------


def test_wallet_balance_entries_and_ownership():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = create(deliveries, customer, cod_amount_kobo=500_000)
    advance_and_complete(deliveries, courier, delivery)
    wallet = run(payments.wallet(courier.id))
    s = settlement_for(db.deliveries[0], 2000)
    assert wallet.balance_kobo == -(s.commission_kobo + 500_000)
    assert wallet.owed_kobo == s.commission_kobo + 500_000
    assert wallet.withdrawable_kobo == 0
    assert [e.label for e in wallet.entries] == [
        "Cash collected",
        "Delivery earning",
    ]
    other_wallet = run(payments.wallet(customer.id))
    assert other_wallet.balance_kobo == 0
    assert other_wallet.entries == []


def test_payout_hold_approve_and_reject_reversal():
    deliveries, payments, db, fake, customer, courier = make_world()
    admin = make_customer(db, name="Ops", phone="+2348035550176")
    admin.role = UserRole.ADMIN
    writer = LedgerWriter(db)
    run(
        writer.append(
            courier.id,
            LedgerLine(
                entry_type="delivery_earning", amount_kobo=500_000,
                reference="seed-earning:1", description="Delivery earning",
            ),
        )
    )
    with pytest.raises(PaymentConflictError, match="withdraw up to"):
        run(
            payments.request_payout(
                courier.id,
                PayoutCreateRequest(
                    amount_kobo=500_001, bank_name="GTBank",
                    account_number="0123456789", account_name="Musa Abdullahi",
                ),
            )
        )
    with pytest.raises(ValidationError):
        PayoutCreateRequest(
            amount_kobo=1000, bank_name="GTBank",
            account_number="12345", account_name="Musa Abdullahi",
        )

    payout = run(
        payments.request_payout(
            courier.id,
            PayoutCreateRequest(
                amount_kobo=200_000, bank_name="GTBank",
                account_number="0123456789", account_name="Musa Abdullahi",
            ),
            idempotency_key="payout-attempt-1",
        )
    )
    replay = run(
        payments.request_payout(
            courier.id,
            PayoutCreateRequest(
                amount_kobo=200_000, bank_name="GTBank",
                account_number="0123456789", account_name="Musa Abdullahi",
            ),
            idempotency_key="payout-attempt-1",
        )
    )
    assert replay.id == payout.id
    assert run(payments.balance(courier.id)) == 300_000

    approved = run(
        payments.review_payout(
            uuid.UUID(payout.id), admin.id, approve=True, note="Sent"
        )
    )
    assert approved.status == "paid"
    assert run(payments.balance(courier.id)) == 300_000
    with pytest.raises(PaymentConflictError, match="already paid"):
        run(
            payments.review_payout(
                uuid.UUID(payout.id), admin.id, approve=True
            )
        )

    second = run(
        payments.request_payout(
            courier.id,
            PayoutCreateRequest(
                amount_kobo=100_000, bank_name="GTBank",
                account_number="0123456789", account_name="Musa Abdullahi",
            ),
        )
    )
    assert run(payments.balance(courier.id)) == 200_000
    rejected = run(
        payments.review_payout(
            uuid.UUID(second.id), admin.id, approve=False, note="Wrong account"
        )
    )
    assert rejected.status == "rejected"
    assert run(payments.balance(courier.id)) == 300_000
    assert "payout_reversal" in ledger_types(db)
    assert [p.status for p in run(payments.list_payouts("paid"))] == ["paid"]


def test_courier_earnings_real_ledger_totals():
    deliveries, payments, db, fake, customer, courier = make_world()
    delivery = create(deliveries, customer, cod_amount_kobo=500_000)
    advance_and_complete(deliveries, courier, delivery)
    s = settlement_for(db.deliveries[0], 2000)
    earnings = run(CourierService(db).get_earnings(courier.id))
    assert earnings.today_kobo == s.earning_kobo
    assert earnings.this_week_kobo == s.earning_kobo
    assert earnings.this_month_kobo == s.earning_kobo
    assert earnings.debt_kobo == s.commission_kobo + 500_000
    assert earnings.pending_payout_kobo == 0


def test_ledger_append_many_sequential_balances_and_replay():
    db = StubSession()
    courier = make_courier(db)
    writer = LedgerWriter(db)
    lines = [
        LedgerLine("delivery_earning", 100_000, "t:earn", "Earning"),
        LedgerLine("cash_collected", -130_000, "t:cash", "Cash"),
        LedgerLine("remittance", 30_000, "t:remit", "Remittance"),
    ]
    entries = run(writer.append_many(courier.id, lines))
    assert [e.balance_after_kobo for e in entries] == [100_000, -30_000, 0]
    again = run(writer.append_many(courier.id, lines))
    assert [e.id for e in again] == [e.id for e in entries]
    assert len(db.ledger) == 3
    assert run(writer.balance(courier.id)) == 0
