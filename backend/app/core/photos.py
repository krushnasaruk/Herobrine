"""Safe handling of complaint photos."""

from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import ValidationAppError

MAX_PHOTO_BYTES = 8 * 1024 * 1024
_MAX_PIXELS = 50_000_000
_LONGEST_SIDE = 1600


def clean_photo(raw: bytes) -> bytes:
    """Return a smaller JPEG holding pixels only, without the GPS point or any other metadata."""
    if len(raw) > MAX_PHOTO_BYTES:
        raise ValidationAppError("The photo is too large.", code="photo_too_large")
    try:
        with Image.open(BytesIO(raw), formats=["JPEG"]) as source:
            if source.width * source.height > _MAX_PIXELS:
                raise ValidationAppError("The photo is too large.", code="photo_too_large")
            upright = ImageOps.exif_transpose(source).convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValidationAppError("The photo is not a valid JPEG.", code="invalid_photo") from exc
    upright.thumbnail((_LONGEST_SIDE, _LONGEST_SIDE))
    # Pillow copies some metadata on save, so the pixels move to an image that never had any.
    clean = Image.new("RGB", upright.size)
    clean.paste(upright)
    out = BytesIO()
    clean.save(out, format="JPEG", quality=82, optimize=True)
    return out.getvalue()
