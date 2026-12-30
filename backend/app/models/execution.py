"""Staff-only evidence and resolution verification records."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ReviewDecision = Literal["approved", "changes_requested"]
MAX_EVIDENCE_BYTES = 5 * 1024 * 1024
MAX_EVIDENCE_FILES = 10


EvidenceRole = Literal[
    "general", "complaint_original", "repair_before", "repair_after", "officer_note"
]


EvidenceVerdict = Literal["matched", "suspicious", "uncertain"]


class PhotoCapture(BaseModel):
    """Where and when the app took a photo, as the phone reported it."""

    latitude: float
    longitude: float
    accuracy_m: float
    captured_at: datetime


class EvidenceFingerprint(BaseModel):
    schema_version: int = 1
    sha256: str
    visual_hash: str | None = None
    crop_hash: str | None = None
    width: int | None = None
    height: int | None = None
    claimed_capture_time: str | None = None
    claimed_location: str | None = None
    # Too dark, too bright or too blurred to compare.
    unclear: bool = False
    provenance: str = "authorized_staff_upload"
    # Set only for photos taken with the app's camera.
    capture: PhotoCapture | None = None
    # From the citizen's photo to this one. Empty when the complaint has no photo place.
    distance_m: float | None = None


class EvidenceAssessment(BaseModel):
    matching_evidence: list[str] = Field(default_factory=list)
    inconsistencies: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    # Advice for the reviewer. Most photos carry no such data, so it never blocks a review.
    metadata_warnings: list[str] = Field(default_factory=list)
    # Plain sentences that say why something was flagged.
    details: list[str] = Field(default_factory=list)
    # Reviews stored before this check have none.
    verdict: EvidenceVerdict | None = None
    observation: str
    uncertainty: str = "Visual similarity and supplied metadata cannot certify repair."
    recommended_action: str = "independent_review"
    override_reason: str | None = None


class EvidenceItem(BaseModel):
    evidence_id: UUID
    filename: str
    media_type: str
    byte_count: int
    uploaded_at: datetime
    role: EvidenceRole = "general"
    verification: EvidenceFingerprint | None = None


class ResolutionReview(BaseModel):
    review_id: UUID
    submitted_by: str
    resolution_summary: str
    evidence_ids: list[UUID]
    submitted_at: datetime
    complaint_updated_at: datetime
    decision: ReviewDecision | None
    reviewed_by: str | None
    remarks: str | None
    reviewed_at: datetime | None
    policy_version: str | None = None
    assessment: EvidenceAssessment | None = None


class ExecutionWorkspace(BaseModel):
    available: bool
    evidence: list[EvidenceItem] = Field(default_factory=list)
    latest_review: ResolutionReview | None = None


class PendingReviewItem(BaseModel):
    complaint_id: str
    submitted_at: datetime


class PendingReviewPage(BaseModel):
    available: bool
    items: list[PendingReviewItem] = Field(default_factory=list)
    next_after: int | None = None


class SubmitResolutionReview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    resolution_summary: str = Field(min_length=5, max_length=3000)


class DecideResolutionReview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: ReviewDecision
    remarks: str = Field(min_length=3, max_length=1500)
