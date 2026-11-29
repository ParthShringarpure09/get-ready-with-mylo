"""Image validation and normalisation. Pure functions, no I/O."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps

try:  # iPhone photos are HEIC by default
    import pillow_heif

    pillow_heif.register_heif_opener()
    _HEIF = {"HEIF"}
except ImportError:  # pragma: no cover - dependency is declared; keep JPEG/PNG working regardless
    _HEIF = set()

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", *_HEIF}
JPEG_QUALITY = 92


class InvalidImage(ValueError):
    """The upload is not an acceptable image. Message is safe to show users."""


@dataclass(frozen=True)
class NormalisedImage:
    data: bytes  # re-encoded JPEG, all metadata removed
    width: int
    height: int
    checksum: str  # SHA-256 of `data`
    mime_type: str = "image/jpeg"


def normalise_upload(raw: bytes, *, max_bytes: int, max_pixels: int) -> NormalisedImage:
    """Validate by content (not filename), fix orientation, strip EXIF/GPS.

    Re-encoding is what removes metadata: only pixel data is written back.
    """
    if not raw:
        raise InvalidImage("The file is empty.")
    if len(raw) > max_bytes:
        raise InvalidImage(f"The file is larger than {max_bytes // (1024 * 1024)} MB.")

    try:
        # Opening reads only the header, so size is checked before any decoding
        # (decompression-bomb guard). Pillow's own global limit stays as a backstop.
        with Image.open(io.BytesIO(raw)) as probe:
            fmt, (w, h) = probe.format, probe.size
            if fmt not in ALLOWED_FORMATS:
                raise InvalidImage("Upload a JPEG, PNG, WebP or HEIC photo.")
            if w * h > max_pixels:
                raise InvalidImage("The image has too many pixels.")
            probe.verify()  # structural check; the image must be reopened after
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)  # bake in rotation before dropping EXIF
            rgb = img.convert("RGB")
    except InvalidImage:
        raise
    except Image.DecompressionBombError as exc:
        raise InvalidImage("The image has too many pixels.") from exc
    except Exception as exc:  # noqa: BLE001 - any decoder failure means "not an image"
        raise InvalidImage("The file is not a readable image.") from exc

    out = io.BytesIO()
    rgb.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    data = out.getvalue()
    return NormalisedImage(
        data=data,
        width=rgb.width,
        height=rgb.height,
        checksum=hashlib.sha256(data).hexdigest(),
    )


def downscale_jpeg(data: bytes, max_side: int) -> bytes:
    """Smaller copy for the vision model (cost and latency scale with pixels)."""
    with Image.open(io.BytesIO(data)) as img:
        img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=88)
        return out.getvalue()


def crop_normalised(
    data: bytes, x: float, y: float, w: float, h: float, pad: float = 0.04
) -> tuple[bytes, int, int]:
    """Crop a normalised (0-1) box with a little padding. Falls back to the
    whole image if the box is degenerate. Returns (jpeg bytes, width, height)."""
    with Image.open(io.BytesIO(data)) as img:
        img = img.convert("RGB")
        W, H = img.size
        if w < 0.02 or h < 0.02:  # degenerate box: keep the whole photo
            x, y, w, h, pad = 0.0, 0.0, 1.0, 1.0, 0.0
        x0, y0 = max(0.0, x - pad), max(0.0, y - pad)
        x1, y1 = min(1.0, x + w + pad), min(1.0, y + h + pad)
        box = (
            int(x0 * W),
            int(y0 * H),
            max(int(x1 * W), int(x0 * W) + 1),
            max(int(y1 * H), int(y0 * H) + 1),
        )
        crop = img.crop(box)
        out = io.BytesIO()
        crop.save(out, format="JPEG", quality=JPEG_QUALITY)
        return out.getvalue(), crop.width, crop.height
