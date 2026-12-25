"""Real image bytes for upload tests (the API now decodes/re-encodes)."""

from io import BytesIO

from PIL import Image


def make_image_bytes(
    fmt: str = "JPEG",
    size: tuple[int, int] = (64, 48),
    mode: str = "RGB",
    color=(0, 107, 116),
) -> bytes:
    image = Image.new(mode, size, color)
    buffer = BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


JPEG_BYTES = make_image_bytes("JPEG")
PNG_BYTES = make_image_bytes("PNG")
WEBP_BYTES = make_image_bytes("WEBP")
