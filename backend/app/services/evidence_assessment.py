"""Deterministic forensic signals for reviewers of uploaded evidence."""

from hashlib import sha256
from io import BytesIO
from typing import cast

from PIL import Image, ImageOps

from app.core.errors import ValidationAppError
from app.core.untrusted_report import advisory_report_text
from app.models.execution import EvidenceAssessment, EvidenceFingerprint, EvidenceItem
from app.policy.runtime import EvidenceMode

_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}
_MAX_PIXELS = 16_000_000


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
            capture = decoded.getexif().get(306)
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
            )
    except (OSError, Image.DecompressionBombError, SyntaxError, ValueError) as exc:
        raise ValidationAppError("The evidence image could not be safely decoded.") from exc


def assess(items: list[EvidenceItem], mode: EvidenceMode) -> EvidenceAssessment:
    before = next(
        (item.verification for item in reversed(items) if item.role == "repair_before"), None
    )
    after = next(
        (item.verification for item in reversed(items) if item.role == "repair_after"), None
    )
    result = EvidenceAssessment(observation="Review the submitted field evidence.")
    if mode == "officer_note" and not any(item.role == "officer_note" for item in items):
        result.missing.append("officer_note")
    if mode == "before_after":
        if before is None:
            result.missing.append("repair_before")
        if after is None:
            result.missing.append("repair_after")
    if before is None or after is None or not before.visual_hash or not after.visual_hash:
        return result

    if before.sha256 == after.sha256:
        result.inconsistencies.append("same_file_before_and_after")
        result.observation = "The before and after files are identical."
    else:
        difference = (int(before.visual_hash, 16) ^ int(after.visual_hash, 16)).bit_count()
        if difference <= 6:
            result.inconsistencies.append("near_identical_before_and_after")
            result.observation = "The two photos have highly similar visual structure."
        else:
            result.observation = "The two photos differ visually."
        crops = ((before.crop_hash, after.visual_hash), (before.visual_hash, after.crop_hash))
        if any(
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
    if (
        before.claimed_location
        and after.claimed_location
        and before.claimed_location.strip().casefold() != after.claimed_location.strip().casefold()
    ):
        result.inconsistencies.append("location_metadata_mismatch")
    elif not before.claimed_location or not after.claimed_location:
        result.metadata_warnings.append("missing_location_metadata")
    if result.inconsistencies or result.matching_evidence:
        result.recommended_action = "inspect_originals_and_confirm_location"
    return result
