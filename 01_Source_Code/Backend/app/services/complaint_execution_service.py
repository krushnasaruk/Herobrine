"""Staff evidence and verification before a citizen receives the proposed fix."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING
from uuid import UUID, uuid5

from app.ai.photo_comparison import CHECKED_PHOTO_SIDE, compare_repair_photos
from app.ai.providers.base import AIModelProvider
from app.core.errors import AuthorizationError, ConflictError, NotFoundError, ValidationAppError
from app.core.logging import request_id_var
from app.core.photos import clean_photo, shrink_photo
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
    PhotoCapture,
    ProofState,
    ResolutionReview,
    SubmitResolutionReview,
)
from app.schemas.work_orders import ChangeWorkTask
from app.services.authorization_service import (
    ComplaintAccessAction,
    HierarchicalAuthorizationService,
)
from app.services.complaint_workflow_service import (
    ComplaintWorkflowService,
    StaffComplaintSummaryItem,
)
from app.services.evidence_assessment import (
    SITE_TOLERANCE_METRES,
    PairChecks,
    ReusedPhoto,
    assess,
    coordinates,
    fingerprint,
    has_detail,
    is_crop_of_other,
    is_near_copy,
    metres_between,
    proof_requests,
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
# The completion photo must come from the place of the citizen's photo.
MAX_COMPLETION_DISTANCE_M = 100.0
MAX_COMPLETION_ACCURACY_M = 50.0
PROOF_CHECK_ACTOR = "system:proof_check"
# After this many automatic questions in a row a supervisor looks at the proof as it is.
MAX_PROOF_REQUESTS = 2
_INDIA = timezone(timedelta(hours=5, minutes=30))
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
        posted_only: bool = False,
    ) -> ComplaintRecord:
        if actor.canonical_role not in _STAFF_ROLES:
            raise AuthorizationError("Only authorized complaint staff can access evidence.")
        record = await self._workflow.enforce_complaint_department_scope(actor, complaint_id)
        located = record.administrative_unit_id is not None or record.assigned_office_id is not None
        # A posting limits its holder to that area. Department staff without one are limited by the
        # department check above, as for every other action on the same complaint. Work sent from
        # the field needs a posting (`posted_only`).
        if located and (posted_only or await self._authorization.has_posting(actor)):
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
        capture: PhotoCapture | None = None,
        distance_m: float | None = None,
        provenance: str | None = None,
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

        if role == "task_proof":
            raise ValidationAppError("Send the photo of a task from the task itself.")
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
        if capture is not None:
            taken = capture.captured_at.astimezone(_INDIA)
            verification = verification.model_copy(
                update={
                    "capture": capture,
                    "distance_m": distance_m,
                    "claimed_location": f"{capture.latitude:.5f},{capture.longitude:.5f}",
                    "claimed_capture_time": f"{taken:%Y:%m:%d %H:%M:%S}",
                    "provenance": provenance or verification.provenance,
                    # The app's camera reads the phone's position while it takes the photo.
                    "device_location": f"{capture.latitude:.5f},{capture.longitude:.5f}",
                    "device_location_accuracy_m": capture.accuracy_m,
                    "device_captured_at": capture.captured_at,
                    "location_source": "device_only",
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
            files = await self._repo.list_evidence(complaint_id)
            if sum(item.role != "task_proof" for item in files) >= MAX_EVIDENCE_FILES:
                raise ConflictError(
                    f"A complaint can have at most {MAX_EVIDENCE_FILES} evidence files."
                )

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
        safe: bool,
        max_side: int | None = None,
    ) -> None:
        """Show neighbours the photo of this fix, or none.

        `safe` means that someone checked it for faces, number plates and documents. A photo of an
        earlier fix never stays. `max_side` keeps it no sharper than the copy that was checked.
        """
        await self._repo.withdraw_completion_photo(complaint_id)
        if not safe or await self._workflow.is_protected_case(complaint_id):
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
            if max_side is not None:
                stripped = await asyncio.to_thread(shrink_photo, stripped, max_side)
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
            if (
                self._latest_after(items) is None
                and "repair_after" not in assessment.missing
                and await self._workflow.photo_required(complaint_id)
            ):
                assessment.missing.append("repair_after")
            if assessment.missing:
                names = {
                    "repair_before": "a photo from before the work",
                    "repair_after": "a photo of the finished work with its place",
                    "officer_note": "an officer note file",
                }
                needed = " and ".join(names.get(role, role) for role in assessment.missing)
                raise ValidationAppError(
                    f"The rules in force also need {needed}.",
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
            resend: list[str] = []
            if not routine_eligible and not is_protected and not assessment.inconsistencies:
                resend = await self._proof_requests(complaint_id, items)
            now = self._clock.now_utc()
            assessment = assessment.model_copy(
                update={
                    "policy_decision": (
                        "auto_accepted" if routine_eligible else "supervisor_review_required"
                    ),
                    "recommended_action": (
                        "auto_advanced_to_citizen_confirmation"
                        if routine_eligible
                        else "send_more_evidence"
                        if resend
                        else assessment.recommended_action
                    ),
                    "resend": resend,
                }
            )
            decided_by = (
                "system:deterministic_policy"
                if routine_eligible
                else PROOF_CHECK_ACTOR
                if resend
                else None
            )
            review = ResolutionReview(
                review_id=review_id,
                resolution_summary=payload.resolution_summary,
                evidence_ids=[item.evidence_id for item in items],
                submitted_by=actor.actor_id,
                submitted_at=now,
                complaint_updated_at=record.updated_at,
                decision=(
                    "approved" if routine_eligible else "changes_requested" if resend else None
                ),
                remarks=(
                    "Policy-verified routine completion; sent for citizen confirmation without "
                    "supervisor wait."
                    if routine_eligible
                    else "Please send the proof again. " + " ".join(resend)
                    if resend
                    else None
                ),
                reviewed_at=now if decided_by else None,
                reviewed_by=decided_by,
                policy_version=effective.version if effective else None,
                assessment=assessment,
            )
            await self._repo.save_review(complaint_id, review)
            await self._record(actor, complaint_id, "resolution_review_requested", review_id)
            if resend:
                await self._audit.record(
                    AuditEntry(
                        complaint_id=complaint_id,
                        actor_type=ActorType.SYSTEM,
                        actor_id=PROOF_CHECK_ACTOR,
                        action="resolution_proof_requested_again",
                        timestamp=now,
                        reason=review.remarks,
                        request_id=request_id_var.get(),
                        metadata={"review_id": str(review_id)},
                    )
                )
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
                seen = checks.comparison if checks is not None else None
                await self._publish_safe_completion_photo(
                    complaint_id=complaint_id,
                    review_id=review_id,
                    safe=seen is not None and seen.private_details_visible == "no",
                    max_side=CHECKED_PHOTO_SIDE,
                )
            return review

    async def _proof_requests(
        self, complaint_id: str, items: list[EvidenceItem]
    ) -> list[str]:
        """Ask again for a photo that has no place, no time or cannot be seen clearly.

        Rules that need a photo already refused a proof without one. Work that needs none, such
        as a certificate, is checked by a supervisor.
        """
        after = self._latest_after(items)
        if after is None:
            return []
        missing = proof_requests(after)
        asked = await self._repo.recent_reviewers(complaint_id, MAX_PROOF_REQUESTS)
        if asked.count(PROOF_CHECK_ACTOR) == MAX_PROOF_REQUESTS:
            return []
        return missing

    async def upload_task_proof(
        self,
        actor: ActorContext,
        task_id: UUID,
        evidence_id: UUID,
        media_type: str,
        content: bytes,
        *,
        device_location: str | None,
        device_accuracy_m: float | None,
        device_captured_at: datetime | None,
    ) -> EvidenceItem:
        """Store one department's photo of its finished part, or say what to send instead."""
        if self._work_tasks is None:
            raise ConflictError("Task plans require PostgreSQL persistence.")
        if media_type not in {"image/jpeg", "image/png"} or not content.startswith(
            _FILE_SIGNATURES[media_type]
        ):
            raise ValidationAppError("Send a JPEG or PNG photo.")
        if len(content) > MAX_EVIDENCE_BYTES:
            raise ValidationAppError("Evidence cannot exceed 5 MiB.")
        mark = await asyncio.to_thread(fingerprint, content, media_type)
        now = self._clock.now_utc()
        item = EvidenceItem(
            evidence_id=evidence_id,
            filename=f"task-proof.{'jpg' if media_type == 'image/jpeg' else 'png'}",
            media_type=media_type,
            byte_count=len(content),
            uploaded_at=now,
            role="task_proof",
            verification=mark.model_copy(
                update={
                    "device_location": device_location,
                    "device_location_accuracy_m": device_accuracy_m,
                    "device_captured_at": device_captured_at,
                    "location_source": _derive_location_source(
                        has_exif=bool(mark.claimed_location),
                        has_device=bool(device_location),
                        hint=None,
                    ),
                    "work_order_id": task_id,
                }
            ),
        )
        missing = proof_requests(item)
        if missing:
            raise ValidationAppError(
                "Please send the proof again. " + " ".join(missing),
                code="proof_needs_more",
                details={"resend": missing},
            )
        # The plan is locked before the complaint, in the order that every task change uses.
        async with self._db.transaction(), self._work_tasks.plan_lock():
            task = await self._work_tasks.task_for_proof(task_id, actor)
            complaint_id = str(task["complaint_id"])
            await self._repo.lock_complaint(complaint_id)
            existing = await self._repo.read_evidence(complaint_id, evidence_id)
            if existing is not None:
                if existing[1] == content and existing[2] == actor.actor_id:
                    return existing[0]
                raise ConflictError("This evidence ID is already in use.")
            files = await self._repo.list_evidence(complaint_id)
            sent = [
                f for f in files if f.verification and f.verification.work_order_id == task_id
            ]
            if len(sent) >= MAX_EVIDENCE_FILES:
                raise ConflictError(
                    f"A task can have at most {MAX_EVIDENCE_FILES} photos."
                )
            item = item.model_copy(
                update={
                    "verification": item.verification.model_copy(
                        update={"notes": await self._task_doubts(complaint_id, item, files)}
                    )
                    if item.verification
                    else None
                }
            )
            await self._repo.save_evidence(complaint_id, item, content, actor.actor_id)
            await self._record(actor, complaint_id, "task_proof_added", evidence_id)
            if task["status"] != "in_progress":
                await self._work_tasks.change(
                    task_id, actor, ChangeWorkTask(action="progress", reason="Photo of the work.")
                )
        return item

    async def task_photo(self, actor: ActorContext, task_id: UUID) -> tuple[EvidenceItem, bytes]:
        """Return the newest photo of a task to its department or to whoever may open the case."""
        if self._work_tasks is None:
            raise NotFoundError("This task has no photo.")
        async with self._db.read_session():
            complaint_id = await self._work_tasks.complaint_of(task_id)
            state = (await self._work_tasks.states([task_id]))[task_id]
            if not actor.department_code or actor.department_code.lower() != state.department_code:
                await self.authorize(actor, complaint_id, action=ComplaintAccessAction.READ)
            found = (
                await self._repo.read_evidence(complaint_id, state.proof_id)
                if state.proof_id is not None
                else None
            )
        if found is None:
            raise NotFoundError("This task has no photo.")
        return found[0], found[1]

    async def _task_doubts(
        self, complaint_id: str, item: EvidenceItem, files: list[EvidenceItem]
    ) -> list[str]:
        """Describe what does not fit, for the supervisor who checks the task."""
        mark = item.verification
        if mark is None:
            return []
        doubts = []
        if any(f.verification and f.verification.sha256 == mark.sha256 for f in files) or any(
            photo.sha256 == mark.sha256 for photo in await self._repo.stored_photos(complaint_id)
        ):
            doubts.append("The same photo was already used before.")
        site = await self._repo.site_coordinates(complaint_id)
        taken = coordinates(mark.claimed_location or mark.device_location or "")
        if site is not None and taken is not None:
            distance = metres_between(site, taken)
            if distance > SITE_TOLERANCE_METRES:
                doubts.append(f"The photo was taken {distance:.0f} m from the reported place.")
        return doubts

    async def complete(
        self,
        actor: ActorContext,
        complaint_id: str,
        operation_id: UUID,
        photo: bytes,
        capture: PhotoCapture,
        payload: SubmitResolutionReview,
    ) -> ResolutionReview:
        """Send a photo of the finished work, taken at the place of the complaint, for checking."""
        async with self._db.read_session():
            record = await self.authorize(
                actor, complaint_id, action=ComplaintAccessAction.MANAGE, posted_only=True
            )
            known = await self._repo.get_review(complaint_id, operation_id)
            reported = await self._repo.app_photo(complaint_id)
            has_before = any(
                item.role == "repair_before"
                for item in await self._repo.list_evidence(complaint_id)
            )
        # A lost answer is sent again; submit() returns the same review for it.
        if known is None:
            if record.status not in _OPEN_FOR_WORK:
                raise ConflictError("Start work on the complaint before you finish it.")
            if capture.accuracy_m > MAX_COMPLETION_ACCURACY_M:
                raise ValidationAppError(
                    "The location is not exact enough. Wait for a better signal.",
                    code="location_not_exact",
                )
            if capture.captured_at < record.created_at:
                raise ValidationAppError(
                    "This photo is older than the complaint. Take a new one.",
                    code="invalid_photo_time",
                )
            distance = None
            if reported is not None:
                origin = reported[1]
                distance = round(
                    metres_between(
                        (origin.latitude, origin.longitude), (capture.latitude, capture.longitude)
                    ),
                    1,
                )
                if distance > MAX_COMPLETION_DISTANCE_M:
                    raise ValidationAppError(
                        f"This photo was taken {distance:.0f} m from the reported place. "
                        f"Go within {MAX_COMPLETION_DISTANCE_M:.0f} m and take it again.",
                        code="too_far_from_report",
                        details={"distance_m": distance, "limit_m": MAX_COMPLETION_DISTANCE_M},
                    )
                if not has_before:
                    await self.upload(
                        actor,
                        complaint_id,
                        uuid5(operation_id, "reported"),
                        "reported.jpg",
                        "image/jpeg",
                        reported[0],
                        "repair_before",
                        capture=origin,
                        provenance="citizen_app_camera",
                    )
            await self.upload(
                actor,
                complaint_id,
                uuid5(operation_id, "completed"),
                "completed.jpg",
                "image/jpeg",
                photo,
                "repair_after",
                capture=capture,
                distance_m=distance,
                provenance="staff_app_camera",
            )
        return await self.submit(actor, complaint_id, operation_id, payload)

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
                    safe=payload.photo_may_be_public,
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
