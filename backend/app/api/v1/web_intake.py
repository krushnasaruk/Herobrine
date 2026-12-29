"""Conversational web chat & voice intake endpoints backed by UnifiedChannelIntakeService."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.ai.models import AIExecutionStatus
from app.ai.stt import SpeechTranscriptionResult, build_stt_provider, validate_audio_upload
from app.api.dependencies import (
    get_app_settings,
    get_clock,
    get_intake_service,
    get_web_conversation_store,
)
from app.channels.intake_service import UnifiedChannelIntakeService
from app.channels.telegram.conversation import (
    ConversationSession,
    ConversationState,
    ConversationStore,
)
from app.core.config import Settings
from app.core.errors import ValidationAppError
from app.core.logging import request_id_var
from app.interfaces.clock import Clock
from app.models.enums import Channel, Language, UrgencyLevel

router = APIRouter(prefix="/intake", tags=["intake"])


class WebChatDraft(BaseModel):
    """Structured grievance draft presented to the citizen for confirmation or editing."""

    language: Language
    category_code: str | None = None
    category_label: str | None = None
    description: str | None = None
    location: str | None = None
    urgency: UrgencyLevel = UrgencyLevel.NORMAL
    ai_summary: str | None = None
    ai_decision_id: str | None = None
    requires_human_review: bool | None = None
    identity_hiding: bool | None = None
    missing_fields: list[str] = Field(default_factory=list)


class WebChatRequest(BaseModel):
    """Request payload for conversational web complaint intake."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=4, max_length=128)
    action: Literal["message", "confirm", "edit", "reset"] = "message"
    message: str | None = Field(default=None, max_length=4000)
    language: Language | None = None
    category_code: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=4000)
    location: str | None = Field(default=None, max_length=255)
    urgency: UrgencyLevel | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)


class WebChatResponse(BaseModel):
    """Conversational web intake response mirroring Telegram flow."""

    session_id: str
    state: ConversationState
    reply: str
    language: Language
    requires_confirmation: bool = False
    draft: WebChatDraft | None = None
    complaint_id: str | None = None
    complaint_status: str | None = None
    assigned_department_code: str | None = None


def _draft_from_session(session: ConversationSession) -> WebChatDraft | None:
    if not session.description and not session.category_code:
        return None
    return WebChatDraft(
        language=session.language or Language.EN,
        category_code=session.category_code,
        category_label=session.category_label,
        description=session.description,
        location=session.location,
        urgency=session.urgency or UrgencyLevel.NORMAL,
        ai_summary=session.ai_summary,
        ai_decision_id=session.ai_decision_id,
        requires_human_review=session.ai_requires_human_review,
        identity_hiding=session.ai_identity_hiding,
        missing_fields=list(session.missing_fields),
    )


def _confirmation_reply(lang: Language, draft: WebChatDraft) -> str:
    if lang == Language.HI:
        return (
            f"कृपया अपने शिकायत मसौदे की पुष्टि करें:\n"
            f"• श्रेणी: {draft.category_label or draft.category_code}\n"
            f"• स्थान: {draft.location or 'अनिर्दिष्ट'}\n"
            f"• तात्कालिकता: {draft.urgency.value}\n"
            f"• विवरण: {draft.description}\n\n"
            "सबमिट करने के लिए 'पुष्टि करें' दबाएँ या विवरण संपादित करें।"
        )
    if lang == Language.MR:
        return (
            f"कृपया तुमच्या तक्रार मसुद्याची पुष्टी करा:\n"
            f"• प्रवर्ग: {draft.category_label or draft.category_code}\n"
            f"• ठिकाण: {draft.location or 'नमूद नाही'}\n"
            f"• तातडी: {draft.urgency.value}\n"
            f"• तपशील: {draft.description}\n\n"
            "सबमिट करण्यासाठी 'पुष्टी करा' दाबा किंवा तपशील संपादित करा."
        )
    return (
        f"Please confirm your grievance draft:\n"
        f"• Category: {draft.category_label or draft.category_code}\n"
        f"• Location: {draft.location or 'Not specified'}\n"
        f"• Urgency: {draft.urgency.value}\n"
        f"• Description: {draft.description}\n\n"
        "Click Confirm to submit your complaint, or edit any field."
    )


@router.post("/voice/transcribe", response_model=SpeechTranscriptionResult)
async def transcribe_voice_complaint(
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File(...)],
    language_hint: Annotated[Language | None, Form()] = None,
    duration_seconds: Annotated[float | None, Form()] = None,
) -> SpeechTranscriptionResult:
    """Transcribe an uploaded citizen voice recording using configured STT provider."""
    payload = await file.read()
    safe_name, safe_mime = validate_audio_upload(
        filename=file.filename,
        content_type=file.content_type,
        payload=payload,
        duration_seconds=duration_seconds,
        max_bytes=settings.stt_max_file_bytes,
        max_duration_seconds=settings.stt_max_duration_seconds,
    )
    provider = build_stt_provider(settings)
    return await provider.transcribe(
        audio_bytes=payload,
        filename=safe_name,
        content_type=safe_mime,
        language_hint=language_hint,
        duration_seconds=duration_seconds,
    )


@router.get("/web/session/{session_id}", response_model=WebChatResponse)
async def get_web_chat_session(
    session_id: str,
    store: Annotated[ConversationStore, Depends(get_web_conversation_store)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> WebChatResponse:
    """Restore an existing persistent web chat session."""
    cleaned_id = session_id.strip()
    session = await store.get(cleaned_id)
    now = clock.now_utc()
    if session is None:
        session = ConversationSession(
            user_key=cleaned_id,
            state=ConversationState.IDLE,
            language=Language.EN,
            created_at=now,
            updated_at=now,
        )
        await store.save(session)
    lang = session.language or Language.EN
    draft = _draft_from_session(session)
    reply = (
        _confirmation_reply(lang, draft)
        if session.state == ConversationState.CONFIRMATION and draft is not None
        else "Welcome to TakrarSetu. Describe your civic grievance in English, Hindi, or Marathi."
    )
    return WebChatResponse(
        session_id=cleaned_id,
        state=session.state,
        reply=reply,
        language=lang,
        requires_confirmation=session.state == ConversationState.CONFIRMATION,
        draft=draft,
        complaint_id=session.completed_complaint_id,
    )


@router.post("/web/chat", response_model=WebChatResponse)
async def web_chat_intake(
    payload: WebChatRequest,
    request: Request,
    intake_service: Annotated[UnifiedChannelIntakeService, Depends(get_intake_service)],
    store: Annotated[ConversationStore, Depends(get_web_conversation_store)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> WebChatResponse:
    """Handle conversational web grievance intake using the shared channel intake service."""
    session_key = payload.session_id.strip()
    now = clock.now_utc()
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()

    async with store.user_lock(session_key):
        session = await store.get(session_key)
        if session is None:
            session = ConversationSession(
                user_key=session_key,
                state=ConversationState.IDLE,
                language=payload.language or Language.EN,
                created_at=now,
                updated_at=now,
            )

        if payload.action == "reset":
            reset_session = session.clear_draft(
                now=now,
                next_state=ConversationState.IDLE,
            ).model_copy(
                update={"language": payload.language or session.language or Language.EN}
            )
            await store.save(reset_session)
            return WebChatResponse(
                session_id=session_key,
                state=reset_session.state,
                reply="Draft cleared. Please describe your grievance to begin.",
                language=reset_session.language or Language.EN,
            )

        if payload.action == "edit":
            if session.state == ConversationState.IDLE:
                raise ValidationAppError(
                    "No active draft to edit. Describe your grievance first.",
                    code="no_active_draft",
                )
            cat_code = payload.category_code or session.category_code
            cat_label = session.category_label
            if payload.category_code:
                cat = await intake_service.resolve_category(payload.category_code)
                if cat is None:
                    raise ValidationAppError(
                        f"Unknown category '{payload.category_code}'.",
                        code="invalid_category",
                    )
                cat_code = cat.code
                lang_key = payload.language or session.language or Language.EN
                cat_label = cat.labels.get(lang_key) or cat.labels.get(Language.EN) or cat.code
            updated = session.model_copy(
                update={
                    "language": payload.language or session.language or Language.EN,
                    "category_code": cat_code,
                    "category_label": cat_label,
                    "description": (
                        intake_service.validate_description(payload.description)
                        if payload.description
                        else session.description
                    ),
                    "location": (
                        intake_service.validate_location(payload.location)
                        if payload.location
                        else session.location
                    ),
                    "urgency": payload.urgency or session.urgency or UrgencyLevel.NORMAL,
                    "state": ConversationState.CONFIRMATION,
                    "updated_at": now,
                }
            )
            await store.save(updated)
            draft = _draft_from_session(updated)
            lang = updated.language or Language.EN
            return WebChatResponse(
                session_id=session_key,
                state=updated.state,
                reply=_confirmation_reply(lang, draft) if draft else "Draft updated.",
                language=lang,
                requires_confirmation=True,
                draft=draft,
            )

        if payload.action == "confirm":
            if session.state == ConversationState.COMPLETED and session.completed_complaint_id:
                return WebChatResponse(
                    session_id=session_key,
                    state=ConversationState.COMPLETED,
                    reply=(
                        "Your grievance is already registered as "
                        f"{session.completed_complaint_id}."
                    ),
                    language=session.language or Language.EN,
                    complaint_id=session.completed_complaint_id,
                )
            if (
                not session.is_ready_for_confirmation()
                or session.language is None
                or session.category_code is None
                or session.description is None
                or session.location is None
                or session.urgency is None
            ):
                raise ValidationAppError(
                    "Draft is incomplete; provide description, category, and location "
                    "before confirming.",
                    code="incomplete_draft",
                )
            idem_key = (
                payload.idempotency_key
                or session.submission_idempotency_key
                or f"web:{session_key}:{uuid4().hex[:12]}"
            )
            record = await intake_service.submit_confirmed_complaint(
                originating_channel=Channel.WEB,
                channel_user_ref=session_key,
                language=session.language,
                category_code=session.category_code,
                description=session.description,
                location=session.location,
                urgency=session.urgency,
                idempotency_key=idem_key,
                ai_decision_id=session.ai_decision_id,
                original_message=session.original_message,
                request_id=req_id,
            )
            completed = session.model_copy(
                update={
                    "state": ConversationState.COMPLETED,
                    "completed_complaint_id": record.complaint_id,
                    "submission_idempotency_key": idem_key,
                    "updated_at": now,
                }
            )
            await store.save(completed)
            return WebChatResponse(
                session_id=session_key,
                state=ConversationState.COMPLETED,
                reply=(
                    f"Grievance registered! Reference: {record.complaint_id}. "
                    f"Assigned department: {record.assigned_department_code or 'Under review'}."
                ),
                language=record.language,
                complaint_id=record.complaint_id,
                complaint_status=record.status.value,
                assigned_department_code=record.assigned_department_code,
            )

        # action == "message"
        raw_msg = (payload.message or "").strip()
        if not raw_msg:
            raise ValidationAppError("Message cannot be empty.", code="empty_message")

        if session.state != ConversationState.CLARIFICATION:
            # The text is a full complaint, so nothing from an earlier draft may survive, such as
            # a corrected place. The key stays, so that a retry cannot file the complaint twice.
            session = session.clear_draft(
                now=now,
                next_state=session.state,
                completed_complaint_id=session.completed_complaint_id,
            ).model_copy(
                update={"submission_idempotency_key": session.submission_idempotency_key}
            )

        combined_msg = (
            f"{session.original_message}\n{raw_msg}".strip()
            if session.original_message and session.state == ConversationState.CLARIFICATION
            else raw_msg
        )
        asked = (
            (session.pending_clarification_field,)
            if session.pending_clarification_field
            else ()
        )
        triage = await intake_service.run_channel_ai_triage(
            channel=Channel.WEB,
            user_key=session_key,
            message=combined_msg,
            language_hint=payload.language or session.language,
            known_location=payload.location or session.location,
            known_duration=session.reported_duration,
            clarification_count=session.clarification_count,
            asked_fields=asked,
            request_id=req_id,
        )
        if triage is None:
            raise ValidationAppError("AI triage is unavailable.", code="triage_unavailable")

        lang = payload.language or triage.detected_language or session.language or Language.EN
        ext = triage.extraction
        cls = triage.classification
        pol = triage.policy_decision
        extracted_loc = (
            ext.location.locality
            or ext.location.landmark
            or ext.location.taluka
            or ext.location.jurisdiction
            if ext is not None
            else None
        )
        extracted_cat_code = (
            (cls.category_code if cls is not None else None)
            or (ext.category_candidate if ext is not None else None)
        )
        extracted_cat_label: str | None = session.category_label
        if extracted_cat_code:
            resolved_cat = await intake_service.resolve_category(extracted_cat_code)
            if resolved_cat is not None:
                extracted_cat_code = resolved_cat.code
                extracted_cat_label = (
                    resolved_cat.labels.get(lang)
                    or resolved_cat.labels.get(Language.EN)
                    or resolved_cat.code
                )
        missing_items = ext.missing_information if ext is not None else ()
        summary_text = ext.summary if ext is not None else None
        urgency_val = ext.urgency if ext is not None else (session.urgency or UrgencyLevel.NORMAL)

        if triage.status == AIExecutionStatus.NEEDS_CLARIFICATION and triage.clarification:
            next_session = session.model_copy(
                update={
                    "state": ConversationState.CLARIFICATION,
                    "intake_mode": "ai",
                    "language": lang,
                    "original_message": combined_msg,
                    "description": summary_text or combined_msg,
                    "location": extracted_loc or session.location,
                    "category_code": extracted_cat_code or session.category_code,
                    "category_label": extracted_cat_label,
                    "urgency": urgency_val,
                    "clarification_count": session.clarification_count + 1,
                    "missing_fields": missing_items,
                    "pending_clarification_field": (
                        missing_items[0] if missing_items else "location"
                    ),
                    "submission_idempotency_key": (
                        session.submission_idempotency_key
                        or f"web:{session_key}:{uuid4().hex[:12]}"
                    ),
                    "updated_at": now,
                }
            )
            await store.save(next_session)
            return WebChatResponse(
                session_id=session_key,
                state=next_session.state,
                reply=triage.clarification.question,
                language=lang,
                requires_confirmation=False,
                draft=_draft_from_session(next_session),
            )

        # Ready for citizen confirmation
        cat_code = extracted_cat_code
        cat_label = extracted_cat_label
        if not cat_code:
            cats = await intake_service.list_categories()
            if cats:
                cat_code = cats[0].code
                cat_label = (
                    cats[0].labels.get(lang) or cats[0].labels.get(Language.EN) or cats[0].code
                )
        location_val = (
            extracted_loc or payload.location or session.location or "Nanded District"
        )
        desc_val = (ext.description if ext is not None else None) or summary_text or combined_msg
        ready_session = session.model_copy(
            update={
                "state": ConversationState.CONFIRMATION,
                "intake_mode": "ai",
                "language": lang,
                "original_message": combined_msg,
                "description": desc_val,
                "ai_summary": summary_text,
                "ai_decision_id": str(pol.decision_id) if pol is not None else None,
                "ai_requires_human_review": pol.requires_human_review if pol is not None else None,
                "ai_identity_hiding": (
                    pol.identity_hiding_required if pol is not None else None
                ),
                "category_code": cat_code,
                "category_label": cat_label,
                "location": location_val,
                "urgency": urgency_val,
                "missing_fields": missing_items,
                "submission_idempotency_key": (
                    session.submission_idempotency_key
                    or f"web:{session_key}:{uuid4().hex[:12]}"
                ),
                "updated_at": now,
            }
        )
        await store.save(ready_session)
        draft = _draft_from_session(ready_session)
        return WebChatResponse(
            session_id=session_key,
            state=ConversationState.CONFIRMATION,
            reply=_confirmation_reply(lang, draft) if draft else "Please confirm your draft.",
            language=lang,
            requires_confirmation=True,
            draft=draft,
        )
