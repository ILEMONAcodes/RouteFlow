"""Phase 7: admin OTP gate, rider documents, admin ops, price rules.

Stub DB + local temp storage only — no real Postgres, S3, SMS, or
browser. Live admin E2E steps are in the README.
"""

import tempfile
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException, Response
from image_fixtures import JPEG_BYTES as JPEG  # noqa: E402
from image_fixtures import PNG_BYTES as PNG  # noqa: E402
from image_fixtures import WEBP_BYTES as WEBP  # noqa: E402
from pydantic import ValidationError
from test_auth import make_service as make_auth_service
from test_deliveries import (
    FakeRedis,
    StubSession,
    create,
    make_courier,
    make_customer,
    run,
)

from app.core.security import create_access_token
from app.core.storage import LocalFileStorage
from app.models import (
    AuditLog,
    CourierDocument,
    CourierStatus,
    Delivery,
    DeliveryStatus,
    DocumentStatus,
    DocumentType,
    IncidentAlert,
    LedgerEntry,
    PackageType,
    PaymentMethod,
    Payout,
    PayoutStatus,
    PriceRule,
    User,
    UserRole,
    VehicleType,
    WhoPays,
)
from app.modules.admin.router import require_admin
from app.modules.admin.schemas import CourierActionRequest, DocumentReviewRequest
from app.modules.admin.service import AdminError, AdminService
from app.modules.auth.schemas import OTPRequest, OTPVerify
from app.modules.auth.service import AuthError
from app.modules.couriers.documents import (
    MAX_DOCUMENT_BYTES,
    REQUIRED_DOCUMENT_TYPES,
    DocumentError,
)
from app.modules.couriers.schemas import AvailabilityUpdate
from app.modules.couriers.service import CourierService
from app.modules.deliveries.service import DeliveryService
from app.modules.payments.schemas import ManualRemittanceRequest
from app.modules.payments.service import PaymentService
from app.modules.pricing.schemas import PriceRuleUpdate
from app.modules.pricing.service import PricingService

PDF = b"%PDF-1.7\nrouteflow document\n%%EOF"
FUTURE = date(2030, 1, 1)
PAST = date(2020, 1, 1)


class AdminStubSession(StubSession):
    def __init__(self):
        super().__init__()
        self.audits: list[AuditLog] = []
        self.price_rules: list[PriceRule] = []
        self.incidents: list[IncidentAlert] = []

    def _rows_for(self, entity):
        return {
            AuditLog: self.audits,
            PriceRule: self.price_rules,
            IncidentAlert: self.incidents,
        }.get(entity, super()._rows_for(entity))

    def add(self, obj):
        if isinstance(obj, AuditLog | PriceRule | IncidentAlert):
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            if getattr(obj, "created_at", None) is None:
                obj.created_at = datetime.now(UTC)
            self._rows_for(type(obj)).append(obj)
            return
        super().add(obj)

    async def delete(self, obj):
        rows = self._rows_for(type(obj))
        if obj in rows:
            rows.remove(obj)

    async def flush(self):
        await super().flush()
        for rows in (self.audits, self.price_rules, self.incidents):
            for obj in rows:
                if getattr(obj, "id", None) is None:
                    obj.id = uuid.uuid4()
                if getattr(obj, "created_at", None) is None:
                    obj.created_at = datetime.now(UTC)


def make_admin(db, phone="+2348035550190", active=True):
    admin = User(
        id=uuid.uuid4(), phone=phone, full_name="Ops Lead",
        role=UserRole.ADMIN, is_active=active, is_verified=True,
        created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
    )
    db.users.append(admin)
    return admin


def profile_of(db, courier):
    return next(p for p in db.profiles if p.user_id == courier.id)


def add_documents(db, profile, *, status=DocumentStatus.APPROVED, expiry=FUTURE,
                  types=REQUIRED_DOCUMENT_TYPES):
    docs = []
    for index, doc_type in enumerate(types):
        doc = CourierDocument(
            id=uuid.uuid4(), courier_id=profile.id, document_type=doc_type,
            status=status,
            file_path=(
                f"couriers/{profile.id}/documents/{doc_type.value}/"
                f"{index:032x}.jpg"
            ),
            expiry_date=expiry if doc_type != DocumentType.PROFILE_PHOTO else None,
            created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
        )
        db.documents.append(doc)
        docs.append(doc)
    return docs


def make_world(courier_status=CourierStatus.PENDING, online=False):
    db = AdminStubSession()
    storage = LocalFileStorage(tempfile.mkdtemp(prefix="routeflow-docs-"))
    admin = make_admin(db)
    courier = make_courier(db, status=courier_status, online=online)
    couriers = CourierService(db, storage=storage)
    deliveries = DeliveryService(
        db, redis_client=FakeRedis(), storage=storage
    )
    admin_service = AdminService(db, storage=storage, delivery_service=deliveries)
    return db, storage, admin, courier, couriers, deliveries, admin_service


def upload(  # noqa: PLR0913 - test helper with keyword options
        couriers, courier, doc_type="operating_permit", expiry=FUTURE,
           data=JPEG, content_type="image/jpeg"):
    return run(
        couriers.upload_document(courier.id, doc_type, expiry, data, content_type)
    )


# --- admin OTP ---------------------------------------------------------------


def test_existing_admin_can_sign_in_with_otp():
    service, db, sender = make_auth_service()
    admin = make_admin(db)
    run(service.request_otp(OTPRequest(phone="08035550190", role="admin")))
    assert sender.sent and sender.sent[0][0] == admin.phone
    tokens = run(
        service.verify_otp(
            OTPVerify(phone=admin.phone, code=sender.sent[0][1], role="admin"),
            Response(),
        )
    )
    assert tokens.role == "admin"
    assert tokens.is_new_user is False
    assert tokens.user_id == str(admin.id)


@pytest.mark.parametrize("kind", ["missing", "customer", "courier", "inactive_admin"])
def test_admin_otp_generic_for_non_admin_phones(kind):
    service, db, sender = make_auth_service()
    phone = "08035550142"
    if kind in ("customer", "courier"):
        db.users.append(User(
            id=uuid.uuid4(), phone="+2348035550142", full_name="Person",
            role=UserRole(kind), is_active=True, is_verified=True,
            created_at=datetime.now(UTC),
        ))
    elif kind == "inactive_admin":
        make_admin(db, phone="+2348035550142", active=False)
    # Generic success, but no SMS and no usable OTP.
    run(service.request_otp(OTPRequest(phone=phone, role="admin")))
    assert sender.sent == []
    assert db.otps == []
    with pytest.raises(AuthError, match="not correct or has expired"):
        run(service.verify_otp(
            OTPVerify(phone=phone, code="123456", role="admin"), Response()
        ))
    # Nobody was created or promoted.
    assert all(user.role != UserRole.ADMIN or kind == "inactive_admin"
               for user in db.users)
    if kind == "missing":
        assert db.users == []


def test_customer_code_cannot_become_admin_session():
    service, db, sender = make_auth_service()
    run(service.request_otp(OTPRequest(phone="08035550142", role="customer")))
    code = sender.sent[-1][1]
    run(service.verify_otp(
        OTPVerify(phone="08035550142", code=code, role="customer"), Response()
    ))
    # Fresh customer code, then try to spend it as admin.
    db.otps.clear()
    run(service.request_otp(OTPRequest(phone="08035550142", role="customer")))
    code = sender.sent[-1][1]
    with pytest.raises(AuthError, match="not correct or has expired"):
        run(service.verify_otp(
            OTPVerify(phone="08035550142", code=code, role="admin"), Response()
        ))
    assert db.users[0].role == UserRole.CUSTOMER
    # The real customer code was not consumed by the admin attempt.
    tokens = run(service.verify_otp(
        OTPVerify(phone="08035550142", code=code, role="customer"), Response()
    ))
    assert tokens.role == "customer"


def test_customer_and_courier_cannot_use_admin_endpoints():
    for role in ("customer", "courier"):
        token = type("T", (), {"role": role, "sub": uuid.uuid4()})()
        with pytest.raises(HTTPException) as exc:
            require_admin(token)
        assert exc.value.status_code == 403
        assert "admin accounts" in exc.value.detail

    # Through the real router: customer token gets 403, admin gets data.
    from fastapi.testclient import TestClient

    from app.main import app
    from app.modules.admin.router import get_admin_service

    db, _storage, admin, courier, _c, _d, admin_service = make_world()
    customer = make_customer(db)
    app.dependency_overrides[get_admin_service] = lambda: admin_service
    try:
        client = TestClient(app, raise_server_exceptions=False)
        for user in (customer, courier):
            token = create_access_token(
                {"sub": str(user.id), "role": user.role.value}
            )
            response = client.get(
                "/v1/admin/overview",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 403
        token = create_access_token({"sub": str(admin.id), "role": "admin"})
        response = client.get(
            "/v1/admin/overview", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200, response.text
        assert response.json()["pending_couriers"] == 1
        assert client.get("/v1/admin/overview").status_code == 401
    finally:
        app.dependency_overrides.clear()


# --- document upload -----------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "content_type"),
    [(JPEG, "image/jpeg"), (PNG, "image/png"), (WEBP, "image/webp"),
     (PDF, "application/pdf")],
)
def test_document_upload_happy_path_each_file_kind(data, content_type):
    db, _s, _a, courier, couriers, _d, _admin = make_world()
    result = upload(couriers, courier, data=data, content_type=content_type)
    assert result.status == "pending"
    assert result.document_type == "operating_permit"
    assert result.file_url and result.file_url.startswith("/v1/files/couriers/")
    assert "file_path" not in result.model_dump()
    listed = run(couriers.list_documents(courier.id))
    assert [doc.id for doc in listed] == [result.id]
    profile = run(couriers.get_profile(courier.id))
    assert profile.documents[0].file_url == result.file_url
    assert len(db.documents) == 1


@pytest.mark.parametrize(
    ("data", "content_type", "message"),
    [
        (b"", "image/jpeg", "empty"),
        (JPEG, "text/plain", "JPG, PNG, WebP, or PDF"),
        (PDF, "image/jpeg", "does not look like"),
        (JPEG, "application/pdf", "does not look like"),
        (b"x" * (MAX_DOCUMENT_BYTES + 1), "application/pdf", "larger than 10MB"),
    ],
)
def test_document_upload_rejects_bad_files(data, content_type, message):
    _db, _s, _a, courier, couriers, _d, _admin = make_world()
    with pytest.raises(DocumentError, match=message):
        upload(couriers, courier, data=data, content_type=content_type)


@pytest.mark.parametrize(
    "doc_type",
    ["operating_permit", "riding_license", "vehicle_insurance",
     "vehicle_inspection"],
)
def test_document_expiry_required_and_future(doc_type):
    _db, _s, _a, courier, couriers, _d, _admin = make_world()
    with pytest.raises(DocumentError, match="expiry date"):
        upload(couriers, courier, doc_type=doc_type, expiry=None)
    with pytest.raises(DocumentError, match="has passed"):
        upload(couriers, courier, doc_type=doc_type, expiry=PAST)
    with pytest.raises(DocumentError, match="has passed"):
        upload(couriers, courier, doc_type=doc_type, expiry=date.today())


@pytest.mark.parametrize("doc_type", ["courier_id", "profile_photo", "vehicle_photo"])
def test_document_expiry_optional_for_id_and_photos(doc_type):
    _db, _s, _a, courier, couriers, _d, _admin = make_world()
    result = upload(couriers, courier, doc_type=doc_type, expiry=None)
    assert result.expiry_date is None
    with pytest.raises(DocumentError, match="has passed"):
        upload(couriers, courier, doc_type=doc_type, expiry=PAST)


def test_reupload_replaces_resets_and_forces_approved_rider_offline():
    db, storage, admin, courier, couriers, _d, admin_service = make_world(
        courier_status=CourierStatus.APPROVED, online=True
    )
    profile = profile_of(db, courier)
    docs = add_documents(db, profile)
    permit = docs[0]
    permit.rejection_reason = "old reason"
    permit.reviewed_by = admin.id
    permit.reviewed_at = datetime.now(UTC)
    old_key = permit.file_path
    storage.put(old_key, JPEG, "image/jpeg")

    result = upload(couriers, courier, data=PDF, content_type="application/pdf")
    assert result.id == str(permit.id)  # same row replaced, not duplicated
    assert result.status == "pending"
    assert result.rejection_reason is None
    assert result.reviewed_at is None
    assert len([d for d in db.documents
                if d.document_type == DocumentType.OPERATING_PERMIT]) == 1
    assert profile.is_online is False
    assert profile.status == CourierStatus.APPROVED  # gate is documents
    with pytest.raises(Exception, match="could not be found"):
        storage.read(old_key)

    # Cannot go back online until re-approved.
    with pytest.raises(ValueError, match="documents must be approved"):
        run(couriers.update_availability(
            courier.id, AvailabilityUpdate(is_online=True, lat=9.07, lng=7.46)
        ))
    run(admin_service.review_document(
        admin.id, permit.id, DocumentReviewRequest(action="approve")
    ))
    online = run(couriers.update_availability(
        courier.id, AvailabilityUpdate(is_online=True, lat=9.07, lng=7.46)
    ))
    assert online.is_online is True


def test_document_file_owner_admin_only_and_traversal_rejected():
    db, _s, admin, courier, couriers, _d, _admin = make_world()
    other = make_courier(db, name="Other Rider", phone="+2348035550177")
    customer = make_customer(db)
    result = upload(couriers, courier)
    key = result.file_url.removeprefix("/v1/files/")
    data, content_type = run(couriers.get_document_file(key, courier.id, "courier"))
    assert data[:3] == b"\xff\xd8\xff" and content_type == "image/jpeg"
    data, _ = run(couriers.get_document_file(key, admin.id, "admin"))
    assert data[:3] == b"\xff\xd8\xff"
    for user, role in [(other, "courier"), (customer, "customer")]:
        with pytest.raises(DocumentError) as exc:
            run(couriers.get_document_file(key, user.id, role))
        assert exc.value.status_code == 404
    for bad_key in [
        "../secret.jpg",
        "couriers/../../etc/passwd",
        f"couriers/{profile_of(db, courier).id}/documents/operating_permit/../../x.jpg",
        "deliveries/not-a-uuid/pickup/" + "a" * 32 + ".jpg",
        key + "/extra",
    ]:
        with pytest.raises(DocumentError) as exc:
            run(couriers.get_document_file(bad_key, admin.id, "admin"))
        assert exc.value.status_code == 404


# --- approval / review ---------------------------------------------------------


def test_approve_blocked_with_plain_missing_list_then_succeeds():
    db, _s, admin, courier, _c, _d, admin_service = make_world()
    profile = profile_of(db, courier)
    with pytest.raises(AdminError) as exc:
        run(admin_service.approve_courier(admin.id, profile.id))
    assert exc.value.status_code == 409
    for label in ("Operating permit", "Courier ID", "Riding licence",
                   "Vehicle insurance", "Vehicle inspection", "Profile photo"):
        assert label in str(exc.value)

    docs = add_documents(db, profile, status=DocumentStatus.PENDING)
    with pytest.raises(AdminError, match="waiting for review"):
        run(admin_service.approve_courier(admin.id, profile.id))

    for doc in docs:
        run(admin_service.review_document(
            admin.id, doc.id, DocumentReviewRequest(action="approve")
        ))
        assert doc.reviewed_by == admin.id and doc.reviewed_at is not None
    detail = run(admin_service.approve_courier(admin.id, profile.user_id))
    assert detail.status == "approved"
    assert detail.missing_documents == []
    assert any(a.action == "courier.approve" for a in db.audits)
    assert sum(a.action == "courier_document.approve" for a in db.audits) == 6
    with pytest.raises(AdminError, match="already approved"):
        run(admin_service.approve_courier(admin.id, profile.id))


def test_approve_blocked_by_expired_document_and_licence():
    db, _s, admin, courier, _c, _d, admin_service = make_world()
    profile = profile_of(db, courier)
    docs = add_documents(db, profile)
    docs[3].expiry_date = PAST  # vehicle insurance
    with pytest.raises(AdminError, match="Vehicle insurance has expired"):
        run(admin_service.approve_courier(admin.id, profile.id))
    docs[3].expiry_date = FUTURE
    profile.license_expiry = PAST
    with pytest.raises(AdminError, match="licence expiry"):
        run(admin_service.approve_courier(admin.id, profile.id))


def test_document_reject_requires_reason_and_expired_approve_refused():
    db, _s, admin, courier, _c, _d, admin_service = make_world(
        courier_status=CourierStatus.APPROVED, online=True
    )
    profile = profile_of(db, courier)
    docs = add_documents(db, profile, status=DocumentStatus.PENDING)
    with pytest.raises(AdminError, match="rejection reason"):
        run(admin_service.review_document(
            admin.id, docs[0].id, DocumentReviewRequest(action="reject")
        ))
    result = run(admin_service.review_document(
        admin.id, docs[0].id,
        DocumentReviewRequest(action="reject", rejection_reason="Blurry photo"),
    ))
    assert result.status == "rejected"
    assert result.rejection_reason == "Blurry photo"
    assert profile.is_online is False  # required doc rejected -> offline
    assert any(a.action == "courier_document.reject" for a in db.audits)

    docs[1].expiry_date = PAST
    with pytest.raises(AdminError, match="expired"):
        run(admin_service.review_document(
            admin.id, docs[1].id, DocumentReviewRequest(action="approve")
        ))


def test_reject_suspend_reinstate_guards_and_offline():
    db, _s, admin, courier, _c, _d, admin_service = make_world(
        courier_status=CourierStatus.APPROVED, online=True
    )
    profile = profile_of(db, courier)
    docs = add_documents(db, profile)

    with pytest.raises(AdminError, match="Give a reason"):
        run(admin_service.suspend_courier(
            admin.id, profile.id, CourierActionRequest()
        ))
    detail = run(admin_service.suspend_courier(
        admin.id, profile.id, CourierActionRequest(reason="Customer complaint")
    ))
    assert detail.status == "suspended" and profile.is_online is False
    with pytest.raises(AdminError, match="Reinstate"):
        run(admin_service.approve_courier(admin.id, profile.id))

    # Documents expired while suspended -> reinstate lands on pending.
    docs[0].expiry_date = PAST
    detail = run(admin_service.reinstate_courier(admin.id, profile.id))
    assert detail.status == "pending"
    assert any("expired" in item for item in detail.missing_documents)
    with pytest.raises(AdminError, match="Only a suspended"):
        run(admin_service.reinstate_courier(admin.id, profile.id))
    with pytest.raises(AdminError, match="Only an approved"):
        run(admin_service.suspend_courier(
            admin.id, profile.id, CourierActionRequest(reason="again")
        ))

    docs[0].expiry_date = FUTURE
    run(admin_service.approve_courier(admin.id, profile.id))
    run(admin_service.suspend_courier(
        admin.id, profile.id, CourierActionRequest(reason="Check")
    ))
    detail = run(admin_service.reinstate_courier(admin.id, profile.id))
    assert detail.status == "approved"

    with pytest.raises(AdminError, match="Give a reason"):
        run(admin_service.reject_courier(
            admin.id, profile.id, CourierActionRequest(reason="  ")
        ))
    profile.is_online = True
    detail = run(admin_service.reject_courier(
        admin.id, profile.id, CourierActionRequest(reason="Fake permit")
    ))
    assert detail.status == "rejected" and profile.is_online is False
    actions = [a.action for a in db.audits]
    assert "courier.suspend" in actions
    assert "courier.reinstate" in actions
    assert "courier.reject" in actions


def test_courier_list_search_status_and_detail():
    db, _s, _a, courier, _c, _d, admin_service = make_world()
    profile = profile_of(db, courier)
    add_documents(db, profile, status=DocumentStatus.PENDING)
    db.ledger.append(LedgerEntry(
        id=uuid.uuid4(), user_id=courier.id, delivery_id=None,
        entry_type="cash_collected", amount_kobo=-250_000,
        balance_after_kobo=-250_000, reference="test-owed",
        description="owed", created_at=datetime.now(UTC),
    ))
    assert len(run(admin_service.list_couriers(status="pending"))) == 1
    assert run(admin_service.list_couriers(status="approved")) == []
    assert run(admin_service.list_couriers(status="online")) == []
    for search in ("Musa", "5550102", profile.license_number, "ABC-123XY",
                   str(profile.id)[:8]):
        assert len(run(admin_service.list_couriers(search=search))) == 1, search
    assert run(admin_service.list_couriers(search="nobody")) == []
    item = run(admin_service.list_couriers())[0]
    assert item.owed_kobo == 250_000
    assert item.documents_pending == 6
    assert item.documents_approved == 0
    detail = run(admin_service.get_courier(courier.id))  # user ID also works
    assert detail.id == str(profile.id)
    assert detail.vehicles[0].plate_number == "ABC-123XY"
    assert len(detail.documents) == 6
    assert all(doc.file_url for doc in detail.documents)


# --- overview ------------------------------------------------------------------


def make_delivery(db, customer, courier=None, **overrides):
    now = overrides.pop("requested_at", datetime.now(UTC))
    delivery = Delivery(
        id=uuid.uuid4(), customer_id=customer.id,
        courier_id=courier.id if courier else None,
        status=overrides.pop("status", DeliveryStatus.REQUESTED),
        vehicle_type=VehicleType.BIKE, speed="standard",
        package_type=PackageType.SMALL_PARCEL, quantity=1, fragile=False,
        receiver_name="Aisha Bello", receiver_phone="+2348035550142",
        who_pays=WhoPays.SENDER,
        payment_method=PaymentMethod.CASH_ON_DELIVERY,
        pickup_lat=Decimal("9.07"), pickup_lng=Decimal("7.465"),
        pickup_address="Wuse Market", dropoff_lat=Decimal("9.109"),
        dropoff_lng=Decimal("7.406"), dropoff_address="Gwarimpa gate",
        price_estimate_kobo=overrides.pop("price_estimate_kobo", 200_000),
        service_fee_kobo=overrides.pop("service_fee_kobo", 20_000),
        commission_kobo=overrides.pop("commission_kobo", None),
        cod_amount_kobo=0, requested_at=now,
        created_at=now, updated_at=now, **overrides,
    )
    db.deliveries.append(delivery)
    return delivery


def test_overview_counts_money_and_lagos_boundary():
    db, _s, _a, courier, _c, _d, admin_service = make_world()
    profile = profile_of(db, courier)
    add_documents(db, profile, status=DocumentStatus.PENDING)
    customer = make_customer(db)
    other_courier = make_courier(
        db, name="Second Rider", phone="+2348035550166",
        status=CourierStatus.APPROVED, online=True,
    )
    # 2026-01-02 00:30 in Lagos == 2026-01-01 23:30 UTC.
    now = datetime(2026, 1, 1, 23, 30, tzinfo=UTC)
    # Delivered 00:15 Lagos today (23:15 UTC yesterday): counts.
    make_delivery(
        db, customer, courier, status=DeliveryStatus.DELIVERED,
        requested_at=now - timedelta(hours=2),
        delivered_at=datetime(2026, 1, 1, 23, 15, tzinfo=UTC),
        commission_kobo=40_000,
    )
    # Delivered 23:30 Lagos yesterday (22:30 UTC): does not count today.
    make_delivery(
        db, customer, courier, status=DeliveryStatus.DELIVERED,
        requested_at=now - timedelta(hours=3),
        delivered_at=datetime(2026, 1, 1, 22, 30, tzinfo=UTC),
        commission_kobo=40_000,
    )
    # Second delivered today without stored commission: 20% of ₦1,000
    # estimate + ₦200 service fee = ₦400 revenue; GMV ₦1,200.
    make_delivery(
        db, customer, courier, status=DeliveryStatus.DELIVERED,
        requested_at=now - timedelta(minutes=50),
        delivered_at=now - timedelta(minutes=5),
        price_estimate_kobo=100_000, commission_kobo=None,
    )
    # Waiting: one due now (oldest 30 min), one scheduled far ahead and
    # one expired — only the first counts as waiting.
    make_delivery(db, customer, requested_at=now - timedelta(minutes=30),
                  expires_at=now + timedelta(minutes=30))
    make_delivery(db, customer, requested_at=now - timedelta(minutes=10),
                  scheduled_for=now + timedelta(hours=5),
                  expires_at=now + timedelta(hours=6))
    make_delivery(db, customer, requested_at=now - timedelta(hours=1),
                  expires_at=now - timedelta(minutes=1))
    make_delivery(db, customer, courier, status=DeliveryStatus.IN_TRANSIT,
                  requested_at=now - timedelta(minutes=20))
    make_delivery(db, customer, courier, status=DeliveryStatus.FAILED,
                  requested_at=now - timedelta(minutes=15),
                  failed_at=now - timedelta(minutes=2))

    for user, amount, ref in [
        (courier, -300_000, "owed-1"),
        (other_courier, 100_000, "earn-1"),
        (other_courier, -50_000, "cash-1"),
        (customer, -999_000, "not-a-rider"),
    ]:
        db.ledger.append(LedgerEntry(
            id=uuid.uuid4(), user_id=user.id, delivery_id=None,
            entry_type="cash_collected", amount_kobo=amount,
            balance_after_kobo=amount, reference=ref, description=ref,
            created_at=now,
        ))
    db.payouts.append(Payout(
        id=uuid.uuid4(), courier_id=other_courier.id, amount_kobo=50_000,
        bank_name="Test Bank", account_number="0123456789",
        account_name="Second Rider", status=PayoutStatus.PENDING,
        reference="payout-test-1", created_at=now, updated_at=now,
    ))

    overview = run(admin_service.overview(now=now))
    assert overview.deliveries_today == 4  # requested since Lagos midnight
    assert overview.delivered_today == 2
    assert overview.failed_today == 1
    assert overview.active_by_status == {
        "requested": 3, "assigned": 0, "picked_up": 0, "in_transit": 1,
    }
    assert overview.unassigned_waiting == 1
    assert overview.oldest_wait_minutes == 30
    assert overview.online_couriers == 1
    assert overview.pending_couriers == 1
    assert overview.pending_documents == 6
    assert overview.pending_payouts == 1
    assert overview.pending_payouts_kobo == 50_000
    assert overview.cod_owed_kobo == 300_000
    assert overview.gmv_today_kobo == 220_000 + 120_000
    # (40_000 commission + 20_000 fee) + (20_000 commission + 20_000 fee)
    assert overview.revenue_today_kobo == 100_000


def test_overview_empty_is_honest_zeroes():
    _db, _s, _a, _courier, _c, _d, admin_service = make_world()
    overview = run(admin_service.overview())
    assert overview.deliveries_today == 0
    assert overview.unassigned_waiting == 0
    assert overview.oldest_wait_minutes is None
    assert overview.cod_owed_kobo == 0
    assert overview.revenue_today_kobo == 0
    assert run(admin_service.list_incident_alerts()) == []


# --- deliveries admin ------------------------------------------------------------


def test_admin_deliveries_filter_search_detail_redacted_and_cancel():
    db, _s, admin, courier, _c, deliveries, admin_service = make_world(
        courier_status=CourierStatus.APPROVED, online=True
    )
    customer = make_customer(db)
    created = create(deliveries, customer)
    other = create(
        deliveries, make_customer(db, name="Bello Shop",
                                  phone="+2348035550133"),
        receiver_name="Chidi Okafor", pickup_address="Banex Plaza",
    )
    assert len(run(admin_service.list_deliveries(status="requested"))) == 2
    assert run(admin_service.list_deliveries(status="delivered")) == []
    for search in ("Aisha", "5550142", "Wuse", "Gwarimpa", "Adaeze",
                   created.id[:8]):
        found = run(admin_service.list_deliveries(search=search))
        assert any(item.id == created.id for item in found), search
    assert [i.id for i in run(admin_service.list_deliveries(search="Banex"))] == [
        other.id
    ]

    run(deliveries.accept_delivery(uuid.UUID(created.id), courier.id))
    assert [i.id for i in run(admin_service.list_deliveries(search="Musa"))] == [
        created.id
    ]
    detail = run(admin_service.get_delivery_detail(admin.id, uuid.UUID(created.id)))
    assert detail.pickup_code is None and detail.receiver_code is None
    assert detail.customer_name == "Adaeze Shop"
    assert detail.courier["full_name"] == "Musa Abdullahi"
    assert [event.event_type for event in detail.events] == [
        "created", "assigned",
    ]
    assert detail.payment_status == "cod_due"

    cancelled = run(admin_service.cancel_delivery(
        admin.id, uuid.UUID(created.id), "Customer asked the office to cancel"
    ))
    assert cancelled.status == "cancelled"
    assert cancelled.cancelled_by_role == "admin"
    assert cancelled.events[-1].actor_role == "admin"
    assert any(a.action == "delivery.cancel" for a in db.audits)
    with pytest.raises(AdminError, match="Only a requested or assigned"):
        run(admin_service.cancel_delivery(
            admin.id, uuid.UUID(created.id), "again please"
        ))


# --- price rules / money admin ---------------------------------------------------


def test_price_rules_effective_defaults_then_update_creates_rule():
    db, _s, admin, _courier, _c, _d, admin_service = make_world()
    pricing = PricingService(db)
    rules = run(admin_service.get_price_rules())
    assert [rule.vehicle_type for rule in rules] == ["bike", "car", "van"]
    assert all(rule.is_default and rule.id is None for rule in rules)
    bike = rules[0]
    assert (bike.base_kobo, bike.per_km_kobo, bike.service_fee_kobo) == (
        120_000, 11_000, 20_000,
    )

    updated = run(pricing.update_price_rule(
        "bike",
        PriceRuleUpdate(base_kobo=150_000, per_km_kobo=13_000),
        admin_id=admin.id,
    ))
    assert updated.is_default is False and updated.id is not None
    # Untouched fields keep placeholder values.
    assert updated.service_fee_kobo == 20_000
    assert updated.rounding_increment_kobo == 5_000
    rules = run(admin_service.get_price_rules())
    assert rules[0].base_kobo == 150_000 and rules[0].is_default is False
    assert rules[1].is_default is True
    assert any(a.action == "price_rule.create" for a in db.audits)

    updated = run(pricing.update_price_rule(
        "bike", PriceRuleUpdate(service_fee_kobo=25_000), admin_id=admin.id
    ))
    assert updated.base_kobo == 150_000
    assert updated.service_fee_kobo == 25_000
    assert len(db.price_rules) == 1
    assert any(a.action == "price_rule.update" for a in db.audits)

    with pytest.raises(ValueError, match="base price or a per-kilometre"):
        run(pricing.update_price_rule(
            "car", PriceRuleUpdate(base_kobo=0, per_km_kobo=0), admin_id=admin.id
        ))
    with pytest.raises(ValidationError):
        PriceRuleUpdate(base_kobo=999_000_000)  # sane ceiling


def test_payout_list_names_review_audit_and_manual_remittance_by_phone():
    db, _s, admin, courier, _c, _d, _admin = make_world(
        courier_status=CourierStatus.APPROVED, online=True
    )
    payments = PaymentService(db)
    payout = Payout(
        id=uuid.uuid4(), courier_id=courier.id, amount_kobo=80_000,
        bank_name="Test Bank", account_number="0123456789",
        account_name="Musa Abdullahi", status=PayoutStatus.PENDING,
        reference="payout-admin-1", created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db.payouts.append(payout)
    listed = run(payments.list_payouts("pending"))
    assert listed[0].courier_name == "Musa Abdullahi"
    assert listed[0].courier_phone == courier.phone
    assert listed[0].account_number == "0123456789"

    reviewed = run(payments.review_payout(
        payout.id, admin.id, approve=True, note="Sent by transfer"
    ))
    assert reviewed.status == "paid"
    assert reviewed.courier_name == "Musa Abdullahi"
    assert any(a.action == "payout.approve" for a in db.audits)

    db.ledger.append(LedgerEntry(
        id=uuid.uuid4(), user_id=courier.id, delivery_id=None,
        entry_type="cash_collected", amount_kobo=-500_000,
        balance_after_kobo=-500_000, reference="owed-manual",
        description="owed", created_at=datetime.now(UTC),
    ))
    result = run(payments.record_manual_remittance(
        admin.id,
        ManualRemittanceRequest(
            courier_phone="08035550102", amount_kobo=200_000,
            reference="OFFICE-1", note="Cash at office",
        ),
    ))
    assert result.courier_id == str(courier.id)
    assert result.owed_kobo == 300_000
    assert any(a.action == "remittance.manual_record" for a in db.audits)
    # Replay is idempotent and does not double-audit the money movement.
    replay = run(payments.record_manual_remittance(
        admin.id,
        ManualRemittanceRequest(
            courier_id=courier.id, amount_kobo=200_000, reference="OFFICE-1"
        ),
    ))
    assert replay.owed_kobo == 300_000
    assert sum(a.action == "remittance.manual_record" for a in db.audits) == 1
