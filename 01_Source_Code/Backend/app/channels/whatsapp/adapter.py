"""Adapter connecting WhatsAppUpdateHandler and WhatsAppCloudTransport."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from app.channels.whatsapp.client import (
    WhatsAppCloudTransport,
    WhatsAppTransportError,
)
from app.channels.whatsapp.handlers import (
    OutgoingWhatsAppAction,
    WhatsAppUpdateHandler,
    WhatsAppWebhookProcessSummary,
)
from app.channels.whatsapp.templates import render_whatsapp_reply
from app.core.logging import APP_LOGGER_NAME
from app.core.security import mask_phone

_wa_adapter_logger = logging.getLogger(f"{APP_LOGGER_NAME}.whatsapp.adapter")


class WhatsAppCloudAdapter:
    """High-level adapter driving inbound webhook processing and safe outbound sends."""

    def __init__(
        self,
        *,
        handler: WhatsAppUpdateHandler,
        transport: WhatsAppCloudTransport | None = None,
    ) -> None:
        self._handler = handler
        self._transport = transport

    async def process_webhook(
        self,
        payload: Mapping[str, Any],
        *,
        request_id: str | None = None,
        deliver_replies: bool = True,
        signed_sender: bool = False,
    ) -> WhatsAppWebhookProcessSummary:
        """Process inbound webhook payload and dispatch replies via configured transport."""
        summary = await self._handler.process_webhook_payload(
            payload,
            request_id=request_id,
            signed_sender=signed_sender,
            on_progress=self._deliver if deliver_replies else None,
        )
        if deliver_replies:
            for action in summary.actions:
                await self._deliver(action)
        return summary

    async def _deliver(self, action: OutgoingWhatsAppAction) -> None:
        if self._transport is None:
            return
        try:
            for part in render_whatsapp_reply(action.text, action.keyboard):
                if isinstance(part, str):
                    await self._transport.send_text(to_wa_id=action.to_wa_id, text=part)
                else:
                    await self._transport.send_interactive(
                        to_wa_id=action.to_wa_id, interactive=part
                    )
        except WhatsAppTransportError as exc:
            _wa_adapter_logger.warning(
                "Failed outbound WhatsApp reply",
                extra={
                    "context": {
                        "to_masked": mask_phone(action.to_wa_id),
                        "error_code": exc.error_code,
                    }
                },
            )
