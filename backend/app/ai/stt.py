"""Configurable speech-to-text providers with validation and secure temp file cleanup."""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any, ClassVar, Protocol

import httpx
from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError, ValidationAppError
from app.core.logging import APP_LOGGER_NAME
from app.models.enums import Language

_stt_logger = logging.getLogger(f"{APP_LOGGER_NAME}.stt")

WHISPER_REPOSITORY = "Systran/faster-whisper-small"
WHISPER_REVISION = "536b0662742c02347bc0e980a01041f333bce120"

# Names Whisper would otherwise spell by ear; a wrong place sends the crew to the wrong spot.
PLACE_NAMES = (
    "Nanded, Vazirabad, Shivaji Nagar, Taroda, CIDCO, Ardhapur, Bhokar, Biloli, Deglur, "
    "Dharmabad, Hadgaon, Himayatnagar, Kandhar, Kinwat, Loha, Mahur, Mudkhed, Mukhed, Naigaon, Umri"
)

ALLOWED_AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {
        "audio/ogg",
        "application/ogg",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/x-m4a",
        "audio/m4a",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/webm",
        "audio/flac",
        "audio/aac",
    }
)

ALLOWED_AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {".ogg", ".oga", ".mp3", ".mp4", ".m4a", ".wav", ".webm", ".flac", ".aac"}
)


class SpeechTranscriptionResult(BaseModel):
    """Normalized transcription response distinguishing mock vs real STT."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    transcript: str
    detected_language: Language | None = None
    provider_name: str
    is_mock: bool = False
    duration_seconds: float | None = None


def validate_audio_upload(
    *,
    filename: str | None,
    content_type: str | None,
    payload: bytes,
    duration_seconds: float | None,
    max_bytes: int,
    max_duration_seconds: int,
) -> tuple[str, str]:
    """Validate audio size, duration, extension, and MIME type."""
    if not payload:
        raise ValidationAppError(
            "Uploaded audio file is empty.",
            code="empty_audio",
        )
    if len(payload) > max_bytes:
        raise ValidationAppError(
            f"Audio file exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
            code="audio_too_large",
        )
    if duration_seconds is not None and duration_seconds > max_duration_seconds:
        raise ValidationAppError(
            f"Audio duration exceeds maximum allowed {max_duration_seconds} seconds.",
            code="audio_too_long",
        )

    clean_name = Path(filename or "voice.ogg").name
    ext = Path(clean_name).suffix.lower()
    mime = (content_type or "").split(";", 1)[0].strip().lower()

    mime_ok = bool(mime and mime in ALLOWED_AUDIO_MIME_TYPES)
    ext_ok = bool(ext and ext in ALLOWED_AUDIO_EXTENSIONS)
    if not mime_ok and not ext_ok:
        raise ValidationAppError(
            "Unsupported audio format. Allowed formats: OGG, MP3, WAV, M4A, WEBM, FLAC, AAC.",
            code="unsupported_audio_format",
        )
    safe_mime = mime if mime_ok else "audio/ogg"
    safe_name = clean_name if ext_ok else f"{clean_name}.ogg"
    return safe_name, safe_mime


class SpeechToTextProvider(Protocol):
    """Abstract STT provider interface."""

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language_hint: Language | None = None,
        duration_seconds: float | None = None,
    ) -> SpeechTranscriptionResult: ...


class MockSpeechToTextProvider:
    """Deterministic offline/dev/test STT provider with Nanded district civic samples."""

    _DEFAULT_SAMPLES: ClassVar[dict[Language, str]] = {
        Language.EN: (
            "Synthetic voice transcript: The main water supply pipeline near Vazirabad Chowk, "
            "Nanded has been leaking since morning and flooding the road."
        ),
        Language.HI: (
            "सिंथेटिक वॉइस ट्रांसक्रिप्ट: नांदेड़ के वजीराबाद चौक के पास मुख्य पानी की पाइपलाइन "
            "सुबह से लीक हो रही है और सड़क पर पानी भर गया है।"
        ),
        Language.MR: (
            "सिंथेटिक व्हॉइस ट्रान्सक्रिप्ट: नांदेडच्या वजीराबाद चौकाजवळ मुख्य पाणीपुरवठा "
            "पाईपलाईन सकाळपासून गळत आहे आणि रस्त्यावर पाणी साचले आहे."
        ),
    }

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language_hint: Language | None = None,
        duration_seconds: float | None = None,
    ) -> SpeechTranscriptionResult:
        del content_type
        suffix = Path(filename).suffix or ".ogg"
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="hf_stt_",
                suffix=suffix,
                delete=False,
            ) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            decoded = audio_bytes.decode("utf-8", errors="ignore").strip()
            if decoded.startswith("MOCK_TRANSCRIPT:"):
                transcript = decoded[len("MOCK_TRANSCRIPT:") :].strip()
                if not transcript:
                    raise ValidationAppError(
                        "Transcription produced an empty result.",
                        code="empty_transcript",
                    )
            else:
                lang = language_hint or Language.EN
                transcript = self._DEFAULT_SAMPLES.get(lang, self._DEFAULT_SAMPLES[Language.EN])
            return SpeechTranscriptionResult(
                transcript=transcript,
                detected_language=language_hint or Language.EN,
                provider_name="mock_stt",
                is_mock=True,
                duration_seconds=duration_seconds,
            )
        finally:
            if tmp_path is not None:
                with contextlib.suppress(OSError):
                    os.unlink(tmp_path)


class OpenAICompatibleSTTProvider:
    """OpenAI-compatible /audio/transcriptions client with temp file cleanup."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout = timeout_seconds

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language_hint: Language | None = None,
        duration_seconds: float | None = None,
    ) -> SpeechTranscriptionResult:
        suffix = Path(filename).suffix or ".ogg"
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="hf_stt_",
                suffix=suffix,
                delete=False,
            ) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            data: dict[str, str] = {"model": self._model}
            if language_hint is not None:
                data["language"] = language_hint.value

            with open(tmp_path, "rb") as audio_fh:
                files = {"file": (filename, audio_fh, content_type)}
                headers = {"Authorization": f"Bearer {self._api_key}"}
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(
                        f"{self._base_url}/audio/transcriptions",
                        headers=headers,
                        data=data,
                        files=files,
                    )
            if response.status_code >= 400:
                _stt_logger.warning(
                    "STT provider returned error status",
                    extra={"context": {"status_code": response.status_code}},
                )
                raise ServiceUnavailableError(
                    "Speech-to-text provider failed to transcribe audio.",
                    code="stt_provider_error",
                )
            payload = response.json()
            transcript = str(payload.get("text") or "").strip()
            if not transcript:
                raise ValidationAppError(
                    "Speech-to-text provider returned an empty transcript.",
                    code="empty_transcript",
                )
            return SpeechTranscriptionResult(
                transcript=transcript,
                detected_language=language_hint,
                provider_name="openai_stt",
                is_mock=False,
                duration_seconds=duration_seconds,
            )
        except (httpx.HTTPError, TimeoutError, OSError) as exc:
            raise ServiceUnavailableError(
                "Speech-to-text service is temporarily unavailable.",
                code="stt_unavailable",
            ) from exc
        finally:
            if tmp_path is not None:
                with contextlib.suppress(OSError):
                    os.unlink(tmp_path)


@lru_cache(maxsize=2)
def _load_whisper(model: str) -> Any:
    """Load a local Whisper model once per process, never downloading at request time."""
    from faster_whisper import WhisperModel  # type: ignore[import-untyped]

    return WhisperModel(
        WHISPER_REPOSITORY if model == "small" else model,
        device="cpu",
        compute_type="int8",
        local_files_only=True,
        revision=WHISPER_REVISION if model == "small" else None,
    )


class LocalWhisperSTTProvider:
    """Offline speech recognition on this machine's CPU; audio never leaves the server."""

    # One transcription at a time: Whisper and the language model share the same few cores.
    _slot: ClassVar[asyncio.Semaphore | None] = None

    def __init__(self, *, model: str, max_duration_seconds: int) -> None:
        self._model = model
        self._max_duration = max_duration_seconds

    def _transcribe_sync(
        self, audio_bytes: bytes, language_hint: Language | None
    ) -> tuple[str, str, float]:
        segments, info = _load_whisper(self._model).transcribe(
            io.BytesIO(audio_bytes),
            language=language_hint.value if language_hint else None,
            vad_filter=True,
            condition_on_previous_text=False,
            hotwords=PLACE_NAMES,
        )
        if info.duration > self._max_duration:
            raise ValidationAppError(
                f"Audio duration exceeds maximum allowed {self._max_duration} seconds.",
                code="audio_too_long",
            )
        return " ".join(s.text.strip() for s in segments).strip(), info.language, info.duration

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language_hint: Language | None = None,
        duration_seconds: float | None = None,
    ) -> SpeechTranscriptionResult:
        del filename, content_type, duration_seconds
        cls = type(self)
        if cls._slot is None:
            cls._slot = asyncio.Semaphore(1)
        try:
            async with cls._slot:
                text, spoken, duration = await asyncio.to_thread(
                    self._transcribe_sync, audio_bytes, language_hint
                )
        except ValidationAppError:
            raise
        except ImportError as exc:
            raise ServiceUnavailableError(
                "Local speech recognition is not installed.", code="stt_not_configured"
            ) from exc
        except Exception as exc:
            # Undecodable audio and a missing model both surface here from native code.
            _stt_logger.warning(
                "Local speech recognition failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            if type(exc).__module__.startswith("av") or isinstance(exc, IndexError):
                raise ValidationAppError(
                    "The audio file could not be decoded.", code="unsupported_audio_format"
                ) from exc
            raise ServiceUnavailableError(
                "Speech-to-text service is temporarily unavailable.", code="stt_unavailable"
            ) from exc
        if not text:
            raise ValidationAppError(
                "No speech was recognised in the recording.", code="empty_transcript"
            )
        return SpeechTranscriptionResult(
            transcript=text,
            detected_language=Language(spoken) if spoken in set(Language) else None,
            provider_name=f"local_whisper:{self._model}",
            is_mock=False,
            duration_seconds=round(duration, 2),
        )


class UnavailableSTTProvider:
    """Refuses honestly when speech recognition is off or not fully configured."""

    def __init__(self, code: str) -> None:
        self._code = code

    async def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language_hint: Language | None = None,
        duration_seconds: float | None = None,
    ) -> SpeechTranscriptionResult:
        del audio_bytes, filename, content_type, language_hint, duration_seconds
        raise ServiceUnavailableError("Speech-to-text is not available.", code=self._code)


def build_stt_provider(settings: Settings) -> SpeechToTextProvider:
    """Select the configured STT provider; canned text is only ever used when asked for by name."""
    if settings.stt_provider == "mock":
        return MockSpeechToTextProvider()
    if settings.stt_provider == "local_whisper":
        return LocalWhisperSTTProvider(
            model=settings.stt_local_model,
            max_duration_seconds=settings.stt_max_duration_seconds,
        )
    if (
        settings.stt_provider == "openai"
        and settings.stt_api_key is not None
        and settings.stt_api_key.get_secret_value().strip()
    ):
        return OpenAICompatibleSTTProvider(
            api_key=settings.stt_api_key.get_secret_value().strip(),
            base_url=settings.stt_base_url,
            model=settings.stt_model,
        )
    return UnavailableSTTProvider(
        "stt_disabled" if settings.stt_provider == "disabled" else "stt_not_configured"
    )
