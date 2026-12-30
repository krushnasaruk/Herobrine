"""python-telegram-bot adapter isolating Telegram SDK types and network transport.

Importing this module performs zero network calls, requires no bot token, and
does not start polling.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from pydantic import SecretStr
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import Application, ApplicationBuilder

from app.ai.stt import (
    ALLOWED_AUDIO_EXTENSIONS,
    ALLOWED_AUDIO_MIME_TYPES,
    SpeechToTextProvider,
    build_stt_provider,
    validate_audio_upload,
)
from app.channels.telegram.handlers import (
    IncomingTelegramEvent,
    IncomingTelegramEventType,
    IncomingTelegramMediaPayload,
    OutgoingTelegramAction,
    TelegramUpdateHandler,
)
from app.channels.telegram.keyboards import KeyboardMarkupSpec
from app.channels.telegram.messages import (
    proof_upload_error_message,
    voice_heard_message,
    voice_not_understood_message,
    voice_unavailable_message,
)
from app.core.config import Settings
from app.core.errors import ServiceUnavailableError, ValidationAppError
from app.core.logging import APP_LOGGER_NAME
from app.core.security import mask_identifier
from app.interfaces.clock import Clock
from app.interfaces.phase8 import WebhookEventRepository
from app.models.enums import Channel, Language, WebhookProcessingStatus
from app.models.incident_proofs import MAX_INCIDENT_PROOF_BYTES, ProofMediaKind
from app.models.phase8 import WebhookEventRecord

_adapter_logger = logging.getLogger(f"{APP_LOGGER_NAME}.telegram.adapter")


class TelegramReplySender(Protocol):
    """Protocol abstracting Telegram outbound message delivery for testability."""

    async def send_actions(
        self,
        actions: tuple[OutgoingTelegramAction, ...],
        *,
        callback_query_id: str | None = None,
    ) -> None:
        """Deliver outgoing Telegram actions to the Telegram Bot API."""
        ...


def to_telegram_markup(spec: KeyboardMarkupSpec | None) -> InlineKeyboardMarkup | None:
    """Convert library-neutral keyboard specs to python-telegram-bot InlineKeyboardMarkup."""
    if spec is None:
        return None
    rows = [
        [InlineKeyboardButton(text=btn.text, callback_data=btn.callback_data) for btn in row]
        for row in spec
    ]
    return InlineKeyboardMarkup(rows)


def normalize_ptb_update(update: Update) -> IncomingTelegramEvent | None:
    """Normalize a python-telegram-bot Update into an internal event.

    Note: Personal profile metadata (username, first_name, last_name) is
    intentionally omitted to avoid retaining unnecessary personal data.
    """
    user = update.effective_user
    chat = update.effective_chat
    if user is None or chat is None:
        return None

    user_key = str(user.id)
    chat_id = str(chat.id)

    if update.callback_query is not None:
        return IncomingTelegramEvent(
            user_key=user_key,
            chat_id=chat_id,
            event_type=IncomingTelegramEventType.CALLBACK,
            callback_data=update.callback_query.data,
        )

    message = update.effective_message
    if message is None:
        return None

    text = message.text
    if isinstance(text, str):
        stripped = text.strip()
        if stripped.startswith("/"):
            parts = stripped.split(maxsplit=1)
            raw_command = parts[0].lstrip("/").split("@", 1)[0].lower()
            args = parts[1].strip() if len(parts) > 1 else ""
            return IncomingTelegramEvent(
                user_key=user_key,
                chat_id=chat_id,
                event_type=IncomingTelegramEventType.COMMAND,
                command=raw_command,
                command_args=args,
                text=stripped,
            )
        return IncomingTelegramEvent(
            user_key=user_key,
            chat_id=chat_id,
            event_type=IncomingTelegramEventType.TEXT,
            text=text,
        )

    return IncomingTelegramEvent(
        user_key=user_key,
        chat_id=chat_id,
        event_type=IncomingTelegramEventType.UNSUPPORTED,
    )


class PTBBotReplySender:
    """Live Telegram Bot API sender supporting webhook Bot or polling Application."""

    def __init__(
        self,
        bot_or_app: Application[Any, Any, Any, Any, Any, Any] | Bot | None = None,
        *,
        bot_token: SecretStr | None = None,
    ) -> None:
        self._bot_or_app = bot_or_app
        self._bot_token = bot_token
        self._lazy_bot: Bot | None = None

    def _resolve_bot(self) -> Bot | None:
        if self._bot_or_app is not None:
            bot_attr = getattr(self._bot_or_app, "bot", self._bot_or_app)
            return bot_attr  # type: ignore[return-value]
        if self._lazy_bot is None and self._bot_token is not None:
            raw = self._bot_token.get_secret_value().strip()
            if raw:
                self._lazy_bot = Bot(token=raw)
        return self._lazy_bot

    async def send_actions(
        self,
        actions: tuple[OutgoingTelegramAction, ...],
        *,
        callback_query_id: str | None = None,
    ) -> None:
        bot = self._resolve_bot()
        if bot is None:
            return
        answered = False
        for action in actions:
            if callback_query_id is not None and not answered:
                answered = True
                try:
                    await bot.answer_callback_query(
                        callback_query_id=callback_query_id,
                        text=action.callback_answer_text,
                    )
                except (TelegramError, ValueError, OSError) as exc:
                    _adapter_logger.warning(
                        "Telegram callback acknowledgement failed safely",
                        extra={
                            "context": {
                                "chat_id_masked": mask_identifier(str(action.chat_id)),
                                "error_type": type(exc).__name__,
                            }
                        },
                    )
            try:
                await bot.send_message(
                    chat_id=int(action.chat_id),
                    text=action.text,
                    parse_mode=action.parse_mode,
                    reply_markup=to_telegram_markup(action.keyboard),
                )
            except (TelegramError, ValueError, OSError) as exc:
                _adapter_logger.warning(
                    "Telegram outbound action delivery failed safely",
                    extra={
                        "context": {
                            "chat_id_masked": mask_identifier(str(action.chat_id)),
                            "error_type": type(exc).__name__,
                        }
                    },
                )


class TelegramBotAdapter:
    """Replaceable adapter isolating python-telegram-bot behind hackfusion contracts."""

    def __init__(
        self,
        *,
        handler: TelegramUpdateHandler,
        bot_token: SecretStr | None = None,
        reply_sender: TelegramReplySender | None = None,
        settings: Settings | None = None,
        stt_provider: SpeechToTextProvider | None = None,
        event_repository: WebhookEventRepository | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._handler = handler
        self._bot_token = bot_token
        self._reply_sender = reply_sender
        self._settings = settings
        self._event_repository = event_repository
        self._clock = clock
        self._stt_provider = stt_provider or (
            build_stt_provider(settings) if settings is not None else None
        )

    def require_bot_token(self) -> str:
        """Validate bot token availability without logging or echoing secrets."""
        if self._bot_token is None or not self._bot_token.get_secret_value().strip():
            raise ValidationAppError(
                "TELEGRAM_BOT_TOKEN is missing. Configure TELEGRAM_BOT_TOKEN in .env "
                "before starting the Telegram bot.",
                code="telegram_token_missing",
            )
        return self._bot_token.get_secret_value().strip()

    async def _download_telegram_bytes(
        self,
        file_id: str,
        *,
        declared_size: int | None = None,
    ) -> bytes | None:
        if declared_size is not None and declared_size > MAX_INCIDENT_PROOF_BYTES:
            raise ValidationAppError(
                "Media file exceeds the 15 MB limit for incident proofs.",
                code="proof_too_large",
            )
        resolver = getattr(self._reply_sender, "_resolve_bot", None)
        bot = resolver() if callable(resolver) else None
        if bot is None:
            return None
        tg_file = await bot.get_file(file_id)
        downloaded = await tg_file.download_as_bytearray()
        raw = bytes(downloaded)
        if len(raw) > MAX_INCIDENT_PROOF_BYTES:
            raise ValidationAppError(
                "Media file exceeds the 15 MB limit for incident proofs.",
                code="proof_too_large",
            )
        return raw

    async def _maybe_resolve_media_or_voice(
        self,
        update: Update,
        event: IncomingTelegramEvent,
    ) -> tuple[IncomingTelegramEvent | OutgoingTelegramAction, str | None]:
        """Resolve Telegram photos, videos, audio files, and voice notes into events.

        Returns (resolved_event_or_error_action, spoken_transcript_for_echo).
        """
        if event.event_type != IncomingTelegramEventType.UNSUPPORTED:
            return event, None
        message = update.effective_message
        if message is None:
            return event, None

        caption = (message.caption or "").strip() or None

        # 1. Photo or Video or supported Document (image/video/audio)
        photo_list = getattr(message, "photo", None)
        video_obj = getattr(message, "video", None) or getattr(message, "video_note", None)
        doc_obj = getattr(message, "document", None)
        voice_obj = getattr(message, "voice", None)
        audio_obj = getattr(message, "audio", None)

        doc_kind: ProofMediaKind | None = None
        if doc_obj is not None:
            doc_mime = (getattr(doc_obj, "mime_type", None) or "").lower()
            doc_ext = Path(getattr(doc_obj, "file_name", None) or "").suffix.lower()
            if doc_mime in {"image/jpeg", "image/png", "image/webp"} or doc_ext in {
                ".jpg",
                ".jpeg",
                ".png",
                ".webp",
            }:
                doc_kind = "photo"
            elif doc_mime in {
                "video/mp4",
                "video/quicktime",
                "video/webm",
                "video/x-matroska",
                "video/3gpp",
            } or doc_ext in {".mp4", ".mov", ".webm", ".mkv", ".3gp"}:
                doc_kind = "video"
            elif doc_mime in ALLOWED_AUDIO_MIME_TYPES or doc_ext in ALLOWED_AUDIO_EXTENSIONS:
                doc_kind = "audio"

        if (photo_list or video_obj is not None or doc_kind in {"photo", "video"}) and (
            self._handler.has_proof_service
        ):
            if photo_list:
                best = photo_list[-1]
                kind: ProofMediaKind = "photo"
                file_id = best.file_id
                unique_id = getattr(best, "file_unique_id", None)
                fname = f"telegram_photo_{unique_id or 'img'}.jpg"
                ctype = "image/jpeg"
                fsize = getattr(best, "file_size", None)
                dur = None
            elif video_obj is not None:
                kind = "video"
                file_id = video_obj.file_id
                unique_id = getattr(video_obj, "file_unique_id", None)
                default_video_name = f"telegram_video_{unique_id or 'clip'}.mp4"
                fname = getattr(video_obj, "file_name", None) or default_video_name
                ctype = getattr(video_obj, "mime_type", None) or "video/mp4"
                fsize = getattr(video_obj, "file_size", None)
                raw_dur = getattr(video_obj, "duration", None)
                dur = float(raw_dur) if raw_dur is not None else None
            else:
                if doc_obj is None or doc_kind is None:
                    return event, None
                kind = doc_kind
                file_id = doc_obj.file_id
                unique_id = getattr(doc_obj, "file_unique_id", None)
                default_ext = ".jpg" if kind == "photo" else ".mp4"
                fname = getattr(doc_obj, "file_name", None) or f"telegram_{kind}{default_ext}"
                ctype = getattr(doc_obj, "mime_type", None) or (
                    "image/jpeg" if kind == "photo" else "video/mp4"
                )
                fsize = getattr(doc_obj, "file_size", None)
                dur = None

            try:
                raw_bytes = await self._download_telegram_bytes(file_id, declared_size=fsize)
            except ValidationAppError as exc:
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=proof_upload_error_message(Language.EN, exc.message),
                    ),
                    None,
                )
            except (TelegramError, OSError, ValueError) as exc:
                _adapter_logger.warning(
                    "Telegram visual media download failed",
                    extra={"context": {"error_type": type(exc).__name__}},
                )
                return (
                    OutgoingTelegramAction(
                        chat_id=event.chat_id,
                        text=proof_upload_error_message(
                            Language.EN, "Telegram file download failed. Please try again."
                        ),
                    ),
                    None,
                )
            if not raw_bytes:
                return event, None
            return (
                IncomingTelegramEvent(
                    user_key=event.user_key,
                    chat_id=event.chat_id,
                    event_type=IncomingTelegramEventType.MEDIA,
                    text=caption,
                    media=IncomingTelegramMediaPayload(
                        media_kind=kind,
                        external_file_id=unique_id,
                        filename=fname,
                        content_type=ctype,
                        payload=raw_bytes,
                        caption=caption,
                        duration_seconds=dur,
                    ),
                ),
                None,
            )

        # 2. Voice note or Audio file
        audio_media = voice_obj or audio_obj or (doc_obj if doc_kind == "audio" else None)
        if audio_media is None:
            return event, None

        in_proof_flow = bool(caption) or (
            self._handler.has_proof_service
            and (
                audio_obj is not None
                or doc_kind == "audio"
                or await self._handler.has_active_draft_or_proof_target(event.user_key)
            )
        )
        unavailable = OutgoingTelegramAction(
            chat_id=event.chat_id, text=voice_unavailable_message()
        )
        if not in_proof_flow and self._stt_provider is None:
            return unavailable, None

        mime_type = getattr(audio_media, "mime_type", None) or "audio/ogg"
        duration = getattr(audio_media, "duration", None)
        seconds = float(duration) if duration is not None else None
        filename = getattr(audio_media, "file_name", None) or "telegram_voice.ogg"
        unique_id = getattr(audio_media, "file_unique_id", None)
        fsize = getattr(audio_media, "file_size", None)

        try:
            downloaded_bytes = await self._download_telegram_bytes(
                audio_media.file_id, declared_size=fsize
            )
        except ValidationAppError as exc:
            return (
                OutgoingTelegramAction(
                    chat_id=event.chat_id,
                    text=proof_upload_error_message(Language.EN, exc.message),
                ),
                None,
            )
        except (TelegramError, OSError, ValueError) as exc:
            _adapter_logger.warning(
                "Telegram voice/audio download failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            return unavailable, None
        if downloaded_bytes is None:
            return unavailable, None

        max_bytes = self._settings.stt_max_file_bytes if self._settings else 10 * 1024 * 1024
        max_dur = self._settings.stt_max_duration_seconds if self._settings else 180
        spoken_text: str | None = None
        spoken_lang: Language | None = None

        if self._stt_provider is not None:
            try:
                safe_name, safe_mime = validate_audio_upload(
                    filename=filename,
                    content_type=mime_type,
                    payload=downloaded_bytes,
                    duration_seconds=seconds,
                    max_bytes=max_bytes,
                    max_duration_seconds=max_dur,
                )
                result = await self._stt_provider.transcribe(
                    audio_bytes=downloaded_bytes,
                    filename=safe_name,
                    content_type=safe_mime,
                    duration_seconds=seconds,
                )
                if not result.is_mock:
                    spoken_text = result.transcript
                    spoken_lang = result.detected_language
            except ValidationAppError:
                if not in_proof_flow:
                    return (
                        OutgoingTelegramAction(
                            chat_id=event.chat_id, text=voice_not_understood_message()
                        ),
                        None,
                    )
            except ServiceUnavailableError as exc:
                _adapter_logger.warning(
                    "Telegram voice transcription unavailable",
                    extra={"context": {"error_code": exc.code}},
                )
                if not in_proof_flow:
                    return unavailable, None

        if not in_proof_flow and not spoken_text:
            # Canned mock text is not what the citizen said, so idle voice intake refuses safely.
            return unavailable, None

        if self._handler.has_proof_service and downloaded_bytes:
            return (
                IncomingTelegramEvent(
                    user_key=event.user_key,
                    chat_id=event.chat_id,
                    event_type=IncomingTelegramEventType.MEDIA,
                    text=spoken_text or caption,
                    media=IncomingTelegramMediaPayload(
                        media_kind="audio",
                        external_file_id=unique_id,
                        filename=filename,
                        content_type=mime_type,
                        payload=downloaded_bytes,
                        caption=caption,
                        duration_seconds=seconds,
                        pre_transcribed_text=spoken_text,
                        pre_transcribed_language=spoken_lang,
                    ),
                ),
                spoken_text,
            )

        return (
            IncomingTelegramEvent(
                user_key=event.user_key,
                chat_id=event.chat_id,
                event_type=IncomingTelegramEventType.TEXT,
                text=spoken_text or "",
            ),
            spoken_text,
        )

    async def process_update(
        self,
        update: Update,
        *,
        request_id: str | None = None,
        deliver_replies: bool = True,
    ) -> tuple[OutgoingTelegramAction, ...]:
        """Normalize and process a Telegram Update, optionally delivering replies."""
        event = normalize_ptb_update(update)
        if event is None:
            return ()
        resolved, spoken_transcript = await self._maybe_resolve_media_or_voice(update, event)
        if isinstance(resolved, OutgoingTelegramAction):
            actions: tuple[OutgoingTelegramAction, ...] = (resolved,)
        else:
            actions = await self._handler.handle_event(
                resolved,
                request_id=request_id,
                on_progress=self._send_progress if deliver_replies else None,
            )
            if spoken_transcript:
                heard = OutgoingTelegramAction(
                    chat_id=resolved.chat_id, text=voice_heard_message(spoken_transcript)
                )
                actions = (heard, *actions)
        if deliver_replies and self._reply_sender is not None:
            cb_id = update.callback_query.id if update.callback_query else None
            await self._reply_sender.send_actions(actions, callback_query_id=cb_id)
        return actions

    async def _send_progress(self, action: OutgoingTelegramAction) -> None:
        if self._reply_sender is not None:
            await self._reply_sender.send_actions((action,))

    async def process_polled_update(self, update: Update) -> tuple[OutgoingTelegramAction, ...]:
        """Process a long-polling update once, sharing the webhook's deduplication record."""
        if self._event_repository is None or self._clock is None:
            return await self.process_update(update, deliver_replies=True)
        dedupe_id = f"tg:{update.update_id}"
        claimed = await self._event_repository.try_claim_event(
            WebhookEventRecord(
                channel=Channel.TELEGRAM,
                external_message_id=dedupe_id,
                event_kind="inbound_message",
                channel_user_key_masked="telegram_update",
                payload_hash=hashlib.sha256(update.to_json().encode("utf-8")).hexdigest(),
                processing_status=WebhookProcessingStatus.RECEIVED,
                received_at=self._clock.now_utc(),
            )
        )
        if not claimed:
            return ()
        status = WebhookProcessingStatus.FAILED
        error_code: str | None = "telegram_update_failed"
        try:
            actions = await self.process_update(update, deliver_replies=True)
            status, error_code = WebhookProcessingStatus.PROCESSED, None
            return actions
        finally:
            await self._event_repository.update_status(
                channel=Channel.TELEGRAM,
                external_message_id=dedupe_id,
                event_kind="inbound_message",
                status=status.value,
                error_code=error_code,
                processed_at=self._clock.now_utc(),
            )

    async def process_raw_payload(
        self,
        payload: Mapping[str, Any],
        *,
        request_id: str | None = None,
        deliver_replies: bool = False,
    ) -> tuple[OutgoingTelegramAction, ...]:
        """Parse raw Telegram webhook JSON via Update.de_json and process it."""
        try:
            update = Update.de_json(dict(payload), bot=None)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationAppError(
                "Invalid Telegram update payload.",
                code="invalid_telegram_update",
            ) from exc
        if update is None:
            raise ValidationAppError(
                "Invalid Telegram update payload.",
                code="invalid_telegram_update",
            )
        return await self.process_update(
            update,
            request_id=request_id,
            deliver_replies=deliver_replies,
        )

    def build_ptb_application(self) -> Application[Any, Any, Any, Any, Any, Any]:
        """Build a python-telegram-bot Application wired to this adapter's handlers."""
        from app.channels.telegram.router import register_ptb_handlers

        token = self.require_bot_token()
        # Concurrent, so one citizen's slow triage does not hold up everyone else. The per-user
        # lock in the conversation store still keeps each citizen's own updates in order.
        application = ApplicationBuilder().token(token).concurrent_updates(16).build()
        if self._reply_sender is None:
            self._reply_sender = PTBBotReplySender(application)
        register_ptb_handlers(application, self)
        return application

    def run_polling(self) -> None:
        """Start long polling (explicit developer CLI only; never auto-run in FastAPI)."""
        application = self.build_ptb_application()
        application.run_polling(drop_pending_updates=False)
