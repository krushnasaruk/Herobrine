"""Persistence protocols for Phase 7 SLA predictions, model runs, and recommendations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.models.complaint import ComplaintRecord
from app.models.enums import ComplaintStatus
from app.models.historical import HistoricalCaseRecord, IncidentRecord, ResolutionStatus
from app.models.prediction import (
    PredictiveModelRunRecord,
    ProactiveRecommendationRecord,
    RecommendationStatus,
    RecommendationTargetType,
    RiskLevel,
    SLAPredictionRecord,
)


@dataclass(frozen=True, slots=True)
class HistoricalWorkloadSummary:
    """Lightweight projection of historical_cases excluding heavy narrative/JSONB columns."""

    historical_case_id: str
    category_code: str
    subcategory_code: str | None
    locality: str | None
    jurisdiction: str
    taluka: str | None
    department_code: str | None
    reported_at: datetime
    resolved_at: datetime | None
    resolution_status: ResolutionStatus
    is_synthetic: bool
    is_sensitive: bool = False


@dataclass(frozen=True, slots=True)
class ComplaintPolicyContext:
    """Authoritative policy and routing context retrieved read-only for SLA scoring."""

    sla_days: int | None
    department_code: str | None
    jurisdiction: str | None
    taluka: str | None
    sensitive: bool
    requires_human_review: bool


# Complaints that wait for staff.
IN_REVIEW = (ComplaintStatus.AWAITING_REVIEW, ComplaintStatus.UNDER_REVIEW)


class PredictionRepository(Protocol):
    """Protocol abstracting durable persistence for Phase 7 predictive intelligence."""

    async def save_model_run(
        self,
        record: PredictiveModelRunRecord,
        *,
        activate: bool = True,
    ) -> PredictiveModelRunRecord:
        """Persist a versioned model training run and optionally set it active."""
        ...

    async def get_active_model_run(self) -> PredictiveModelRunRecord | None:
        """Return currently active model training metadata row, if present."""
        ...

    async def list_model_runs(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[PredictiveModelRunRecord]:
        """List recorded model runs ordered newest first."""
        ...

    async def save_sla_prediction(
        self,
        prediction: SLAPredictionRecord,
    ) -> SLAPredictionRecord:
        """Persist an SLA prediction log record."""
        ...

    async def get_latest_prediction_for_complaint(
        self,
        complaint_id: str,
    ) -> SLAPredictionRecord | None:
        """Retrieve latest stored prediction for a canonical complaint ID."""
        ...

    async def list_recent_predictions(
        self,
        *,
        limit: int = 200,
    ) -> Sequence[SLAPredictionRecord]:
        """List recent prediction logs ordered newest first for monitoring and drift."""
        ...

    async def create_recommendation(
        self,
        recommendation: ProactiveRecommendationRecord,
    ) -> ProactiveRecommendationRecord:
        """Persist a new proactive recommendation requiring human authorization."""
        ...

    async def get_recommendation(
        self,
        recommendation_id: UUID,
    ) -> ProactiveRecommendationRecord | None:
        """Retrieve a proactive recommendation by UUID."""
        ...

    async def find_standing_recommendation(
        self,
        *,
        recommendation_type: str,
        target_type: RecommendationTargetType,
        target_id: str,
        reviewed_since: datetime | None = None,
    ) -> ProactiveRecommendationRecord | None:
        """Find one that is still pending, or that staff reviewed at or after reviewed_since."""
        ...

    async def list_recommendations(
        self,
        *,
        status: RecommendationStatus | None = None,
        risk_level: RiskLevel | None = None,
        target_type: RecommendationTargetType | None = None,
        department_code: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[ProactiveRecommendationRecord]:
        """List filtered proactive recommendations ordered newest first."""
        ...

    async def review_recommendation(
        self,
        recommendation_id: UUID,
        *,
        new_status: RecommendationStatus,
        reviewed_by_actor_id: str,
        review_notes: str | None,
        reviewed_at: datetime,
    ) -> ProactiveRecommendationRecord:
        """Transition a pending recommendation after authorized human review."""
        ...

    async def list_all_complaints(self, *, limit: int = 2000) -> Sequence[ComplaintRecord]:
        """List submitted active/resolved complaints for analytics and prioritization."""
        ...

    async def list_complaints_in_review(self, *, limit: int) -> Sequence[ComplaintRecord]:
        """List complaints that wait for staff, oldest first."""
        ...

    async def list_all_historical_cases(
        self, *, limit: int = 5000
    ) -> Sequence[HistoricalCaseRecord]:
        """List historical cases ordered chronologically for trends and SLA context."""
        ...

    async def list_all_incidents(self, *, limit: int = 1000) -> Sequence[IncidentRecord]:
        """List operational incidents ordered by latest reported timestamp."""
        ...

    async def get_complaint_incident_counts(self) -> dict[str, int]:
        """Map complaint_id -> maximum linked incident complaint_count."""
        ...

    async def get_complaint_policy_context(
        self,
        complaint_id: str,
    ) -> ComplaintPolicyContext | None:
        """Fetch the latest SLA and review flags, with the department of the intake decision."""
        ...
