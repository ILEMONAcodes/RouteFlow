"""Rider document rules shared by upload, approval, and the dashboard.

Required before a rider can be approved / go online: operating permit,
courier ID, riding licence, vehicle insurance, vehicle inspection, and
profile photo. Expiry dates are required for the dated papers (permit,
licence, insurance, inspection) and optional for courier ID / photos.

Files are JPEG, PNG, WebP, or PDF, at most 10MB, checked by magic bytes
against the declared content type. The server generates the storage
key; a client-supplied path or filename is never trusted or stored.
"""

from datetime import date
from uuid import UUID, uuid4

from app.core.storage import FileStorage, StorageError, is_document_key
from app.models import CourierDocument, CourierProfile, DocumentStatus, DocumentType
from app.modules.couriers.schemas import CourierDocumentResponse

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
WEBP_HEADER_BYTES = 12  # RIFF + size + WEBP

REQUIRED_DOCUMENT_TYPES: tuple[DocumentType, ...] = (
    DocumentType.OPERATING_PERMIT,
    DocumentType.COURIER_ID,
    DocumentType.RIDING_LICENSE,
    DocumentType.VEHICLE_INSURANCE,
    DocumentType.VEHICLE_INSPECTION,
    DocumentType.PROFILE_PHOTO,
)

EXPIRY_REQUIRED_TYPES = {
    DocumentType.OPERATING_PERMIT,
    DocumentType.RIDING_LICENSE,
    DocumentType.VEHICLE_INSURANCE,
    DocumentType.VEHICLE_INSPECTION,
}

DOCUMENT_LABELS: dict[DocumentType, str] = {
    DocumentType.OPERATING_PERMIT: "Operating permit",
    DocumentType.COURIER_ID: "Courier ID",
    DocumentType.RIDING_LICENSE: "Riding licence",
    DocumentType.VEHICLE_INSURANCE: "Vehicle insurance",
    DocumentType.VEHICLE_INSPECTION: "Vehicle inspection",
    DocumentType.PROFILE_PHOTO: "Profile photo",
    DocumentType.VEHICLE_PHOTO: "Vehicle photo",
    DocumentType.OTHER: "Other document",
}

_EXTENSION_CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "pdf": "application/pdf",
}
_CONTENT_TYPE_EXTENSIONS = {value: key for key, value in _EXTENSION_CONTENT_TYPES.items()}


class DocumentError(ValueError):
    """Plain document failure safe to show the rider/admin."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def parse_document_type(value: str) -> DocumentType:
    try:
        return DocumentType(value)
    except ValueError as exc:
        raise DocumentError("Choose a document type from the list.") from exc


def validate_expiry(document_type: DocumentType, expiry_date: date | None) -> None:
    label = DOCUMENT_LABELS[document_type]
    if document_type in EXPIRY_REQUIRED_TYPES and expiry_date is None:
        raise DocumentError(f"Enter the expiry date on your {label.lower()}.")
    if expiry_date is not None and expiry_date <= date.today():
        raise DocumentError(
            f"That {label.lower()} expiry date has passed. "
            "Upload a current document with a future expiry date."
        )


def validate_document_file(data: bytes, content_type: str | None) -> tuple[str, str]:
    """Return (extension, canonical content type) or raise plainly."""
    if not data:
        raise DocumentError("That file is empty. Choose the document again.")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentError("That file is larger than 10MB. Choose a smaller photo or PDF.")
    declared = (content_type or "").split(";")[0].strip().lower()
    extension = _CONTENT_TYPE_EXTENSIONS.get(declared)
    if extension is None:
        raise DocumentError("Upload a JPG, PNG, WebP, or PDF file.")

    magic_ok = {
        "jpg": data.startswith(b"\xff\xd8\xff"),
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "webp": (
            len(data) >= WEBP_HEADER_BYTES
            and data[:4] == b"RIFF"
            and data[8:WEBP_HEADER_BYTES] == b"WEBP"
        ),
        "pdf": data.startswith(b"%PDF-"),
    }[extension]
    if not magic_ok:
        raise DocumentError(
            "That file does not look like the document type it claims to be. "
            "Choose the original photo or PDF and try again."
        )
    return extension, _EXTENSION_CONTENT_TYPES[extension]


def new_document_key(profile_id: UUID, document_type: DocumentType, extension: str) -> str:
    return (
        f"couriers/{profile_id}/documents/{document_type.value}/"
        f"{uuid4().hex}.{extension}"
    )


def latest_by_type(
    documents: list[CourierDocument],
) -> dict[DocumentType, CourierDocument]:
    """One current row per type; newest wins if legacy duplicates exist."""
    latest: dict[DocumentType, CourierDocument] = {}
    for document in documents:
        current = latest.get(document.document_type)
        if current is None:
            latest[document.document_type] = document
            continue
        new_stamp = document.updated_at or document.created_at
        old_stamp = current.updated_at or current.created_at
        if new_stamp is not None and (old_stamp is None or new_stamp >= old_stamp):
            latest[document.document_type] = document
    return latest


def document_problems(
    profile: CourierProfile, documents: list[CourierDocument]
) -> list[str]:
    """Plain list of everything blocking rider approval."""
    problems: list[str] = []
    by_type = latest_by_type(documents)
    today = date.today()
    for document_type in REQUIRED_DOCUMENT_TYPES:
        label = DOCUMENT_LABELS[document_type]
        document = by_type.get(document_type)
        if document is None:
            problems.append(f"{label} has not been sent")
        elif document.expiry_date is not None and document.expiry_date < today:
            problems.append(f"{label} has expired")
        elif document.status == DocumentStatus.PENDING:
            problems.append(f"{label} is waiting for review")
        elif document.status == DocumentStatus.REJECTED:
            reason = (document.rejection_reason or "").strip()
            problems.append(
                f"{label} was rejected" + (f": {reason}" if reason else "")
            )
        elif document.status != DocumentStatus.APPROVED:
            problems.append(f"{label} is not approved")
        elif document_type in EXPIRY_REQUIRED_TYPES and document.expiry_date is None:
            problems.append(f"{label} needs an expiry date")
    if profile.license_expiry <= today:
        problems.append("Riding licence expiry date on the profile has passed")
    return problems


def has_valid_documents(profile: CourierProfile, documents: list[CourierDocument]) -> bool:
    return not document_problems(profile, documents)


def document_response(
    document: CourierDocument, storage: FileStorage | None
) -> CourierDocumentResponse:
    file_url = None
    if storage is not None and is_document_key(document.file_path):
        try:
            file_url = storage.url_for(document.file_path)
        except StorageError:
            file_url = None
    return CourierDocumentResponse(
        id=str(document.id),
        courier_id=str(document.courier_id),
        document_type=document.document_type.value,
        status=document.status.value,
        file_url=file_url,
        expiry_date=document.expiry_date,
        rejection_reason=document.rejection_reason,
        reviewed_by=str(document.reviewed_by) if document.reviewed_by else None,
        reviewed_at=document.reviewed_at,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )
