"""Phone call conversation flow. Each webhook advances one stored session and returns TwiML."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from app.ai.models import AIExecutionStatus, AITriageResult
from app.ai.prompts.clarification import build_clarification_question
from app.channels.intake_service import TALUKA_FIELD, UnifiedChannelIntakeService
from app.channels.telegram.conversation import (
    ConversationSession,
    ConversationState,
    ConversationStore,
    assert_valid_transition,
)
from app.channels.telegram.messages import STATUS_LABELS
from app.channels.voice import messages, twiml
from app.channels.whatsapp.templates import parse_language_input
from app.core.config import Settings
from app.core.errors import ValidationAppError
from app.core.logging import APP_LOGGER_NAME
from app.interfaces.clock import Clock
from app.models.enums import Channel, Language, UrgencyLevel
from app.notifications.service import UnifiedNotificationService

_voice_logger = logging.getLogger(f"{APP_LOGGER_NAME}.voice.handler")

MAX_TURNS = 12
MAX_MISSES = 3
MAX_WAITS = 5
STATUS_LIMIT = 3
READ_BACK_CHARS = 300
SESSION_IDLE_LIMIT = timedelta(minutes=30)

_E164 = re.compile(r"\+([1-9]\d{7,14})")
# Carriers can send a hidden caller as the keypad spelling of
# ANONYMOUS, RESTRICTED, or UNAVAILABLE. Those are not real numbers.
_WITHHELD_NUMBERS = frozenset({"266696687", "7378742833", "86282452253"})


def caller_number(raw_from: str) -> str | None:
    """Return the caller's digits without the plus sign, or None when the number is hidden."""
    match = _E164.fullmatch(raw_from.strip())
    if match is None or match.group(1) in _WITHHELD_NUMBERS:
        return None
    return match.group(1)


@dataclass(frozen=True, slots=True)
class CallTurn:
    """One caller response posted by the telephony provider."""

    call_sid: str
    raw_from: str
    digits: str = ""
    speech: str = ""
    number: int = 0
    misses: int = 0
    request_id: str | None = None

    @property
    def owner_ref(self) -> str:
        """Complaint owner. Hidden callers never share one identity."""
        return caller_number(self.raw_from) or f"anonymous:{self.call_sid}"


class VoiceCallHandler:
    """Runs the phone conversation on top of the shared channel intake service."""

    def __init__(
        self,
        *,
        intake_service: UnifiedChannelIntakeService,
        conversation_store: ConversationStore,
        notification_service: UnifiedNotificationService,
        clock: Clock,
        settings: Settings,
        triage_wait_seconds: float = 8.0,
        poll_seconds: float = 0.25,
    ) -> None:
        self._intake = intake_service
        self._store = conversation_store
        self._notifications = notification_service
        self._clock = clock
        self._settings = settings
        self._triage_wait = triage_wait_seconds
        self._poll = poll_seconds
        # asyncio keeps only weak references to tasks.
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self, turn: CallTurn) -> str:
        """Greet the caller and ask for a language."""
        now = self._clock.now_utc()
        # Every call has its own session, so callers who hang up would leave drafts behind.
        await self._store.delete_idle(before=now - SESSION_IDLE_LIMIT)
        session = ConversationSession(
            user_key=turn.call_sid,
            state=ConversationState.LANGUAGE_SELECTION,
            submission_idempotency_key=f"voice:{turn.call_sid}",
            created_at=now,
            updated_at=now,
        )
        await self._store.save(session)
        return await self._prompt(session, turn)

    async def respond(self, turn: CallTurn) -> str:
        """Advance the call by one caller response."""
        async with self._store.user_lock(turn.call_sid):
            session = await self._store.get(turn.call_sid)
            outcome = (
                None
                if session is None or session.pending_triage_token
                else await self._advance(session, turn)
            )
        if session is None:
            return await self.start(turn)
        if isinstance(outcome, str):
            return outcome
        if outcome is not None:
            # Started outside the lock: a new task copies the current database transaction.
            task = asyncio.create_task(self._run_triage(outcome, turn))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        return await self._await_triage(turn, waits=0)

    async def resume(self, turn: CallTurn, *, waits: int) -> str:
        """Continue a call that is waiting for AI triage."""
        if waits >= MAX_WAITS:
            async with self._store.user_lock(turn.call_sid):
                session = await self._store.get(turn.call_sid)
                if session is not None and session.pending_triage_token:
                    await self._store.save(await self._apply_triage(session, None))
        return await self._await_triage(turn, waits=waits)

    async def _await_triage(self, turn: CallTurn, *, waits: int) -> str:
        # Reads the stored session, so any backend process can answer the next webhook.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._triage_wait
        while True:
            session = await self._store.get(turn.call_sid)
            if session is None:
                return await self.start(turn)
            if not session.pending_triage_token:
                return await self._prompt(session, turn)
            if loop.time() >= deadline:
                language = session.language or Language.EN
                return twiml.hold(
                    [(language, messages.ONE_MOMENT[language])],
                    next_url=self._url("wait", n=turn.number, w=waits + 1),
                )
            await asyncio.sleep(self._poll)

    async def _advance(
        self, session: ConversationSession, turn: CallTurn
    ) -> str | ConversationSession:
        """Return TwiML, or a saved session whose triage must now run."""
        state = session.state
        language = session.language
        if state == ConversationState.LANGUAGE_SELECTION or language is None:
            chosen = parse_language_input(turn.digits)
            if chosen is None:
                return await self._miss(session, turn)
            return await self._move(
                session, turn, ConversationState.DESCRIPTION, {"language": chosen}
            )

        if state == ConversationState.COMPLETED and session.completed_complaint_id:
            return self._finished(session.completed_complaint_id, language, turn)

        speech = " ".join(turn.speech.split())

        if state == ConversationState.DESCRIPTION:
            if turn.digits == "2":
                return await self._prompt(session, turn, lead=await self._status(language, turn))
            try:
                text = self._intake.validate_description(self._clip(speech))
            except ValidationAppError:
                return await self._miss(session, turn)
            return await self._begin_triage(
                session, {"description": text, "original_message": text}
            )

        if state == ConversationState.CLARIFICATION:
            field = session.pending_clarification_field
            known: dict[str, object] = {}
            try:
                if field == "location":
                    known["location"] = self._intake.validate_location(speech)
                elif not speech:
                    return await self._miss(session, turn)
            except ValidationAppError:
                return await self._miss(session, turn)
            if field == "reported_duration":
                known["reported_duration"] = speech[:128]
            if field == "category":
                known["original_message"] = self._clip(f"{session.original_message} {speech}")
            known["description"] = self._clip(
                f"{session.description}\nClarification ({field or 'detail'}): {speech}"
            )
            return await self._begin_triage(session, known)

        if state == ConversationState.LOCATION:
            if session.location and session.pending_clarification_field == TALUKA_FIELD:
                # The taluka only helps, so silence here never ends the call.
                location = self._intake.add_taluka(session.location, speech)
            else:
                try:
                    location = self._intake.validate_location(speech)
                except ValidationAppError:
                    return await self._miss(session, turn)
            target, changes = await self._after_location(session, location)
            return await self._move(session, turn, target, changes)

        if state == ConversationState.CONFIRMATION:
            if turn.digits == "1":
                return await self._submit(session, turn)
            if turn.digits == "2":
                assert_valid_transition(state, ConversationState.DESCRIPTION)
                fresh = session.clear_draft(
                    now=self._clock.now_utc(), next_state=ConversationState.DESCRIPTION
                ).model_copy(
                    update={"submission_idempotency_key": session.submission_idempotency_key}
                )
                await self._store.save(fresh)
                return await self._prompt(fresh, turn)
            if turn.digits == "3":
                return await self._end(session, messages.CANCELLED[language])
            return await self._miss(session, turn)

        return await self._prompt(session, turn)

    def _clip(self, text: str) -> str:
        return text[: self._settings.complaint_description_max_length]

    async def _move(
        self,
        session: ConversationSession,
        turn: CallTurn,
        target: ConversationState,
        changes: dict[str, object],
    ) -> str:
        assert_valid_transition(session.state, target)
        updated = session.model_copy(
            update={**changes, "state": target, "updated_at": self._clock.now_utc()}
        )
        await self._store.save(updated)
        return await self._prompt(updated, turn)

    async def _begin_triage(
        self, session: ConversationSession, changes: dict[str, object]
    ) -> ConversationSession:
        pending = session.model_copy(
            update={
                **changes,
                "pending_triage_token": uuid4().hex,
                "updated_at": self._clock.now_utc(),
            }
        )
        await self._store.save(pending)
        return pending

    async def _run_triage(self, session: ConversationSession, turn: CallTurn) -> None:
        """Run AI triage without holding the lock, then store the outcome if still wanted."""
        field = session.pending_clarification_field
        try:
            result = await self._intake.run_channel_ai_triage(
                channel=Channel.VOICE,
                user_key=turn.owner_ref,
                message=session.description or "",
                language_hint=session.language,
                known_location=session.location,
                known_duration=session.reported_duration,
                clarification_count=session.clarification_count,
                asked_fields=(field,) if field else (),
                request_id=turn.request_id,
            )
        except Exception as exc:
            _voice_logger.warning(
                "Voice AI triage failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            result = None
        try:
            async with self._store.user_lock(turn.call_sid):
                latest = await self._store.get(turn.call_sid)
                if (
                    latest is not None
                    and latest.pending_triage_token == session.pending_triage_token
                ):
                    await self._store.save(await self._apply_triage(latest, result))
        except Exception:
            # The wait step stops waiting and uses the fallback category.
            _voice_logger.exception("Could not store voice triage outcome")

    async def _apply_triage(
        self, session: ConversationSession, result: AITriageResult | None
    ) -> ConversationSession:
        """Choose the next step from the triage result. None means AI gave no answer."""
        if result is not None and (
            result.fallback_to_manual
            or result.status in {AIExecutionStatus.DISABLED, AIExecutionStatus.FALLBACK_TO_MANUAL}
        ):
            result = None
        language = session.language or Language.EN
        extraction = result.extraction if result is not None else None
        decision = result.policy_decision if result is not None else None
        location = session.location or (extraction.location.formatted() if extraction else None)
        changes: dict[str, object] = {
            "pending_triage_token": None,
            "location": location,
            "updated_at": self._clock.now_utc(),
        }

        if (
            result is not None
            and result.status == AIExecutionStatus.NEEDS_CLARIFICATION
            and result.clarification is not None
        ):
            return self._to(
                session,
                ConversationState.CLARIFICATION,
                changes,
                pending_clarification_field=result.clarification.field,
                clarification_count=result.clarification_count,
            )

        category = None
        if (
            result is not None
            and result.classification is not None
            and result.classification.validated_against_master_data
            and result.classification.category_code
        ):
            category = await self._intake.resolve_category(result.classification.category_code)
        if category is None and result is not None and "category" not in session.missing_fields:
            return self._to(
                session,
                ConversationState.CLARIFICATION,
                changes,
                pending_clarification_field="category",
                missing_fields=(*session.missing_fields, "category"),
            )

        intake_mode = "ai" if category is not None else "manual"
        if category is None and self._settings.voice_fallback_category_code:
            category = await self._intake.resolve_category(
                self._settings.voice_fallback_category_code
            )
        if category is None:
            _voice_logger.error("VOICE_FALLBACK_CATEGORY_CODE is unset or not in master data")
            return self._to(session, ConversationState.CANCELLED, changes)

        target, asked = await self._after_location(session, location)
        return self._to(
            session,
            target,
            {**changes, **asked},
            intake_mode=intake_mode,
            category_code=category.code,
            category_label=category.label_for(language),
            urgency=extraction.urgency if extraction else UrgencyLevel.NORMAL,
            ai_summary=extraction.summary if extraction else None,
            ai_decision_id=str(decision.decision_id) if decision else None,
        )

    async def _after_location(
        self, session: ConversationSession, location: str | None
    ) -> tuple[ConversationState, dict[str, object]]:
        """Read the draft back, or first ask for a missing place or an unknown taluka."""
        changes: dict[str, object] = {"location": location, "pending_clarification_field": None}
        if not location:
            return ConversationState.LOCATION, changes
        if await self._intake.needs_taluka(location, session.asked_fields):
            return ConversationState.LOCATION, {
                **changes,
                "pending_clarification_field": TALUKA_FIELD,
                "asked_fields": (*session.asked_fields, TALUKA_FIELD),
            }
        return ConversationState.CONFIRMATION, changes

    @staticmethod
    def _to(
        session: ConversationSession,
        target: ConversationState,
        changes: dict[str, object],
        **more: object,
    ) -> ConversationSession:
        assert_valid_transition(session.state, target)
        return session.model_copy(update={**changes, **more, "state": target})

    async def _submit(self, session: ConversationSession, turn: CallTurn) -> str:
        if (
            session.language is None
            or session.category_code is None
            or session.description is None
            or session.location is None
            or session.urgency is None
        ):
            raise ValidationAppError("Voice draft is incomplete.", code="incomplete_draft")
        record = await self._intake.submit_confirmed_complaint(
            originating_channel=Channel.VOICE,
            channel_user_ref=turn.owner_ref,
            language=session.language,
            category_code=session.category_code,
            description=session.description,
            location=session.location,
            urgency=session.urgency,
            idempotency_key=session.submission_idempotency_key,
            ai_decision_id=session.ai_decision_id,
            ai_summary=session.ai_summary,
            original_message=session.original_message,
            request_id=turn.request_id,
        )
        await self._store.save(
            session.clear_draft(
                now=self._clock.now_utc(),
                next_state=ConversationState.COMPLETED,
                completed_complaint_id=record.complaint_id,
            )
        )
        return self._finished(record.complaint_id, session.language, turn)

    def _finished(self, complaint_id: str, language: Language, turn: CallTurn) -> str:
        sms_follows = (
            self._settings.is_sms_configured
            and self._settings.notifications_enabled
            and caller_number(turn.raw_from) is not None
        )
        text = messages.registered(language, complaint_id, sms_follows=sms_follows)
        return twiml.hang_up([(language, text)])

    async def _status(self, language: Language, turn: CallTurn) -> str:
        number = caller_number(turn.raw_from)
        if number is None:
            return messages.STATUS_NUMBER_HIDDEN[language]
        records = await self._intake.list_for_user(
            originating_channel=Channel.VOICE, channel_user_ref=number, limit=STATUS_LIMIT
        )
        if not records:
            return messages.STATUS_NONE[language]
        lines: list[str] = []
        for record in records:
            # Caller ID can be faked and phones are shared, so protected topics stay unsaid.
            protected = await self._notifications.is_complaint_sensitive(
                complaint_id=record.complaint_id, category_code=record.category_code
            )
            lines.append(
                messages.status_line(
                    language,
                    complaint_id=record.complaint_id,
                    category=None if protected else record.category_label,
                    status=STATUS_LABELS[language][record.status],
                )
            )
        return " ".join(lines)

    async def _miss(self, session: ConversationSession, turn: CallTurn) -> str:
        language = session.language or Language.EN
        misses = turn.misses + 1
        if misses >= MAX_MISSES:
            return await self._end(session, messages.GOODBYE[language])
        lead = messages.NOT_HEARD[language] if session.language else None
        return await self._prompt(session, turn, lead=lead, misses=misses)

    async def _end(self, session: ConversationSession, text: str) -> str:
        await self._store.delete(session.user_key)
        return twiml.hang_up([(session.language or Language.EN, text)])

    async def _prompt(
        self,
        session: ConversationSession,
        turn: CallTurn,
        *,
        lead: str | None = None,
        misses: int = 0,
    ) -> str:
        """Ask the question that belongs to the session's current state."""
        language = session.language or Language.EN
        if session.state == ConversationState.CANCELLED:
            return await self._end(session, messages.CANNOT_REGISTER[language])
        if turn.number >= MAX_TURNS:
            return await self._end(session, messages.GOODBYE[language])
        url = self._url("turn", n=turn.number + 1, m=misses)
        if session.state == ConversationState.LANGUAGE_SELECTION:
            return twiml.ask(messages.GREETING, action_url=url, listen_for="dtmf")

        listen_for: twiml.Listen = "speech"
        if session.state == ConversationState.CONFIRMATION:
            listen_for = "dtmf"
            text = messages.confirmation(
                language,
                category=session.category_label or "",
                location=session.location or "",
                words=(session.original_message or "")[:READ_BACK_CHARS],
                officer_will_sort=session.intake_mode == "manual",
            )
        elif session.state == ConversationState.LOCATION:
            text = (
                build_clarification_question(field=TALUKA_FIELD, language=language)
                if session.pending_clarification_field == TALUKA_FIELD
                else messages.ASK_LOCATION[language]
            )
        elif session.state == ConversationState.CLARIFICATION:
            field = session.pending_clarification_field or "description"
            if field == "category":
                text = messages.REPHRASE[language]
            elif field == "location":
                text = messages.ASK_LOCATION[language]
            else:
                text = build_clarification_question(field=field, language=language)
        else:
            listen_for = "dtmf speech"
            text = messages.DESCRIBE[language]
        lines = [(language, lead), (language, text)] if lead else [(language, text)]
        return twiml.ask(lines, action_url=url, listen_for=listen_for, language=language)

    def _url(self, step: str, **params: int) -> str:
        query = "&".join(f"{key}={value}" for key, value in params.items())
        base = self._settings.voice_public_base_url or ""
        return f"{base}{self._settings.api_v1_prefix}/channels/voice/{step}?{query}"
