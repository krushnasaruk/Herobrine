"""Approved template names, reply parsing and message layout for the WhatsApp Cloud API."""

from __future__ import annotations

import html
from collections.abc import Iterator
from typing import Any

from app.channels.telegram.keyboards import KeyboardMarkupSpec
from app.models.enums import Language, UrgencyLevel

# Limits of the WhatsApp Cloud API.
MAX_TEXT = 4096
MAX_INTERACTIVE_BODY = 1024
MAX_REPLY_BUTTONS = 3
MAX_LIST_ROWS = 10

LIST_BUTTON = "Options / विकल्प"
NUMBER_HINT = "Reply with a number / नंबर लिखकर भेजें / क्रमांक लिहून पाठवा"

# Meta accepts sign-in codes only in a template of the "authentication" category.
SIGN_IN_CODE_TEMPLATE = "grievance_sign_in_code"

APPROVED_WHATSAPP_TEMPLATES: dict[str, dict[Language, str]] = {
    "grievance_status_update": {
        Language.EN: "en_US",
        Language.HI: "hi",
        Language.MR: "mr",
    },
    "grievance_registered": {
        Language.EN: "en_US",
        Language.HI: "hi",
        Language.MR: "mr",
    },
    "grievance_clarification_request": {
        Language.EN: "en_US",
        Language.HI: "hi",
        Language.MR: "mr",
    },
    "grievance_resolution_notice": {
        Language.EN: "en_US",
        Language.HI: "hi",
        Language.MR: "mr",
    },
    SIGN_IN_CODE_TEMPLATE: {
        Language.EN: "en_US",
        Language.HI: "hi",
        Language.MR: "mr",
    },
}


def parse_language_input(raw_text: str) -> Language | None:
    """Parse explicit WhatsApp language choice cleanly."""
    cleaned = raw_text.strip().lower()
    mapping = {
        "1": Language.EN,
        "en": Language.EN,
        "english": Language.EN,
        "lang:en": Language.EN,
        "2": Language.HI,
        "hi": Language.HI,
        "hindi": Language.HI,
        "हिन्दी": Language.HI,
        "हिंदी": Language.HI,
        "lang:hi": Language.HI,
        "3": Language.MR,
        "mr": Language.MR,
        "marathi": Language.MR,
        "मराठी": Language.MR,
        "lang:mr": Language.MR,
    }
    return mapping.get(cleaned)


def parse_whatsapp_urgency(raw_text: str) -> UrgencyLevel | None:
    """Parse numbered or keyword urgency choice."""
    cleaned = raw_text.strip().lower().removeprefix("urg:")
    num_map = {
        "1": UrgencyLevel.LOW,
        "2": UrgencyLevel.NORMAL,
        "3": UrgencyLevel.HIGH,
        "4": UrgencyLevel.URGENT,
    }
    if cleaned in num_map:
        return num_map[cleaned]
    try:
        return UrgencyLevel(cleaned)
    except ValueError:
        return None


def whatsapp_text(message: str) -> str:
    """Turn the shared chat messages, written in Telegram HTML, into WhatsApp formatting."""
    for tag, mark in (("b", "*"), ("i", "_"), ("code", "`")):
        message = message.replace(f"<{tag}>", mark).replace(f"</{tag}>", mark)
    return html.unescape(message)


def render_whatsapp_reply(
    message: str, keyboard: KeyboardMarkupSpec | None
) -> list[str | dict[str, Any]]:
    """Return what to send: plain texts, and buttons or a list as an `interactive` object."""
    text = whatsapp_text(message)
    buttons = [button for row in keyboard or () for button in row]
    if len(buttons) > MAX_LIST_ROWS:
        numbered = "\n".join(f"{n}. {button.text}" for n, button in enumerate(buttons, start=1))
        text = f"{text}\n\n{numbered}\n\n{NUMBER_HINT}"
        buttons = []
    if not buttons:
        return list(_split(text))
    before: list[str | dict[str, Any]] = []
    if len(text) > MAX_INTERACTIVE_BODY:
        before, text = list(_split(text)), "👇"
    if len(buttons) <= MAX_REPLY_BUTTONS:
        return [
            *before,
            {
                "type": "button",
                "body": {"text": text},
                "action": {
                    "buttons": [
                        {
                            "type": "reply",
                            "reply": {"id": button.callback_data, "title": button.text[:20]},
                        }
                        for button in buttons
                    ]
                },
            },
        ]
    rows = [
        {
            "id": button.callback_data,
            "title": button.text[:24],
            **({"description": button.text[:72]} if len(button.text) > 24 else {}),
        }
        for button in buttons
    ]
    return [
        *before,
        {
            "type": "list",
            "body": {"text": text},
            "action": {"button": LIST_BUTTON, "sections": [{"rows": rows}]},
        },
    ]


def _split(text: str) -> Iterator[str]:
    for start in range(0, len(text), MAX_TEXT):
        yield text[start : start + MAX_TEXT]
