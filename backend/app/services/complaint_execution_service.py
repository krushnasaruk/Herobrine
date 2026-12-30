"""Staff evidence and verification before a citizen receives the proposed fix."""

import asyncio
from datetime import timedelta, timezone
from uuid import UUID, uuid5

from app.ai.photo_comparison import compare_repair_photos
from app.ai.providers.base import AIModelProvider
from app.core.errors import AuthorizationError, ConflictError, NotFoundError, ValidationAppError
from app.core.logging import request_id_var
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
    EvidenceItem,
    EvidenceRole,
    ExecutionWorkspace,
    PendingReviewPage,
    PhotoCapture,
    ResolutionReview,
    SubmitResolutionReview,
)
from app.services.authorization_service import (
    ComplaintAccessAction,
    HierarchicalAuthorizationService,
)
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.evidence_assessment import (
    PairChecks,
    ReusedPhoto,
    assess,
    fingerprint,
    has_detail,
    is_crop_of_other,
    is_near_copy,
    metres_between,
)
from app.services.policy_service import PolicyService

_FILE_SIGNATURES = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "application/pdf": b"%PDF-",
}
_REVIEW_ROLES = {CanonicalRole.LOCAL_SUPERVISOR, CanonicalRole.SYSTEM_ADMIN}
_STAFF_ROLES = _REVIEW_ROLES | {CanonicalRole.LOCAL_OFFICER}
_OPEN_FOR_WORK = {ComplaintStatus.UNDER_REVIEW, ComplaintStatus.REOPENED}
# The completion photo must come from the place of the citizen's photo.
MAX_COMPLETION_DISTANCE_M = 100.0
MAX_COMPLETION_ACCURACY_M = 50.0
_INDIA = timezone(timedelta(hours=5, minutes=30))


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
    ) -> None:
        self._photo_ai = photo_ai
        self._db = db
        self._repo = PostgreSQLExecutionRepository(db)
        self._workflow = workflow
        self._authorization = authorization
        self._audit = audit
        self._clock = clock
        self._policy = policy_service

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
        if record.administrative_unit_id is not None or record.assigned_office_id is not None:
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

    async def pending_reviews(self, actor: ActorContext, after: int) -> PendingReviewPage:
        if actor.canonical_role not in _REVIEW_ROLES:
            raise AuthorizationError("Only reviewers can access the verification queue.")
        page_size = 25
        async with self._db.read_session():
            candidates = await self._repo.pending_reviews(
                after=after,
                department_code=(
                    actor.department_code
                    if actor.canonical_role is not CanonicalRole.SYSTEM_ADMIN
                    else None
                ),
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

        if role in {"repair_before", "repair_after"} and media_type not in {
            "image/jpeg",
            "image/png",
        }:
            raise ValidationAppError("Before and after evidence must be photos.")
        verification = fingerprint(content, media_type)
        if capture is not None:
            taken = capture.captured_at.astimezone(_INDIA)
            verification = verification.model_copy(
                update={
                    "capture": capture,
                    "distance_m": distance_m,
                    "claimed_location": f"{capture.latitude:.5f},{capture.longitude:.5f}",
                    "claimed_capture_time": f"{taken:%Y:%m:%d %H:%M:%S}",
                    "provenance": provenance or verification.provenance,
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

    async def _check_pair(
        self, actor: ActorContext, complaint_id: str
    ) -> tuple[tuple[UUID, UUID], PairChecks] | None:
        """Run the slow picture checks before the review's transaction opens."""
        async with self._db.read_session():
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.MANAGE)
            pair = self._latest_pair(await self._repo.list_evidence(complaint_id))
            if pair is None:
                return None
            before, after = pair
            files = [
                await self._repo.read_evidence(complaint_id, item.evidence_id) for item in pair
            ]
            if files[0] is None or files[1] is None:
                return None
            contents = (files[0][1], files[1][1])
            stored = await self._repo.stored_photos(complaint_id)
            original = await self._repo.original_photo(complaint_id)
            # Photos of protected cases never leave for the vision model.
            ask_ai = (
                self._photo_ai is not None
                and self._photo_ai.provider_name != "mock"
                and not await self._workflow.is_protected_case(complaint_id)
            )
        reused = []
        for item in (before, after):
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
        same_file = contents[0] == contents[1]
        crop = not same_file and await asyncio.to_thread(is_crop_of_other, *contents)
        near_copy = same_file or await asyncio.to_thread(is_near_copy, *contents)
        comparison = None
        if ask_ai and self._photo_ai is not None and not same_file:
            comparison = await compare_repair_photos(
                self._photo_ai,
                before=contents[0],
                after=contents[1],
                original=original,
                category_label=record.category_label,
            )
        return (before.evidence_id, after.evidence_id), PairChecks(
            crop_match=crop,
            near_copy=near_copy,
            reused=reused[:6],
            comparison=comparison,
            comparison_expected=ask_ai and not same_file,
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
        checked = None if waiting else await self._check_pair(actor, complaint_id)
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
            # A photo added in the meantime was not part of the checks above.
            current = pair is not None and checked is not None and (
                checked[0] == (pair[0].evidence_id, pair[1].evidence_id)
            )
            assessment = assess(
                items,
                effective.evidence_mode if effective else "existing",
                checks=checked[1] if checked is not None and current else None,
                reported_at=record.created_at,
            )
            if assessment.missing:
                raise ValidationAppError(
                    "Add the evidence required by the active policy.",
                    code="policy_evidence_required",
                    details={"missing": assessment.missing},
                )
            review = ResolutionReview(
                review_id=review_id,
                resolution_summary=payload.resolution_summary,
                evidence_ids=[item.evidence_id for item in items],
                submitted_by=actor.actor_id,
                submitted_at=self._clock.now_utc(),
                complaint_updated_at=record.updated_at,
                decision=None,
                remarks=None,
                reviewed_at=None,
                reviewed_by=None,
                policy_version=effective.version if effective else None,
                assessment=assessment,
            )
            await self._repo.save_review(complaint_id, review)
            await self._record(actor, complaint_id, "resolution_review_requested", review_id)
            return review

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
            record = await self.authorize(actor, complaint_id, action=ComplaintAccessAction.MANAGE)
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
            raise AuthorizationError("Only a supervisor or system admin can decide a review.")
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
