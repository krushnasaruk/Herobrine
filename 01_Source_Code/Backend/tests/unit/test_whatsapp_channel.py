"""WhatsApp uses the Telegram conversation: buttons, typed replies, media and sign-in codes."""

from __future__ import annotations

import io
import json
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from itertools import count
from typing import Any

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr

from app.api.container import ServiceContainer, build_default_container
from app.channels.base import NormalizedMessageKind
from app.channels.telegram.keyboards import KeyboardButtonSpec
from app.channels.whatsapp.client import (
    HttpxWhatsAppTransport,
    MockWhatsAppTransport,
    WhatsAppMediaTooLargeError,
    WhatsAppTransportError,
)
from app.channels.whatsapp.handlers import parse_whatsapp_webhook_payload
from app.channels.whatsapp.templates import SIGN_IN_CODE_TEMPLATE, render_whatsapp_reply
from app.core.config import Settings
from app.models.enums import Channel, NotificationChannel

pytestmark = pytest.mark.unit

CITIZEN = "919876543210"
_ids = count(1)


def _payload(*messages: dict[str, Any]) -> dict[str, Any]:
    stamp = str(int(datetime.now(UTC).timestamp()))
    full = [
        {"from": CITIZEN, "id": f"wamid.{next(_ids)}", "timestamp": stamp, **message}
        for message in messages
    ]
    value = {"metadata": {"phone_number_id": "1"}, "messages": full}
    return {"entry": [{"changes": [{"field": "messages", "value": value}]}]}


def _text(body: str) -> dict[str, Any]:
    return {"type": "text", "text": {"body": body}}


def _tap(button_id: str) -> dict[str, Any]:
    reply = {"id": button_id, "title": "x"}
    return {"type": "interactive", "interactive": {"button_reply": reply}}


@pytest.fixture
async def chat() -> AsyncIterator[tuple[ServiceContainer, MockWhatsAppTransport]]:
    container = build_default_container(
        Settings.for_testing(
            persistence_backend="memory", ai_provider="mock", embedding_provider="mock"
        )
    )
    assert isinstance(container.whatsapp_transport, MockWhatsAppTransport)
    yield container, container.whatsapp_transport
    await container.aclose()


async def _send(container: ServiceContainer, *messages: dict[str, Any]) -> None:
    for message in messages:
        summary = await container.whatsapp_adapter.process_webhook(_payload(message))
        assert summary.failed_events == 0


async def _complaints(container: ServiceContainer) -> list[Any]:
    return list(
        await container.complaint_service.list_for_channel_user(
            originating_channel=Channel.WHATSAPP, channel_user_ref=CITIZEN
        )
    )


async def test_buttons_take_a_complaint_from_hello_to_sent(
    chat: tuple[ServiceContainer, MockWhatsAppTransport],
) -> None:
    container, transport = chat
    await _send(container, _text("Hello"))
    welcome = transport.sent_messages[-1].interactive
    assert welcome is not None
    ids = [button["reply"]["id"] for button in welcome["action"]["buttons"]]
    assert ids == ["lang:en", "lang:hi", "lang:mr"]

    await _send(container, _tap("lang:en"))
    category = (await container.complaint_service.list_categories())[0]
    session = await container.whatsapp_conversation_store.get(CITIZEN)
    assert session is not None
    await container.whatsapp_conversation_store.save(
        session.model_copy(update={"intake_mode": "manual"})
    )
    await _send(
        container,
        _text("The street light near the bus stand has been broken for a week."),
        _tap(f"cat:{category.code}"),
        _text("Bus stand, Shivaji Nagar"),
        _tap("urg:high"),
    )
    assert await _complaints(container) == []

    # The edit list has six rows. A typed "1" means its first row, never "send it".
    await _send(container, _tap("action:edit"), _text("1"))
    assert await _complaints(container) == []

    await _send(container, _text("Yes"))
    [record] = await _complaints(container)
    assert record.complaint_id in (transport.sent_messages[-1].text or "")
    assert not any("<b>" in (m.text or "") for m in transport.sent_messages)

    # A second tap on the old button does not send it twice.
    await _send(container, _tap("action:confirm"))
    assert len(await _complaints(container)) == 1


async def test_plain_text_starts_the_ai_conversation_and_photo_joins_the_draft(
    chat: tuple[ServiceContainer, MockWhatsAppTransport],
) -> None:
    container, transport = chat
    await _send(container, _text("Water pipe is leaking near Shivaji Nagar bus stand since Monday"))
    session = await container.whatsapp_conversation_store.get(CITIZEN)
    assert session is not None and session.intake_mode == "ai"

    picture = io.BytesIO()
    Image.new("RGB", (80, 60), "blue").save(picture, format="JPEG")
    transport.media["photo-1"] = picture.getvalue()
    await _send(container, {"type": "image", "image": {"id": "photo-1", "mime_type": "image/jpeg"}})
    session = await container.whatsapp_conversation_store.get(CITIZEN)
    assert session is not None and session.staged_proof_summaries[0].startswith("Photo:")

    await _send(container, {"type": "image", "image": {"id": "gone", "mime_type": "image/jpeg"}})
    assert "download failed" in (transport.sent_messages[-1].text or "")


def test_parser_reads_commands_media_usernames_and_skips_reactions() -> None:
    messages, _ = parse_whatsapp_webhook_payload(
        _payload(
            _text("help, there is no water in our village"),
            _text("status HF-2026-1A2B3C4D"),
            _text("status of my road complaint"),
            {
                "type": "audio",
                "audio": {"id": "a1", "mime_type": "audio/ogg; codecs=opus", "voice": True},
            },
            {"type": "document", "document": {"id": "d1", "mime_type": "application/pdf"}},
            {"type": "reaction", "reaction": {"emoji": "👍"}},
            {"from": None, "from_user_id": "IN.1349120865", **_text("hi")},
        ),
        now=datetime.now(UTC),
    )
    kind = NormalizedMessageKind
    assert [m.event_kind for m in messages] == [
        kind.TEXT,
        kind.COMMAND,
        kind.TEXT,
        kind.MEDIA,
        kind.UNSUPPORTED,
        kind.TEXT,
    ]
    assert messages[3].media is not None
    assert (messages[3].media.mime_type, messages[3].media.is_voice_note) == ("audio/ogg", True)
    assert messages[-1].channel_user_ref == "IN.1349120865"


def test_replies_stay_inside_the_whatsapp_limits() -> None:
    def keyboard(size: int) -> tuple[tuple[KeyboardButtonSpec, ...], ...]:
        return tuple((KeyboardButtonSpec(f"Choice {'x' * 90}", f"cat:{n}"),) for n in range(size))

    assert render_whatsapp_reply("<b>A &amp; B</b> <code>/help</code>", None) == ["*A & B* `/help`"]

    [buttons] = render_whatsapp_reply("Pick", keyboard(3))
    assert isinstance(buttons, dict) and buttons["type"] == "button"
    assert all(len(b["reply"]["title"]) <= 20 for b in buttons["action"]["buttons"])

    [listed] = render_whatsapp_reply("Pick", keyboard(10))
    assert isinstance(listed, dict) and len(listed["action"]["button"]) <= 20
    [section] = listed["action"]["sections"]
    assert all(len(r["title"]) <= 24 and len(r["description"]) <= 72 for r in section["rows"])

    [numbered] = render_whatsapp_reply("Pick", keyboard(30))
    assert isinstance(numbered, str) and "\n30. Choice" in numbered

    first, second, last = render_whatsapp_reply("y" * 5000, keyboard(3))
    assert (len(first), len(second)) == (4096, 904)
    assert isinstance(last, dict) and len(last["body"]["text"]) <= 1024


def _live(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[httpx.Request], httpx.Response]
) -> HttpxWhatsAppTransport:
    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw)
    )
    return HttpxWhatsAppTransport(access_token=SecretStr("token"), phone_number_id="555")


async def test_live_payloads_for_codes_and_hidden_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    transport = _live(monkeypatch, answer)
    await transport.send_template(
        to_wa_id=CITIZEN,
        template_name=SIGN_IN_CODE_TEMPLATE,
        language_code="mr",
        body_parameters=("482913",),
        copy_code="482913",
    )
    await transport.send_text(to_wa_id="IN.1349120865", text="hi")
    code = [{"type": "text", "text": "482913"}]
    assert sent[0]["to"] == CITIZEN
    assert sent[0]["template"]["components"] == [
        {"type": "body", "parameters": code},
        {"type": "button", "sub_type": "url", "index": "0", "parameters": code},
    ]
    assert sent[1]["recipient"] == "IN.1349120865" and "to" not in sent[1]


async def test_media_download_checks_size_and_address(monkeypatch: pytest.MonkeyPatch) -> None:
    address = "https://lookaside.fbsbx.com/file"

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"url": address})
        return httpx.Response(200, content=b"12345")

    transport = _live(monkeypatch, answer)
    assert await transport.download_media("42", max_bytes=5) == b"12345"
    with pytest.raises(WhatsAppMediaTooLargeError):
        await transport.download_media("42", max_bytes=4)
    address = "http://insecure.example/file"
    with pytest.raises(WhatsAppTransportError):
        await transport.download_media("42", max_bytes=5)


@pytest.mark.parametrize("template_approved", [True, False])
async def test_sign_in_code_uses_the_template_or_else_plain_text(
    chat: tuple[ServiceContainer, MockWhatsAppTransport],
    monkeypatch: pytest.MonkeyPatch,
    template_approved: bool,
) -> None:
    container, transport = chat
    if not template_approved:

        async def rejected(**_: Any) -> None:
            raise WhatsAppTransportError("no", error_code="whatsapp_provider_4xx", status_code=404)

        monkeypatch.setattr(transport, "send_template", rejected)
    outcome = await container.notification_service.dispatch_ephemeral_channel_message(
        recipient_channel=NotificationChannel.WHATSAPP,
        recipient_user_ref=CITIZEN,
        subject="Code",
        body="Your code is 482913.",
        metadata={
            "whatsapp_template_name": SIGN_IN_CODE_TEMPLATE,
            "whatsapp_params": ("482913",),
        },
    )
    assert outcome.accepted
    message = transport.sent_messages[-1]
    if template_approved:
        assert (message.body_parameters, message.copy_code) == (("482913",), "482913")
    else:
        assert message.text == "Your code is 482913."
