"""Private file storage for delivery photos.

Two implementations behind one interface:

- S3-compatible object storage (boto3) when S3 credentials are
  configured. Objects are private; reads go through short-lived
  presigned URLs. The bucket itself must be private — we never set a
  public ACL, and modern S3 buckets often reject ACLs entirely.
- Local filesystem under UPLOAD_DIR for development only. In production
  with no S3 config, uploads fail loudly instead of silently writing to
  a container disk that disappears on redeploy.

Keys are random UUID paths chosen by the server
(deliveries/{delivery_id}/{kind}/{uuid}.{ext}); user filenames are never
used. Photo metadata (EXIF, including location) is NOT stripped yet —
that needs an image library decision (see README launch TODOs), so do
not claim otherwise.
"""

import contextlib
import re
from pathlib import Path
from typing import Any, Protocol

from app.core.config import Settings, get_settings

# deliveries/{uuid}/{parcel|pickup|proof}/{32 hex}.{jpg|png|webp}
PHOTO_KEY_PATTERN = re.compile(
    r"^deliveries/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"/(parcel|pickup|proof)/[0-9a-f]{32}\.(jpg|png|webp)$"
)

CONTENT_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}

PRESIGNED_URL_EXPIRY_SECONDS = 15 * 60


class StorageError(RuntimeError):
    """Storage is not configured or the object could not be stored."""


class FileStorage(Protocol):
    is_local: bool

    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def delete(self, key: str) -> None: ...

    def url_for(self, key: str) -> str | None:
        """Short-lived readable URL, or the authenticated local file path."""
        ...


def is_photo_key(key: str | None) -> bool:
    return bool(key and PHOTO_KEY_PATTERN.match(key))


def photo_kind_of(key: str | None) -> str | None:
    if not key:
        return None
    match = PHOTO_KEY_PATTERN.match(key)
    return match.group(1) if match else None


class LocalFileStorage:
    """Development storage. Files are served only through the
    authenticated GET /v1/files/{key} endpoint, never statically."""

    is_local = True

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path_for(self, key: str) -> Path:
        if not is_photo_key(key):
            raise StorageError("That file could not be found.")
        path = (self.root / key).resolve()
        root = self.root.resolve()
        if root not in path.parents:
            raise StorageError("That file could not be found.")
        return path

    def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def delete(self, key: str) -> None:
        with contextlib.suppress(StorageError, OSError):
            self._path_for(key).unlink(missing_ok=True)

    def read(self, key: str) -> tuple[bytes, str]:
        path = self._path_for(key)
        if not path.is_file():
            raise StorageError("That file could not be found.")
        suffix = path.suffix.lstrip(".").lower()
        return path.read_bytes(), CONTENT_TYPES.get(suffix, "application/octet-stream")

    def url_for(self, key: str) -> str | None:
        if not is_photo_key(key):
            return None
        return f"/v1/files/{key}"


class S3FileStorage:
    is_local = False

    def __init__(self, settings: Settings, client: Any = None):
        self.bucket = settings.s3_bucket
        if client is not None:
            self.client = client
        else:
            import boto3  # type: ignore[import-not-found]

            self.client = boto3.client(
                "s3",
                endpoint_url=settings.s3_endpoint or None,
                aws_access_key_id=settings.s3_access_key,
                aws_secret_access_key=settings.s3_secret_key,
                region_name=settings.s3_region,
            )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        if not is_photo_key(key):
            raise StorageError("That photo could not be saved. Try again.")
        try:
            self.client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
            )
        except Exception as exc:
            raise StorageError(
                "That photo could not be saved. Check your network and try again."
            ) from exc

    def delete(self, key: str) -> None:
        # Best effort: a leftover object is harmless, a failed delivery
        # transition over cleanup is not.
        with contextlib.suppress(Exception):
            self.client.delete_object(Bucket=self.bucket, Key=key)

    def url_for(self, key: str) -> str | None:
        if not is_photo_key(key):
            return None
        try:
            url: str = self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=PRESIGNED_URL_EXPIRY_SECONDS,
            )
        except Exception:
            return None
        return url


def get_storage(settings: Settings | None = None, client: Any = None) -> FileStorage:
    settings = settings or get_settings()
    has_access = bool(settings.s3_access_key)
    has_secret = bool(settings.s3_secret_key)
    if has_access and has_secret:
        return S3FileStorage(settings, client=client)
    if has_access != has_secret:
        raise StorageError(
            "Photo storage is not set up correctly. Set both S3_ACCESS_KEY "
            "and S3_SECRET_KEY, or neither for local development storage."
        )
    if settings.environment == "production":
        raise StorageError(
            "Photo storage is not set up. Set S3_ACCESS_KEY and "
            "S3_SECRET_KEY before accepting photo uploads in production."
        )
    return LocalFileStorage(settings.upload_dir)
