"""WhatsApp Business Cloud API HTTP transport and test doubles with bounded retry handling."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, Protocol
from urllib.parse import quote
from uuid import uuid4

import httpx
from pydantic import SecretStr

from app.core.logging import APP_LOGGER_NAME
from app.core.security import mask_phone

_wa_client_logger = logging.getLogger(f"{APP_LOGGER_NAME}.whatsapp.client")


class WhatsAppTransportError(RuntimeError):
    """Normalized outbound WhatsApp Cloud API delivery failure without exposing tokens."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "whatsapp_delivery_failed",
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.status_code = status_code
        self.retryable = retryable


class WhatsAppRateLimitError(WhatsAppTransportError):
    """Raised when Meta Graph API throttles outbound WhatsApp requests (HTTP 429)."""

    def __init__(self, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(
            "WhatsApp Cloud API rate limit encountered.",
            error_code="whatsapp_rate_limited",
            status_code=429,
            retryable=True,
        )
        self.retry_after_seconds = retry_after_seconds


class WhatsAppMediaTooLargeError(WhatsAppTransportError):
    """Raised when a file is larger than the caller accepts."""

    def __init__(self) -> None:
        super().__init__("The file is too large.", error_code="whatsapp_media_too_large")


def _recipient(user_ref: str) -> dict[str, str]:
    """Address a phone number, or the ID that Meta gives for people who hide their number."""
    ref = user_ref.strip()
    return {"to": ref} if ref.lstrip("+").isdigit() else {"recipient": ref}


def _meta_error_code(response: httpx.Response) -> int | None:
    """Read Meta's own error number, which says what to fix. The text can hold personal data."""
    try:
        error = response.json()["error"]
        return int(error["code"]) if isinstance(error, Mapping) else None
    except (ValueError, KeyError, TypeError):
        return None


@dataclass(frozen=True, slots=True)
class WhatsAppSendResult:
    """Normalized provider response returned after outbound message acceptance."""

    provider_message_id: str
    accepted: bool
    status_code: int = 200
    payload: dict[str, Any] | None = None


class WhatsAppCloudTransport(Protocol):
    """Protocol abstracting Meta WhatsApp Business Cloud API transport."""

    async def send_text(
        self,
        *,
        to_wa_id: str,
        text: str,
    ) -> WhatsAppSendResult:
        """Send a plain text customer-service reply to a WhatsApp user."""
        ...

    async def send_template(
        self,
        *,
        to_wa_id: str,
        template_name: str,
        language_code: str,
        body_parameters: tuple[str, ...],
        copy_code: str | None = None,
    ) -> WhatsAppSendResult:
        """Send an approved template; `copy_code` fills the button of a sign-in code template."""
        ...

    async def send_interactive(
        self,
        *,
        to_wa_id: str,
        interactive: dict[str, Any],
    ) -> WhatsAppSendResult:
        """Send a message with reply buttons or a list."""
        ...

    async def download_media(self, media_id: str, *, max_bytes: int) -> bytes:
        """Download a file that a citizen sent."""
        ...


@dataclass(frozen=True, slots=True)
class RecordedWhatsAppOutbound:
    """Captured outbound WhatsApp payload used in MockWhatsAppTransport assertions."""

    kind: str
    to_wa_id: str
    text: str | None
    template_name: str | None
    language_code: str | None
    body_parameters: tuple[str, ...]
    provider_message_id: str
    interactive: dict[str, Any] | None = None
    copy_code: str | None = None


class MockWhatsAppTransport:
    """Credential-free mock WhatsApp transport recording outbound calls without network I/O."""

    def __init__(self, *, fail_next_attempts: int = 0, always_fail: bool = False) -> None:
        self.media: dict[str, bytes] = {}
        self._sent: list[RecordedWhatsAppOutbound] = []
        self._fail_remaining = fail_next_attempts
        self._always_fail = always_fail

    @property
    def sent_messages(self) -> tuple[RecordedWhatsAppOutbound, ...]:
        """Return immutable snapshot of recorded mock deliveries."""
        return tuple(self._sent)

    async def send_text(
        self,
        *,
        to_wa_id: str,
        text: str,
    ) -> WhatsAppSendResult:
        """Record a mock text message send or raise configured simulated errors."""
        if self._always_fail or self._fail_remaining > 0:
            if self._fail_remaining > 0:
                self._fail_remaining -= 1
            raise WhatsAppRateLimitError(retry_after_seconds=0.0)
        msg_id = f"wamid.mock.{uuid4().hex[:16]}"
        self._sent.append(
            RecordedWhatsAppOutbound(
                kind="text",
                to_wa_id=to_wa_id,
                text=text,
                template_name=None,
                language_code=None,
                body_parameters=(),
                provider_message_id=msg_id,
            )
        )
        return WhatsAppSendResult(provider_message_id=msg_id, accepted=True, status_code=200)

    async def send_template(
        self,
        *,
        to_wa_id: str,
        template_name: str,
        language_code: str,
        body_parameters: tuple[str, ...],
        copy_code: str | None = None,
    ) -> WhatsAppSendResult:
        """Record a mock approved template message send."""
        if self._always_fail or self._fail_remaining > 0:
            if self._fail_remaining > 0:
                self._fail_remaining -= 1
            raise WhatsAppTransportError(
                "Simulated WhatsApp Cloud API outage.",
                error_code="whatsapp_provider_5xx",
                status_code=503,
                retryable=True,
            )
        msg_id = f"wamid.tmpl.{uuid4().hex[:16]}"
        self._sent.append(
            RecordedWhatsAppOutbound(
                kind="template",
                to_wa_id=to_wa_id,
                text=None,
                template_name=template_name,
                language_code=language_code,
                body_parameters=body_parameters,
                provider_message_id=msg_id,
                copy_code=copy_code,
            )
        )
        return WhatsAppSendResult(provider_message_id=msg_id, accepted=True, status_code=200)

    async def send_interactive(
        self,
        *,
        to_wa_id: str,
        interactive: dict[str, Any],
    ) -> WhatsAppSendResult:
        """Record a mock message with buttons or a list."""
        result = await self.send_text(to_wa_id=to_wa_id, text=interactive["body"]["text"])
        self._sent[-1] = replace(self._sent[-1], kind="interactive", interactive=interactive)
        return result

    async def download_media(self, media_id: str, *, max_bytes: int) -> bytes:
        """Return a file that a test stored in `media`."""
        if media_id not in self.media:
            raise WhatsAppTransportError("Unknown media.", error_code="whatsapp_media_unavailable")
        return self.media[media_id]


class HttpxWhatsAppTransport:
    """Official Meta WhatsApp Business Cloud API transport with retry and secret hygiene."""

    def __init__(
        self,
        *,
        access_token: SecretStr | None,
        phone_number_id: str | None,
        api_version: str = "v27.0",
        base_url: str = "https://graph.facebook.com",
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ) -> None:
        self._access_token = access_token
        self._phone_number_id = (phone_number_id or "").strip()
        self._api_version = api_version.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max_retries

    async def send_text(
        self,
        *,
        to_wa_id: str,
        text: str,
    ) -> WhatsAppSendResult:
        """Post a Cloud API text message payload."""
        body: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            **_recipient(to_wa_id),
            "type": "text",
            "text": {"preview_url": False, "body": text},
        }
        return await self._post_with_retry(to_wa_id=to_wa_id, payload=body)

    async def send_template(
        self,
        *,
        to_wa_id: str,
        template_name: str,
        language_code: str,
        body_parameters: tuple[str, ...],
        copy_code: str | None = None,
    ) -> WhatsAppSendResult:
        """Post a Cloud API approved template message payload."""
        components: list[dict[str, Any]] = []
        if body_parameters:
            components.append(
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": p} for p in body_parameters],
                }
            )
        if copy_code is not None:
            components.append(
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": copy_code}],
                }
            )
        body: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            **_recipient(to_wa_id),
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": components,
            },
        }
        return await self._post_with_retry(to_wa_id=to_wa_id, payload=body)

    async def send_interactive(
        self,
        *,
        to_wa_id: str,
        interactive: dict[str, Any],
    ) -> WhatsAppSendResult:
        """Post a Cloud API message with reply buttons or a list."""
        body: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            **_recipient(to_wa_id),
            "type": "interactive",
            "interactive": interactive,
        }
        return await self._post_with_retry(to_wa_id=to_wa_id, payload=body)

    async def download_media(self, media_id: str, *, max_bytes: int) -> bytes:
        """Ask Meta for the short-lived address of a file, then download it with a size limit."""
        failed = WhatsAppTransportError(
            "Unable to download the WhatsApp media file.",
            error_code="whatsapp_media_unavailable",
            retryable=True,
        )
        if self._access_token is None:
            raise failed
        headers = {"Authorization": f"Bearer {self._access_token.get_secret_value().strip()}"}
        lookup = f"{self._base_url}/{self._api_version}/{quote(media_id, safe='')}"
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                found = await client.get(lookup, headers=headers)
                found.raise_for_status()
                url = str(found.json()["url"])
                if not url.startswith("https://"):
                    raise failed
                content = bytearray()
                async with client.stream("GET", url, headers=headers) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        content += chunk
                        if len(content) > max_bytes:
                            raise WhatsAppMediaTooLargeError
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            _wa_client_logger.warning(
                "WhatsApp media download failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            raise failed from exc
        return bytes(content)

    async def _post_with_retry(
        self,
        *,
        to_wa_id: str,
        payload: dict[str, Any],
    ) -> WhatsAppSendResult:
        if self._access_token is None or not self._access_token.get_secret_value().strip():
            raise WhatsAppTransportError(
                "WHATSAPP_ACCESS_TOKEN is not configured.",
                error_code="whatsapp_token_missing",
                retryable=False,
            )
        if not self._phone_number_id:
            raise WhatsAppTransportError(
                "WHATSAPP_PHONE_NUMBER_ID is not configured.",
                error_code="whatsapp_phone_id_missing",
                retryable=False,
            )

        url = f"{self._base_url}/{self._api_version}/{self._phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self._access_token.get_secret_value().strip()}",
            "Content-Type": "application/json",
        }
        masked_to = mask_phone(to_wa_id)

        attempt = 0
        while True:
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(url, headers=headers, json=payload)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt < self._max_retries:
                    attempt += 1
                    await asyncio.sleep(min(0.25 * attempt, 1.0))
                    continue
                _wa_client_logger.warning(
                    "WhatsApp transport error",
                    extra={"context": {"to_masked": masked_to, "error_type": type(exc).__name__}},
                )
                raise WhatsAppTransportError(
                    "Unable to reach WhatsApp Cloud API.",
                    error_code="whatsapp_network_error",
                    retryable=True,
                ) from exc

            if response.status_code == 429:
                retry_after_raw = response.headers.get("Retry-After")
                retry_after = (
                    float(retry_after_raw)
                    if retry_after_raw and retry_after_raw.replace(".", "", 1).isdigit()
                    else 0.5
                )
                if attempt < self._max_retries:
                    attempt += 1
                    await asyncio.sleep(min(retry_after, 2.0))
                    continue
                raise WhatsAppRateLimitError(retry_after_seconds=retry_after)

            if response.status_code >= 500:
                if attempt < self._max_retries:
                    attempt += 1
                    await asyncio.sleep(min(0.25 * attempt, 1.0))
                    continue
                raise WhatsAppTransportError(
                    "WhatsApp Cloud API returned a server error.",
                    error_code="whatsapp_provider_5xx",
                    status_code=response.status_code,
                    retryable=True,
                )

            if response.status_code >= 400:
                _wa_client_logger.warning(
                    "WhatsApp rejected a message",
                    extra={
                        "context": {
                            "to_masked": masked_to,
                            "status_code": response.status_code,
                            "meta_error_code": _meta_error_code(response),
                        }
                    },
                )
                raise WhatsAppTransportError(
                    "WhatsApp Cloud API rejected the outbound payload.",
                    error_code="whatsapp_provider_4xx",
                    status_code=response.status_code,
                    retryable=False,
                )

            parsed: dict[str, Any] = {}
            try:
                data = response.json()
                if isinstance(data, dict):
                    parsed = data
            except ValueError:
                parsed = {}

            messages = parsed.get("messages")
            msg_id = (
                str(messages[0]["id"])
                if isinstance(messages, list) and messages and isinstance(messages[0], dict)
                else f"wamid.accepted.{uuid4().hex[:12]}"
            )
            return WhatsAppSendResult(
                provider_message_id=msg_id,
                accepted=True,
                status_code=response.status_code,
                payload=parsed,
            )
