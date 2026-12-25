"""Server-side image sanitization for photos and rider documents.

Every uploaded image is decoded and re-encoded before storage so camera
metadata (EXIF GPS, device details, ICC profiles, PNG text chunks) never
reaches disk or S3. EXIF orientation is applied to the pixels first, the
longest side is capped, and animated images keep only their first frame.

Output policy is consistent: images with transparency are stored as PNG;
everything else is stored as JPEG (quality 85). PDFs are not handled here
and pass through the document flow unchanged — PDF metadata stripping is
still a launch TODO.
"""

from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_PIXELS = 40_000_000
MAX_IMAGE_DIMENSION = 2048
JPEG_QUALITY = 85

# Pillow format name -> the extension our magic-byte checks already used.
_FORMAT_EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


class ImageSanitizationError(ValueError):
    """Plain upload failure safe to show the customer/rider."""


@dataclass(frozen=True)
class SanitizedImage:
    data: bytes
    extension: str
    content_type: str
    width: int
    height: int


def _plain_error() -> ImageSanitizationError:
    return ImageSanitizationError(
        "That image could not be read. Take the photo again or choose "
        "another file and retry."
    )


def sanitize_image(data: bytes, expected_extension: str) -> SanitizedImage:
    """Decode, orient, strip metadata, cap size, and re-encode an image.

    ``expected_extension`` comes from the caller's magic-byte check; the
    decoded format must agree with it. Raises ImageSanitizationError with
    a plain message for corrupt, truncated, mismatched, or oversized
    (decompression-bomb) images.
    """
    try:
        with Image.open(BytesIO(data)) as probe:
            detected_format = probe.format
            width, height = probe.size
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise _plain_error() from exc
    if _FORMAT_EXTENSIONS.get(detected_format or "") != expected_extension:
        raise _plain_error()
    # Header-only check before decoding pixels: a small file can
    # declare enormous dimensions (decompression bomb).
    if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
        raise ImageSanitizationError(
            "That image is too large. Choose a smaller photo and retry."
        )
    try:
        with Image.open(BytesIO(data)) as probe:
            probe.verify()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise _plain_error() from exc

    try:
        with Image.open(BytesIO(data)) as opened:
            # Animated WebP/PNG: first frame only, stored as a still image.
            opened.seek(0)
            oriented = ImageOps.exif_transpose(opened)
            oriented.load()
            image = oriented.copy()
    except ImageSanitizationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise _plain_error() from exc

    if max(image.size) > MAX_IMAGE_DIMENSION:
        image.thumbnail(
            (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS
        )

    has_alpha = image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    )
    output = BytesIO()
    if has_alpha:
        rgba = image.convert("RGBA")
        # A fresh image carries no EXIF/ICC/text metadata into the encoder.
        clean = Image.frombytes("RGBA", rgba.size, rgba.tobytes())
        clean.save(output, format="PNG", optimize=True)
        return SanitizedImage(
            data=output.getvalue(),
            extension="png",
            content_type="image/png",
            width=clean.width,
            height=clean.height,
        )

    rgb = image.convert("RGB")
    clean_rgb = Image.frombytes("RGB", rgb.size, rgb.tobytes())
    clean_rgb.save(
        output,
        format="JPEG",
        quality=JPEG_QUALITY,
        optimize=True,
        progressive=False,
    )
    return SanitizedImage(
        data=output.getvalue(),
        extension="jpg",
        content_type="image/jpeg",
        width=clean_rgb.width,
        height=clean_rgb.height,
    )
