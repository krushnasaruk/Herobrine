"""Deterministic forensic signals for reviewers of uploaded evidence."""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from typing import Any, Literal, cast

import numpy as np
from PIL import ExifTags, Image, ImageOps

from app.ai.photo_comparison import PhotoComparison
from app.core.errors import ValidationAppError
from app.core.untrusted_report import advisory_report_text
from app.models.execution import (
    BaselineSource,
    EvidenceAssessment,
    EvidenceFingerprint,
    EvidenceItem,
)
from app.policy.runtime import EvidenceMode

_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}
_MAX_PIXELS = 16_000_000
_SAME_PLACE_METRES = 300.0
SITE_TOLERANCE_METRES = 500.0
_MAX_DEVICE_ACCURACY_METRES = 200.0
_MAX_DEVICE_AGE = timedelta(hours=24)
# Phones write local time without a zone, so a day of difference proves nothing.
_CLOCK_MARGIN = timedelta(days=1)
_CROP_SIDE = 96
# Generated cut-outs score 0.93 or more, repairs and other scenes at most 0.78.
_CROP_MATCH = 0.88
_CROP_LEAD = 0.05
# Hashes of almost flat pictures carry no detail, so unrelated ones would look alike.
_MIN_HASH_DETAIL = 8


@dataclass(frozen=True, slots=True)
class ReusedPhoto:
    """The same or a nearly identical photo found outside this pair."""

    role: str
    exact: bool
    source: Literal["another_case", "original_complaint"]
    # Only for a case the reviewer's own department also handles.
    complaint_id: str | None = None


@dataclass(frozen=True, slots=True)
class PairChecks:
    """Results that need the picture files, other cases or the vision model."""

    # Replaces the coarse centre-crop hash whenever the picture files were compared.
    crop_match: bool | None = None
    # The coarse hash also matches a real repair taken from the same spot; the pixels settle it.
    near_copy: bool | None = None
    reused: Sequence[ReusedPhoto] = field(default_factory=tuple)
    comparison: PhotoComparison | None = None
    comparison_expected: bool = False


def has_detail(visual_hash: str) -> bool:
    return _MIN_HASH_DETAIL <= int(visual_hash, 16).bit_count() <= 64 - _MIN_HASH_DETAIL


def sanitize_document_text(raw_text: str) -> tuple[str, bool]:
    """Route any OCR- or document-extracted prose through the advisory trust boundary.

    Returns (sanitized_advisory_text, instruction_ignored). Callers must never pass
    raw attack snippets to public projections, tool calls, or policy authority checks.
    """
    return advisory_report_text(raw_text)


def _gradient_hash(image: Image.Image) -> str:
    sample = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    value = 0
    for row in range(8):
        for column in range(8):
            left = cast(int, sample.getpixel((column, row)))
            right = cast(int, sample.getpixel((column + 1, row)))
            value = (value << 1) | int(left > right)
    return f"{value:016x}"


def _gps_position(exif: Image.Exif) -> str | None:
    """Return the photo's own GPS tag as 'latitude,longitude', or None if absent or invalid."""
    gps: dict[int, Any] = exif.get_ifd(ExifTags.IFD.GPSInfo)
    try:
        position = []
        for value_tag, ref_tag, negative, limit in ((2, 1, "S", 90), (4, 3, "W", 180)):
            degrees, minutes, seconds = (float(part) for part in gps[value_tag])
            value = degrees + minutes / 60 + seconds / 3600
            if not math.isfinite(value) or value > limit:
                return None
            reference = gps.get(ref_tag, "")
            if isinstance(reference, bytes):
                reference = reference.decode("ascii", "ignore")
            is_negative = str(reference).strip("\x00 ").upper() == negative
            position.append(-value if is_negative else value)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    # Some cameras write zeros when they have no fix.
    return None if position == [0.0, 0.0] else f"{position[0]:.4f},{position[1]:.4f}"


def coordinates(text: str) -> tuple[float, float] | None:
    try:
        latitude, longitude = (float(part) for part in text.split(","))
    except ValueError:
        return None
    return latitude, longitude


def metres_between(first: tuple[float, float], second: tuple[float, float]) -> float:
    lat_a, lon_a, lat_b, lon_b = (math.radians(value) for value in (*first, *second))
    chord = (
        math.sin((lat_b - lat_a) / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin((lon_b - lon_a) / 2) ** 2
    )
    return 12_742_000 * math.asin(math.sqrt(min(1.0, chord)))


def _is_unclear(image: Image.Image) -> bool:
    gray = image.convert("L")
    gray.thumbnail((256, 256))
    pixels = np.asarray(gray, dtype=np.float32)
    if not 20 <= float(pixels.mean()) <= 240:
        return True
    edges = (
        4 * pixels[1:-1, 1:-1]
        - pixels[:-2, 1:-1]
        - pixels[2:, 1:-1]
        - pixels[1:-1, :-2]
        - pixels[1:-1, 2:]
    )
    return float(edges.var()) < 12.0


def _full_frame_fit(first: Image.Image, second: Image.Image) -> float:
    """Correlation of the two complete views; high when both show the scene from one spot."""
    views = [
        np.asarray(
            image.convert("L").resize((_CROP_SIDE, _CROP_SIDE), Image.Resampling.BOX),
            dtype=np.float64,
        )
        for image in (first, second)
    ]
    left, right = (view - view.mean() for view in views)
    strength = math.sqrt(float((left**2).sum()) * float((right**2).sum()))
    return float((left * right).sum()) / max(strength, 1e-9)


def _crop_fit(whole: Image.Image, part: Image.Image) -> float:
    """Slide the part over the whole at several sizes and return the best correlation."""
    base = whole.convert("L")
    base.thumbnail((_CROP_SIDE, _CROP_SIDE), Image.Resampling.BOX)
    area = np.asarray(base, dtype=np.float64)
    gray = part.convert("L")
    best = 0.0
    for percent in range(30, 92, 3):
        width = round(base.width * percent / 100)
        height = round(width * gray.height / gray.width)
        if min(width, height) < 12 or height > base.height:
            continue
        sample = np.asarray(gray.resize((width, height), Image.Resampling.BOX), dtype=np.float64)
        sample = sample - sample.mean()
        strength = float(np.sqrt((sample**2).sum()))
        if strength < 2.0 * math.sqrt(sample.size):
            continue
        windows = np.lib.stride_tricks.sliding_window_view(area, sample.shape)
        spread = np.sqrt(np.maximum(windows.var(axis=(2, 3)) * sample.size, 1e-9))
        fit = np.einsum("ijkl,kl->ij", windows, sample) / (spread * strength)
        best = max(best, float(fit.max()))
    return best


def is_near_copy(first: bytes, second: bytes) -> bool:
    """Tell whether no part of the view changed, allowing for re-saving and exposure."""
    views = []
    for content in (first, second):
        with Image.open(BytesIO(content)) as file:
            gray = ImageOps.exif_transpose(file).convert("L")
        pixels = np.asarray(gray.resize((64, 64), Image.Resampling.BOX), dtype=np.float64)
        views.append((pixels - pixels.mean()) / max(float(pixels.std()), 1.0))
    blocks = (views[0] - views[1]).reshape(16, 4, 16, 4).mean(axis=(1, 3))
    return float(np.abs(blocks).max()) < 0.35


def is_crop_of_other(first: bytes, second: bytes) -> bool:
    """Tell whether either photo is a cut-out of the other one, from any part of it."""
    with Image.open(BytesIO(first)) as left_file, Image.open(BytesIO(second)) as right_file:
        left = ImageOps.exif_transpose(left_file)
        right = ImageOps.exif_transpose(right_file)
        best = max(_crop_fit(left, right), _crop_fit(right, left))
        # A repair seen from the same spot fits best as a whole, a cut-out only as a part.
        return best >= _CROP_MATCH and best > _full_frame_fit(left, right) + _CROP_LEAD


def fingerprint(content: bytes, media_type: str) -> EvidenceFingerprint:
    digest = sha256(content).hexdigest()
    if media_type not in _FORMATS:
        return EvidenceFingerprint(sha256=digest)
    try:
        with Image.open(BytesIO(content), formats=[_FORMATS[media_type]]) as file:
            width, height = file.size
            if width < 32 or height < 32 or width * height > _MAX_PIXELS:
                raise ValidationAppError("Photo dimensions must be between safe evidence limits.")
            if getattr(file, "n_frames", 1) != 1:
                raise ValidationAppError("Submit a single still photo.")
            file.verify()
        with Image.open(BytesIO(content), formats=[_FORMATS[media_type]]) as decoded:
            exif = decoded.getexif()
            # The moment of the shot; 306 is only the last change of the file.
            capture = exif.get_ifd(ExifTags.IFD.Exif).get(36867) or exif.get(306)
            position = _gps_position(exif)
            image = ImageOps.exif_transpose(decoded)
            image.load()
            width, height = image.size
            center = image.crop((width // 5, height // 5, width * 4 // 5, height * 4 // 5))
            return EvidenceFingerprint(
                sha256=digest,
                visual_hash=_gradient_hash(image),
                crop_hash=_gradient_hash(center),
                width=width,
                height=height,
                claimed_capture_time=capture[:24] if isinstance(capture, str) else None,
                claimed_location=position,
                unclear=_is_unclear(image),
            )
    except (OSError, Image.DecompressionBombError, SyntaxError, ValueError) as exc:
        raise ValidationAppError("The evidence image could not be safely decoded.") from exc


def _capture_time(value: str | None) -> datetime | None:
    try:
        return datetime.strptime((value or "")[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


_RESEND = {
    "no_photo": "Take a photo of the finished work at the place.",
    "no_geotag": (
        "The photo has no location. Turn on the location and take the photo again at the place."
    ),
    "inaccurate_geotag": (
        "The location is not exact enough. Wait for a better signal and take the photo again."
    ),
    "stale_geotag": "The location was read too long before the upload. Take a new photo now.",
    "no_time": "The photo has no time. Take a new photo with the camera of the phone.",
    "unclear_photo": "The photo is too dark, bright or blurred. Take a clearer one.",
}


def proof_requests(photo: EvidenceItem | None) -> list[str]:
    """Say what is still missing before anybody can check a repair photo.

    Only gaps are listed, because a gap means "send more". Signs that a photo is not genuine are
    left to a person.
    """
    mark = photo.verification if photo is not None else None
    if photo is None or mark is None:
        return [_RESEND["no_photo"]]
    missing = []
    if not mark.claimed_location and not mark.device_location:
        missing.append("no_geotag")
    elif (mark.device_location_accuracy_m or 0) > _MAX_DEVICE_ACCURACY_METRES:
        missing.append("inaccurate_geotag")
    if mark.device_captured_at is not None:
        read_at, sent_at = mark.device_captured_at, photo.uploaded_at
        if abs(sent_at - read_at) > _MAX_DEVICE_AGE:
            missing.append("stale_geotag")
    elif not mark.claimed_capture_time:
        missing.append("no_time")
    if mark.unclear:
        missing.append("unclear_photo")
    return [_RESEND[code] for code in missing]


_CHANGE_NOTES = {
    "same_file_before_and_after": "The before and after photos are one and the same file.",
    "near_identical_before_and_after": "The after photo shows almost no change from before.",
    "possible_crop_match": "One photo looks like a cut-out of the other one.",
    "claimed_capture_order_reversed": "The after photo says it was taken before the before photo.",
    "after_photo_predates_complaint": "The after photo is older than the complaint itself.",
    "photos_may_show_different_places": "Fixed features in the two photos do not seem to match.",
    "problem_may_still_be_visible": "The problem may still be visible in the after photo.",
    "unclear_photo": "A photo is too dark, bright or blurred. Ask for a clearer one.",
    "missing_capture_timestamp_metadata": (
        "A photo carries no time of capture. Ask for the original file or another photo."
    ),
    "missing_location_metadata": "A photo carries no location. Confirm the place another way.",
    "stale_device_location": "The device location reading is too old for the time of upload.",
    "inaccurate_device_location": "The device GPS accuracy exceeds the permitted tolerance.",
    "photo_device_location_conflict": (
        "The photo's embedded EXIF GPS differs significantly from the device reading."
    ),
    "site_location_mismatch": (
        "The submitted completion location does not match the recorded work site."
    ),
    "baseline_from_citizen_photo": (
        "No officer before-photo was supplied; compared against the citizen's original photo."
    ),
    "visual_comparison_unavailable": "The automatic visual comparison could not run.",
    "visual_comparison_uncertain": "The photos do not show enough to say if the place is the same.",
}


def _add_pair_checks(result: EvidenceAssessment, checks: PairChecks) -> None:
    if checks.crop_match:
        result.matching_evidence.append("possible_crop_match")
    for match in checks.reused:
        likeness = "the same file as" if match.exact else "nearly identical to"
        if match.source == "original_complaint":
            if match.role == "repair_before":
                result.matching_evidence.append("before_photo_matches_original_complaint")
                continue
            code = "after_photo_matches_original_complaint"
            where = "the citizen's photo of the problem"
        else:
            code = "photo_reused_from_another_case"
            where = f"a photo in {match.complaint_id or 'a case of another department'}"
        if code not in result.inconsistencies:
            result.inconsistencies.append(code)
        photo = "after" if match.role == "repair_after" else "before"
        result.details.append(f"The {photo} photo is {likeness} {where}.")
    seen = checks.comparison
    if seen is None:
        if checks.comparison_expected:
            result.metadata_warnings.append("visual_comparison_unavailable")
        return
    result.observation = seen.what_changed
    if seen.same_place == "no":
        result.inconsistencies.append("photos_may_show_different_places")
    elif seen.same_place == "yes":
        result.matching_evidence.append("visual_comparison_same_place")
    else:
        result.metadata_warnings.append("visual_comparison_uncertain")
    if seen.problem_still_visible == "yes":
        result.inconsistencies.append("problem_may_still_be_visible")


def assess(
    items: list[EvidenceItem],
    mode: EvidenceMode,
    *,
    checks: PairChecks | None = None,
    reported_at: datetime | None = None,
    site_coordinates: tuple[float, float] | None = None,
    site_tolerance_metres: float = SITE_TOLERANCE_METRES,
    citizen_baseline: EvidenceFingerprint | None = None,
    allow_citizen_baseline: bool = True,
) -> EvidenceAssessment:
    """Describe agreements and doubts for the reviewer; it never accepts or rejects a repair."""
    before_item = next(
        (item for item in reversed(items) if item.role == "repair_before"), None
    )
    after_item = next(
        (item for item in reversed(items) if item.role == "repair_after"), None
    )
    before = before_item.verification if before_item else None
    after = after_item.verification if after_item else None

    baseline_source: BaselineSource = "none"
    effective_before = before
    if before is not None:
        baseline_source = "repair_before"
    elif (
        after is not None
        and allow_citizen_baseline
        and citizen_baseline is not None
        and citizen_baseline.visual_hash
        and not citizen_baseline.unclear
    ):
        effective_before = citizen_baseline
        baseline_source = "citizen_original"

    result = EvidenceAssessment(
        observation="Review the submitted field evidence.",
        baseline_source=baseline_source,
    )
    if mode == "officer_note" and not any(item.role == "officer_note" for item in items):
        result.missing.append("officer_note")
    if mode == "before_after":
        if effective_before is None:
            result.missing.append("repair_before")
        if after is None:
            result.missing.append("repair_after")
    if baseline_source == "citizen_original":
        result.matching_evidence.append("baseline_from_citizen_photo")

    if after is not None and after_item is not None:
        # Evaluate device reading vs EXIF GPS and confirmed work-site coordinates on the upload.
        if (
            after.device_location_accuracy_m is not None
            and after.device_location_accuracy_m > _MAX_DEVICE_ACCURACY_METRES
        ):
            result.metadata_warnings.append("inaccurate_device_location")
        if after.device_captured_at is not None:
            uploaded_utc = (
                after_item.uploaded_at.replace(tzinfo=UTC)
                if after_item.uploaded_at.tzinfo is None
                else after_item.uploaded_at.astimezone(UTC)
            )
            dev_utc = (
                after.device_captured_at.replace(tzinfo=UTC)
                if after.device_captured_at.tzinfo is None
                else after.device_captured_at.astimezone(UTC)
            )
            if abs(uploaded_utc - dev_utc) > _MAX_DEVICE_AGE:
                result.metadata_warnings.append("stale_device_location")

        exif_coords = coordinates(after.claimed_location) if after.claimed_location else None
        dev_coords = coordinates(after.device_location) if after.device_location else None
        if exif_coords is not None and dev_coords is not None:
            drift = metres_between(exif_coords, dev_coords)
            if drift > _SAME_PLACE_METRES:
                result.inconsistencies.append("photo_device_location_conflict")
                result.details.append(
                    f"Photo EXIF GPS and device GPS are {drift:.0f} m apart."
                )
        chosen_coords = exif_coords or dev_coords
        if site_coordinates is not None and chosen_coords is not None:
            site_dist = metres_between(chosen_coords, site_coordinates)
            if site_dist > site_tolerance_metres:
                result.inconsistencies.append("site_location_mismatch")
                result.details.append(
                    f"Submitted location is {site_dist:.0f} m from the confirmed site."
                )
            elif "location_metadata_match" not in result.matching_evidence:
                result.matching_evidence.append("location_metadata_match")

    if (
        effective_before is None
        or after is None
        or not effective_before.visual_hash
        or not after.visual_hash
    ):
        return result

    before = effective_before
    before_visual_hash = before.visual_hash
    after_visual_hash = after.visual_hash
    if not before_visual_hash or not after_visual_hash:
        return result
    if before.sha256 == after.sha256:
        result.inconsistencies.append("same_file_before_and_after")
        result.observation = "The before and after files are identical."
    else:
        difference = (int(before_visual_hash, 16) ^ int(after_visual_hash, 16)).bit_count()
        if difference <= 6 and (checks is None or checks.near_copy is not False):
            result.inconsistencies.append("near_identical_before_and_after")
            result.observation = "The two photos have highly similar visual structure."
        else:
            result.observation = "The two photos differ visually."
        crops = ((before.crop_hash, after.visual_hash), (before.visual_hash, after.crop_hash))
        by_hash = checks is None or checks.crop_match is None
        if by_hash and any(
            left and right and (int(left, 16) ^ int(right, 16)).bit_count() <= 6
            for left, right in crops
        ):
            result.matching_evidence.append("possible_crop_match")
    if (
        before.claimed_capture_time
        and after.claimed_capture_time
        and (before.claimed_capture_time > after.claimed_capture_time)
    ):
        result.inconsistencies.append("claimed_capture_order_reversed")
    if not before.claimed_capture_time or not after.claimed_capture_time:
        result.metadata_warnings.append("missing_capture_timestamp_metadata")
    before_loc = before.claimed_location or before.device_location
    after_loc = after.claimed_location or after.device_location
    if before_loc and after_loc:
        first, second = coordinates(before_loc), coordinates(after_loc)
        if first is not None and second is not None:
            distance = metres_between(first, second)
            far = distance > _SAME_PLACE_METRES
            shown = f"{distance / 1000:.1f} km" if distance >= 1000 else f"{distance:.0f} m"
            result.details.append(f"The photos' GPS positions are {shown} apart.")
        else:
            far = before_loc.strip().casefold() != after_loc.strip().casefold()
        if far:
            result.inconsistencies.append("location_metadata_mismatch")
        elif "location_metadata_match" not in result.matching_evidence:
            result.matching_evidence.append("location_metadata_match")
    elif after_loc and site_coordinates is None and baseline_source == "citizen_original":
        # Device/EXIF GPS captured on completion without GPS in citizen preview still needs review
        # unless corroborated by confirmed site coordinates.
        result.metadata_warnings.append("missing_location_metadata")
    elif not before_loc or not after_loc:
        result.metadata_warnings.append("missing_location_metadata")
    taken = _capture_time(after.claimed_capture_time)
    if (
        taken is not None
        and reported_at is not None
        and taken < reported_at.replace(tzinfo=None) - _CLOCK_MARGIN
    ):
        result.inconsistencies.append("after_photo_predates_complaint")
    if before.unclear or after.unclear:
        result.metadata_warnings.append("unclear_photo")
    _add_pair_checks(result, checks or PairChecks())

    suspicious = bool(result.inconsistencies) or "possible_crop_match" in result.matching_evidence
    supported = {"location_metadata_match", "visual_comparison_same_place"} & set(
        result.matching_evidence
    )
    if suspicious:
        result.verdict = "suspicious"
    elif supported and "unclear_photo" not in result.metadata_warnings:
        result.verdict = "matched"
    else:
        result.verdict = "uncertain"
    if suspicious:
        result.recommended_action = "inspect_originals_and_confirm_location"
    codes = (*result.inconsistencies, *result.matching_evidence, *result.metadata_warnings)
    result.details.extend(_CHANGE_NOTES[code] for code in codes if code in _CHANGE_NOTES)
    return result
