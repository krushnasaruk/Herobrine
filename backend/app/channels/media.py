"""Turning downloaded chat media into conversation events, shared by Telegram and WhatsApp."""

from __future__ import annotations

import logging
from pathlib import Path

from app.ai.stt import (
    ALLOWED_AUDIO_EXTENSIONS,
    ALLOWED_AUDIO_MIME_TYPES,
    SpeechToTextProvider,
    validate_audio_upload,
)
from app.channels.telegram.handlers import (
    IncomingTelegramEvent,
    IncomingTelegramEventType,
    IncomingTelegramMediaPayload,
    OutgoingTelegramAction,
)
from app.channels.telegram.messages import voice_not_understood_message, voice_unavailable_message
from app.core.config import Settings
from app.core.errors import ServiceUnavailableError, ValidationAppError
from app.core.logging import APP_LOGGER_NAME
from app.models.enums import Language
from app.models.incident_proofs import ProofMediaKind

_media_logger = logging.getLogger(f"{APP_LOGGER_NAME}.channels.media")

_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}
_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
_VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm", "video/x-matroska", "video/3gpp"}
_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".3gp"}


def document_proof_kind(mime_type: str | None, filename: str | None) -> ProofMediaKind | None:
    """Return which kind of proof a file sent as a document is, or None if it is not one."""
    mime = (mime_type or "").lower()
    extension = Path(filename or "").suffix.lower()
    if mime in _PHOTO_TYPES or extension in _PHOTO_EXTENSIONS:
        return "photo"
    if mime in _VIDEO_TYPES or extension in _VIDEO_EXTENSIONS:
        return "video"
    if mime in ALLOWED_AUDIO_MIME_TYPES or extension in ALLOWED_AUDIO_EXTENSIONS:
        return "audio"
    return None


async def resolve_audio_event(
    event: IncomingTelegramEvent,
    *,
    payload: bytes,
    filename: str,
    content_type: str,
    caption: str | None,
    duration_seconds: float | None,
    external_file_id: str | None,
    in_proof_flow: bool,
    has_proof_service: bool,
    stt_provider: SpeechToTextProvider | None,
    settings: Settings | None,
) -> tuple[IncomingTelegramEvent | OutgoingTelegramAction, str | None]:
    """Transcribe a recording; return the event or an error reply, and the words that were heard."""
    unavailable = OutgoingTelegramAction(chat_id=event.chat_id, text=voice_unavailable_message())
    spoken_text: str | None = None
    spoken_lang: Language | None = None

    if stt_provider is not None:
        try:
            safe_name, safe_mime = validate_audio_upload(
                filename=filename,
                content_type=content_type,
                payload=payload,
                duration_seconds=duration_seconds,
                max_bytes=settings.stt_max_file_bytes if settings else 10 * 1024 * 1024,
                max_duration_seconds=settings.stt_max_duration_seconds if settings else 180,
            )
            result = await stt_provider.transcribe(
                audio_bytes=payload,
                filename=safe_name,
                content_type=safe_mime,
                duration_seconds=duration_seconds,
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
            _media_logger.warning(
                "Voice transcription unavailable",
                extra={"context": {"error_code": exc.code}},
            )
            if not in_proof_flow:
                return unavailable, None

    if not in_proof_flow and not spoken_text:
        # Canned mock text is not what the citizen said, so idle voice intake refuses safely.
        return unavailable, None

    if has_proof_service and payload:
        return (
            event.model_copy(
                update={
                    "event_type": IncomingTelegramEventType.MEDIA,
                    "text": spoken_text or caption,
                    "media": IncomingTelegramMediaPayload(
                        media_kind="audio",
                        external_file_id=external_file_id,
                        filename=filename,
                        content_type=content_type,
                        payload=payload,
                        caption=caption,
                        duration_seconds=duration_seconds,
                        pre_transcribed_text=spoken_text,
                        pre_transcribed_language=spoken_lang,
                    ),
                }
            ),
            spoken_text,
        )

    return (
        event.model_copy(
            update={"event_type": IncomingTelegramEventType.TEXT, "text": spoken_text or ""}
        ),
        spoken_text,
    )
