"""Synthetic photo checks that do not treat visual similarity as repair certification."""

from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from app.core.errors import ValidationAppError
from app.models.execution import EvidenceItem, EvidenceRole
from app.services.evidence_assessment import assess, fingerprint


def photo(color: str) -> bytes:
    image = Image.new("RGB", (64, 64), color)
    ImageDraw.Draw(image).rectangle((5, 15, 43, 61), fill="white")
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def evidence(data: bytes, role: EvidenceRole) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=uuid4(),
        filename="synthetic.png",
        media_type="image/png",
        byte_count=len(data),
        uploaded_at=datetime.now(UTC),
        role=role,
        verification=fingerprint(data, "image/png"),
    )


def test_decoded_photo_checks_and_reused_pair() -> None:
    with pytest.raises(ValidationAppError):
        fingerprint(b"\x89PNG\r\n\x1a\ninvalid", "image/png")
    first = evidence(photo("black"), "repair_before")
    assert assess([first], "before_after").missing == ["repair_after"]
    duplicate = evidence(photo("black"), "repair_after")
    suspicious = assess([first, duplicate], "before_after")
    assert "same_file_before_and_after" in suspicious.inconsistencies
    assert suspicious.recommended_action == "inspect_originals_and_confirm_location"
