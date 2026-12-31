"""Conversational web chat & voice intake endpoints backed by UnifiedChannelIntakeService."""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.ai.models import AIExecutionStatus, AITriageResult, StructuredGrievanceExtraction
from app.ai.prompts import build_clarification_question
from app.ai.stt import SpeechTranscriptionResult, build_stt_provider, validate_audio_upload
from app.api.dependencies import (
    get_app_settings,
    get_clock,
    get_intake_service,
    get_master_data_repository,
    get_optional_actor,
    get_web_conversation_store,
)
from app.channels.intake_service import TALUKA_FIELD, UnifiedChannelIntakeService
from app.channels.telegram.conversation import (
    ConversationSession,
    ConversationState,
    ConversationStore,
)
from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    ValidationAppError,
)
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.interfaces.clock import Clock
from app.interfaces.master_data import MasterDataRepository
from app.models.complaint import CategoryOption
from app.models.enums import Channel, Language, Role, UrgencyLevel

router = APIRouter(prefix="/intake", tags=["intake"])

_NO_DRAFT_STATES = frozenset(
    {ConversationState.IDLE, ConversationState.COMPLETED, ConversationState.CANCELLED}
)


@dataclass(frozen=True, slots=True)
class _Caller:
    """Who is chatting: the draft's private key and the identity the complaint is filed under."""

    store_key: str
    owner_ref: str
    channel: Channel = Channel.WEB


def get_caller_number(
    settings: Annotated[Settings, Depends(get_app_settings)],
    x_phone_agent_secret: Annotated[str | None, Header()] = None,
    x_caller_number: Annotated[str | None, Header()] = None,
) -> str | None:
    """Return the number of a call that the phone agent passes on, as phone calls store it.

    Anyone can reach this chat, so the number counts only together with the agent's secret.
    None for the website, and for a call with a hidden or foreign number.
    """
    if x_phone_agent_secret is None and x_caller_number is None:
        return None
    expected = settings.phone_agent_secret
    if expected is None or not hmac.compare_digest(
        (x_phone_agent_secret or "").encode(), expected.get_secret_value().encode()
    ):
        raise AuthenticationError("Invalid phone agent secret.", code="invalid_phone_agent_secret")
    digits = re.sub(r"[\s+-]", "", x_caller_number or "")
    match = re.fullmatch(r"(?:0|91)?([6-9][0-9]{9})", digits)
    return f"91{match.group(1)}" if match else None


CallerNumber = Annotated[str | None, Depends(get_caller_number)]


def _identify(
    session_id: str,
    actor: ActorContext | None,
    authorization: str | None,
    caller_number: str | None,
) -> _Caller:
    """Bind a chat to the signed-in citizen or the caller, so nobody else can open or file it."""
    if actor is None:
        if authorization:
            # Filing under a random browser ID here would leave a complaint nobody can follow.
            raise AuthenticationError()
        if caller_number is not None:
            return _Caller(_private_key(caller_number, session_id), caller_number, Channel.VOICE)
        return _Caller(session_id, session_id)
    if actor.role != Role.STUDENT:
        raise AuthorizationError("Only citizens can file a complaint in the chat.")
    if actor.channel and actor.channel.strip().lower() != Channel.WEB.value:
        raise AuthorizationError("This sign-in belongs to another channel.")
    owner = (actor.channel_user_ref or actor.actor_id).strip()
    return _Caller(_private_key(owner, session_id), owner)


def _private_key(owner: str, session_id: str) -> str:
    digest = hashlib.sha256(f"{owner}\n{session_id}".encode()).hexdigest()
    return f"web:{digest}"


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


def _confirmation_reply(lang: Language, draft: WebChatDraft | ConversationSession) -> str:
    urgency = (draft.urgency or UrgencyLevel.NORMAL).value
    if lang == Language.HI:
        return (
            f"कृपया अपने शिकायत मसौदे की पुष्टि करें:\n"
            f"• श्रेणी: {draft.category_label or draft.category_code}\n"
            f"• स्थान: {draft.location or 'अनिर्दिष्ट'}\n"
            f"• तात्कालिकता: {urgency}\n"
            f"• विवरण: {draft.description}\n\n"
            "सबमिट करने के लिए 'पुष्टि करें' दबाएँ या विवरण संपादित करें।"
        )
    if lang == Language.MR:
        return (
            f"कृपया तुमच्या तक्रार मसुद्याची पुष्टी करा:\n"
            f"• प्रवर्ग: {draft.category_label or draft.category_code}\n"
            f"• ठिकाण: {draft.location or 'नमूद नाही'}\n"
            f"• तातडी: {urgency}\n"
            f"• तपशील: {draft.description}\n\n"
            "सबमिट करण्यासाठी 'पुष्टी करा' दाबा किंवा तपशील संपादित करा."
        )
    return (
        f"Please confirm your grievance draft:\n"
        f"• Category: {draft.category_label or draft.category_code}\n"
        f"• Location: {draft.location or 'Not specified'}\n"
        f"• Urgency: {urgency}\n"
        f"• Description: {draft.description}\n\n"
        "Click Confirm to submit your complaint, or edit any field."
    )


_WELCOME: dict[Language, str] = {
    Language.EN: (
        "Welcome to TakrarSetu. Describe your civic grievance in English, Hindi, or Marathi."
    ),
    Language.HI: "TakrarSetu में आपका स्वागत है। अपनी शिकायत हिन्दी, मराठी या अंग्रेज़ी में लिखें।",
    Language.MR: "TakrarSetu मध्ये स्वागत आहे. तुमची तक्रार मराठी, हिंदी किंवा इंग्रजीत लिहा.",
}
_CLEARED: dict[Language, str] = {
    Language.EN: "Draft cleared. Please describe your grievance to begin.",
    Language.HI: "ड्राफ्ट हटा दिया गया। शुरू करने के लिए अपनी शिकायत लिखें।",
    Language.MR: "मसुदा काढून टाकला. सुरुवात करण्यासाठी तुमची तक्रार लिहा.",
}
_ALREADY_FILED: dict[Language, str] = {
    Language.EN: "Your grievance is already registered as {id}.",
    Language.HI: "आपकी शिकायत पहले ही दर्ज है: {id}।",
    Language.MR: "तुमची तक्रार आधीच नोंदवली आहे: {id}.",
}
_FILED: dict[Language, str] = {
    Language.EN: "Grievance registered! Reference: {id}. Assigned department: {dept}.",
    Language.HI: "शिकायत दर्ज हो गई! संदर्भ: {id}। विभाग: {dept}।",
    Language.MR: "तक्रार नोंदवली! संदर्भ: {id}. विभाग: {dept}.",
}
_UNDER_REVIEW: dict[Language, str] = {
    Language.EN: "Under review",
    Language.HI: "समीक्षाधीन",
    Language.MR: "पुनरावलोकनात",
}
_ASK_CATEGORY: dict[Language, str] = {
    Language.EN: "I could not tell which type of problem this is. Reply with a number:",
    Language.HI: "समस्या का प्रकार स्पष्ट नहीं हुआ। कृपया संख्या लिखकर चुनें:",
    Language.MR: "समस्येचा प्रकार स्पष्ट झाला नाही. कृपया क्रमांक लिहून निवडा:",
}


def _category_question(lang: Language, categories: Sequence[CategoryOption]) -> str:
    lines = [f"{i}. {cat.label_for(lang)}" for i, cat in enumerate(categories, start=1)]
    return "\n".join([_ASK_CATEGORY[lang], *lines])


def _pick_category(text: str, categories: Sequence[CategoryOption]) -> CategoryOption | None:
    """Match a citizen's reply to one catalogue entry by its number, code, or exact label."""
    answer = text.strip().rstrip(".").casefold()
    if answer.isdecimal():
        index = int(answer) - 1
        return categories[index] if 0 <= index < len(categories) else None
    return next(
        (
            cat
            for cat in categories
            if answer == cat.code.casefold()
            or answer in {label.casefold() for label in cat.labels.values()}
        ),
        None,
    )


async def _advance_draft(
    session: ConversationSession, intake_service: UnifiedChannelIntakeService
) -> tuple[ConversationSession, str]:
    """Ask for whatever the draft still lacks, and never fill a gap with an invented value."""
    lang = session.language or Language.EN
    if not session.category_code:
        cats = await intake_service.list_categories()
        return (
            session.model_copy(update={"state": ConversationState.CATEGORY}),
            _category_question(lang, cats),
        )
    if not session.location:
        return (
            session.model_copy(update={"state": ConversationState.LOCATION}),
            build_clarification_question(field="location", language=lang),
        )
    if await intake_service.needs_taluka(session.location, session.asked_fields):
        return (
            session.model_copy(
                update={
                    "state": ConversationState.LOCATION,
                    "pending_clarification_field": TALUKA_FIELD,
                    "asked_fields": (*session.asked_fields, TALUKA_FIELD),
                }
            ),
            build_clarification_question(field=TALUKA_FIELD, language=lang),
        )
    ready = session.model_copy(
        update={"state": ConversationState.CONFIRMATION, "pending_clarification_field": None}
    )
    return ready, _confirmation_reply(lang, ready)


def _current_reply(session: ConversationSession) -> str:
    """What the assistant last asked, for a page that was reloaded."""
    lang = session.language or Language.EN
    if session.state == ConversationState.CONFIRMATION:
        return _confirmation_reply(lang, session)
    if session.state == ConversationState.LOCATION:
        return build_clarification_question(
            field=session.pending_clarification_field or "location", language=lang
        )
    if session.state == ConversationState.CLARIFICATION and session.pending_clarification_field:
        return build_clarification_question(
            field=session.pending_clarification_field, language=lang
        )
    if session.state == ConversationState.COMPLETED and session.completed_complaint_id:
        return _ALREADY_FILED[lang].format(id=session.completed_complaint_id)
    return _WELCOME[lang]


def _respond(session_id: str, session: ConversationSession, reply: str) -> WebChatResponse:
    return WebChatResponse(
        session_id=session_id,
        state=session.state,
        reply=reply,
        language=session.language or Language.EN,
        requires_confirmation=session.state == ConversationState.CONFIRMATION,
        draft=_draft_from_session(session),
    )


@router.post("/voice/transcribe", response_model=SpeechTranscriptionResult)
async def transcribe_voice_complaint(
    settings: Annotated[Settings, Depends(get_app_settings)],
    file: Annotated[UploadFile, File(...)],
    language_hint: Annotated[Language | None, Form()] = None,
    duration_seconds: Annotated[float | None, Form()] = None,
) -> SpeechTranscriptionResult:
    """Transcribe an uploaded citizen voice recording using configured STT provider."""
    # One byte past the limit is enough to refuse a file that is too large.
    payload = await file.read(settings.stt_max_file_bytes + 1)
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
    intake_service: Annotated[UnifiedChannelIntakeService, Depends(get_intake_service)],
    store: Annotated[ConversationStore, Depends(get_web_conversation_store)],
    clock: Annotated[Clock, Depends(get_clock)],
    actor: Annotated[ActorContext | None, Depends(get_optional_actor)],
    caller_number: CallerNumber,
    authorization: Annotated[str | None, Header()] = None,
) -> WebChatResponse:
    """Restore an existing persistent web chat session."""
    cleaned_id = session_id.strip()
    store_key = _identify(cleaned_id, actor, authorization, caller_number).store_key
    session = await store.get(store_key)
    now = clock.now_utc()
    if session is None:
        session = ConversationSession(
            user_key=store_key,
            state=ConversationState.IDLE,
            language=Language.EN,
            created_at=now,
            updated_at=now,
        )
        await store.save(session)
    reply = _current_reply(session)
    if session.state == ConversationState.CATEGORY:
        cats = await intake_service.list_categories()
        reply = _category_question(session.language or Language.EN, cats)
    return _respond(cleaned_id, session, reply).model_copy(
        update={"complaint_id": session.completed_complaint_id}
    )


@router.post("/web/chat", response_model=WebChatResponse)
async def web_chat_intake(
    payload: WebChatRequest,
    request: Request,
    intake_service: Annotated[UnifiedChannelIntakeService, Depends(get_intake_service)],
    store: Annotated[ConversationStore, Depends(get_web_conversation_store)],
    clock: Annotated[Clock, Depends(get_clock)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    actor: Annotated[ActorContext | None, Depends(get_optional_actor)],
    master_repo: Annotated[MasterDataRepository, Depends(get_master_data_repository)],
    caller_number: CallerNumber,
    authorization: Annotated[str | None, Header()] = None,
) -> WebChatResponse:
    """Handle conversational web grievance intake using the shared channel intake service."""
    session_id = payload.session_id.strip()
    caller = _identify(session_id, actor, authorization, caller_number)
    session_key = caller.store_key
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
            ).model_copy(update={"language": payload.language or session.language or Language.EN})
            await store.save(reset_session)
            return WebChatResponse(
                session_id=session_id,
                state=reset_session.state,
                reply=_CLEARED[reset_session.language or Language.EN],
                language=reset_session.language or Language.EN,
            )

        if payload.action == "edit":
            if session.state in _NO_DRAFT_STATES:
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
                    # The stored decision was scored on the old text and category.
                    "ai_decision_id": (
                        None
                        if payload.description or payload.category_code
                        else session.ai_decision_id
                    ),
                    "ai_summary": None if payload.description else session.ai_summary,
                    "triage_token": None,
                    "updated_at": now,
                }
            )
            updated, reply = await _advance_draft(updated, intake_service)
            await store.save(updated)
            return _respond(session_id, updated, reply)

        if payload.action == "confirm":
            if session.state == ConversationState.COMPLETED and session.completed_complaint_id:
                return WebChatResponse(
                    session_id=session_id,
                    state=ConversationState.COMPLETED,
                    reply=_ALREADY_FILED[session.language or Language.EN].format(
                        id=session.completed_complaint_id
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
                originating_channel=caller.channel,
                channel_user_ref=caller.owner_ref,
                language=session.language,
                category_code=session.category_code,
                description=session.description,
                location=session.location,
                urgency=session.urgency,
                idempotency_key=idem_key,
                ai_decision_id=session.ai_decision_id,
                ai_summary=session.ai_summary,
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
            department = (
                await master_repo.get_department(record.assigned_department_code)
                if record.assigned_department_code
                else None
            )
            return WebChatResponse(
                session_id=session_id,
                state=ConversationState.COMPLETED,
                reply=_FILED[record.language].format(
                    id=record.complaint_id,
                    dept=department.department_name
                    if department
                    else _UNDER_REVIEW[record.language],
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

        # The model has already read this grievance; a direct answer needs no second pass.
        if session.description and session.state == ConversationState.CATEGORY:
            cats = await intake_service.list_categories()
            chosen = _pick_category(raw_msg, cats)
            lang = payload.language or session.language or Language.EN
            if chosen is not None:
                session = session.model_copy(
                    update={
                        "category_code": chosen.code,
                        "category_label": chosen.label_for(lang),
                        "ai_decision_id": None,
                        "triage_token": None,
                        "updated_at": now,
                    }
                )
                session, reply = await _advance_draft(session, intake_service)
                await store.save(session)
                return _respond(session_id, session, reply)
            if raw_msg.rstrip(".").isdecimal():
                return _respond(session_id, session, _category_question(lang, cats))
            # Callers answer in their own words, so the model reads them with the complaint below.
        if session.description and session.state == ConversationState.LOCATION:
            location = (
                intake_service.add_taluka(session.location, raw_msg)
                if session.location and session.pending_clarification_field == TALUKA_FIELD
                else intake_service.validate_location(raw_msg)
            )
            session = session.model_copy(update={"location": location, "updated_at": now})
            session, reply = await _advance_draft(session, intake_service)
            await store.save(session)
            return _respond(session_id, session, reply)

        # shortcut: held only in this request, so a second message sent while the model still reads
        # this one starts over. Store it with the session if callers lose drafts that way.
        finished = session if session.state == ConversationState.CONFIRMATION else None
        continuing = session.original_message and (
            session.state in {ConversationState.CLARIFICATION, ConversationState.CATEGORY}
            or session.triage_token is not None
        )
        if not continuing:
            # A full new complaint: nothing from an earlier draft may survive, such as its place.
            # The key follows the text, so a repeat of it cannot file the complaint twice.
            content = f"{session_key}\n{' '.join(raw_msg.split())}"
            key = f"web:{hashlib.sha256(content.encode()).hexdigest()}"
            session = session.clear_draft(
                now=now,
                next_state=ConversationState.IDLE,
                completed_complaint_id=session.completed_complaint_id,
            ).model_copy(update={"submission_idempotency_key": key})
        # An edit changes only the description, while a waiting message is only in the original.
        earlier = (
            session.original_message
            if session.triage_token is not None
            else session.description or session.original_message
        )
        combined_msg = f"{earlier}\n{raw_msg}".strip() if continuing else raw_msg
        if len(combined_msg) >= settings.complaint_description_min_length:
            combined_msg = intake_service.validate_description(combined_msg)
        known_location = payload.location or session.location
        if (
            session.triage_token is None
            and session.pending_clarification_field == "location"
            and session.state == ConversationState.CLARIFICATION
        ):
            known_location = intake_service.validate_location(raw_msg)
        token = uuid4().hex
        # Saved before the slow model call, so a restart or a second message loses nothing.
        pending = session.model_copy(
            update={
                "original_message": combined_msg,
                "location": known_location,
                "submission_idempotency_key": (
                    session.submission_idempotency_key or f"web:{session_key}:{uuid4().hex[:12]}"
                ),
                "triage_token": token,
                "updated_at": now,
            }
        )
        await store.save(pending)

    # Outside the lock: a local model can take over a minute, and the lock holds a connection.
    triage = await intake_service.run_channel_ai_triage(
        channel=caller.channel,
        user_key=caller.owner_ref,
        message=combined_msg,
        language_hint=payload.language or session.language,
        known_location=known_location,
        known_duration=session.reported_duration,
        clarification_count=session.clarification_count,
        asked_fields=session.asked_fields,
        request_id=req_id,
    )

    async with store.user_lock(session_key):
        latest = await store.get(session_key)
        if latest is None or latest.triage_token != token:
            raise ConflictError(
                "This message was replaced by a newer one.", code="superseded_message"
            )
        ext = triage.extraction if triage is not None else None
        if finished is not None and (
            len(raw_msg) < settings.complaint_description_min_length
            or (ext is not None and "description" in {m.lower() for m in ext.missing_information})
        ):
            kept = _add_detail(
                finished, raw_msg, ext, now=clock.now_utc(), intake_service=intake_service
            )
            await store.save(kept)
            return _respond(
                session_id, kept, _confirmation_reply(kept.language or Language.EN, kept)
            )
        return await _finish_triage(
            latest.model_copy(update={"triage_token": None, "updated_at": clock.now_utc()}),
            triage,
            session_id=session_id,
            combined_msg=combined_msg,
            requested_language=payload.language,
            intake_service=intake_service,
            store=store,
        )


def _add_detail(
    draft: ConversationSession,
    text: str,
    ext: StructuredGrievanceExtraction | None,
    *,
    now: datetime,
    intake_service: UnifiedChannelIntakeService,
) -> ConversationSession:
    """Add a reply that names no problem of its own, such as "five days", to a finished draft."""
    description, location = draft.description or "", draft.location or ""
    if text.casefold() not in description.casefold():
        description = intake_service.validate_description(f"{description}\n{text}")
    place = ext.location.formatted() if ext is not None and ext.location.is_specific() else None
    if ext is not None and place and place.casefold() not in location.casefold():
        # Another village or area corrects the place. A landmark alone only narrows it down.
        location = place if ext.location.locality else f"{place}, {location}"[:200]
        location = intake_service.validate_location(location)
    if (description, location) == (draft.description, draft.location):
        return draft
    return draft.model_copy(
        update={
            "description": description,
            "location": location,
            "reported_duration": (ext.reported_duration if ext is not None else None)
            or draft.reported_duration,
            # The stored decision and summary were made from the old text.
            "ai_decision_id": None,
            "ai_summary": None,
            "updated_at": now,
        }
    )


async def _finish_triage(
    session: ConversationSession,
    triage: AITriageResult | None,
    *,
    session_id: str,
    combined_msg: str,
    requested_language: Language | None,
    intake_service: UnifiedChannelIntakeService,
    store: ConversationStore,
) -> WebChatResponse:
    """Turn a triage result into the next question or a draft for the citizen to confirm."""
    ext = triage.extraction if triage is not None else None
    cls = triage.classification if triage is not None else None
    pol = triage.policy_decision if triage is not None else None
    lang = (
        requested_language
        or (triage.detected_language if triage is not None else None)
        or session.language
        or Language.EN
    )
    category = (
        await intake_service.resolve_category(cls.category_code)
        if cls is not None and cls.category_code
        else None
    )
    updates: dict[str, Any] = {
        "intake_mode": "ai" if ext is not None else "manual",
        "language": lang,
        # The citizen's own words are filed; the model's summary is only shown beside them.
        "description": combined_msg,
        "ai_summary": ext.summary if ext is not None else None,
        "category_code": category.code if category else None,
        "category_label": category.label_for(lang) if category else None,
        "location": session.location or (ext.location.formatted() if ext is not None else None),
        "reported_duration": session.reported_duration
        or (ext.reported_duration if ext is not None else None),
        "urgency": ext.urgency if ext is not None else (session.urgency or UrgencyLevel.NORMAL),
        "missing_fields": ext.missing_information if ext is not None else (),
        "ai_decision_id": str(pol.decision_id) if pol is not None else None,
        "ai_requires_human_review": pol.requires_human_review if pol is not None else None,
        "ai_identity_hiding": pol.identity_hiding_required if pol is not None else None,
        "pending_clarification_field": None,
    }

    if (
        triage is not None
        and triage.status == AIExecutionStatus.NEEDS_CLARIFICATION
        and triage.clarification
    ):
        field = triage.clarification.field
        asking = session.model_copy(
            update={
                **updates,
                "state": ConversationState.CLARIFICATION,
                "clarification_count": triage.clarification_count,
                "asked_fields": tuple(dict.fromkeys((*session.asked_fields, field))),
                "pending_clarification_field": field,
            }
        )
        await store.save(asking)
        return _respond(session_id, asking, triage.clarification.question)

    # Too short to file on its own, and the model had no further question to ask.
    updates["description"] = intake_service.validate_description(combined_msg)
    ready, reply = await _advance_draft(session.model_copy(update=updates), intake_service)
    await store.save(ready)
    return _respond(session_id, ready, reply)
