"""Staff-only evidence and resolution verification records."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ReviewDecision = Literal["approved", "changes_requested"]
MAX_EVIDENCE_BYTES = 5 * 1024 * 1024
# Room for the first proof and for the photos that were asked for again.
MAX_EVIDENCE_FILES = 20


EvidenceRole = Literal[
    "general",
    "complaint_original",
    "repair_before",
    "repair_after",
    "officer_note",
    # The photo of one department's part. It never counts as the proof of the whole case.
    "task_proof",
]


EvidenceVerdict = Literal["matched", "suspicious", "uncertain"]


LocationSource = Literal[
    "exif_and_device", "exif_only", "device_only", "manual_confirmed", "none"
]
CompletionPolicyDecision = Literal["auto_accepted", "supervisor_review_required"]
BaselineSource = Literal["repair_before", "citizen_original", "none"]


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
    device_location: str | None = None
    device_location_accuracy_m: float | None = None
    device_captured_at: datetime | None = None
    location_source: LocationSource | None = None
    location_consent_granted: bool | None = None
    work_performed: str | None = None
    completion_at: datetime | None = None
    work_order_id: UUID | None = None
    policy_version: str | None = None
    # Too dark, too bright or too blurred to compare.
    unclear: bool = False
    provenance: str = "authorized_staff_upload"
    # Set only for photos taken with the app's camera.
    capture: PhotoCapture | None = None
    # What the reviewer of a task photo must look at. Doubts are never a proof of cheating.
    notes: list[str] = Field(default_factory=list)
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
    policy_decision: CompletionPolicyDecision | None = None
    baseline_source: BaselineSource | None = None
    # What the officer must send again, as sentences. Empty when the proof can be checked.
    resend: list[str] = Field(default_factory=list)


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


class ProofState(BaseModel):
    """How far the proof of a fix is, for the list of cases."""

    evidence_count: int = 0
    review: Literal["pending", "approved", "changes_requested"] | None = None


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
    work_performed: str | None = Field(default=None, max_length=2000)
    completion_at: datetime | None = None
    work_order_id: UUID | None = None


class DecideResolutionReview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: ReviewDecision
    remarks: str = Field(min_length=3, max_length=1500)
    # The supervisor looked: no face, number plate or document. Only then do neighbours see it.
    photo_may_be_public: bool = False
