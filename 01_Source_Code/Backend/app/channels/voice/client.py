"""Twilio SMS transport used for complaint IDs, status updates, and sign-in codes."""

from __future__ import annotations

import logging
from typing import Protocol

import httpx
from pydantic import SecretStr

from app.core.logging import APP_LOGGER_NAME
from app.core.security import mask_phone

_sms_logger = logging.getLogger(f"{APP_LOGGER_NAME}.voice.sms")


class SmsTransportError(RuntimeError):
    """Normalized outbound SMS failure without exposing credentials."""

    def __init__(self, message: str, *, error_code: str, retryable: bool) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.retryable = retryable


class SmsTransport(Protocol):
    """Protocol abstracting an SMS gateway."""

    async def send_sms(self, *, to_number: str, body: str) -> str:
        """Send one SMS to an E.164 number and return the provider message ID."""
        ...


class TwilioSmsTransport:
    """Twilio Messages API client. The notification worker owns retries."""

    def __init__(
        self,
        *,
        account_sid: str,
        auth_token: SecretStr,
        from_number: str,
        timeout_seconds: float = 5.0,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._account_sid = account_sid
        self._auth_token = auth_token
        self._from_number = from_number
        self._timeout = timeout_seconds
        self._http_transport = http_transport

    async def send_sms(self, *, to_number: str, body: str) -> str:
        """Post one message to Twilio, mapping failures to SmsTransportError."""
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self._account_sid}/Messages.json"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._http_transport
            ) as client:
                response = await client.post(
                    url,
                    auth=(self._account_sid, self._auth_token.get_secret_value()),
                    data={"To": to_number, "From": self._from_number, "Body": body},
                )
        except httpx.HTTPError as exc:
            raise SmsTransportError(
                "Unable to reach the SMS provider.",
                error_code="sms_network_error",
                retryable=True,
            ) from exc
        if response.status_code >= 400:
            _sms_logger.warning(
                "SMS provider rejected message",
                extra={
                    "context": {
                        "to_masked": mask_phone(to_number),
                        "status_code": response.status_code,
                    }
                },
            )
            retryable = response.status_code == 429 or response.status_code >= 500
            raise SmsTransportError(
                "The SMS provider did not accept the message.",
                error_code="sms_provider_unavailable" if retryable else "sms_provider_rejected",
                retryable=retryable,
            )
        return str(response.json()["sid"])
