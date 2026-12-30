"""Channel notification transport adapters (In-App, Telegram, WhatsApp, SMS, Email stub)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4

from app.channels.telegram.keyboards import KeyboardMarkupSpec, solved_keyboard
from app.channels.voice.client import SmsTransport, SmsTransportError
from app.channels.whatsapp.client import (
    WhatsAppCloudTransport,
    WhatsAppTransportError,
)
from app.channels.whatsapp.templates import APPROVED_WHATSAPP_TEMPLATES, SIGN_IN_CODE_TEMPLATE
from app.models.enums import Language, NotificationChannel, NotificationEventType
from app.models.phase8 import NotificationRecord


@dataclass(frozen=True, slots=True)
class ChannelDeliveryOutcome:
    """Normalized delivery outcome returned by a channel notification sender."""

    accepted: bool
    provider_message_id: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    retryable: bool = False
    skipped: bool = False


class ExternalNotificationSender(Protocol):
    """Protocol for delivering a rendered notification over a specific channel."""

    channel: NotificationChannel

    async def send(self, record: NotificationRecord) -> ChannelDeliveryOutcome:
        """Attempt delivery of a single notification record."""
        ...


class InAppNotificationSender:
    """Durable in-app notification inbox delivery (always ready once persisted in DB)."""

    channel = NotificationChannel.IN_APP

    async def send(self, record: NotificationRecord) -> ChannelDeliveryOutcome:
        """Confirm in-app delivery immediately without external network I/O."""
        return ChannelDeliveryOutcome(
            accepted=True,
            provider_message_id=f"inapp.{record.notification_id}",
        )


TelegramDispatchCallable = Callable[[str, str], Awaitable[str | None]]
TelegramButtonsCallable = Callable[[str, str, KeyboardMarkupSpec], Awaitable[str | None]]


class TelegramNotificationSender:
    """Telegram outbound notification sender using injected Bot/mock callable."""

    channel = NotificationChannel.TELEGRAM

    def __init__(
        self,
        dispatcher: TelegramDispatchCallable | None = None,
        *,
        buttons_dispatcher: TelegramButtonsCallable | None = None,
    ) -> None:
        self._dispatcher = dispatcher
        self._buttons_dispatcher = buttons_dispatcher

    async def send(self, record: NotificationRecord) -> ChannelDeliveryOutcome:
        """Dispatch Telegram message cleanly via injected transport, or report unavailable."""
        if self._dispatcher is None:
            return ChannelDeliveryOutcome(
                accepted=False,
                skipped=True,
                error_code="telegram_outbound_not_configured",
                error_detail="Telegram outbound sender is not active in this runtime.",
                retryable=False,
            )
        try:
            if (
                self._buttons_dispatcher is not None
                and record.event_type is NotificationEventType.RESOLUTION_PROPOSED
                and record.complaint_id
            ):
                # The citizen answers right here instead of looking for the website.
                msg_id = await self._buttons_dispatcher(
                    record.recipient_user_ref,
                    record.body,
                    solved_keyboard(record.language, record.complaint_id),
                )
            else:
                msg_id = await self._dispatcher(record.recipient_user_ref, record.body)
            return ChannelDeliveryOutcome(
                accepted=True,
                provider_message_id=msg_id or f"tg.{uuid4().hex[:12]}",
            )
        except Exception as exc:
            return ChannelDeliveryOutcome(
                accepted=False,
                error_code="telegram_delivery_failed",
                error_detail=type(exc).__name__,
                retryable=True,
            )


class WhatsAppNotificationSender:
    """WhatsApp Cloud API notification sender preferring approved templates."""

    channel = NotificationChannel.WHATSAPP

    def __init__(self, transport: WhatsAppCloudTransport | None = None) -> None:
        self._transport = transport

    async def send(self, record: NotificationRecord) -> ChannelDeliveryOutcome:
        """Dispatch approved WhatsApp template via configured Cloud API or mock transport."""
        if self._transport is None:
            return ChannelDeliveryOutcome(
                accepted=False,
                skipped=True,
                error_code="whatsapp_transport_not_configured",
                error_detail="WhatsApp outbound transport is not configured.",
                retryable=False,
            )
        tmpl_name = str(record.metadata.get("whatsapp_template_name") or "grievance_status_update")
        lang_codes = APPROVED_WHATSAPP_TEMPLATES.get(
            tmpl_name,
            {Language.EN: "en_US", Language.HI: "hi", Language.MR: "mr"},
        )
        lang_code = lang_codes.get(record.language, "en_US")
        raw_params = record.metadata.get("whatsapp_params")
        params = (
            tuple(str(p) for p in raw_params)
            if isinstance(raw_params, list | tuple)
            else (record.complaint_id or "update", record.delivery_status.value)
        )
        is_sign_in_code = tmpl_name == SIGN_IN_CODE_TEMPLATE
        try:
            try:
                result = await self._transport.send_template(
                    to_wa_id=record.recipient_user_ref,
                    template_name=tmpl_name,
                    language_code=lang_code,
                    body_parameters=params,
                    copy_code=params[0] if is_sign_in_code else None,
                )
            except WhatsAppTransportError as exc:
                # Meta approves code templates only for verified businesses.
                # shortcut: plain text arrives only within 24 hours of the citizen's last message;
                # remove this once the template is approved.
                if not is_sign_in_code or exc.error_code != "whatsapp_provider_4xx":
                    raise
                result = await self._transport.send_text(
                    to_wa_id=record.recipient_user_ref, text=record.body
                )
            return ChannelDeliveryOutcome(
                accepted=result.accepted,
                provider_message_id=result.provider_message_id,
            )
        except WhatsAppTransportError as exc:
            return ChannelDeliveryOutcome(
                accepted=False,
                error_code=exc.error_code,
                error_detail=str(exc),
                retryable=exc.retryable,
            )


class EmailNotificationSender:
    """Interface stub for future institutional SMTP/API email notifications."""

    channel = NotificationChannel.EMAIL

    async def send(self, record: NotificationRecord) -> ChannelDeliveryOutcome:
        """Report explicitly that external Email transport is not configured yet."""
        _ = record
        return ChannelDeliveryOutcome(
            accepted=False,
            skipped=True,
            error_code="email_provider_not_configured",
            error_detail="External email provider is reserved for deployment configuration.",
            retryable=False,
        )


class SMSNotificationSender:
    """SMS sender for people who reported by phone."""

    channel = NotificationChannel.SMS

    def __init__(self, transport: SmsTransport | None = None) -> None:
        self._transport = transport

    async def send(self, record: NotificationRecord) -> ChannelDeliveryOutcome:
        """Send the title and complaint ID only, because phones are often shared."""
        if self._transport is None:
            return ChannelDeliveryOutcome(
                accepted=False,
                skipped=True,
                error_code="sms_provider_not_configured",
                error_detail="External SMS gateway is reserved for deployment configuration.",
                retryable=False,
            )
        if not record.recipient_user_ref.isdigit():
            return ChannelDeliveryOutcome(
                accepted=False,
                skipped=True,
                error_code="sms_recipient_not_a_number",
                error_detail="The recipient has no phone number.",
                retryable=False,
            )
        is_sign_in_code = record.template_key == "citizen_verification_challenge"
        try:
            message_id = await self._transport.send_sms(
                to_number=f"+{record.recipient_user_ref}",
                body=record.body if is_sign_in_code else f"TakrarSetu: {record.subject}",
            )
        except SmsTransportError as exc:
            return ChannelDeliveryOutcome(
                accepted=False,
                error_code=exc.error_code,
                error_detail=str(exc),
                retryable=exc.retryable,
            )
        return ChannelDeliveryOutcome(accepted=True, provider_message_id=message_id)
