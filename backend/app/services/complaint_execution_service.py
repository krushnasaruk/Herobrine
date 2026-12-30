"""Staff evidence and verification before a citizen receives the proposed fix."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from app.ai.photo_comparison import compare_repair_photos
from app.ai.providers.base import AIModelProvider
from app.core.errors import AuthorizationError, ConflictError, NotFoundError, ValidationAppError
from app.core.logging import request_id_var
from app.core.photos import clean_photo
from app.core.security import ActorContext
from app.database.engine import DatabaseManager
from app.infrastructure.postgres_execution_repository import PostgreSQLExecutionRepository
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, CanonicalRole, ComplaintStatus
from app.models.execution import (
    MAX_EVIDENCE_BYTES,
    MAX_EVIDENCE_FILES,
    DecideResolutionReview,
    EvidenceFingerprint,
    EvidenceItem,
    EvidenceRole,
    ExecutionWorkspace,
    LocationSource,
    PendingReviewPage,
    ProofState,
    ResolutionReview,
    SubmitResolutionReview,
)
from app.services.authorization_service import (
    ComplaintAccessAction,
    HierarchicalAuthorizationService,
)
from app.services.complaint_workflow_service import (
    ComplaintWorkflowService,
    StaffComplaintSummaryItem,
)
from app.services.evidence_assessment import (
    PairChecks,
    ReusedPhoto,
    assess,
    fingerprint,
    has_detail,
    is_crop_of_other,
    is_near_copy,
)
from app.services.policy_service import PolicyService

if TYPE_CHECKING:
    from app.services.work_order_workflow import WorkOrderWorkflow

_FILE_SIGNATURES = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "application/pdf": b"%PDF-",
}
_REVIEW_ROLES = {CanonicalRole.LOCAL_SUPERVISOR}
_STAFF_ROLES = _REVIEW_ROLES | {CanonicalRole.LOCAL_OFFICER}
_OPEN_FOR_WORK = {ComplaintStatus.UNDER_REVIEW, ComplaintStatus.REOPENED}
_BLOCKING_METADATA_WARNINGS = frozenset(
    {
        "unclear_photo",
        "stale_device_location",
        "inaccurate_device_location",
        "visual_comparison_unavailable",
        "visual_comparison_uncertain",
    }
)


def _derive_location_source(
    *,
    has_exif: bool,
    has_device: bool,
    hint: LocationSource | None,
) -> LocationSource:
    if has_exif and has_device:
        return "exif_and_device"
    if has_exif:
        return "exif_only"
    if has_device:
        return "device_only"
    if hint == "manual_confirmed":
        return "manual_confirmed"
    return "none"


class ComplaintExecutionService:
    def __init__(
        self,
        db: DatabaseManager,
        workflow: ComplaintWorkflowService,
        authorization: HierarchicalAuthorizationService,
        audit: AuditSink,
        clock: Clock,
        policy_service: PolicyService,
        photo_ai: AIModelProvider | None = None,
        work_tasks: WorkOrderWorkflow | None = None,
    ) -> None:
        self._photo_ai = photo_ai
        self._db = db
        self._repo = PostgreSQLExecutionRepository(db)
        self._workflow = workflow
        self._authorization = authorization
        self._audit = audit
        self._clock = clock
        self._policy = policy_service
        self._work_tasks = work_tasks

    async def authorize(
        self,
        actor: ActorContext,
        complaint_id: str,
        *,
        action: ComplaintAccessAction,
    ) -> ComplaintRecord:
        if actor.canonical_role not in _STAFF_ROLES:
            raise AuthorizationError("Only authorized complaint staff can access evidence.")
        record = await self._workflow.enforce_complaint_department_scope(actor, complaint_id)
        located = record.administrative_unit_id is not None or record.assigned_office_id is not None
        # A posting limits its holder to that area. Department staff without one are limited by the
        # department check above, as for every other action on the same complaint.
        if located and await self._authorization.has_posting(actor):
            await self._authorization.enforce_complaint_access(
                actor,
                action=action,
                complaint_unit_id=record.administrative_unit_id,
                complaint_office_id=record.assigned_office_id,
                complaint_department_code=record.assigned_department_code,
            )
        return record

    async def workspace(self, actor: ActorContext, complaint_id: str) -> ExecutionWorkspace:
        async with self._db.read_session():
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.READ)
            return ExecutionWorkspace(
                available=True,
                evidence=await self._repo.list_evidence(record.complaint_id),
                latest_review=await self._repo.get_review(record.complaint_id),
            )

    async def cases(
        self, actor: ActorContext, *, limit: int
    ) -> list[tuple[StaffComplaintSummaryItem, ProofState]]:
        """The caller's cases, newest first, with the state of their proof."""
        items = await self._workflow.list_staff_complaints(actor, limit=limit)
        states = await self._repo.proof_states([item.record.complaint_id for item in items])
        return [(item, states.get(item.record.complaint_id, ProofState())) for item in items]

    async def pending_reviews(self, actor: ActorContext, after: int) -> PendingReviewPage:
        if actor.canonical_role not in _REVIEW_ROLES:
            raise AuthorizationError("Only reviewers can access the verification queue.")
        page_size = 25
        async with self._db.read_session():
            candidates = await self._repo.pending_reviews(
                after=after,
                department_code=actor.department_code,
                limit=page_size + 1,
            )
            items = []
            for _, item in candidates[:page_size]:
                try:
                    await self.authorize(
                        actor,
                        item.complaint_id,
                        action=ComplaintAccessAction.MANAGE,
                    )
                except AuthorizationError:
                    continue
                items.append(item)
            return PendingReviewPage(
                available=True,
                items=items,
                next_after=candidates[page_size - 1][0] if len(candidates) > page_size else None,
            )

    async def download(
        self,
        actor: ActorContext,
        complaint_id: str,
        evidence_id: UUID,
    ) -> tuple[EvidenceItem, bytes]:
        async with self._db.read_session():
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.READ)
            result = await self._repo.read_evidence(record.complaint_id, evidence_id)
            if result is None:
                raise NotFoundError("Evidence file was not found for this complaint.")
            item, content, _ = result
            return item, content

    async def upload(
        self,
        actor: ActorContext,
        complaint_id: str,
        evidence_id: UUID,
        filename: str,
        media_type: str,
        content: bytes,
        role: EvidenceRole = "general",
        *,
        device_location: str | None = None,
        device_accuracy_m: float | None = None,
        device_captured_at: datetime | None = None,
        location_source_hint: LocationSource | None = None,
        location_consent_granted: bool | None = None,
        work_performed: str | None = None,
        completion_at: datetime | None = None,
        work_order_id: UUID | None = None,
    ) -> EvidenceItem:
        if (
            not filename
            or len(filename) > 160
            or any(char in "/\\" or not char.isprintable() for char in filename)
        ):
            raise ValidationAppError("Supply a valid file name of at most 160 characters.")
        signature = _FILE_SIGNATURES.get(media_type)
        if signature is None or not content.startswith(signature):
            raise ValidationAppError("Evidence must be a JPEG, PNG, or PDF file.")
        if len(content) > MAX_EVIDENCE_BYTES:
            raise ValidationAppError("Evidence cannot exceed 5 MiB.")

        if role in {"repair_before", "repair_after"} and media_type not in {
            "image/jpeg",
            "image/png",
        }:
            raise ValidationAppError("Before and after evidence must be photos.")
        base_fp = fingerprint(content, media_type)
        loc_source = _derive_location_source(
            has_exif=bool(base_fp.claimed_location),
            has_device=bool(device_location),
            hint=location_source_hint,
        )
        effective_runtime = await self._policy.case_runtime(complaint_id)
        verification = base_fp.model_copy(
            update={
                "device_location": device_location,
                "device_location_accuracy_m": device_accuracy_m,
                "device_captured_at": device_captured_at,
                "location_source": loc_source,
                "location_consent_granted": location_consent_granted,
                "work_performed": work_performed.strip()[:1500] if work_performed else None,
                "completion_at": completion_at,
                "work_order_id": work_order_id,
                "policy_version": effective_runtime.version if effective_runtime else None,
            }
        )
        async with self._db.transaction():
            await self._repo.lock_complaint(complaint_id)
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.MANAGE)
            existing = await self._repo.read_evidence(complaint_id, evidence_id)
            if existing is not None:
                item, prior_content, uploaded_by = existing
                if (actor.actor_id, filename, media_type, content, role) == (
                    uploaded_by,
                    item.filename,
                    item.media_type,
                    prior_content,
                    item.role,
                ):
                    return item
                raise ConflictError("This evidence ID is already in use.")
            if record.status not in _OPEN_FOR_WORK | {ComplaintStatus.AWAITING_REVIEW}:
                raise ConflictError(
                    "Evidence can only be added while the complaint is open for work."
                )
            latest = await self._repo.get_review(complaint_id)
            if latest is not None and latest.decision is None:
                raise ConflictError("Wait for the pending review before adding more evidence.")
            if len(await self._repo.list_evidence(complaint_id)) >= MAX_EVIDENCE_FILES:
                raise ConflictError("A complaint can have at most 10 evidence files.")

            item = EvidenceItem(
                evidence_id=evidence_id,
                filename=filename,
                media_type=media_type,
                byte_count=len(content),
                uploaded_at=self._clock.now_utc(),
                role=role,
                verification=verification,
            )
            await self._repo.save_evidence(complaint_id, item, content, actor.actor_id)
            await self._record(actor, complaint_id, "resolution_evidence_added", evidence_id)
            return item

    @staticmethod
    def _latest_pair(items: list[EvidenceItem]) -> tuple[EvidenceItem, EvidenceItem] | None:
        """The photos that assess() compares: the newest of each kind."""
        newest = {item.role: item for item in items if item.verification is not None}
        before, after = newest.get("repair_before"), newest.get("repair_after")
        return (before, after) if before is not None and after is not None else None

    @staticmethod
    def _latest_after(items: list[EvidenceItem]) -> EvidenceItem | None:
        for item in reversed(items):
            if item.role == "repair_after" and item.verification is not None:
                return item
        return None

    async def _check_pair(
        self, actor: ActorContext, complaint_id: str
    ) -> tuple[
        tuple[UUID | None, UUID] | None,
        PairChecks | None,
        tuple[float, float] | None,
        EvidenceFingerprint | None,
    ]:
        """Run slow picture, site, and citizen-baseline checks before opening the transaction."""
        async with self._db.read_session():
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.MANAGE)
            items = await self._repo.list_evidence(complaint_id)
            site_coords = await self._repo.site_coordinates(complaint_id)
            original = await self._repo.original_photo(complaint_id)
            citizen_fp: EvidenceFingerprint | None = None
            if original is not None:
                try:
                    citizen_fp = fingerprint(original, "image/jpeg")
                    if site_coords is not None and citizen_fp.claimed_location is None:
                        citizen_fp = citizen_fp.model_copy(
                            update={
                                "claimed_location": f"{site_coords[0]:.4f},{site_coords[1]:.4f}",
                                "provenance": "citizen_original_photo",
                            }
                        )
                except ValidationAppError:
                    citizen_fp = None

            pair = self._latest_pair(items)
            after_only = self._latest_after(items) if pair is None else None
            before_bytes: bytes | None = None
            after_bytes: bytes | None = None
            pair_keys: tuple[UUID | None, UUID] | None = None
            compare_items: list[EvidenceItem] = []

            if pair is not None:
                before_item, after_item = pair
                f0 = await self._repo.read_evidence(complaint_id, before_item.evidence_id)
                f1 = await self._repo.read_evidence(complaint_id, after_item.evidence_id)
                if f0 is None or f1 is None:
                    return None, None, site_coords, citizen_fp
                before_bytes, after_bytes = f0[1], f1[1]
                pair_keys = (before_item.evidence_id, after_item.evidence_id)
                compare_items = [before_item, after_item]
            elif after_only is not None and original is not None and citizen_fp is not None:
                f1 = await self._repo.read_evidence(complaint_id, after_only.evidence_id)
                if f1 is None:
                    return None, None, site_coords, citizen_fp
                before_bytes, after_bytes = original, f1[1]
                pair_keys = (None, after_only.evidence_id)
                compare_items = [after_only]
            else:
                return None, None, site_coords, citizen_fp

            stored = await self._repo.stored_photos(complaint_id)
            ask_ai = (
                self._photo_ai is not None
                and self._photo_ai.provider_name != "mock"
                and not await self._workflow.is_protected_case(complaint_id)
            )

        assert before_bytes is not None and after_bytes is not None  # noqa: S101
        reused = []
        for item in compare_items:
            mark = item.verification
            if mark is None:
                continue
            for photo in stored:
                exact = photo.sha256 == mark.sha256
                alike = (
                    mark.visual_hash is not None
                    and photo.visual_hash is not None
                    and has_detail(mark.visual_hash)
                    and (int(mark.visual_hash, 16) ^ int(photo.visual_hash, 16)).bit_count() <= 4
                )
                if not exact and not alike:
                    continue
                own = photo.complaint_id == complaint_id
                shown = (
                    not own
                    and photo.department_code is not None
                    and photo.department_code == record.assigned_department_code
                )
                reused.append(
                    ReusedPhoto(
                        role=item.role,
                        exact=exact,
                        source="original_complaint" if own else "another_case",
                        complaint_id=photo.complaint_id if shown else None,
                    )
                )
        same_file = before_bytes == after_bytes
        crop = not same_file and await asyncio.to_thread(
            is_crop_of_other, before_bytes, after_bytes
        )
        near_copy = same_file or await asyncio.to_thread(is_near_copy, before_bytes, after_bytes)
        comparison = None
        if ask_ai and self._photo_ai is not None and not same_file:
            comparison = await compare_repair_photos(
                self._photo_ai,
                before=before_bytes,
                after=after_bytes,
                original=original,
                category_label=record.category_label,
            )
        return (
            pair_keys,
            PairChecks(
                crop_match=crop,
                near_copy=near_copy,
                reused=reused[:6],
                comparison=comparison,
                comparison_expected=ask_ai and not same_file,
            ),
            site_coords,
            citizen_fp,
        )

    async def _publish_safe_completion_photo(
        self,
        *,
        complaint_id: str,
        review_id: UUID,
    ) -> None:
        """Publish an EXIF-stripped completion image if complaint is public and non-protected."""
        if await self._workflow.is_protected_case(complaint_id):
            return
        items = await self._repo.list_evidence(complaint_id)
        after = self._latest_after(items)
        if after is None:
            return
        loaded = await self._repo.read_evidence(complaint_id, after.evidence_id)
        if loaded is None:
            return
        _, raw_bytes, _ = loaded
        try:
            stripped = await asyncio.to_thread(clean_photo, raw_bytes)
        except ValidationAppError:
            return
        await self._repo.publish_completion_photo(
            complaint_id=complaint_id,
            review_id=review_id,
            clean_jpeg=stripped,
            published_at=self._clock.now_utc(),
        )

    async def submit(
        self,
        actor: ActorContext,
        complaint_id: str,
        review_id: UUID,
        payload: SubmitResolutionReview,
    ) -> ResolutionReview:
        known = await self._repo.get_review(complaint_id)
        waiting = known is not None and known.decision is None
        pair_keys = None
        checks = None
        site_coords: tuple[float, float] | None = None
        citizen_fp: EvidenceFingerprint | None = None
        if not waiting:
            pair_keys, checks, site_coords, citizen_fp = await self._check_pair(actor, complaint_id)

        async with self._db.transaction():
            await self._repo.lock_complaint(complaint_id)
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.MANAGE)
            existing = await self._repo.get_review(complaint_id, review_id)
            if existing is not None:
                if (
                    existing.submitted_by == actor.actor_id
                    and existing.resolution_summary == payload.resolution_summary
                ):
                    return existing
                raise ConflictError("This review ID is already in use.")
            if record.status not in _OPEN_FOR_WORK:
                raise ConflictError("Start work on the complaint before requesting verification.")
            latest = await self._repo.get_review(complaint_id)
            if latest is not None and latest.decision is None:
                raise ConflictError("A review is already pending for this complaint.")
            items = await self._repo.list_evidence(complaint_id)
            if not items:
                raise ConflictError("Upload at least one evidence file before requesting review.")
            effective = await self._policy.case_runtime(complaint_id)
            pair = self._latest_pair(items)
            after_only = self._latest_after(items) if pair is None else None
            current_keys: tuple[UUID | None, UUID] | None = None
            if pair is not None:
                current_keys = (pair[0].evidence_id, pair[1].evidence_id)
            elif after_only is not None and citizen_fp is not None:
                current_keys = (None, after_only.evidence_id)
            current = (
                pair_keys is not None and current_keys is not None and pair_keys == current_keys
            )
            assessment = assess(
                items,
                effective.evidence_mode if effective else "existing",
                checks=checks if checks is not None and current else None,
                reported_at=record.created_at,
                site_coordinates=site_coords,
                citizen_baseline=citizen_fp,
            )
            if assessment.missing:
                raise ValidationAppError(
                    "Add the evidence required by the active policy.",
                    code="policy_evidence_required",
                    details={"missing": assessment.missing},
                )

            tasks_complete = True
            if self._work_tasks is not None:
                try:
                    await self._work_tasks.require_complete(complaint_id)
                except ConflictError:
                    tasks_complete = False

            is_protected = await self._workflow.is_protected_case(complaint_id)
            ai_ok = True
            if checks is not None and checks.comparison_expected:
                ai_ok = (
                    checks.comparison is not None
                    and checks.comparison.same_place == "yes"
                    and checks.comparison.problem_still_visible == "no"
                )
            routine_eligible = (
                not is_protected
                and record.dispute_count == 0
                and tasks_complete
                and current
                and assessment.baseline_source in {"repair_before", "citizen_original"}
                and assessment.verdict == "matched"
                and not assessment.inconsistencies
                and not (_BLOCKING_METADATA_WARNINGS & set(assessment.metadata_warnings))
                and "location_metadata_match" in assessment.matching_evidence
                and ai_ok
            )
            now = self._clock.now_utc()
            assessment = assessment.model_copy(
                update={
                    "policy_decision": (
                        "auto_accepted" if routine_eligible else "supervisor_review_required"
                    ),
                    "recommended_action": (
                        "auto_advanced_to_citizen_confirmation"
                        if routine_eligible
                        else assessment.recommended_action
                    ),
                }
            )
            review = ResolutionReview(
                review_id=review_id,
                resolution_summary=payload.resolution_summary,
                evidence_ids=[item.evidence_id for item in items],
                submitted_by=actor.actor_id,
                submitted_at=now,
                complaint_updated_at=record.updated_at,
                decision="approved" if routine_eligible else None,
                remarks=(
                    "Policy-verified routine completion; sent for citizen confirmation without "
                    "supervisor wait."
                    if routine_eligible
                    else None
                ),
                reviewed_at=now if routine_eligible else None,
                reviewed_by="system:deterministic_policy" if routine_eligible else None,
                policy_version=effective.version if effective else None,
                assessment=assessment,
            )
            await self._repo.save_review(complaint_id, review)
            await self._record(actor, complaint_id, "resolution_review_requested", review_id)
            if routine_eligible:
                await self._audit.record(
                    AuditEntry(
                        complaint_id=complaint_id,
                        actor_type=ActorType.SYSTEM,
                        actor_id="system:deterministic_policy",
                        action="resolution_review_policy_accepted",
                        timestamp=now,
                        reason=review.remarks,
                        request_id=request_id_var.get(),
                        metadata={
                            "review_id": str(review_id),
                            "baseline_source": assessment.baseline_source,
                            "policy_version": review.policy_version,
                        },
                    )
                )
                await self._workflow.propose_resolution(
                    actor,
                    complaint_id=complaint_id,
                    resolution_summary=review.resolution_summary,
                    request_id=request_id_var.get(),
                    approved_review_id=review_id,
                    approved_by_id="system:deterministic_policy",
                )
                await self._publish_safe_completion_photo(
                    complaint_id=complaint_id,
                    review_id=review_id,
                )
            return review

    async def decide(
        self,
        actor: ActorContext,
        complaint_id: str,
        review_id: UUID,
        payload: DecideResolutionReview,
    ) -> ResolutionReview:
        if actor.canonical_role not in _REVIEW_ROLES:
            raise AuthorizationError("Only an authorized supervisor can decide a review.")
        async with self._db.transaction():
            await self._repo.lock_complaint(complaint_id)
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.MANAGE)
            review = await self._repo.get_review(complaint_id, review_id)
            if review is None:
                raise NotFoundError("Resolution review was not found for this complaint.")
            if review.submitted_by == actor.actor_id:
                raise AuthorizationError("A reviewer must be different from the staff submitter.")
            if review.decision is not None:
                if (review.decision, review.remarks, review.reviewed_by) == (
                    payload.decision,
                    payload.remarks,
                    actor.actor_id,
                ):
                    return review
                raise ConflictError("This review has already been decided.")
            effective = await self._policy.case_runtime(complaint_id)
            if payload.decision == "approved" and (
                record.status not in _OPEN_FOR_WORK
                or record.updated_at != review.complaint_updated_at
                or review.policy_version != (effective.version if effective else None)
            ):
                raise ConflictError(
                    "The complaint changed after submission. Request a fresh review."
                )

            updated = await self._repo.decide_review(
                complaint_id,
                review_id,
                payload,
                actor.actor_id,
                self._clock.now_utc(),
            )
            await self._record(
                actor, complaint_id, f"resolution_review_{payload.decision}", review_id
            )
            if updated.decision == "approved":
                await self._workflow.propose_resolution(
                    actor,
                    complaint_id=complaint_id,
                    resolution_summary=updated.resolution_summary,
                    request_id=request_id_var.get(),
                    approved_review_id=review_id,
                )
                await self._publish_safe_completion_photo(
                    complaint_id=complaint_id,
                    review_id=review_id,
                )
            return updated

    async def _record(
        self,
        actor: ActorContext,
        complaint_id: str,
        action: str,
        record_id: UUID,
    ) -> None:
        await self._audit.record(
            AuditEntry(
                complaint_id=complaint_id,
                actor_type=ActorType.USER,
                actor_id=actor.actor_id,
                action=action,
                timestamp=self._clock.now_utc(),
                request_id=request_id_var.get(),
                metadata={"record_id": str(record_id)},
            )
        )
