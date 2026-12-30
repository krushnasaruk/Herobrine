"""Safe handling of complaint photos."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from app.core.errors import ValidationAppError

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_ACCURACY_M = 200.0
MAX_PHOTO_AGE = timedelta(hours=24)
MAX_CLOCK_AHEAD = timedelta(minutes=5)
_MAX_PIXELS = 50_000_000
_LONGEST_SIDE = 1600
_SMALL_SIDE = 800
_FONTS = Path(__file__).resolve().parents[1] / "assets"
_INDIA = timezone(timedelta(hours=5, minutes=30), "IST")


def check_capture(captured_at: datetime, accuracy_m: float, now: datetime) -> datetime:
    """Refuse a photo whose reported time or place cannot be right. Returns the time in UTC."""
    if captured_at.tzinfo is None:
        raise ValidationAppError("The photo time needs a time zone.", code="invalid_photo_time")
    if not now - MAX_PHOTO_AGE <= captured_at <= now + MAX_CLOCK_AHEAD:
        raise ValidationAppError(
            "Take a new photo. This one is too old, or the phone's clock is wrong.",
            code="invalid_photo_time",
        )
    if accuracy_m > MAX_ACCURACY_M:
        raise ValidationAppError(
            "The location is not exact enough. Wait for a better signal and take the photo again.",
            code="location_not_exact",
        )
    return captured_at.astimezone(UTC)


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


def place_label(name: str | None, parent: str | None) -> str:
    """Join an area with its taluka, such as "Bhokar Town, Bhokar, Nanded"."""
    parts = [
        part.removesuffix(" Taluka").removesuffix(" District") for part in (name, parent) if part
    ]
    return ", ".join(dict.fromkeys([*parts, "Nanded"]))


def full_geotag(
    place: str, latitude: float, longitude: float, accuracy_m: float, taken: datetime
) -> list[str]:
    """The tag for officers and the reporter. Neighbours must never receive it."""
    return [
        place,
        f"{abs(latitude):.5f}° {'S' if latitude < 0 else 'N'}, "
        f"{abs(longitude):.5f}° {'W' if longitude < 0 else 'E'} (within {accuracy_m:.0f} m)",
        f"{taken.astimezone(_INDIA):%d %b %Y, %H:%M} IST",
    ]


def neighbour_geotag(area: str, taken: datetime) -> list[str]:
    """The tag for neighbours: the village and the date, without the exact place."""
    return [area, f"{taken.astimezone(_INDIA):%d %b %Y}"]


@dataclass(frozen=True, slots=True)
class PhotoView:
    """How an app wants to show a photo."""

    small: bool = False
    # Width divided by height. The cut comes first, so a list never cuts off the tag.
    crop: float | None = None
    # A thumbnail is too small to read a tag.
    tag: bool = True


def draw_geotag(
    image: bytes, lines: Sequence[str], *, kind: str = "Reported", view: PhotoView = PhotoView()
) -> bytes:
    """Draw the tag over the bottom of a stored JPEG. The stored picture stays as it is."""
    with Image.open(BytesIO(image), formats=["JPEG"]) as source:
        photo = source.convert("RGB")
    if view.crop is not None:
        width = min(photo.width, round(photo.height * view.crop))
        height = min(photo.height, round(photo.width / view.crop))
        photo = ImageOps.fit(photo, (max(1, width), max(1, height)))
    if view.small:
        photo.thumbnail((_SMALL_SIDE, _SMALL_SIDE))
    if view.tag:
        _draw_strip(photo, lines, kind)
    out = BytesIO()
    photo.save(out, format="JPEG", quality=82, optimize=True)
    return out.getvalue()


def _draw_strip(photo: Image.Image, lines: Sequence[str], kind: str) -> None:
    size = max(9, round(min(photo.width, photo.height * 1.2) / 27))
    pad, row = size, round(size * 1.4)
    height = min(photo.height, row * len(lines) + pad)
    top = photo.height - height
    draw = ImageDraw.Draw(photo, "RGBA")
    draw.rectangle((0, top, photo.width, photo.height), fill=(23, 25, 29, 224))
    bold = ImageFont.truetype(str(_FONTS / "InstrumentSans-Bold.ttf"), size)
    regular = ImageFont.truetype(str(_FONTS / "InstrumentSans-Regular.ttf"), size)
    kind_width = draw.textlength(kind, font=bold)
    for index, line in enumerate(lines):
        font = regular if index else bold
        room = photo.width - 2 * pad - (0 if index else kind_width + pad)
        text = line
        while len(text) > 1 and draw.textlength(text, font=font) > room:
            text = text.rstrip("…")[:-1] + "…"
        draw.text((pad, top + pad // 2 + index * row), text, font=font, fill="white")
    draw.text(
        (photo.width - pad - kind_width, top + pad // 2), kind, font=bold, fill=(143, 208, 236)
    )


def shrink_photo(content: bytes, side: int) -> bytes:
    """A smaller JPEG copy that fits into a square of `side` pixels."""
    with Image.open(BytesIO(content)) as image:
        copy = image.convert("RGB")
    copy.thumbnail((side, side))
    out = BytesIO()
    copy.save(out, format="JPEG", quality=85)
    return out.getvalue()
