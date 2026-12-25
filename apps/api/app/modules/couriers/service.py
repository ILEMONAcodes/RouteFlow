import contextlib
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.images import ImageSanitizationError, sanitize_image
from app.core.storage import (
    FileStorage,
    LocalFileStorage,
    StorageError,
    get_storage,
    is_document_key,
)
from app.core.time import lagos_period_starts
from app.models import (
    CourierDocument,
    CourierLocation,
    CourierProfile,
    CourierStatus,
    CourierVehicle,
    DocumentStatus,
    LedgerEntry,
    Payout,
    PayoutStatus,
    User,
    UserRole,
)
from app.modules.couriers.documents import (
    REQUIRED_DOCUMENT_TYPES,
    DocumentError,
    document_problems,
    document_response,
    latest_by_type,
    new_document_key,
    parse_document_type,
    validate_document_file,
    validate_expiry,
)
from app.modules.couriers.schemas import (
    AvailabilityUpdate,
    CourierDocumentResponse,
    CourierOnboardingRequest,
    CourierProfileResponse,
    CourierVehicleResponse,
    EarningsResponse,
)
from app.modules.payments.service import PaymentService

settings = get_settings()


class CourierService:
    def __init__(self, db: AsyncSession, storage: FileStorage | None = None):
        self.db = db
        self._storage = storage

    @property
    def storage(self) -> FileStorage:
        if self._storage is None:
            self._storage = get_storage()
        return self._storage

    def _storage_or_none(self) -> FileStorage | None:
        # Profile/list reads should still work if storage is misconfigured;
        # uploads fail loudly instead (see upload_document).
        try:
            return self.storage
        except StorageError:
            return None

    async def onboard_courier(
        self, user_id: UUID, data: CourierOnboardingRequest
    ) -> CourierProfileResponse:
        user = await self.db.get(User, user_id)
        if not user or user.role != UserRole.COURIER:
            raise ValueError("Courier user not found")

        existing = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == user_id)
        )
        if existing.scalars().first():
            raise ValueError("Courier profile already exists")

        if data.full_name:
            user.full_name = data.full_name

        license_expiry = data.license_expiry
        if license_expiry <= date.today():
            raise ValueError(
                "Enter a riding licence expiry date in the future. "
                "An expired licence cannot be approved."
            )

        profile = CourierProfile(
            user_id=user_id,
            license_number=data.license_number,
            license_expiry=license_expiry,
            license_class=data.license_class,
            status=CourierStatus.PENDING,
        )
        self.db.add(profile)
        await self.db.flush()

        vehicle = CourierVehicle(
            courier_id=profile.id,
            plate_number=data.vehicle.plate_number.upper(),
            make=data.vehicle.make,
            model=data.vehicle.model,
            year=data.vehicle.year,
            color=data.vehicle.color,
            vehicle_type=data.vehicle.vehicle_type,
        )
        self.db.add(vehicle)
        await self.db.flush()

        return await self.get_profile(user_id)

    async def get_profile(self, user_id: UUID) -> CourierProfileResponse:
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == user_id)
        )
        profile = result.scalars().first()
        if not profile:
            raise ValueError("Rider profile not found")

        vehicles_result = await self.db.execute(
            select(CourierVehicle).where(
                CourierVehicle.courier_id == profile.id,
                CourierVehicle.is_active.is_(True),
            )
        )
        vehicles = vehicles_result.scalars().all()

        docs_result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.courier_id == profile.id)
        )
        documents = docs_result.scalars().all()

        return CourierProfileResponse(
            id=str(profile.id),
            user_id=str(profile.user_id),
            status=profile.status.value,
            license_number=profile.license_number,
            license_expiry=profile.license_expiry,
            license_class=profile.license_class,
            rating=float(profile.rating),
            total_deliveries=profile.total_deliveries,
            acceptance_rate=float(profile.acceptance_rate),
            cancellation_rate=float(profile.cancellation_rate),
            is_online=profile.is_online,
            current_lat=float(profile.current_lat) if profile.current_lat else None,
            current_lng=float(profile.current_lng) if profile.current_lng else None,
            last_location_update=profile.last_location_update,
            vehicles=[CourierVehicleResponse.model_validate(v) for v in vehicles],
            documents=self._document_responses(list(documents)),
        )

    def _document_responses(
        self, documents: list[CourierDocument]
    ) -> list[CourierDocumentResponse]:
        by_type = latest_by_type(documents)
        ordered = [by_type[t] for t in REQUIRED_DOCUMENT_TYPES if t in by_type]
        ordered.extend(
            doc for doc_type, doc in by_type.items()
            if doc_type not in REQUIRED_DOCUMENT_TYPES
        )
        storage = self._storage_or_none()
        return [document_response(doc, storage) for doc in ordered]

    async def list_documents(self, user_id: UUID) -> list[CourierDocumentResponse]:
        profile = await self._get_profile_by_user(user_id)
        result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.courier_id == profile.id)
        )
        return self._document_responses(list(result.scalars().all()))

    async def upload_document(
        self,
        user_id: UUID,
        document_type_value: str,
        expiry_date: date | None,
        data: bytes,
        content_type: str | None,
    ) -> CourierDocumentResponse:
        """Store one rider document privately and reset it to pending.

        Re-uploading the same type replaces the file on the same row,
        clears any rejection/review, and — for a required document on an
        approved rider — forces the rider offline until an admin
        re-approves it. The profile status itself stays approved; the
        document gate is what blocks going online again.
        """
        profile = await self._get_profile_by_user(user_id)
        document_type = parse_document_type(document_type_value)
        validate_expiry(document_type, expiry_date)
        extension, canonical_type = validate_document_file(data, content_type)
        if extension != "pdf":
            # Images are decoded/re-encoded with EXIF and other metadata
            # stripped; PDFs pass through unchanged for now (documented
            # launch TODO — PDF metadata is not stripped).
            try:
                sanitized = sanitize_image(data, extension)
            except ImageSanitizationError as exc:
                raise DocumentError(str(exc)) from exc
            data = sanitized.data
            extension = sanitized.extension
            canonical_type = sanitized.content_type
        try:
            storage = self.storage
        except StorageError as exc:
            raise DocumentError(str(exc), 503) from exc

        key = new_document_key(profile.id, document_type, extension)
        try:
            storage.put(key, data, canonical_type)
        except StorageError as exc:
            raise DocumentError(str(exc), 503) from exc

        result = await self.db.execute(
            select(CourierDocument).where(
                CourierDocument.courier_id == profile.id,
                CourierDocument.document_type == document_type,
            )
        )
        existing = list(result.scalars().all())
        document = latest_by_type(existing).get(document_type)
        old_keys = [doc.file_path for doc in existing if is_document_key(doc.file_path)]
        try:
            if document is None:
                document = CourierDocument(
                    courier_id=profile.id,
                    document_type=document_type,
                    file_path=key,
                    expiry_date=expiry_date,
                    status=DocumentStatus.PENDING,
                )
                self.db.add(document)
            else:
                document.file_path = key
                document.expiry_date = expiry_date
                document.status = DocumentStatus.PENDING
                document.rejection_reason = None
                document.reviewed_by = None
                document.reviewed_at = None
                document.updated_at = datetime.now(UTC)
            # Collapse any legacy duplicate rows for this type.
            for duplicate in existing:
                if duplicate is not document and hasattr(self.db, "delete"):
                    await self.db.delete(duplicate)
            if (
                profile.status == CourierStatus.APPROVED
                and document_type in REQUIRED_DOCUMENT_TYPES
            ):
                await self.force_offline(profile)
            await self.db.flush()
        except Exception:
            storage.delete(key)
            raise
        for old_key in old_keys:
            if old_key != key:
                storage.delete(old_key)
        return document_response(document, storage)

    async def get_document_file(
        self, key: str, user_id: UUID, user_role: str
    ) -> tuple[bytes, str]:
        """Read a locally stored rider document after an ownership check.

        Owner rider or admin only. Everyone else gets the same 404 as a
        missing/malformed key, so document existence is not leaked.
        With S3 configured, responses carry presigned URLs instead.
        """
        if not is_document_key(key):
            raise DocumentError("We could not find that document.", 404)
        result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.file_path == key)
        )
        document = result.scalars().first()
        if document is None:
            raise DocumentError("We could not find that document.", 404)
        profile = await self.db.get(CourierProfile, document.courier_id)
        is_owner = (
            user_role == "courier"
            and profile is not None
            and profile.user_id == user_id
        )
        if not is_owner and user_role != "admin":
            raise DocumentError("We could not find that document.", 404)
        storage = self._storage_or_none()
        if not isinstance(storage, LocalFileStorage):
            raise DocumentError("We could not find that document.", 404)
        try:
            return storage.read(key)
        except StorageError as exc:
            raise DocumentError("We could not find that document.", 404) from exc

    async def force_offline(self, profile: CourierProfile) -> None:
        """Take a rider offline in the DB and clear Redis presence."""
        was_online = profile.is_online
        profile.is_online = False
        if was_online:
            with contextlib.suppress(Exception):
                await self._update_redis_location(profile.user_id, None, None, False)

    async def update_availability(
        self, user_id: UUID, data: AvailabilityUpdate
    ) -> CourierProfileResponse:
        profile = await self._get_profile_by_user(user_id)

        if data.is_online:
            if profile.status != CourierStatus.APPROVED:
                raise ValueError(
                    "You cannot go online yet. Your rider account is still waiting for approval."
                )
            if not await self._has_valid_documents(profile):
                raise ValueError(
                    "You cannot go online yet. Your documents must be approved and not expired."
                )
            if data.lat is None or data.lng is None:
                raise ValueError("Turn on location so we can send you nearby requests.")
            # COD debt ceiling: remit before taking more cash jobs.
            await PaymentService(self.db).assert_courier_can_work(user_id)

        profile.is_online = data.is_online
        if data.lat is not None:
            profile.current_lat = Decimal(str(data.lat))
        if data.lng is not None:
            profile.current_lng = Decimal(str(data.lng))
        profile.last_location_update = datetime.now(UTC)

        if data.is_online:
            loc = CourierLocation(
                courier_id=user_id,
                lat=Decimal(str(data.lat)),
                lng=Decimal(str(data.lng)),
                heading=Decimal(str(data.heading)) if data.heading else None,
                speed_kmh=Decimal(str(data.speed_kmh)) if data.speed_kmh else None,
                is_online=True,
            )
            self.db.add(loc)
        else:
            await self._update_redis_location(user_id, None, None, False)

        await self.db.flush()
        return await self.get_profile(user_id)

    async def get_earnings(self, user_id: UUID) -> EarningsResponse:
        """Real ledger-derived earnings.

        Today/week/month sum delivery_earning entries only (remittances
        and payout reversals are not earnings). Pending payout is the
        sum of payout requests awaiting ops transfer; debt is how far
        the wallet balance is below zero (COD cash owed).
        """
        await self._get_profile_by_user(user_id)  # 404 if no courier profile
        # Africa/Lagos calendar boundaries: Abuja "today", not UTC today.
        today_start, week_start, month_start = lagos_period_starts()

        result = await self.db.execute(
            select(LedgerEntry).where(LedgerEntry.user_id == user_id)
        )
        entries = list(result.scalars().all())
        balance = sum(entry.amount_kobo for entry in entries)

        def earned_since(start: datetime) -> int:
            total = 0
            for entry in entries:
                if entry.entry_type != "delivery_earning":
                    continue
                created = entry.created_at
                if created is None:
                    continue
                if created.tzinfo is None:
                    created = created.replace(tzinfo=UTC)
                if created >= start:
                    total += entry.amount_kobo
            return total

        payout_result = await self.db.execute(
            select(Payout).where(
                Payout.courier_id == user_id,
                Payout.status == PayoutStatus.PENDING,
            )
        )
        pending_payout_kobo = sum(
            payout.amount_kobo for payout in payout_result.scalars().all()
        )

        return EarningsResponse(
            today_kobo=earned_since(today_start),
            this_week_kobo=earned_since(week_start),
            this_month_kobo=earned_since(month_start),
            pending_payout_kobo=pending_payout_kobo,
            debt_kobo=max(0, -balance),
        )

    async def _get_profile_by_user(self, user_id: UUID) -> CourierProfile:
        result = await self.db.execute(
            select(CourierProfile).where(CourierProfile.user_id == user_id)
        )
        profile = result.scalars().first()
        if not profile:
            raise ValueError("Rider profile not found")
        return profile

    async def _has_valid_documents(self, profile: CourierProfile) -> bool:
        result = await self.db.execute(
            select(CourierDocument).where(CourierDocument.courier_id == profile.id)
        )
        return not document_problems(profile, list(result.scalars().all()))

    async def _update_redis_location(
        self,
        user_id: UUID,
        lat: float | None,
        lng: float | None,
        is_online: bool,
    ):
        from app.core.redis import get_redis_client
        redis = get_redis_client()
        if not redis:
            return

        key = f"courier:location:{user_id}"
        if lat is not None and lng is not None and is_online:
            await redis.geoadd("couriers:online", (lng, lat, str(user_id)))
            await redis.hset(key, mapping={
                "lat": str(lat),
                "lng": str(lng),
                "is_online": "1",
                "updated_at": datetime.now(UTC).isoformat(),
            })
            await redis.expire(key, 300)
        else:
            await redis.zrem("couriers:online", str(user_id))
            await redis.delete(key)