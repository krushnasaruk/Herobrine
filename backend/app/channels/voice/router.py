"""Signed Twilio voice webhooks. Valid calls always get TwiML back, even on failure."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from urllib.parse import parse_qsl

from fastapi import APIRouter, Header, Request
from fastapi.responses import Response

from app.api.dependencies import get_container
from app.channels.voice import messages, twiml
from app.channels.voice.handlers import CallTurn, VoiceCallHandler
from app.core.errors import AuthenticationError, ServiceUnavailableError, ValidationAppError
from app.core.logging import APP_LOGGER_NAME, request_id_var
from app.core.security import verify_twilio_signature

_voice_router_logger = logging.getLogger(f"{APP_LOGGER_NAME}.voice.router")

MAX_BODY_BYTES = 65_536


async def _verified_form(request: Request, signature: str | None) -> dict[str, str]:
    """Return the posted fields after checking that Twilio signed them."""
    container = get_container(request)
    settings = container.settings
    if (
        not settings.is_voice_configured
        or settings.twilio_auth_token is None
        or settings.voice_public_base_url is None
    ):
        raise ServiceUnavailableError(
            "Voice channel is not configured.", code="voice_channel_disabled"
        )
    raw_body = b""
    async for chunk in request.stream():
        raw_body += chunk
        if len(raw_body) > MAX_BODY_BYTES:
            raise ValidationAppError(
                "Voice webhook payload is too large.", code="webhook_payload_too_large"
            )
    fields = parse_qsl(raw_body.decode("utf-8", errors="replace"), keep_blank_values=True)
    # A proxy hides the address Twilio called, so rebuild it from configuration.
    url = f"{settings.voice_public_base_url}{request.url.path}"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    if not verify_twilio_signature(
        url=url,
        fields=fields,
        signature_header=signature,
        auth_token=settings.twilio_auth_token.get_secret_value(),
    ):
        container.ops_tracker.record_webhook_failure("invalid_twilio_signature")
        raise AuthenticationError(
            "Invalid Twilio webhook signature.", code="invalid_twilio_signature"
        )
    return dict(fields)


async def _reply(
    request: Request,
    signature: str | None,
    step: Callable[[VoiceCallHandler, CallTurn], Awaitable[str]],
    *,
    number: int = 0,
    misses: int = 0,
) -> Response:
    form = await _verified_form(request, signature)
    container = get_container(request)
    try:
        turn = CallTurn(
            call_sid=form["CallSid"],
            raw_from=form.get("From", ""),
            digits=form.get("Digits", ""),
            speech=form.get("SpeechResult", ""),
            number=number,
            misses=misses,
            request_id=getattr(request.state, "request_id", None) or request_id_var.get(),
        )
        body = await step(container.voice_handler, turn)
    except Exception as exc:
        # An HTTP error would make Twilio play its own English message.
        container.ops_tracker.record_webhook_failure("voice_call_processing_failed")
        _voice_router_logger.exception(
            "Voice webhook failed", extra={"context": {"error_type": type(exc).__name__}}
        )
        body = twiml.hang_up(messages.ERROR)
    return Response(content=body, media_type="application/xml")


def build_voice_webhook_router() -> APIRouter:
    """Build the incoming call, caller response, and AI wait webhooks."""
    router = APIRouter(prefix="/channels/voice", tags=["voice"])

    @router.post("/incoming")
    async def receive_call(
        request: Request, x_twilio_signature: str | None = Header(default=None)
    ) -> Response:
        return await _reply(request, x_twilio_signature, lambda h, t: h.start(t))

    @router.post("/turn")
    async def receive_turn(
        request: Request,
        n: int = 1,
        m: int = 0,
        x_twilio_signature: str | None = Header(default=None),
    ) -> Response:
        return await _reply(
            request, x_twilio_signature, lambda h, t: h.respond(t), number=n, misses=m
        )

    @router.post("/wait")
    async def continue_waiting(
        request: Request,
        n: int = 1,
        w: int = 0,
        x_twilio_signature: str | None = Header(default=None),
    ) -> Response:
        return await _reply(
            request, x_twilio_signature, lambda h, t: h.resume(t, waits=w), number=n
        )

    return router
