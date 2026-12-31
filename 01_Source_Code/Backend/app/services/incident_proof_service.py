"""Authoritative service for citizen incident proofs and officer summary reports."""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

from app.ai.proof_decoder import IncidentProofDecoder
from app.ai.sentiment import SentimentAnalyzer, compute_priority_breakdown
from app.core.config import Settings
from app.core.errors import AppError, AuthorizationError, ConflictError, NotFoundError
from app.core.logging import APP_LOGGER_NAME
from app.core.security import ActorContext, mask_identifier, redact_contact_details
from app.database.engine import TransactionManager
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.incident_proofs import IncidentProofRepository
from app.interfaces.work_orders import WorkOrderRepository
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, CanonicalRole, Channel, ComplaintStatus, Language, Role
from app.models.ids import parse_complaint_id
from app.models.incident_proofs import (
    MAX_INCIDENT_PROOFS_PER_COMPLAINT,
    ComplaintSummaryReport,
    IncidentProofRecord,
    ProofMediaKind,
)
from app.models.observability import TelemetryEventRecord
from app.realtime.broker import RealtimeEventBroker
from app.services.authorization_service import ComplaintAccessAction
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.observability_service import ObservabilityService

_proof_logger = logging.getLogger(f"{APP_LOGGER_NAME}.services.incident_proofs")

PROOF_DECODER_COMPONENT_ID = "incident_proof_decoder"
_TERMINAL_NO_UPLOAD = frozenset({ComplaintStatus.CLOSED})
_STAFF_CANONICAL_ROLES = frozenset(
    {
        CanonicalRole.LOCAL_OFFICER,
        CanonicalRole.LOCAL_SUPERVISOR,
        CanonicalRole.AUTHORITY_HEAD,
        CanonicalRole.COLLECTOR,
        CanonicalRole.SYSTEM_ADMIN,
    }
)


def build_draft_proof_key(channel: Channel, user_ref: str, submission_key: str) -> str:
    """Build deterministic draft key linking staged proofs to a channel intake draft."""
    return f"{channel.value}:{user_ref.strip()}:{submission_key.strip()}"[:160]


def _hide_story(proof: IncidentProofRecord) -> IncidentProofRecord:
    """Remove what the citizen wrote or said from a proof of a protected complaint."""
    analysis = proof.decoded_analysis.model_copy(
        update={
            "summary": "Protected proof. Open the file to review it.",
            "transcript": None,
            "extracted_visible_text": None,
            "detected_elements": [],
        }
    )
    return proof.model_copy(
        update={
            "caption": None,
            "filename": f"protected_{proof.media_kind}",
            "decoded_analysis": analysis,
        }
    )


class IncidentProofService:
    """Coordinates multimodal proof storage, agent decoding, RBAC, and summary reports."""

    def __init__(
        self,
        *,
        proof_repo: IncidentProofRepository,
        complaint_repo: ComplaintRepository,
        workflow_service: ComplaintWorkflowService,
        work_order_repo: WorkOrderRepository | None,
        decoder: IncidentProofDecoder,
        audit_sink: AuditSink,
        observability_service: ObservabilityService | None,
        realtime_broker: RealtimeEventBroker | None,
        transaction_manager: TransactionManager,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._proofs = proof_repo
        self._complaints = complaint_repo
        self._workflow = workflow_service
        self._work_orders = work_order_repo
        self._decoder = decoder
        self._audit = audit_sink
        self._observability = observability_service
        self._realtime = realtime_broker
        self._tx = transaction_manager
        self._clock = clock
        self._settings = settings
        self._sentiment = SentimentAnalyzer(settings=settings, clock=clock)

    async def list_draft_proofs(self, draft_session_key: str) -> tuple[IncidentProofRecord, ...]:
        """List proofs currently staged for an unconfirmed intake draft."""
        return await self._proofs.list_for_draft(draft_session_key)

    async def stage_draft_proof(
        self,
        *,
        draft_session_key: str,
        originating_channel: Channel,
        uploader_ref: str,
        payload: bytes,
        filename: str | None,
        content_type: str | None,
        declared_kind: ProofMediaKind | None = None,
        external_file_id: str | None = None,
        caption: str | None = None,
        draft_description: str | None = None,
        draft_category: str | None = None,
        draft_location: str | None = None,
        language_hint: Language | None = None,
        pre_transcribed_text: str | None = None,
        pre_transcribed_language: Language | None = None,
    ) -> IncidentProofRecord:
        """Validate, decode, and stage a citizen proof prior to complaint confirmation."""
        existing = await self._proofs.list_for_draft(draft_session_key)
        if external_file_id:
            for item in existing:
                if item.external_file_id == external_file_id:
                    return item
        if len(existing) >= MAX_INCIDENT_PROOFS_PER_COMPLAINT:
            raise ConflictError(
                f"A complaint draft can include at most {MAX_INCIDENT_PROOFS_PER_COMPLAINT} "
                "proofs.",
                code="proof_limit_reached",
            )

        decoded = await self._decoder.decode(
            payload=payload,
            filename=filename,
            content_type=content_type,
            declared_kind=declared_kind,
            caption=caption,
            complaint_description=draft_description,
            complaint_category=draft_category,
            complaint_location=draft_location,
            language_hint=language_hint,
            pre_transcribed_text=pre_transcribed_text,
            pre_transcribed_language=pre_transcribed_language,
        )
        now = self._clock.now_utc()
        return await self._proofs.save_proof(
            proof_id=uuid4(),
            complaint_id=None,
            draft_session_key=draft_session_key,
            originating_channel=originating_channel.value,
            uploader_ref=uploader_ref,
            external_file_id=external_file_id,
            media_kind=decoded.validated.media_kind,
            filename=decoded.validated.safe_filename,
            media_type=decoded.validated.safe_media_type,
            sha256=decoded.validated.sha256,
            caption=(
                redact_contact_details(caption.strip())[:600]
                if caption and caption.strip()
                else None
            ),
            decode_status=decoded.decode_status,
            decoded_analysis=decoded.analysis,
            content=payload,
            preview_jpeg=decoded.preview_jpeg,
            uploaded_at=now,
            decoded_at=now,
        )

    async def attach_staged_proofs_to_complaint(
        self,
        *,
        draft_session_key: str,
        complaint_id: str,
        uploader_ref: str,
        originating_channel: Channel,
        request_id: str | None = None,
    ) -> tuple[IncidentProofRecord, ...]:
        """Bind staged intake proofs to a newly confirmed complaint with audits and SSE."""
        cleaned_id = complaint_id.strip().upper()
        staged = await self._proofs.list_for_draft(draft_session_key)
        if not staged:
            return ()

        now = self._clock.now_utc()
        masked = mask_identifier(uploader_ref)
        async with self._tx.transaction():
            attached = await self._proofs.attach_draft_proofs_to_complaint(
                draft_session_key=draft_session_key,
                complaint_id=cleaned_id,
            )
            for item in staged:
                await self._record_proof_audits(
                    complaint_id=cleaned_id,
                    proof=item,
                    user_actor_id=f"{originating_channel.value}:{masked}",
                    now=now,
                    request_id=request_id,
                )

        complaint = await self._complaints.get_by_id(cleaned_id)
        await self._emit_proof_telemetry_and_sse(
            complaint_id=cleaned_id,
            proofs=staged,
            department_code=complaint.assigned_department_code if complaint else None,
            channel_user_ref=uploader_ref,
            request_id=request_id,
        )
        return attached

    async def upload_proof_for_channel_user(
        self,
        *,
        complaint_id: str,
        originating_channel: Channel,
        channel_user_ref: str,
        payload: bytes,
        filename: str | None,
        content_type: str | None,
        declared_kind: ProofMediaKind | None = None,
        external_file_id: str | None = None,
        caption: str | None = None,
        pre_transcribed_text: str | None = None,
        pre_transcribed_language: Language | None = None,
        request_id: str | None = None,
    ) -> IncidentProofRecord:
        """Attach and decode a citizen proof onto an existing owned complaint."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        complaint = await self._complaints.get_by_id(cleaned_id)
        if complaint is None:
            raise NotFoundError(f"Complaint '{cleaned_id}' was not found.")
        if (
            complaint.originating_channel != originating_channel
            or complaint.channel_user_ref != channel_user_ref
        ):
            raise AuthorizationError("You do not have permission to add proofs to this complaint.")
        if complaint.status in _TERMINAL_NO_UPLOAD:
            raise ConflictError(
                "Proofs cannot be added after a complaint is closed.",
                code="complaint_closed",
            )

        return await self._decode_and_persist_complaint_proof(
            complaint=complaint,
            originating_channel=originating_channel.value,
            uploader_ref=channel_user_ref,
            user_actor_id=f"{originating_channel.value}:{mask_identifier(channel_user_ref)}",
            payload=payload,
            filename=filename,
            content_type=content_type,
            declared_kind=declared_kind,
            external_file_id=external_file_id,
            caption=caption,
            pre_transcribed_text=pre_transcribed_text,
            pre_transcribed_language=pre_transcribed_language,
            request_id=request_id,
        )

    async def upload_proof_for_actor(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        payload: bytes,
        filename: str | None,
        content_type: str | None,
        declared_kind: ProofMediaKind | None = None,
        caption: str | None = None,
        request_id: str | None = None,
    ) -> IncidentProofRecord:
        """Authenticated web citizen (owner) or staff (scoped) proof upload."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        is_staff = actor.canonical_role in _STAFF_CANONICAL_ROLES
        if is_staff:
            complaint = await self._workflow.enforce_complaint_department_scope(actor, cleaned_id)
            user_actor_id = actor.actor_id
            channel_val = "web"
        else:
            complaint, _ = await self._workflow.get_citizen_complaint_detail(actor, cleaned_id)
            user_actor_id = f"web:{mask_identifier(actor.actor_id)}"
            channel_val = complaint.originating_channel.value

        if complaint.status in _TERMINAL_NO_UPLOAD:
            raise ConflictError(
                "Proofs cannot be added after a complaint is closed.",
                code="complaint_closed",
            )

        saved = await self._decode_and_persist_complaint_proof(
            complaint=complaint,
            originating_channel=channel_val,
            uploader_ref=actor.actor_id,
            user_actor_id=user_actor_id,
            payload=payload,
            filename=filename,
            content_type=content_type,
            declared_kind=declared_kind,
            external_file_id=None,
            caption=caption,
            pre_transcribed_text=None,
            pre_transcribed_language=None,
            request_id=request_id,
        )
        return await self._for_staff(saved) if is_staff else saved

    async def _for_staff(self, proof: IncidentProofRecord) -> IncidentProofRecord:
        protected = proof.complaint_id is None or await self._workflow.is_protected(
            proof.complaint_id
        )
        return _hide_story(proof) if protected else proof

    async def list_for_staff(
        self,
        actor: ActorContext,
        complaint_id: str,
    ) -> tuple[IncidentProofRecord, ...]:
        """List decoded proof records for authorized staff."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        await self._workflow.enforce_complaint_department_scope(
            actor, cleaned_id, action=ComplaintAccessAction.VIEW
        )
        proofs = await self._proofs.list_for_complaint(cleaned_id)
        if await self._workflow.is_protected(cleaned_id):
            return tuple(_hide_story(p) for p in proofs)
        return proofs

    async def list_for_citizen(
        self,
        actor: ActorContext,
        complaint_id: str,
    ) -> tuple[IncidentProofRecord, ...]:
        """List decoded proof records for the owning citizen."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        await self._workflow.get_citizen_complaint_detail(actor, cleaned_id)
        return await self._proofs.list_for_complaint(cleaned_id)

    async def read_media_for_staff(
        self,
        actor: ActorContext,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes]:
        """Stream original photo, video, or audio bytes to authorized staff."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        await self._workflow.enforce_complaint_department_scope(
            actor, cleaned_id, action=ComplaintAccessAction.VIEW
        )
        found = await self._proofs.read_media(complaint_id=cleaned_id, proof_id=proof_id)
        if found is None:
            raise NotFoundError("Incident proof was not found for this complaint.")
        return found

    async def read_preview_for_staff(
        self,
        actor: ActorContext,
        complaint_id: str,
        proof_id: UUID,
    ) -> tuple[IncidentProofRecord, bytes]:
        """Return JPEG thumbnail/keyframe preview for authorized staff."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        await self._workflow.enforce_complaint_department_scope(
            actor, cleaned_id, action=ComplaintAccessAction.VIEW
        )
        found = await self._proofs.read_preview(complaint_id=cleaned_id, proof_id=proof_id)
        if found is None:
            raise NotFoundError("Preview image is not available for this proof.")
        return found

    async def redecode_proof_for_staff(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        proof_id: UUID,
        request_id: str | None = None,
    ) -> IncidentProofRecord:
        """Re-run agent proof decoding against full complaint context."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        complaint = await self._workflow.enforce_complaint_department_scope(actor, cleaned_id)
        media = await self._proofs.read_media(complaint_id=cleaned_id, proof_id=proof_id)
        if media is None:
            raise NotFoundError("Incident proof was not found for this complaint.")
        existing, raw_bytes = media
        updated = await self._redecode_single_proof(
            complaint=complaint,
            existing=existing,
            raw_bytes=raw_bytes,
            request_id=request_id,
        )
        return await self._for_staff(updated)

    async def redecode_complaint_proofs_background(
        self,
        complaint_id: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, int]:
        """Used by PostSubmissionWorkflow to verify staged proofs against confirmed facts."""
        complaint = await self._complaints.get_by_id(complaint_id)
        if complaint is None:
            return {"checked": 0, "updated": 0}
        items = await self._proofs.list_for_complaint(complaint_id)
        updated_count = 0
        for item in items:
            if (
                item.decode_status in {"pending", "partial"}
                or item.decoded_analysis.consistency_with_complaint == "unverified"
            ):
                loaded = await self._proofs.read_media(
                    complaint_id=complaint_id,
                    proof_id=item.proof_id,
                )
                if loaded is None:
                    continue
                _, raw_bytes = loaded
                try:
                    await self._redecode_single_proof(
                        complaint=complaint,
                        existing=item,
                        raw_bytes=raw_bytes,
                        request_id=request_id,
                    )
                except AppError as exc:
                    # One unreadable file must not hold up routing of the complaint.
                    _proof_logger.warning(
                        "Proof could not be read again",
                        extra={"context": {"error_code": exc.code}},
                    )
                    continue
                updated_count += 1
        return {"checked": len(items), "updated": updated_count}

    async def build_summary_report(
        self,
        actor: ActorContext,
        complaint_id: str,
    ) -> ComplaintSummaryReport:
        """Synthesize an authoritative executive summary report for an officer."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        detail = await self._workflow.get_staff_complaint_detail(actor, cleaned_id)
        rec = detail.record
        proofs = list(await self._proofs.list_for_complaint(cleaned_id))
        work_orders = (
            list(await self._work_orders.list_work_orders(cleaned_id))
            if self._work_orders is not None
            else []
        )

        decisions = detail.policy_decisions
        policy = decisions[0] if decisions else None
        is_sensitive = any(bool(d.sensitive) for d in decisions)
        requires_human = (
            any(bool(d.requires_human_review) for d in decisions) if decisions else True
        )
        identity_protected = any(bool(d.identity_hiding_required) for d in decisions)
        # Same rule as the officer's case page: these cases show no story and no place.
        protected = is_sensitive or identity_protected
        if protected:
            proofs = [_hide_story(p) for p in proofs]
        location = "Restricted location" if protected else rec.location

        sentiment = self._sentiment.analyze(rec.description)
        sentiment_label = sentiment.label if sentiment is not None else None
        prio = compute_priority_breakdown(
            urgency=rec.urgency,
            sentiment=sentiment_label,
            text=rec.description,
            is_sensitive=is_sensitive,
        )

        counts = {
            "total": len(proofs),
            "photo": sum(1 for p in proofs if p.media_kind == "photo"),
            "video": sum(1 for p in proofs if p.media_kind == "video"),
            "audio": sum(1 for p in proofs if p.media_kind == "audio"),
        }
        proof_highlights: list[str] = []
        for idx, p in enumerate(proofs, start=1):
            label = p.media_kind.capitalize()
            line = f"Proof #{idx} ({label}): {p.decoded_analysis.summary}"
            if p.decoded_analysis.transcript and p.media_kind != "audio":
                line += f" | Spoken transcript: \"{p.decoded_analysis.transcript[:180]}\""
            proof_highlights.append(line)

        active_wos = sum(
            1 for wo in work_orders if wo.status not in {"completed", "cancelled", "verified"}
        )
        completed_wos = sum(1 for wo in work_orders if wo.status in {"completed", "verified"})

        incident_ref = detail.incidents[0].incident_reference if detail.incidents else None
        dup_count = (
            len(detail.related_candidates.candidates)
            if detail.related_candidates is not None
            else 0
        )
        # Practice cases happened in other places at other times; they are not part of this one.
        hist_hits = [
            hit
            for hit in (detail.historical_evidence.results if detail.historical_evidence else [])
            if not hit.is_synthetic
        ]
        precedent_note: str | None = None
        if hist_hits:
            top_hit = hist_hits[0]
            precedent_note = (
                f"A different, older case ({top_hit.historical_case_id}) "
                f"({round((top_hit.combined_score or top_hit.similarity_score) * 100)}% match): "
                f"{top_hit.resolution_summary or top_hit.summary}"
            )[:360]

        dept_code = rec.assigned_department_code or (
            policy.selected_department.department_code
            if policy and policy.selected_department
            else None
        )
        headline = rec.category_label if protected else f"{rec.category_label} at {location}"
        base_summary = (
            "Protected complaint details."
            if protected
            else rec.ai_summary or redact_contact_details(rec.description[:280])
        )
        kinds = ", ".join(
            f"{counts[kind]} {word}"
            for kind, word in (("photo", "photo"), ("video", "video"), ("audio", "voice/audio"))
            if counts[kind]
        )
        proof_clause = f" Proof sent by the citizen: {kinds}." if kinds else ""
        sla_pred = detail.sla_prediction
        exec_summary = f"{base_summary}{proof_clause}"

        if is_sensitive:
            verdict = (
                "Confidential / Sensitive category: Mandatory human review; citizen identity "
                "masked; automatic closure strictly prohibited."
            )
        elif requires_human:
            verdict = (
                f"Routed to {dept_code or 'unassigned queue'} with human review required "
                f"(policy {policy.policy_version if policy else 'active'})."
            )
        else:
            verdict = (
                f"Policy-approved routing to {dept_code or 'primary department'} "
                f"(target SLA: {policy.sla_days if policy else 7} days)."
            )

        next_steps = self._recommend_next_steps(
            status=rec.status,
            dept_code=dept_code,
            assigned_officer=rec.assigned_officer_id,
            proof_count=counts["total"],
            active_wos=active_wos,
            is_sensitive=is_sensitive,
            dispute_count=rec.dispute_count,
        )

        return ComplaintSummaryReport(
            complaint_id=rec.complaint_id,
            generated_at=self._clock.now_utc(),
            status=rec.status.value,
            category_code=rec.category_code,
            category_label=rec.category_label,
            assigned_department_code=dept_code,
            location=location,
            urgency=rec.urgency.value,
            originating_channel=rec.originating_channel.value,
            language=rec.language.value,
            created_at=rec.created_at,
            masked_citizen_ref=(
                "Protected (Confidential Category)"
                if identity_protected
                else detail.masked_reporter_ref
            ),
            identity_protected=identity_protected,
            executive_headline=headline,
            executive_summary=exec_summary,
            citizen_statement_excerpt=(
                "Protected complaint details."
                if protected
                else redact_contact_details(rec.description[:500])
            ),
            policy_verdict=verdict,
            requires_human_review=requires_human,
            is_sensitive=is_sensitive,
            sla_days=policy.sla_days if policy else None,
            sla_risk_level=sla_pred.risk_level.value if sla_pred else None,
            sla_breach_probability=(
                sla_pred.sla_breach_probability if sla_pred else None
            ),
            predicted_resolution_days=(
                sla_pred.predicted_resolution_days if sla_pred else None
            ),
            priority_score=round(prio.priority_score * 100.0, 1),
            sentiment_label=sentiment_label.value if sentiment_label is not None else "neutral",
            proof_counts=counts,
            decoded_proof_highlights=proof_highlights,
            linked_incident_reference=incident_ref,
            duplicate_candidate_count=dup_count,
            similar_historical_count=len(hist_hits),
            historical_precedent_note=precedent_note,
            active_work_order_count=active_wos,
            completed_work_order_count=completed_wos,
            dispute_count=rec.dispute_count,
            recommended_officer_next_steps=next_steps,
            proofs=proofs,
        )

    @staticmethod
    def _recommend_next_steps(
        *,
        status: ComplaintStatus,
        dept_code: str | None,
        assigned_officer: str | None,
        proof_count: int,
        active_wos: int,
        is_sensitive: bool,
        dispute_count: int,
    ) -> list[str]:
        steps: list[str] = []
        if status in {ComplaintStatus.AWAITING_REVIEW, ComplaintStatus.REOPENED}:
            if dispute_count > 0:
                steps.append(
                    "Review the citizen's dispute reason and inspect all attached proofs "
                    "before re-dispatching."
                )
            steps.append("Claim this complaint ('Take this case') to move it into Under Review.")
        if not dept_code or not assigned_officer:
            steps.append(
                "Assign a responsible department officer (or run Workload-Aware Auto-Assign)."
            )
        if proof_count > 0:
            steps.append(
                f"Inspect the {proof_count} citizen proof(s) and agent-decoded findings "
                "in the Proofs section."
            )
        if status in {
            ComplaintStatus.UNDER_REVIEW,
            ComplaintStatus.CLARIFICATION_REQUESTED,
            ComplaintStatus.REOPENED,
        }:
            if active_wos == 0 and not is_sensitive:
                steps.append("Dispatch a field Work Order or generate the AI Inspection Checklist.")
            steps.append(
                "Upload field repair evidence (before/after photos or officer note) and "
                "propose the resolution for citizen confirmation."
            )
        if status == ComplaintStatus.RESOLUTION_PROPOSED:
            steps.append(
                "Await explicit citizen confirmation or dispute before final closure."
            )
        if not steps:
            steps.append("Monitor audit trail; complaint lifecycle is complete unless reopened.")
        return steps

    async def _decode_and_persist_complaint_proof(
        self,
        *,
        complaint: ComplaintRecord,
        originating_channel: str,
        uploader_ref: str,
        user_actor_id: str,
        payload: bytes,
        filename: str | None,
        content_type: str | None,
        declared_kind: ProofMediaKind | None,
        external_file_id: str | None,
        caption: str | None,
        pre_transcribed_text: str | None,
        pre_transcribed_language: Language | None,
        request_id: str | None,
    ) -> IncidentProofRecord:
        existing = await self._proofs.list_for_complaint(complaint.complaint_id)
        if external_file_id:
            for item in existing:
                if item.external_file_id == external_file_id:
                    return item
        if len(existing) >= MAX_INCIDENT_PROOFS_PER_COMPLAINT:
            raise ConflictError(
                f"Complaint '{complaint.complaint_id}' already has the maximum "
                f"{MAX_INCIDENT_PROOFS_PER_COMPLAINT} incident proofs.",
                code="proof_limit_reached",
            )

        decoded = await self._decoder.decode(
            payload=payload,
            filename=filename,
            content_type=content_type,
            declared_kind=declared_kind,
            caption=caption,
            complaint_description=complaint.description,
            complaint_category=complaint.category_label,
            complaint_location=complaint.location,
            language_hint=complaint.language,
            pre_transcribed_text=pre_transcribed_text,
            pre_transcribed_language=pre_transcribed_language,
        )
        # Flag duplicate proof hashes across the same complaint
        if any(p.sha256 == decoded.validated.sha256 for p in existing):
            notes = [
                *decoded.analysis.authenticity_notes,
                "Identical file hash already attached to this complaint.",
            ]
            decoded_analysis = decoded.analysis.model_copy(update={"authenticity_notes": notes})
        else:
            decoded_analysis = decoded.analysis

        now = self._clock.now_utc()
        async with self._tx.transaction():
            saved = await self._proofs.save_proof(
                proof_id=uuid4(),
                complaint_id=complaint.complaint_id,
                draft_session_key=None,
                originating_channel=originating_channel,
                uploader_ref=uploader_ref,
                external_file_id=external_file_id,
                media_kind=decoded.validated.media_kind,
                filename=decoded.validated.safe_filename,
                media_type=decoded.validated.safe_media_type,
                sha256=decoded.validated.sha256,
                caption=(
                    redact_contact_details(caption.strip())[:600]
                    if caption and caption.strip()
                    else None
                ),
                decode_status=decoded.decode_status,
                decoded_analysis=decoded_analysis,
                content=payload,
                preview_jpeg=decoded.preview_jpeg,
                uploaded_at=now,
                decoded_at=now,
            )
            await self._record_proof_audits(
                complaint_id=complaint.complaint_id,
                proof=saved,
                user_actor_id=user_actor_id,
                now=now,
                request_id=request_id,
            )

        await self._emit_proof_telemetry_and_sse(
            complaint_id=complaint.complaint_id,
            proofs=(saved,),
            department_code=complaint.assigned_department_code,
            channel_user_ref=complaint.channel_user_ref,
            request_id=request_id,
        )
        return saved

    async def _redecode_single_proof(
        self,
        *,
        complaint: ComplaintRecord,
        existing: IncidentProofRecord,
        raw_bytes: bytes,
        request_id: str | None,
    ) -> IncidentProofRecord:
        decoded = await self._decoder.decode(
            payload=raw_bytes,
            filename=existing.filename,
            content_type=existing.media_type,
            declared_kind=existing.media_kind,
            caption=existing.caption,
            complaint_description=complaint.description,
            complaint_category=complaint.category_label,
            complaint_location=complaint.location,
            language_hint=complaint.language,
            pre_transcribed_text=existing.decoded_analysis.transcript,
        )
        now = self._clock.now_utc()
        async with self._tx.transaction():
            updated = await self._proofs.update_decoded_analysis(
                proof_id=existing.proof_id,
                decode_status=decoded.decode_status,
                decoded_analysis=decoded.analysis,
                preview_jpeg=decoded.preview_jpeg,
                decoded_at=now,
            )
            target = updated or existing
            await self._audit.record(
                AuditEntry(
                    complaint_id=complaint.complaint_id,
                    actor_type=ActorType.AI_SYSTEM,
                    actor_id=f"ai_system:{PROOF_DECODER_COMPONENT_ID}",
                    component_id=PROOF_DECODER_COMPONENT_ID,
                    action="incident_proof_decoded",
                    timestamp=now,
                    reason=f"Citizen {target.media_kind} proof was read again.",
                    request_id=request_id,
                    metadata={
                        "proof_id": str(target.proof_id),
                        "media_kind": target.media_kind,
                        "decode_mode": target.decoded_analysis.decode_mode,
                        "consistency": target.decoded_analysis.consistency_with_complaint,
                        "model_provider": target.decoded_analysis.provider,
                        "model_name": target.decoded_analysis.model,
                    },
                )
            )
        return target

    async def _record_proof_audits(
        self,
        *,
        complaint_id: str,
        proof: IncidentProofRecord,
        user_actor_id: str,
        now: object,
        request_id: str | None,
    ) -> None:
        ts = self._clock.now_utc()
        del now
        await self._audit.record(
            AuditEntry(
                complaint_id=complaint_id,
                actor_type=ActorType.USER,
                actor_id=user_actor_id,
                action="incident_proof_uploaded",
                timestamp=ts,
                request_id=request_id,
                metadata={
                    "proof_id": str(proof.proof_id),
                    "media_kind": proof.media_kind,
                    "media_type": proof.media_type,
                    "byte_count": proof.byte_count,
                    "sha256": proof.sha256,
                },
            )
        )
        await self._audit.record(
            AuditEntry(
                complaint_id=complaint_id,
                actor_type=ActorType.AI_SYSTEM,
                actor_id=f"ai_system:{PROOF_DECODER_COMPONENT_ID}",
                component_id=PROOF_DECODER_COMPONENT_ID,
                action="incident_proof_decoded",
                timestamp=ts,
                # The audit log is permanent, so it never holds what the citizen said.
                reason=f"Citizen {proof.media_kind} proof was read.",
                request_id=request_id,
                metadata={
                    "proof_id": str(proof.proof_id),
                    "media_kind": proof.media_kind,
                    "decode_status": proof.decode_status,
                    "decode_mode": proof.decoded_analysis.decode_mode,
                    "has_transcript": bool(proof.decoded_analysis.transcript),
                    "model_provider": proof.decoded_analysis.provider,
                    "model_name": proof.decoded_analysis.model,
                },
            )
        )

    async def _emit_proof_telemetry_and_sse(
        self,
        *,
        complaint_id: str,
        proofs: tuple[IncidentProofRecord, ...],
        department_code: str | None = None,
        channel_user_ref: str | None = None,
        request_id: str | None = None,
    ) -> None:
        now = self._clock.now_utc()
        if self._observability is not None:
            spans = [
                TelemetryEventRecord(
                    execution_id=f"proof-{complaint_id}",
                    correlation_id=request_id,
                    complaint_id=complaint_id,
                    span_id=f"proof:{p.proof_id}",
                    component_id=PROOF_DECODER_COMPONENT_ID,
                    component_type="llm_provider",
                    event_type="incident_proof_decoded",
                    status="completed" if p.decode_status in {"decoded", "partial"} else "failed",
                    provider_name=p.decoded_analysis.provider or "internal",
                    model_name=p.decoded_analysis.model,
                    input_summary={"media_kind": p.media_kind, "byte_count": p.byte_count},
                    output_summary={
                        "decode_mode": p.decoded_analysis.decode_mode,
                        "consistency": p.decoded_analysis.consistency_with_complaint,
                        "severity": p.decoded_analysis.severity_indicator,
                    },
                    started_at=now,
                    completed_at=now,
                    created_at=now,
                )
                for p in proofs
            ]
            try:
                await self._observability.record_spans(spans)
            except Exception as exc:
                _proof_logger.warning(
                    "Proof telemetry span skipped safely",
                    extra={"context": {"error_type": type(exc).__name__}},
                )

        if self._realtime is not None:
            targets = (channel_user_ref,) if channel_user_ref else ()
            await self._realtime.publish(
                event_type="complaint.proof_added",
                complaint_id=complaint_id,
                department_code=department_code,
                target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                target_actor_ids=targets,
                payload={
                    "complaint_id": complaint_id,
                    "proof_count": len(proofs),
                    "media_kinds": [p.media_kind for p in proofs],
                },
            )
