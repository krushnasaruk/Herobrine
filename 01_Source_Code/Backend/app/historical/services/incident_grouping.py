"""Groups a clear duplicate into an incident; anything uncertain is left for an officer."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.database.engine import DatabaseManager, NoOpTransactionManager, TransactionManager
from app.historical.services.incident_service import IncidentService
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.historical import HistoricalRepository
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType
from app.models.historical import (
    DuplicateOutcome,
    IncidentRelationshipType,
    IncidentStatus,
)
from app.schemas.historical import (
    DuplicateCandidateResponse,
    IncidentCreateRequest,
    IncidentLinkComplaintRequest,
)

GROUPING_ACTOR_ID = "ai_system:duplicate_detection_agent"

# Same meaning and category, but the place is too vague to decide.
_AMBIGUOUS_SEMANTIC_SCORE = 0.55
# Serialises grouping, so two duplicates handled at once cannot open two incidents.
_GROUPING_LOCK_KEY = int.from_bytes(
    hashlib.sha256(b"automatic-incident-grouping").digest()[:8], byteorder="big", signed=True
)


@dataclass(frozen=True, slots=True)
class GroupingResult:
    """What was done with a complaint's duplicate candidates."""

    outcome: Literal["unique", "grouped", "already_grouped", "needs_review"]
    incident_id: UUID | None = None
    review_reason: str | None = None


class AutomaticIncidentGrouping:
    """Applies the existing duplicate outcomes through IncidentService, once per complaint."""

    def __init__(
        self,
        *,
        historical_repo: HistoricalRepository,
        complaint_repo: ComplaintRepository,
        incident_service: IncidentService,
        min_semantic: float,
        transaction_manager: TransactionManager | None = None,
    ) -> None:
        self._hist_repo = historical_repo
        self._complaint_repo = complaint_repo
        self._incidents = incident_service
        self._min_semantic = min_semantic
        self._tx = transaction_manager or NoOpTransactionManager()

    async def apply(
        self,
        complaint: ComplaintRecord,
        candidates: Sequence[DuplicateCandidateResponse],
        *,
        automatic: bool = True,
        request_id: str | None = None,
    ) -> GroupingResult:
        """Link a clear duplicate; never merge, delete or change either complaint."""
        async with self._tx.transaction():
            if isinstance(self._tx, DatabaseManager):
                async with self._tx.advisory_lock(_GROUPING_LOCK_KEY):
                    return await self._apply(complaint, candidates, automatic, request_id)
            return await self._apply(complaint, candidates, automatic, request_id)

    async def _apply(
        self,
        complaint: ComplaintRecord,
        candidates: Sequence[DuplicateCandidateResponse],
        automatic: bool,
        request_id: str | None,
    ) -> GroupingResult:
        existing = await self._hist_repo.list_incidents_for_complaint(complaint.complaint_id)
        if existing:
            return GroupingResult("already_grouped", existing[0].incident_id)

        likely = [c for c in candidates if c.outcome == DuplicateOutcome.LIKELY_DUPLICATE]
        if not likely:
            reason = self._ambiguity(candidates)
            return GroupingResult("needs_review" if reason else "unique", review_reason=reason)
        if not automatic:
            return GroupingResult("needs_review", review_reason="sensitive_possible_duplicate")
        likely = [c for c in likely if c.signals.semantic_similarity >= self._min_semantic]
        if not likely:
            return GroupingResult("needs_review", review_reason="likely_duplicate_not_certain")

        distinct = {
            c.candidate_complaint_id
            for c in candidates
            if c.outcome == DuplicateOutcome.SIMILAR_BUT_DISTINCT
        }
        ungrouped: list[tuple[ComplaintRecord, DuplicateCandidateResponse]] = []
        incident_id: UUID | None = None
        for candidate in likely:
            incidents = await self._hist_repo.list_incidents_for_complaint(
                candidate.candidate_complaint_id
            )
            is_open = [
                i for i in incidents if i.status in {IncidentStatus.OPEN, IncidentStatus.MONITORING}
            ]
            if is_open and incident_id is None:
                pairs = await self._hist_repo.list_incident_complaints(is_open[0].incident_id)
                if distinct & {link.complaint_id for link, _ in pairs}:
                    return GroupingResult(
                        "needs_review", review_reason="incident_contains_distinct_complaint"
                    )
                incident_id = is_open[0].incident_id
            elif not incidents:
                other = await self._complaint_repo.get_by_id(candidate.candidate_complaint_id)
                if other is not None:
                    ungrouped.append((other, candidate))

        # Reports that arrived together join too, so the first one is never left out.
        ungrouped.sort(key=lambda item: item[0].created_at)
        if incident_id is None:
            if not ungrouped:
                return GroupingResult("needs_review", review_reason="earlier_incident_is_closed")
            first, _ = ungrouped.pop(0)
            created = await self._incidents.create_incident(
                IncidentCreateRequest(
                    title=f"{first.category_label} - {first.location}"[:255],
                    category_code=first.category_code,
                    jurisdiction="default",
                    locality=first.location[:160],
                    initial_complaint_id=first.complaint_id,
                    linking_reason="First report of an issue that was reported again.",
                ),
                actor_id=GROUPING_ACTOR_ID,
                actor_type=ActorType.AI_SYSTEM,
                request_id=request_id,
            )
            incident_id = created.incident_id
        for other, candidate in ungrouped:
            await self._link(incident_id, other, candidate, complaint.complaint_id, request_id)
        best = likely[0]
        await self._link(incident_id, complaint, best, best.candidate_complaint_id, request_id)
        return GroupingResult("grouped", incident_id)

    @staticmethod
    def _ambiguity(candidates: Sequence[DuplicateCandidateResponse]) -> str | None:
        for candidate in candidates:
            if candidate.outcome == DuplicateOutcome.RELATED_INCIDENT:
                return "possibly_related_complaint"
            signals = candidate.signals
            if (
                signals.geographic_basis == "insufficient_location"
                and signals.semantic_similarity >= _AMBIGUOUS_SEMANTIC_SCORE
                and signals.category_compatibility >= 0.70
            ):
                return "similar_complaint_with_unclear_location"
        return None

    async def _link(
        self,
        incident_id: UUID,
        complaint: ComplaintRecord,
        candidate: DuplicateCandidateResponse,
        matched_complaint_id: str,
        request_id: str | None,
    ) -> None:
        await self._incidents.link_complaint(
            incident_id=incident_id,
            payload=IncidentLinkComplaintRequest(
                complaint_id=complaint.complaint_id,
                relationship_type=IncidentRelationshipType.DUPLICATE,
                similarity_score=candidate.candidate_score,
                similarity_signals={
                    **candidate.signals.model_dump(mode="json"),
                    "matched_complaint_id": matched_complaint_id,
                },
                # Shown in the public trace, so it never names the other complaint.
                linking_reason=(
                    "Same place, time and issue as an earlier report "
                    f"(score {candidate.candidate_score:.2f}); every complaint stays open."
                ),
            ),
            actor_id=GROUPING_ACTOR_ID,
            actor_type=ActorType.AI_SYSTEM,
            request_id=request_id,
        )
