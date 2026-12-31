"""Library-independent Telegram conversation update handler."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from textwrap import shorten
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from app.ai.models import AIExecutionStatus, AITriageResult
from app.ai.prompts.clarification import build_clarification_question
from app.ai.providers.mock import detect_language_heuristic
from app.ai.services.ai_triage_service import AITriageService
from app.channels.intake_service import TALUKA_FIELD, UnifiedChannelIntakeService
from app.channels.telegram.conversation import (
    ACTIVE_DRAFT_STATES,
    ConversationSession,
    ConversationState,
    ConversationStore,
    assert_valid_transition,
)
from app.channels.telegram.keyboards import (
    NOT_FIXED_REASONS,
    KeyboardMarkupSpec,
    category_keyboard,
    confirmation_keyboard,
    edit_menu_keyboard,
    language_keyboard,
    not_fixed_keyboard,
    urgency_keyboard,
)
from app.channels.telegram.messages import (
    ai_clarification_prompt,
    ai_fallback_manual_notice,
    already_completed_message,
    cancelled_message,
    category_prompt,
    completion_message,
    description_prompt,
    edit_field_prompt,
    expired_session_prompt,
    fix_answer_message,
    format_single_status,
    format_status_list,
    help_message,
    idle_prompt,
    invalid_complaint_id_message,
    invalid_step_input_prompt,
    language_select_prompt,
    language_updated_message,
    location_prompt,
    no_active_draft_message,
    not_a_complaint_message,
    proof_attached_to_complaint_message,
    proof_attached_to_draft_message,
    proof_question_message,
    proof_ready_prompt,
    proof_upload_error_message,
    review_card_message,
    safe_internal_error_message,
    status_denied_or_not_found_message,
    status_empty_message,
    tap_button_prompt,
    triage_welcome_prompt,
    triage_working_message,
    unsupported_message_type_prompt,
    urgency_prompt,
    validation_feedback,
    welcome_language_prompt,
)
from app.core.config import Settings
from app.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationAppError,
)
from app.core.logging import APP_LOGGER_NAME
from app.core.security import ActorContext, mask_identifier
from app.interfaces.clock import Clock
from app.models.enums import Channel, Language, Role, UrgencyLevel
from app.models.ids import is_valid_complaint_id
from app.models.incident_proofs import MAX_INCIDENT_PROOFS_PER_COMPLAINT, ProofMediaKind
from app.services.complaint_service import ComplaintService
from app.services.incident_proof_service import IncidentProofService, build_draft_proof_key

if TYPE_CHECKING:
    from app.services.complaint_workflow_service import ComplaintWorkflowService

_COMPLAINT_ID_IN_TEXT_RE = re.compile(r"\b(HF-\d{4}-[A-Z0-9]{8})\b", re.IGNORECASE)

_telegram_logger = logging.getLogger(f"{APP_LOGGER_NAME}.telegram")

# A local model can need over a minute, so the citizen is told if an answer is not immediate.
_WORKING_NOTICE_AFTER_SECONDS = 3.0


class IncomingTelegramEventType(StrEnum):
    """Normalized incoming Telegram event types."""

    COMMAND = "command"
    TEXT = "text"
    CALLBACK = "callback"
    MEDIA = "media"
    UNSUPPORTED = "unsupported"


class IncomingTelegramMediaPayload(BaseModel):
    """Downloaded Telegram photo, video, or audio proof payload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    media_kind: ProofMediaKind
    external_file_id: str | None = None
    filename: str
    content_type: str
    payload: bytes
    caption: str | None = None
    duration_seconds: float | None = None
    pre_transcribed_text: str | None = None
    pre_transcribed_language: Language | None = None


class IncomingTelegramEvent(BaseModel):
    """Minimal normalized Telegram event discarding unnecessary personal fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_key: str
    chat_id: str
    event_type: IncomingTelegramEventType
    command: str | None = None
    command_args: str = ""
    text: str | None = None
    callback_data: str | None = None
    media: IncomingTelegramMediaPayload | None = None


class OutgoingTelegramAction(BaseModel):
    """Library-neutral outgoing Telegram response action."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chat_id: str
    text: str
    parse_mode: Literal["HTML"] | None = "HTML"
    keyboard: KeyboardMarkupSpec | None = None
    callback_answer_text: str | None = None
    complaint_id: str | None = None


ProgressSender = Callable[[OutgoingTelegramAction], Awaitable[None]]


@asynccontextmanager
async def _working_notice(
    event: IncomingTelegramEvent, lang: Language, on_progress: ProgressSender | None
) -> AsyncIterator[None]:
    """Tell the citizen we are still working if the wrapped step is slow."""

    async def notify() -> None:
        await asyncio.sleep(_WORKING_NOTICE_AFTER_SECONDS)
        if on_progress is not None:
            await on_progress(
                OutgoingTelegramAction(chat_id=event.chat_id, text=triage_working_message(lang))
            )

    task = asyncio.create_task(notify())
    try:
        yield
    finally:
        task.cancel()
        # A failed courtesy notice must never cost the citizen their real answer.
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


@dataclass(frozen=True, slots=True)
class _PendingTelegramAITriage:
    session_snapshot: ConversationSession
    raw_message: str
    known_location: str | None
    known_duration: str | None
    asked_fields: tuple[str, ...]
    request_id: str | None
    original_message: str
    leading_actions: tuple[OutgoingTelegramAction, ...] = ()


class TelegramUpdateHandler:
    """Orchestrate the chat intake shared by Telegram and WhatsApp."""

    def __init__(
        self,
        *,
        complaint_service: ComplaintService,
        conversation_store: ConversationStore,
        clock: Clock,
        settings: Settings,
        ai_triage_service: AITriageService | None = None,
        intake_service: UnifiedChannelIntakeService | None = None,
        proof_service: IncidentProofService | None = None,
        workflow_service: ComplaintWorkflowService | None = None,
        channel: Channel = Channel.TELEGRAM,
    ) -> None:
        self._workflow_service = workflow_service
        self._channel = channel
        self._ttl_seconds = (
            settings.whatsapp_conversation_ttl_seconds
            if channel == Channel.WHATSAPP
            else settings.telegram_conversation_ttl_seconds
        )
        self._complaint_service = complaint_service
        self._store = conversation_store
        self._clock = clock
        self._settings = settings
        self._ai_triage_service = ai_triage_service
        self._proof_service = proof_service
        self._intake_service = intake_service or UnifiedChannelIntakeService(
            complaint_service=complaint_service,
            clock=clock,
            settings=settings,
            ai_triage_service=ai_triage_service,
        )

    @property
    def has_proof_service(self) -> bool:
        """Return True when multimodal proof storage/decoding is wired."""
        return self._proof_service is not None

    async def has_active_draft_or_proof_target(self, user_key: str) -> bool:
        """Return True when user is in an active draft or has a /proof target complaint."""
        session = await self._store.get(user_key)
        if session is None:
            return False
        return bool(
            session.state in ACTIVE_DRAFT_STATES or session.pending_proof_complaint_id is not None
        )

    async def handle_event(
        self,
        event: IncomingTelegramEvent,
        *,
        request_id: str | None = None,
        on_progress: ProgressSender | None = None,
    ) -> tuple[OutgoingTelegramAction, ...]:
        """Process a single normalized Telegram event under a per-user lock."""
        masked_user = mask_identifier(event.user_key)
        try:
            async with self._store.user_lock(event.user_key):
                outcome = await self._process_event(event, request_id=request_id)
                token = uuid4().hex
                if isinstance(outcome, _PendingTelegramAITriage):
                    # Saved before the slow model call, so a restart or a second message
                    # never loses what the citizen already wrote.
                    await self._store.save(
                        outcome.session_snapshot.model_copy(
                            update={
                                "description": outcome.raw_message,
                                "original_message": outcome.original_message,
                                "location": outcome.known_location,
                                "reported_duration": outcome.known_duration,
                                "triage_token": token,
                                "updated_at": self._clock.now_utc(),
                            }
                        )
                    )
            if isinstance(outcome, _PendingTelegramAITriage):
                notice_lang, _ = detect_language_heuristic(
                    outcome.raw_message, fallback_hint=outcome.session_snapshot.language
                )
                if outcome.session_snapshot.language_chosen:
                    notice_lang = outcome.session_snapshot.language or notice_lang
                async with _working_notice(event, notice_lang, on_progress):
                    ai_result = await self._intake_service.run_channel_ai_triage(
                        channel=self._channel,
                        user_key=event.user_key,
                        message=outcome.raw_message,
                        language_hint=outcome.session_snapshot.language,
                        known_location=outcome.known_location,
                        known_duration=outcome.known_duration,
                        clarification_count=outcome.session_snapshot.clarification_count,
                        asked_fields=outcome.asked_fields,
                        ai_triage_override=self._ai_triage_service,
                        request_id=outcome.request_id,
                    )
                async with self._store.user_lock(event.user_key):
                    latest = await self._store.get(event.user_key)
                    if (
                        latest is None
                        or latest.submission_idempotency_key
                        != outcome.session_snapshot.submission_idempotency_key
                        or latest.state
                        not in {ConversationState.DESCRIPTION, ConversationState.CLARIFICATION}
                    ):
                        fallback_lang = (
                            latest.language
                            if latest is not None and latest.language is not None
                            else Language.EN
                        )
                        return (
                            OutgoingTelegramAction(
                                chat_id=event.chat_id,
                                text=idle_prompt(fallback_lang),
                            ),
                        )
                    if latest.triage_token != token:
                        # The citizen wrote again meanwhile. That run has the full text and
                        # will answer, so this older one stays silent.
                        return ()
                    final_actions = await self._finalize_ai_triage_flow(
                        event,
                        session=latest.model_copy(update={"triage_token": None}),
                        result=ai_result,
                        raw_message=outcome.raw_message,
                        known_location=outcome.known_location,
                        known_duration=outcome.known_duration,
                        original_message=outcome.original_message,
                    )
                    return (*outcome.leading_actions, *final_actions)
            return outcome
        except ServiceUnavailableError:
            _telegram_logger.error(
                "Backend persistence unavailable while handling Telegram update",
                extra={
                    "context": {
                        "user_ref_masked": masked_user,
                        "event_type": event.event_type.value,
                        "command": event.command or "",
                    }
                },
            )
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=safe_internal_error_message(Language.EN),
                    callback_answer_text=(
                        "Service unavailable"
                        if event.event_type == IncomingTelegramEventType.CALLBACK
                        else None
                    ),
                ),
            )
        except Exception:
            _telegram_logger.exception(
                "Unhandled error while processing Telegram update",
                extra={
                    "context": {
                        "user_ref_masked": masked_user,
                        "event_type": event.event_type.value,
                        "command": event.command or "",
                    }
                },
            )
            lang = Language.EN
            try:
                session = await self._store.get(event.user_key)
                if session and session.language:
                    lang = session.language
            except Exception:
                lang = Language.EN
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=safe_internal_error_message(lang),
                    callback_answer_text=(
                        "Error" if event.event_type == IncomingTelegramEventType.CALLBACK else None
                    ),
                ),
            )

    async def _process_event(
        self,
        event: IncomingTelegramEvent,
        *,
        request_id: str | None,
    ) -> tuple[OutgoingTelegramAction, ...] | _PendingTelegramAITriage:
        now = self._clock.now_utc()
        session = await self._store.get(event.user_key)
        lang = session.language if session and session.language else Language.EN
        command = event.command.lower() if event.command else None

        if event.callback_data is not None and event.callback_data.startswith("fix:"):
            # Belongs to a finished repair, so it works in any state and leaves a draft alone.
            return (await self._handle_fix_answer(event, request_id=request_id),)

        if (
            session is not None
            and session.is_expired(now, self._ttl_seconds)
            and command not in {"start", "triage"}
        ):
            cleared = session.clear_draft(now=now, next_state=ConversationState.IDLE)
            await self._store.save(cleared)
            session = cleared
            _telegram_logger.info(
                "Expired inactive Telegram draft",
                extra={"context": {"user_ref_masked": mask_identifier(event.user_key)}},
            )
            if command not in {"help", "status"}:
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=expired_session_prompt(lang),
                        callback_answer_text=(
                            "Session expired"
                            if event.event_type == IncomingTelegramEventType.CALLBACK
                            else None
                        ),
                    ),
                )

        if event.event_type == IncomingTelegramEventType.COMMAND:
            return await self._handle_command(
                event,
                session=session,
                command=command,
                now=now,
                request_id=request_id,
            )

        if event.event_type == IncomingTelegramEventType.MEDIA and event.media is not None:
            return await self._handle_media_event(
                event,
                session=session,
                lang=lang,
                now=now,
                request_id=request_id,
            )

        if session is None or session.state in {
            ConversationState.IDLE,
            ConversationState.COMPLETED,
            ConversationState.CANCELLED,
        }:
            if self.starts_ai_conversation(event):
                message = (event.text or "").strip()
                return _PendingTelegramAITriage(
                    session_snapshot=ConversationSession(
                        user_key=event.user_key,
                        state=ConversationState.DESCRIPTION,
                        intake_mode="ai",
                        language=session.language if session else None,
                        submission_idempotency_key=uuid4().hex,
                        created_at=now,
                        updated_at=now,
                    ),
                    raw_message=message,
                    known_location=None,
                    known_duration=None,
                    asked_fields=(),
                    request_id=request_id,
                    original_message=message,
                )
            return await self._handle_inactive_state(event, session=session, lang=lang)

        if event.event_type == IncomingTelegramEventType.UNSUPPORTED:
            return (await self._handle_unsupported(event, session=session, lang=lang),)

        if (
            session.state == ConversationState.LANGUAGE_SELECTION
            and not session.return_to_confirmation
            and self.starts_ai_conversation(event)
        ):
            # They told us the problem instead of tapping a language; the text shows which it is.
            message = (event.text or "").strip()
            return _PendingTelegramAITriage(
                session_snapshot=session.model_copy(
                    update={"state": ConversationState.DESCRIPTION, "intake_mode": "ai"}
                ),
                raw_message=message,
                known_location=None,
                known_duration=None,
                asked_fields=(),
                request_id=request_id,
                original_message=message,
            )

        return await self._handle_active_step(
            event,
            session=session,
            lang=lang,
            request_id=request_id,
        )

    def _ai_can_talk(self) -> bool:
        return self._ai_triage_service is not None and self._settings.is_ai_triage_active

    def starts_ai_conversation(self, event: IncomingTelegramEvent) -> bool:
        """Return True when plain text from an idle citizen reads as a grievance to triage."""
        text = (event.text or "").strip()
        return (
            event.event_type == IncomingTelegramEventType.TEXT
            and self._ai_can_talk()
            and self._settings.complaint_description_min_length
            <= len(text)
            <= self._settings.complaint_description_max_length
        )

    async def _handle_command(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession | None,
        command: str | None,
        now: datetime,
        request_id: str | None = None,
    ) -> tuple[OutgoingTelegramAction, ...] | _PendingTelegramAITriage:
        lang = session.language if session and session.language else Language.EN

        if command == "start":
            fresh = ConversationSession(
                user_key=event.user_key,
                state=ConversationState.LANGUAGE_SELECTION,
                intake_mode="ai" if self._ai_can_talk() else "manual",
                submission_idempotency_key=uuid4().hex,
                created_at=now,
                updated_at=now,
            )
            await self._store.save(fresh)
            _telegram_logger.info(
                "Started Telegram grievance session",
                extra={"context": {"user_ref_masked": mask_identifier(event.user_key)}},
            )
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=welcome_language_prompt(),
                    keyboard=language_keyboard(),
                ),
            )

        if command == "triage":
            fresh_ai = ConversationSession(
                user_key=event.user_key,
                state=ConversationState.DESCRIPTION,
                intake_mode="ai",
                language=lang,
                submission_idempotency_key=uuid4().hex,
                created_at=now,
                updated_at=now,
            )
            await self._store.save(fresh_ai)
            _telegram_logger.info(
                "Started AI-assisted Telegram grievance triage session",
                extra={"context": {"user_ref_masked": mask_identifier(event.user_key)}},
            )
            inline_text = event.command_args.strip()
            if inline_text:
                if len(inline_text) > self._settings.complaint_description_max_length:
                    return (
                        OutgoingTelegramAction(
                            chat_id=event.chat_id,
                            text=validation_feedback(
                                lang,
                                error_code="description_too_long",
                                min_length=self._settings.complaint_description_min_length,
                                max_length=self._settings.complaint_description_max_length,
                            ),
                        ),
                    )
                if self._ai_triage_service is None:
                    return (
                        await self._fallback_to_manual_category(
                            event,
                            session=fresh_ai,
                            lang=lang,
                            raw_message=inline_text,
                            original_message=fresh_ai.original_message or inline_text,
                            known_location=None,
                        ),
                    )
                return _PendingTelegramAITriage(
                    session_snapshot=fresh_ai,
                    raw_message=inline_text,
                    known_location=None,
                    known_duration=None,
                    asked_fields=(),
                    request_id=request_id,
                    original_message=fresh_ai.original_message or inline_text,
                )
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=triage_welcome_prompt(lang),
                ),
            )

        if command == "help":
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=help_message(lang),
                ),
            )

        if command == "cancel":
            if session is None or session.state not in ACTIVE_DRAFT_STATES:
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=no_active_draft_message(lang),
                    ),
                )
            assert_valid_transition(session.state, ConversationState.CANCELLED)
            cancelled = session.clear_draft(
                now=now,
                next_state=ConversationState.CANCELLED,
            )
            await self._store.save(cancelled)
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=cancelled_message(lang),
                ),
            )

        if command == "status":
            return (
                await self._handle_status_command(
                    event=event,
                    lang=lang,
                    complaint_id_arg=event.command_args,
                ),
            )

        if command == "language":
            return (
                await self._handle_language_command(
                    event=event,
                    session=session,
                    lang=lang,
                    now=now,
                    lang_arg=event.command_args,
                ),
            )

        if command == "proof":
            return (
                await self._handle_proof_command(
                    event=event,
                    session=session,
                    lang=lang,
                    now=now,
                ),
            )

        return (
            OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=help_message(lang),
            ),
        )

    async def _handle_fix_answer(
        self, event: IncomingTelegramEvent, *, request_id: str | None
    ) -> OutgoingTelegramAction:
        """Record the citizen's yes or no to a solved complaint."""
        parts = (event.callback_data or "").split(":")
        answer, code, complaint_id = parts[1:] if len(parts) == 4 else ("", "", "")
        lang = Language(code) if code in set(Language) else Language.EN

        def reply(
            kind: Literal["confirmed", "reopened", "why", "answered"],
            keyboard: KeyboardMarkupSpec | None = None,
        ) -> OutgoingTelegramAction:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=fix_answer_message(lang, kind, complaint_id),
                keyboard=keyboard,
            )

        reasons = NOT_FIXED_REASONS[lang]
        if (
            self._workflow_service is None
            or not is_valid_complaint_id(complaint_id)
            or answer not in {"yes", "no", *reasons}
        ):
            return OutgoingTelegramAction(
                chat_id=event.chat_id, text=status_denied_or_not_found_message(lang)
            )
        if answer == "no":
            return reply("why", not_fixed_keyboard(lang, complaint_id))
        # The workflow checks that this Telegram user sent the complaint.
        citizen = ActorContext(
            actor_id=event.user_key,
            role=Role.STUDENT,
            channel=Channel.TELEGRAM.value,
            channel_user_ref=event.user_key,
        )
        try:
            if answer == "yes":
                await self._workflow_service.citizen_confirm_resolution(
                    citizen, complaint_id=complaint_id, request_id=request_id
                )
                return reply("confirmed")
            await self._workflow_service.citizen_dispute_resolution(
                citizen,
                complaint_id=complaint_id,
                reason=reasons[answer],
                request_id=request_id,
            )
            return reply("reopened")
        except ConflictError:
            return reply("answered")
        except (NotFoundError, AuthorizationError):
            return OutgoingTelegramAction(
                chat_id=event.chat_id, text=status_denied_or_not_found_message(lang)
            )

    async def _handle_language_command(
        self,
        *,
        event: IncomingTelegramEvent,
        session: ConversationSession | None,
        lang: Language,
        now: datetime,
        lang_arg: str,
    ) -> OutgoingTelegramAction:
        arg = lang_arg.strip().lower()
        arg_map = {
            "en": Language.EN,
            "english": Language.EN,
            "hi": Language.HI,
            "hindi": Language.HI,
            "mr": Language.MR,
            "marathi": Language.MR,
        }
        chosen = arg_map.get(arg)
        if chosen is None:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=language_select_prompt(lang),
                keyboard=language_keyboard(),
            )
        if session is None:
            updated = ConversationSession(
                user_key=event.user_key,
                state=ConversationState.IDLE,
                language=chosen,
                created_at=now,
                updated_at=now,
            )
            await self._store.save(updated)
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=language_updated_message(chosen),
            )
        return await self._apply_mid_flow_language(
            event=event,
            session=session,
            chosen=chosen,
            now=now,
        )

    async def _apply_mid_flow_language(
        self,
        *,
        event: IncomingTelegramEvent,
        session: ConversationSession,
        chosen: Language,
        now: datetime,
        callback_answer: str | None = None,
    ) -> OutgoingTelegramAction:
        refreshed_label = session.category_label
        if session.category_code is not None:
            cat = await self._complaint_service.resolve_category(session.category_code)
            if cat is not None:
                refreshed_label = cat.label_for(chosen)
        updated = session.model_copy(
            update={
                "language": chosen,
                "language_chosen": True,
                "category_label": refreshed_label,
                "updated_at": now,
            }
        )
        await self._store.save(updated)
        if updated.state == ConversationState.CONFIRMATION and updated.is_ready_for_confirmation():
            return self._build_review_action(
                event.chat_id, updated, callback_answer=callback_answer
            )
        if (
            updated.state in ACTIVE_DRAFT_STATES
            and updated.state != ConversationState.LANGUAGE_SELECTION
        ):
            prompt_map = {
                ConversationState.DESCRIPTION: description_prompt(chosen),
                ConversationState.CATEGORY: category_prompt(chosen),
                ConversationState.LOCATION: (
                    build_clarification_question(field=TALUKA_FIELD, language=chosen)
                    if updated.pending_clarification_field == TALUKA_FIELD
                    else location_prompt(chosen)
                ),
                ConversationState.URGENCY: urgency_prompt(chosen),
            }
            next_prompt = prompt_map.get(updated.state)
            kb = await self._keyboard_for_state(updated.state, chosen)
            text_out = (
                f"{language_updated_message(chosen)}\n\n{next_prompt}"
                if next_prompt
                else language_updated_message(chosen)
            )
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=text_out,
                keyboard=kb,
                callback_answer_text=callback_answer,
            )
        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=language_updated_message(chosen),
            callback_answer_text=callback_answer,
        )

    async def _handle_status_command(
        self,
        *,
        event: IncomingTelegramEvent,
        lang: Language,
        complaint_id_arg: str,
    ) -> OutgoingTelegramAction:
        arg = complaint_id_arg.strip()
        if arg:
            candidate_id = arg.upper()
            if not is_valid_complaint_id(candidate_id):
                return OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=invalid_complaint_id_message(lang),
                )
            try:
                record = await self._complaint_service.get_status_for_channel_user(
                    complaint_id=candidate_id,
                    originating_channel=self._channel,
                    channel_user_ref=event.user_key,
                )
            except (NotFoundError, AuthorizationError):
                return OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=status_denied_or_not_found_message(lang),
                )
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=format_single_status(lang, record),
            )

        records = await self._complaint_service.list_for_channel_user(
            originating_channel=self._channel,
            channel_user_ref=event.user_key,
        )
        if not records:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=status_empty_message(lang),
            )
        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=format_status_list(lang, records),
        )

    async def _handle_inactive_state(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession | None,
        lang: Language,
    ) -> tuple[OutgoingTelegramAction, ...]:
        if (
            event.event_type == IncomingTelegramEventType.CALLBACK
            and event.callback_data
            and event.callback_data.startswith("lang:")
        ):
            code = event.callback_data.removeprefix("lang:")
            try:
                selected_lang = Language(code)
            except ValueError:
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=invalid_step_input_prompt(lang),
                        keyboard=language_keyboard(),
                        callback_answer_text="Unsupported language",
                    ),
                )
            now = self._clock.now_utc()
            updated = (
                session.model_copy(update={"language": selected_lang, "updated_at": now})
                if session is not None
                else ConversationSession(
                    user_key=event.user_key,
                    state=ConversationState.IDLE,
                    language=selected_lang,
                    created_at=now,
                    updated_at=now,
                )
            )
            await self._store.save(updated)
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=language_updated_message(selected_lang),
                    callback_answer_text="Language updated",
                ),
            )
        if (
            session is not None
            and session.state == ConversationState.COMPLETED
            and event.event_type == IncomingTelegramEventType.CALLBACK
            and event.callback_data == "action:confirm"
            and session.completed_complaint_id is not None
        ):
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=already_completed_message(lang, session.completed_complaint_id),
                    callback_answer_text="Already submitted",
                ),
            )
        return (
            OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=idle_prompt(lang),
                callback_answer_text=(
                    "Use /start" if event.event_type == IncomingTelegramEventType.CALLBACK else None
                ),
            ),
        )

    async def _handle_unsupported(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
    ) -> OutgoingTelegramAction:
        if session.state in {
            ConversationState.DESCRIPTION,
            ConversationState.LOCATION,
            ConversationState.CLARIFICATION,
        }:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=unsupported_message_type_prompt(lang),
            )
        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=invalid_step_input_prompt(lang),
            keyboard=await self._keyboard_for_state(session.state, lang),
        )

    async def _handle_active_step(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
        request_id: str | None,
    ) -> tuple[OutgoingTelegramAction, ...] | _PendingTelegramAITriage:
        if (
            session.state != ConversationState.LANGUAGE_SELECTION
            and event.event_type == IncomingTelegramEventType.CALLBACK
            and event.callback_data
            and event.callback_data.startswith("lang:")
        ):
            code = event.callback_data.removeprefix("lang:")
            try:
                selected_lang = Language(code)
            except ValueError:
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=invalid_step_input_prompt(lang),
                        keyboard=language_keyboard(),
                        callback_answer_text="Unsupported language",
                    ),
                )
            return (
                await self._apply_mid_flow_language(
                    event=event,
                    session=session,
                    chosen=selected_lang,
                    now=self._clock.now_utc(),
                    callback_answer="Language updated",
                ),
            )
        if session.state == ConversationState.LANGUAGE_SELECTION:
            return (await self._step_language(event, session=session, lang=lang),)
        if session.state == ConversationState.DESCRIPTION:
            desc_res = await self._step_description(
                event,
                session=session,
                lang=lang,
                request_id=request_id,
            )
            return desc_res if isinstance(desc_res, _PendingTelegramAITriage) else (desc_res,)
        if session.state == ConversationState.CLARIFICATION:
            clar_res = await self._step_clarification(
                event,
                session=session,
                lang=lang,
                request_id=request_id,
            )
            return clar_res if isinstance(clar_res, _PendingTelegramAITriage) else (clar_res,)
        if session.state == ConversationState.CATEGORY:
            return await self._step_category(event, session=session, lang=lang)
        if session.state == ConversationState.LOCATION:
            return await self._step_location(event, session=session, lang=lang)
        if session.state == ConversationState.URGENCY:
            return await self._step_urgency(event, session=session, lang=lang)
        if session.state == ConversationState.CONFIRMATION:
            return (
                await self._step_confirmation(
                    event,
                    session=session,
                    lang=lang,
                    request_id=request_id,
                ),
            )
        return (
            OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=idle_prompt(lang),
            ),
        )

    async def _step_language(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
    ) -> OutgoingTelegramAction:
        if event.event_type != IncomingTelegramEventType.CALLBACK or not (
            event.callback_data and event.callback_data.startswith("lang:")
        ):
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=invalid_step_input_prompt(lang),
                keyboard=language_keyboard(),
                callback_answer_text=(
                    "Invalid option"
                    if event.event_type == IncomingTelegramEventType.CALLBACK
                    else None
                ),
            )

        code = event.callback_data.removeprefix("lang:")
        try:
            selected_lang = Language(code)
        except ValueError:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=invalid_step_input_prompt(lang),
                keyboard=language_keyboard(),
                callback_answer_text="Unsupported language",
            )

        now = self._clock.now_utc()
        if session.return_to_confirmation and session.is_ready_for_confirmation():
            assert_valid_transition(session.state, ConversationState.CONFIRMATION)
            refreshed_label = session.category_label
            if session.category_code is not None:
                cat = await self._complaint_service.resolve_category(session.category_code)
                if cat is not None:
                    refreshed_label = cat.label_for(selected_lang)
            updated = session.model_copy(
                update={
                    "state": ConversationState.CONFIRMATION,
                    "language": selected_lang,
                    "language_chosen": True,
                    "category_label": refreshed_label,
                    "return_to_confirmation": False,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            return self._build_review_action(event.chat_id, updated, callback_answer="Updated")

        assert_valid_transition(session.state, ConversationState.DESCRIPTION)
        updated = session.model_copy(
            update={
                "state": ConversationState.DESCRIPTION,
                "language": selected_lang,
                "language_chosen": True,
                "return_to_confirmation": False,
                "updated_at": now,
            }
        )
        await self._store.save(updated)
        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=description_prompt(selected_lang),
            callback_answer_text="Language updated",
        )

    async def _step_description(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
        request_id: str | None = None,
    ) -> OutgoingTelegramAction | _PendingTelegramAITriage:
        if event.event_type == IncomingTelegramEventType.CALLBACK:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=invalid_step_input_prompt(lang),
                callback_answer_text="Text required",
            )
        if event.event_type != IncomingTelegramEventType.TEXT:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=unsupported_message_type_prompt(lang),
            )

        raw_text = (event.text or "").strip()
        if raw_text and session.triage_token is not None and session.description:
            raw_text = f"{session.description}\n{raw_text}"
        if (
            session.intake_mode == "ai"
            and not session.return_to_confirmation
            and raw_text
            and len(raw_text) <= self._settings.complaint_description_max_length
        ):
            if self._ai_triage_service is not None:
                return _PendingTelegramAITriage(
                    session_snapshot=session,
                    raw_message=raw_text,
                    known_location=session.location,
                    known_duration=session.reported_duration,
                    asked_fields=(),
                    request_id=request_id,
                    original_message=session.original_message or raw_text,
                )
            return await self._fallback_to_manual_category(
                event,
                session=session,
                lang=lang,
                raw_message=raw_text,
            )

        try:
            cleaned = self._complaint_service.validate_description(event.text or "")
        except ValidationAppError as exc:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=validation_feedback(
                    lang,
                    error_code=exc.code,
                    min_length=self._settings.complaint_description_min_length,
                    max_length=self._settings.complaint_description_max_length,
                ),
            )

        now = self._clock.now_utc()
        if session.return_to_confirmation and session.is_ready_for_confirmation():
            assert_valid_transition(session.state, ConversationState.CONFIRMATION)
            updated = session.model_copy(
                update={
                    "state": ConversationState.CONFIRMATION,
                    "description": cleaned,
                    "ai_decision_id": None,  # it was scored on the old text
                    "ai_summary": None,
                    "original_message": session.original_message or cleaned,
                    "return_to_confirmation": False,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            return self._build_review_action(event.chat_id, updated)

        assert_valid_transition(session.state, ConversationState.CATEGORY)
        updated = session.model_copy(
            update={
                "state": ConversationState.CATEGORY,
                "description": cleaned,
                "ai_decision_id": None,
                "ai_summary": None,
                "return_to_confirmation": False,
                "updated_at": now,
            }
        )
        await self._store.save(updated)
        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=category_prompt(lang),
            keyboard=category_keyboard(await self._complaint_service.list_categories(), lang),
        )

    async def _step_category(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
    ) -> tuple[OutgoingTelegramAction, ...]:
        categories = await self._complaint_service.list_categories()
        if event.event_type != IncomingTelegramEventType.CALLBACK or not (
            event.callback_data
            and (event.callback_data.startswith("cat:") or event.callback_data.startswith("cat_h:"))
        ):
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=(
                        invalid_step_input_prompt(lang)
                        if event.event_type == IncomingTelegramEventType.CALLBACK
                        else tap_button_prompt(lang)
                    ),
                    keyboard=category_keyboard(categories, lang),
                    callback_answer_text=(
                        "Invalid option"
                        if event.event_type == IncomingTelegramEventType.CALLBACK
                        else None
                    ),
                ),
            )

        category = None
        if event.callback_data.startswith("cat_h:"):
            target_digest = event.callback_data.removeprefix("cat_h:")
            for item in categories:
                if hashlib.sha256(item.code.encode("utf-8")).hexdigest()[:16] == target_digest:
                    category = item
                    break
        else:
            cat_code = event.callback_data.removeprefix("cat:")
            category = await self._complaint_service.resolve_category(cat_code)
        if category is None:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=invalid_step_input_prompt(lang),
                    keyboard=category_keyboard(categories, lang),
                    callback_answer_text="Unknown category",
                ),
            )

        now = self._clock.now_utc()
        if (session.return_to_confirmation and session.is_ready_for_confirmation()) or (
            session.intake_mode == "ai"
            and session.language is not None
            and session.description is not None
            and session.location is not None
            and session.urgency is not None
        ):
            assert_valid_transition(session.state, ConversationState.CONFIRMATION)
            updated = session.model_copy(
                update={
                    "state": ConversationState.CONFIRMATION,
                    "category_code": category.code,
                    "category_label": category.label_for(lang),
                    "return_to_confirmation": False,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            if session.return_to_confirmation:
                return (
                    self._build_review_action(event.chat_id, updated, callback_answer="Updated"),
                )
            return await self._first_review(event, updated, callback_answer="Updated")

        assert_valid_transition(session.state, ConversationState.LOCATION)
        updated = session.model_copy(
            update={
                "state": ConversationState.LOCATION,
                "category_code": category.code,
                "category_label": category.label_for(lang),
                "return_to_confirmation": False,
                "updated_at": now,
            }
        )
        await self._store.save(updated)
        return (
            OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=location_prompt(lang),
                callback_answer_text="Category selected",
            ),
        )

    async def _step_location(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
    ) -> tuple[OutgoingTelegramAction, ...]:
        if event.event_type == IncomingTelegramEventType.CALLBACK:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=invalid_step_input_prompt(lang),
                    callback_answer_text="Text required",
                ),
            )
        if event.event_type != IncomingTelegramEventType.TEXT:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=unsupported_message_type_prompt(lang),
                ),
            )

        adds_taluka = (
            session.location is not None and session.pending_clarification_field == TALUKA_FIELD
        )
        try:
            cleaned = (
                self._intake_service.add_taluka(session.location, event.text or "")
                if session.location is not None and adds_taluka
                else self._complaint_service.validate_location(event.text or "")
            )
        except ValidationAppError as exc:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=validation_feedback(
                        lang,
                        error_code=exc.code,
                        min_length=self._settings.complaint_location_min_length,
                        max_length=self._settings.complaint_location_max_length,
                    ),
                ),
            )

        now = self._clock.now_utc()
        if (
            (session.return_to_confirmation or adds_taluka) and session.is_ready_for_confirmation()
        ) or (
            session.intake_mode == "ai"
            and session.language is not None
            and session.description is not None
            and session.category_code is not None
            and session.category_label is not None
            and session.urgency is not None
        ):
            assert_valid_transition(session.state, ConversationState.CONFIRMATION)
            updated = session.model_copy(
                update={
                    "state": ConversationState.CONFIRMATION,
                    "location": cleaned,
                    # A summary written for another place must not stay on the complaint.
                    "ai_summary": (
                        session.ai_summary
                        if adds_taluka or session.location in {None, cleaned}
                        else None
                    ),
                    "pending_clarification_field": None,
                    "return_to_confirmation": False,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            if session.return_to_confirmation:
                return (self._build_review_action(event.chat_id, updated),)
            return await self._first_review(event, updated)

        assert_valid_transition(session.state, ConversationState.URGENCY)
        updated = session.model_copy(
            update={
                "state": ConversationState.URGENCY,
                "location": cleaned,
                "return_to_confirmation": False,
                "updated_at": now,
            }
        )
        await self._store.save(updated)
        return (
            OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=urgency_prompt(lang),
                keyboard=urgency_keyboard(lang),
            ),
        )

    async def _step_urgency(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
    ) -> tuple[OutgoingTelegramAction, ...]:
        if event.event_type != IncomingTelegramEventType.CALLBACK or not (
            event.callback_data and event.callback_data.startswith("urg:")
        ):
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=invalid_step_input_prompt(lang),
                    keyboard=urgency_keyboard(lang),
                    callback_answer_text=(
                        "Invalid option"
                        if event.event_type == IncomingTelegramEventType.CALLBACK
                        else None
                    ),
                ),
            )

        urg_code = event.callback_data.removeprefix("urg:")
        try:
            selected_urgency = UrgencyLevel(urg_code)
        except ValueError:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=invalid_step_input_prompt(lang),
                    keyboard=urgency_keyboard(lang),
                    callback_answer_text="Unsupported urgency",
                ),
            )

        now = self._clock.now_utc()
        assert_valid_transition(session.state, ConversationState.CONFIRMATION)
        updated = session.model_copy(
            update={
                "state": ConversationState.CONFIRMATION,
                "urgency": selected_urgency,
                "return_to_confirmation": False,
                "updated_at": now,
            }
        )
        await self._store.save(updated)
        return await self._first_review(event, updated, callback_answer="Urgency selected")

    async def _step_confirmation(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
        request_id: str | None,
    ) -> OutgoingTelegramAction:
        if event.event_type != IncomingTelegramEventType.CALLBACK or not event.callback_data:
            return self._build_review_action(event.chat_id, session)

        cb = event.callback_data
        now = self._clock.now_utc()

        if cb == "action:confirm":
            if (
                session.language is None
                or session.category_code is None
                or session.description is None
                or session.location is None
                or session.urgency is None
            ):
                return OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=invalid_step_input_prompt(lang),
                    callback_answer_text="Incomplete draft",
                )

            record = await self._intake_service.submit_confirmed_complaint(
                originating_channel=self._channel,
                channel_user_ref=event.user_key,
                language=session.language,
                category_code=session.category_code,
                description=session.description,
                location=session.location,
                urgency=session.urgency,
                idempotency_key=session.submission_idempotency_key,
                ai_decision_id=session.ai_decision_id,
                ai_summary=session.ai_summary,
                original_message=session.original_message,
                request_id=request_id,
            )
            attached_count = 0
            if self._proof_service is not None and session.submission_idempotency_key:
                draft_key = build_draft_proof_key(
                    self._channel,
                    event.user_key,
                    session.submission_idempotency_key,
                )
                attached = await self._proof_service.attach_staged_proofs_to_complaint(
                    draft_session_key=draft_key,
                    complaint_id=record.complaint_id,
                    uploader_ref=event.user_key,
                    originating_channel=self._channel,
                    request_id=request_id,
                )
                attached_count = len(attached)

            assert_valid_transition(session.state, ConversationState.COMPLETED)
            completed = session.clear_draft(
                now=now,
                next_state=ConversationState.COMPLETED,
                completed_complaint_id=record.complaint_id,
            )
            await self._store.save(completed)
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=completion_message(
                    lang,
                    record.complaint_id,
                    attached_proof_count=attached_count,
                ),
                complaint_id=record.complaint_id,
                callback_answer_text="Submitted",
            )

        if cb == "action:cancel":
            assert_valid_transition(session.state, ConversationState.CANCELLED)
            cancelled = session.clear_draft(
                now=now,
                next_state=ConversationState.CANCELLED,
            )
            await self._store.save(cancelled)
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=cancelled_message(lang),
                callback_answer_text="Cancelled",
            )

        if cb == "action:edit":
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=edit_field_prompt(lang),
                keyboard=edit_menu_keyboard(lang),
                callback_answer_text="Choose field",
            )

        if cb == "edit:back":
            return self._build_review_action(event.chat_id, session, callback_answer="Review")

        edit_targets: dict[str, tuple[ConversationState, str, KeyboardMarkupSpec | None]] = {
            "edit:description": (ConversationState.DESCRIPTION, description_prompt(lang), None),
            "edit:category": (
                ConversationState.CATEGORY,
                category_prompt(lang),
                category_keyboard(await self._complaint_service.list_categories(), lang),
            ),
            "edit:location": (ConversationState.LOCATION, location_prompt(lang), None),
            "edit:urgency": (
                ConversationState.URGENCY,
                urgency_prompt(lang),
                urgency_keyboard(lang),
            ),
            "edit:language": (
                ConversationState.LANGUAGE_SELECTION,
                welcome_language_prompt(),
                language_keyboard(),
            ),
        }
        if cb in edit_targets:
            target_state, prompt_text, markup = edit_targets[cb]
            assert_valid_transition(session.state, target_state)
            updated = session.model_copy(
                update={
                    "state": target_state,
                    "return_to_confirmation": target_state != ConversationState.URGENCY,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=prompt_text,
                keyboard=markup,
                callback_answer_text="Editing",
            )

        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=invalid_step_input_prompt(lang),
            keyboard=confirmation_keyboard(lang),
            callback_answer_text="Invalid option",
        )

    async def _first_review(
        self,
        event: IncomingTelegramEvent,
        session: ConversationSession,
        *,
        callback_answer: str | None = None,
    ) -> tuple[OutgoingTelegramAction, ...]:
        """Show the finished draft and ask for proof unless a photo or video is already there.

        A place that names no area we know is asked about once before that.
        """
        lang = session.language or Language.EN
        if session.location is not None and await self._intake_service.needs_taluka(
            session.location, session.asked_fields
        ):
            assert_valid_transition(session.state, ConversationState.LOCATION)
            await self._store.save(
                session.model_copy(
                    update={
                        "state": ConversationState.LOCATION,
                        "pending_clarification_field": TALUKA_FIELD,
                        "asked_fields": (*session.asked_fields, TALUKA_FIELD),
                    }
                )
            )
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=build_clarification_question(field=TALUKA_FIELD, language=lang),
                    callback_answer_text=callback_answer,
                ),
            )
        review = self._build_review_action(event.chat_id, session, callback_answer=callback_answer)
        has_picture = any(
            proof.startswith(("Photo:", "Video:")) for proof in session.staged_proof_summaries
        )
        if self._proof_service is None or has_picture:
            return (review,)
        return (
            review,
            OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=proof_question_message(lang, sensitive=bool(session.ai_identity_hiding)),
            ),
        )

    def _build_review_action(
        self,
        chat_id: str,
        session: ConversationSession,
        *,
        callback_answer: str | None = None,
    ) -> OutgoingTelegramAction:
        lang = session.language or Language.EN
        if (
            session.category_label is None
            or session.description is None
            or session.location is None
            or session.urgency is None
        ):
            return OutgoingTelegramAction(
                chat_id=chat_id,
                text=idle_prompt(lang),
                callback_answer_text=callback_answer,
            )
        return OutgoingTelegramAction(
            chat_id=chat_id,
            text=review_card_message(
                language=lang,
                category_label=session.category_label,
                description=session.description,
                location=session.location,
                urgency=session.urgency,
                ai_summary=session.ai_summary,
                requires_human_review=bool(session.ai_requires_human_review),
                identity_hiding_required=bool(session.ai_identity_hiding),
                staged_proofs=session.staged_proof_summaries,
            ),
            keyboard=confirmation_keyboard(lang),
            callback_answer_text=callback_answer,
        )

    async def _step_clarification(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
        request_id: str | None = None,
    ) -> OutgoingTelegramAction | _PendingTelegramAITriage:
        if event.event_type == IncomingTelegramEventType.CALLBACK:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=invalid_step_input_prompt(lang),
                callback_answer_text="Text required",
            )
        if event.event_type != IncomingTelegramEventType.TEXT:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=unsupported_message_type_prompt(lang),
            )

        cleaned_answer = (event.text or "").strip()
        # While a triage runs the question is already answered, so more text is extra detail.
        pending_field = (
            session.pending_clarification_field if session.triage_token is None else None
        )
        if not cleaned_answer:
            err_code = "empty_location" if pending_field == "location" else "empty_description"
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=validation_feedback(
                    lang,
                    error_code=err_code,
                    min_length=1,
                    max_length=self._settings.complaint_description_max_length,
                ),
            )
        if len(cleaned_answer) > self._settings.complaint_description_max_length:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=validation_feedback(
                    lang,
                    error_code="description_too_long",
                    min_length=self._settings.complaint_description_min_length,
                    max_length=self._settings.complaint_description_max_length,
                ),
            )

        known_location = session.location
        if pending_field == "location":
            try:
                known_location = self._complaint_service.validate_location(cleaned_answer)
            except ValidationAppError as exc:
                return OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=validation_feedback(
                        lang,
                        error_code=exc.code,
                        min_length=self._settings.complaint_location_min_length,
                        max_length=self._settings.complaint_location_max_length,
                    ),
                )

        known_duration = (
            cleaned_answer
            if pending_field in {"reported_duration", "duration"}
            else session.reported_duration
        )

        base_text = session.description or session.original_message or ""
        if not base_text or base_text == cleaned_answer:
            combined_text = cleaned_answer
        else:
            # The citizen reads this text back, so nothing in another language is added to it.
            combined_text = f"{base_text}\n{cleaned_answer}"
            if len(combined_text) > self._settings.complaint_description_max_length:
                combined_text = combined_text[: self._settings.complaint_description_max_length]

        if self._ai_triage_service is None:
            return await self._fallback_to_manual_category(
                event,
                session=session,
                lang=lang,
                raw_message=combined_text,
                original_message=session.original_message or base_text,
                known_location=known_location,
            )

        asked = tuple(
            dict.fromkeys(
                f for f in (*session.asked_fields, session.pending_clarification_field) if f
            )
        )
        return _PendingTelegramAITriage(
            session_snapshot=session,
            raw_message=combined_text,
            known_location=known_location,
            known_duration=known_duration,
            asked_fields=asked,
            request_id=request_id,
            original_message=session.original_message or base_text,
        )

    async def _finalize_ai_triage_flow(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        result: AITriageResult | None,
        raw_message: str,
        known_location: str | None,
        known_duration: str | None,
        original_message: str,
    ) -> tuple[OutgoingTelegramAction, ...]:
        now = self._clock.now_utc()
        original_msg = session.original_message or original_message
        if result is None:
            return (
                await self._fallback_to_manual_category(
                    event,
                    session=session,
                    lang=session.language or Language.EN,
                    raw_message=raw_message,
                    original_message=original_msg,
                    known_location=known_location,
                ),
            )
        detected_lang = (
            session.language
            if session.language_chosen and session.language is not None
            else result.detected_language
        )

        if (
            result.status in {AIExecutionStatus.DISABLED, AIExecutionStatus.FALLBACK_TO_MANUAL}
            or result.fallback_to_manual
        ):
            return (
                await self._fallback_to_manual_category(
                    event,
                    session=session,
                    lang=detected_lang,
                    raw_message=raw_message,
                    original_message=original_msg,
                    known_location=known_location,
                ),
            )

        extracted = result.extraction
        if (
            extracted is not None
            and not extracted.is_grievance
            and not extracted.sensitive_content_detected
        ):
            return (await self._refuse_non_complaint(event, session=session, lang=detected_lang),)

        extracted_loc_text: str | None = known_location
        if extracted_loc_text is None and extracted is not None and extracted.location.is_usable():
            extracted_loc_text = extracted.location.formatted()

        valid_loc: str | None = None
        if extracted_loc_text is not None:
            try:
                valid_loc = self._complaint_service.validate_location(extracted_loc_text)
            except ValidationAppError:
                valid_loc = None

        extracted_dur = known_duration or (extracted.reported_duration if extracted else None)
        extracted_summary = extracted.summary if extracted else None
        extracted_missing = extracted.missing_information if extracted else ()

        if (
            result.status == AIExecutionStatus.NEEDS_CLARIFICATION
            and result.clarification is not None
        ):
            assert_valid_transition(session.state, ConversationState.CLARIFICATION)
            updated = session.model_copy(
                update={
                    "state": ConversationState.CLARIFICATION,
                    "intake_mode": "ai",
                    "language": detected_lang,
                    "description": raw_message,
                    "original_message": original_msg,
                    "ai_summary": extracted_summary,
                    "location": valid_loc,
                    "reported_duration": extracted_dur,
                    "missing_fields": extracted_missing,
                    "pending_clarification_field": result.clarification.field,
                    "clarification_count": result.clarification_count,
                    "asked_fields": tuple(
                        dict.fromkeys((*session.asked_fields, result.clarification.field))
                    ),
                    "return_to_confirmation": False,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=ai_clarification_prompt(
                        detected_lang,
                        build_clarification_question(
                            field=result.clarification.field, language=detected_lang
                        ),
                        # Read back once; repeating it on every question is tiring.
                        understood=(extracted_summary if result.clarification_count <= 1 else None),
                        sensitive=bool(
                            extracted is not None and extracted.sensitive_content_detected
                        ),
                    ),
                ),
            )

        try:
            valid_desc = self._complaint_service.validate_description(raw_message)
        except ValidationAppError as exc:
            updated = session.model_copy(
                update={
                    "state": ConversationState.DESCRIPTION,
                    "intake_mode": "manual",
                    "language": detected_lang,
                    "original_message": original_msg,
                    "pending_clarification_field": None,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=validation_feedback(
                        detected_lang,
                        error_code=exc.code,
                        min_length=self._settings.complaint_description_min_length,
                        max_length=self._settings.complaint_description_max_length,
                    ),
                ),
            )

        resolved_cat = None
        if (
            result.classification is not None
            and result.classification.validated_against_master_data
            and result.classification.category_code is not None
        ):
            resolved_cat = await self._complaint_service.resolve_category(
                result.classification.category_code
            )

        urgency_val = extracted.urgency if extracted else UrgencyLevel.NORMAL
        decision = result.policy_decision
        decision_id_str = str(decision.decision_id) if decision is not None else None
        req_human_review = bool(decision.requires_human_review) if decision is not None else True
        identity_hiding = bool(decision.identity_hiding_required) if decision is not None else False

        base_updates = {
            "intake_mode": "ai",
            "language": detected_lang,
            "description": valid_desc,
            "original_message": original_msg,
            "ai_summary": extracted_summary,
            "ai_decision_id": decision_id_str,
            "ai_requires_human_review": req_human_review,
            "ai_identity_hiding": identity_hiding,
            "missing_fields": extracted_missing,
            "pending_clarification_field": None,
            "clarification_count": result.clarification_count,
            "reported_duration": extracted_dur,
            "category_code": resolved_cat.code if resolved_cat is not None else None,
            "category_label": (
                resolved_cat.label_for(detected_lang) if resolved_cat is not None else None
            ),
            "location": valid_loc,
            "urgency": urgency_val,
            "return_to_confirmation": False,
            "updated_at": now,
        }

        if resolved_cat is None:
            assert_valid_transition(session.state, ConversationState.CATEGORY)
            updated = session.model_copy(
                update={**base_updates, "state": ConversationState.CATEGORY}
            )
            await self._store.save(updated)
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=category_prompt(detected_lang),
                    keyboard=category_keyboard(
                        await self._complaint_service.list_categories(),
                        detected_lang,
                    ),
                ),
            )

        if valid_loc is None:
            assert_valid_transition(session.state, ConversationState.LOCATION)
            updated = session.model_copy(
                update={**base_updates, "state": ConversationState.LOCATION}
            )
            await self._store.save(updated)
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=location_prompt(detected_lang),
                ),
            )

        assert_valid_transition(session.state, ConversationState.CONFIRMATION)
        updated = session.model_copy(
            update={**base_updates, "state": ConversationState.CONFIRMATION}
        )
        await self._store.save(updated)
        return await self._first_review(event, updated)

    async def _refuse_non_complaint(
        self, event: IncomingTelegramEvent, *, session: ConversationSession, lang: Language
    ) -> OutgoingTelegramAction:
        """Drop chat, spam and other text that reports no problem, and ask for a complaint."""
        now = self._clock.now_utc()
        cleared = session.clear_draft(now=now, next_state=ConversationState.IDLE)
        if session.language_chosen or session.staged_proof_summaries:
            # They began a complaint with /start or a photo, so only the text is dropped.
            cleared = cleared.model_copy(
                update={
                    "state": ConversationState.DESCRIPTION,
                    "intake_mode": "ai",
                    "language_chosen": session.language_chosen,
                    "staged_proof_summaries": session.staged_proof_summaries,
                    "submission_idempotency_key": session.submission_idempotency_key,
                }
            )
        await self._store.save(cleared)
        return OutgoingTelegramAction(chat_id=event.chat_id, text=not_a_complaint_message(lang))

    async def _fallback_to_manual_category(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession,
        lang: Language,
        raw_message: str,
        original_message: str | None = None,
        known_location: str | None = None,
    ) -> OutgoingTelegramAction:
        now = self._clock.now_utc()
        orig = original_message or raw_message
        try:
            valid_desc = self._complaint_service.validate_description(raw_message)
        except ValidationAppError as exc:
            updated = session.model_copy(
                update={
                    "state": ConversationState.DESCRIPTION,
                    "intake_mode": "manual",
                    "language": lang,
                    "original_message": orig,
                    "pending_clarification_field": None,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            notice = ai_fallback_manual_notice(lang)
            err_text = validation_feedback(
                lang,
                error_code=exc.code,
                min_length=self._settings.complaint_description_min_length,
                max_length=self._settings.complaint_description_max_length,
            )
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=f"{notice}\n\n{err_text}",
            )

        assert_valid_transition(session.state, ConversationState.CATEGORY)
        updated = session.model_copy(
            update={
                "state": ConversationState.CATEGORY,
                "intake_mode": "manual",
                "language": lang,
                "description": valid_desc,
                "ai_decision_id": None,
                "ai_summary": None,
                "original_message": orig,
                "location": known_location,
                "pending_clarification_field": None,
                "return_to_confirmation": False,
                "updated_at": now,
            }
        )
        await self._store.save(updated)
        notice = ai_fallback_manual_notice(lang)
        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=f"{notice}\n\n{category_prompt(lang)}",
            keyboard=category_keyboard(await self._complaint_service.list_categories(), lang),
        )

    @staticmethod
    def _open_question(session: ConversationSession, lang: Language) -> str | None:
        """Repeat what the citizen was being asked; None once the draft is ready to send."""
        if (
            session.state == ConversationState.CLARIFICATION
            or session.pending_clarification_field == TALUKA_FIELD
        ):
            return build_clarification_question(
                field=session.pending_clarification_field or "description", language=lang
            )
        if session.state == ConversationState.DESCRIPTION:
            return "" if session.description else None
        questions = {
            ConversationState.LANGUAGE_SELECTION: language_select_prompt,
            ConversationState.CATEGORY: category_prompt,
            ConversationState.LOCATION: location_prompt,
            ConversationState.URGENCY: urgency_prompt,
        }
        question = questions.get(session.state)
        return question(lang) if question else None

    async def _keyboard_for_state(
        self,
        state: ConversationState,
        lang: Language,
    ) -> KeyboardMarkupSpec | None:
        if state == ConversationState.LANGUAGE_SELECTION:
            return language_keyboard()
        if state == ConversationState.CATEGORY:
            return category_keyboard(await self._complaint_service.list_categories(), lang)
        if state == ConversationState.URGENCY:
            return urgency_keyboard(lang)
        if state == ConversationState.CONFIRMATION:
            return confirmation_keyboard(lang)
        return None

    async def _handle_proof_command(
        self,
        *,
        event: IncomingTelegramEvent,
        session: ConversationSession | None,
        lang: Language,
        now: datetime,
    ) -> OutgoingTelegramAction:
        arg = event.command_args.strip()
        if arg:
            candidate_id = arg.upper()
            if not is_valid_complaint_id(candidate_id):
                return OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=invalid_complaint_id_message(lang),
                )
            try:
                await self._complaint_service.get_status_for_channel_user(
                    complaint_id=candidate_id,
                    originating_channel=self._channel,
                    channel_user_ref=event.user_key,
                )
            except (NotFoundError, AuthorizationError):
                return OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=status_denied_or_not_found_message(lang),
                )
            updated = (
                session.model_copy(
                    update={"pending_proof_complaint_id": candidate_id, "updated_at": now}
                )
                if session is not None
                else ConversationSession(
                    user_key=event.user_key,
                    state=ConversationState.IDLE,
                    language=lang,
                    pending_proof_complaint_id=candidate_id,
                    created_at=now,
                    updated_at=now,
                )
            )
            await self._store.save(updated)
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=proof_ready_prompt(lang, candidate_id),
            )

        if session is not None and session.state in ACTIVE_DRAFT_STATES:
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=proof_ready_prompt(lang, None),
            )
        if session is not None and session.completed_complaint_id:
            updated = session.model_copy(
                update={
                    "pending_proof_complaint_id": session.completed_complaint_id,
                    "updated_at": now,
                }
            )
            await self._store.save(updated)
            return OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=proof_ready_prompt(lang, session.completed_complaint_id),
            )
        return OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=proof_ready_prompt(lang, None),
        )

    async def _handle_media_event(
        self,
        event: IncomingTelegramEvent,
        *,
        session: ConversationSession | None,
        lang: Language,
        now: datetime,
        request_id: str | None,
    ) -> tuple[OutgoingTelegramAction, ...] | _PendingTelegramAITriage:
        media = event.media
        if media is None or self._proof_service is None:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=unsupported_message_type_prompt(lang),
                ),
            )

        caption_text = (media.caption or "").strip()
        spoken_or_caption = (media.pre_transcribed_text or caption_text).strip()
        id_match = _COMPLAINT_ID_IN_TEXT_RE.search(caption_text)
        explicit_cid = id_match.group(1).upper() if id_match else None
        target_cid = explicit_cid or (
            session.pending_proof_complaint_id if session is not None else None
        )
        if (
            target_cid is None
            and session is not None
            and session.state == ConversationState.COMPLETED
            and session.completed_complaint_id is not None
            and len(spoken_or_caption) < self._settings.complaint_description_min_length
        ):
            target_cid = session.completed_complaint_id

        # 1. Attach proof directly onto an existing owned complaint
        if target_cid is not None and (
            session is None or session.state not in ACTIVE_DRAFT_STATES or explicit_cid is not None
        ):
            try:
                saved = await self._proof_service.upload_proof_for_channel_user(
                    complaint_id=target_cid,
                    originating_channel=self._channel,
                    channel_user_ref=event.user_key,
                    payload=media.payload,
                    filename=media.filename,
                    content_type=media.content_type,
                    declared_kind=media.media_kind,
                    external_file_id=media.external_file_id,
                    caption=caption_text or None,
                    pre_transcribed_text=media.pre_transcribed_text,
                    pre_transcribed_language=media.pre_transcribed_language,
                    request_id=request_id,
                )
            except (NotFoundError, AuthorizationError):
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=status_denied_or_not_found_message(lang),
                    ),
                )
            except (ValidationAppError, ConflictError) as exc:
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=proof_upload_error_message(lang, exc.message),
                    ),
                )
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=proof_attached_to_complaint_message(
                        lang,
                        complaint_id=target_cid,
                        media_kind=saved.media_kind,
                        summary=saved.decoded_analysis.summary,
                        transcript=saved.decoded_analysis.transcript,
                    ),
                ),
            )

        # 2. Stage proof onto an active draft (or start a fresh draft from idle)
        is_active = session is not None and session.state in ACTIVE_DRAFT_STATES
        base_session = (
            session
            if (is_active and session is not None)
            else ConversationSession(
                user_key=event.user_key,
                state=ConversationState.DESCRIPTION,
                intake_mode="ai" if self._ai_can_talk() else "manual",
                language=session.language if session else None,
                submission_idempotency_key=uuid4().hex,
                created_at=now,
                updated_at=now,
            )
        )
        sub_key = base_session.submission_idempotency_key or uuid4().hex
        draft_key = build_draft_proof_key(self._channel, event.user_key, sub_key)
        try:
            staged = await self._proof_service.stage_draft_proof(
                draft_session_key=draft_key,
                originating_channel=self._channel,
                uploader_ref=event.user_key,
                payload=media.payload,
                filename=media.filename,
                content_type=media.content_type,
                declared_kind=media.media_kind,
                external_file_id=media.external_file_id,
                caption=caption_text or None,
                draft_description=base_session.description,
                draft_category=base_session.category_label,
                draft_location=base_session.location,
                language_hint=base_session.language,
                pre_transcribed_text=media.pre_transcribed_text,
                pre_transcribed_language=media.pre_transcribed_language,
            )
        except (ValidationAppError, ConflictError) as exc:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=proof_upload_error_message(lang, exc.message),
                ),
            )

        all_staged = await self._proof_service.list_draft_proofs(draft_key)
        summaries = tuple(
            f"{p.media_kind.capitalize()}: "
            f"{shorten(p.decoded_analysis.summary, width=100, placeholder='...')}"
            for p in all_staged
        )
        updated_session = base_session.model_copy(
            update={
                "submission_idempotency_key": sub_key,
                "staged_proof_summaries": summaries,
                "updated_at": now,
            }
        )

        # If caption or speech provides complaint text during DESCRIPTION / CLARIFICATION / new
        # draft, advance the intake flow automatically with the proof already staged.
        can_advance_with_text = (
            len(spoken_or_caption) >= self._settings.complaint_description_min_length
            and updated_session.state
            in {
                ConversationState.DESCRIPTION,
                ConversationState.CLARIFICATION,
                ConversationState.LANGUAGE_SELECTION,
            }
        ) or (
            # A short spoken reply such as a place name answers the question that was asked.
            bool((media.pre_transcribed_text or "").strip())
            and updated_session.state
            in {ConversationState.CLARIFICATION, ConversationState.LOCATION}
        )
        if can_advance_with_text:
            if updated_session.state == ConversationState.LANGUAGE_SELECTION:
                updated_session = updated_session.model_copy(
                    update={"state": ConversationState.DESCRIPTION, "language": lang}
                )
            await self._store.save(updated_session)
            proof_notice = OutgoingTelegramAction(
                chat_id=event.chat_id,
                text=proof_attached_to_draft_message(
                    lang,
                    media_kind=staged.media_kind,
                    summary=staged.decoded_analysis.summary,
                    count=len(all_staged),
                    max_count=MAX_INCIDENT_PROOFS_PER_COMPLAINT,
                    follow_up="",
                ),
            )
            text_event = IncomingTelegramEvent(
                user_key=event.user_key,
                chat_id=event.chat_id,
                event_type=IncomingTelegramEventType.TEXT,
                text=spoken_or_caption,
            )
            step_res = await self._handle_active_step(
                text_event,
                session=updated_session,
                lang=lang,
                request_id=request_id,
            )
            if isinstance(step_res, _PendingTelegramAITriage):
                # Pure voice notes already receive voice_heard_message in adapter.py.
                extra_lead = () if media.pre_transcribed_text else (proof_notice,)
                return _PendingTelegramAITriage(
                    session_snapshot=step_res.session_snapshot,
                    raw_message=step_res.raw_message,
                    known_location=step_res.known_location,
                    known_duration=step_res.known_duration,
                    asked_fields=step_res.asked_fields,
                    request_id=step_res.request_id,
                    original_message=step_res.original_message,
                    leading_actions=extra_lead,
                )
            if media.pre_transcribed_text:
                return step_res
            return (proof_notice, *step_res)

        await self._store.save(updated_session)
        needs_desc = (
            updated_session.state == ConversationState.DESCRIPTION
            and not updated_session.description
        )
        notice_action = OutgoingTelegramAction(
            chat_id=event.chat_id,
            text=proof_attached_to_draft_message(
                lang,
                media_kind=staged.media_kind,
                summary=staged.decoded_analysis.summary,
                count=len(all_staged),
                max_count=MAX_INCIDENT_PROOFS_PER_COMPLAINT,
                needs_description=needs_desc,
                follow_up=self._open_question(updated_session, lang),
            ),
            keyboard=(
                None
                if updated_session.state == ConversationState.CONFIRMATION
                else await self._keyboard_for_state(updated_session.state, lang)
            ),
        )
        if (
            updated_session.state == ConversationState.CONFIRMATION
            and updated_session.is_ready_for_confirmation()
        ):
            return (notice_action, self._build_review_action(event.chat_id, updated_session))
        return (notice_action,)
