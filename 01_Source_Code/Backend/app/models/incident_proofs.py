"""Domain models for citizen incident proofs (photo, video, audio) and summary reports."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

MAX_INCIDENT_PROOF_BYTES = 15 * 1024 * 1024  # 15 MiB
MAX_INCIDENT_PROOFS_PER_COMPLAINT = 5

ProofMediaKind = Literal["photo", "video", "audio"]
ProofDecodeStatus = Literal["pending", "decoded", "partial", "failed"]
ProofConsistency = Literal["consistent", "unclear", "mismatch", "unverified"]
ProofSeverity = Literal["low", "moderate", "high", "critical", "unknown"]


class ProofTechnicalMetadata(BaseModel):
    """Deterministic container, image, video, and audio inspection metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    fps: float | None = None
    has_audio_track: bool | None = None
    visual_hash: str | None = None
    crop_hash: str | None = None
    claimed_capture_time: str | None = None


class DecodedProofAnalysis(BaseModel):
    """Advisory AI + forensic decoding output for a citizen incident proof."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    summary: str = Field(default="Pending agent inspection.", max_length=1200)
    transcript: str | None = Field(default=None, max_length=4000)
    detected_language: str | None = Field(default=None, max_length=16)
    extracted_visible_text: str | None = Field(default=None, max_length=1000)
    detected_elements: list[str] = Field(default_factory=list)
    severity_indicator: ProofSeverity = "unknown"
    consistency_with_complaint: ProofConsistency = "unverified"
    authenticity_notes: list[str] = Field(default_factory=list)
    decode_mode: str = Field(default="pending", max_length=64)
    provider: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=128)
    prompt_injection_filtered: bool = False
    technical: ProofTechnicalMetadata = Field(default_factory=ProofTechnicalMetadata)


class IncidentProofRecord(BaseModel):
    """Metadata projection of a stored citizen proof (excludes raw binary payload)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    proof_id: UUID
    complaint_id: str | None = None
    draft_session_key: str | None = None
    originating_channel: str
    masked_uploader_ref: str
    external_file_id: str | None = None
    media_kind: ProofMediaKind
    filename: str
    media_type: str
    byte_count: int
    sha256: str
    caption: str | None = None
    decode_status: ProofDecodeStatus
    decoded_analysis: DecodedProofAnalysis
    has_preview: bool = False
    uploaded_at: datetime
    decoded_at: datetime | None = None


class ComplaintSummaryReport(BaseModel):
    """Synthesized executive briefing report for an officer clicking a complaint."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    complaint_id: str
    generated_at: datetime
    status: str
    category_code: str
    category_label: str
    assigned_department_code: str | None = None
    location: str
    urgency: str
    originating_channel: str
    language: str
    created_at: datetime
    masked_citizen_ref: str
    identity_protected: bool
    executive_headline: str
    executive_summary: str
    citizen_statement_excerpt: str
    policy_verdict: str
    requires_human_review: bool
    is_sensitive: bool
    sla_days: int | None = None
    sla_risk_level: str | None = None
    sla_breach_probability: float | None = None
    predicted_resolution_days: float | None = None
    priority_score: float | None = None
    sentiment_label: str | None = None
    proof_counts: dict[str, int] = Field(default_factory=dict)
    decoded_proof_highlights: list[str] = Field(default_factory=list)
    linked_incident_reference: str | None = None
    duplicate_candidate_count: int = 0
    similar_historical_count: int = 0
    historical_precedent_note: str | None = None
    active_work_order_count: int = 0
    completed_work_order_count: int = 0
    dispute_count: int = 0
    recommended_officer_next_steps: list[str] = Field(default_factory=list)
    proofs: list[IncidentProofRecord] = Field(default_factory=list)
