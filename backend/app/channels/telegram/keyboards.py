"""Channel-neutral inline keyboard definitions for the Telegram workflow."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from app.channels.telegram.messages import LANGUAGE_NATIVE_NAMES, URGENCY_LABELS
from app.models.complaint import CategoryOption
from app.models.enums import Language, UrgencyLevel

TELEGRAM_CALLBACK_MAX_BYTES = 64


def encode_category_callback_data(category_code: str) -> str:
    """Encode category callback data within Telegram's 64-byte UTF-8 hard limit."""
    raw = f"cat:{category_code}"
    if len(raw.encode("utf-8")) <= TELEGRAM_CALLBACK_MAX_BYTES:
        return raw
    digest = hashlib.sha256(category_code.encode("utf-8")).hexdigest()[:16]
    return f"cat_h:{digest}"


@dataclass(frozen=True, slots=True)
class KeyboardButtonSpec:
    """Library-neutral button specification."""

    text: str
    callback_data: str

    def __post_init__(self) -> None:
        if len(self.callback_data.encode("utf-8")) > TELEGRAM_CALLBACK_MAX_BYTES:
            raise ValueError(
                f"Telegram callback_data exceeds {TELEGRAM_CALLBACK_MAX_BYTES} UTF-8 bytes."
            )


KeyboardMarkupSpec = tuple[tuple[KeyboardButtonSpec, ...], ...]


def language_keyboard() -> KeyboardMarkupSpec:
    """Inline keyboard for English, Hindi, and Marathi selection."""
    return (
        (
            KeyboardButtonSpec(
                text=LANGUAGE_NATIVE_NAMES[Language.EN],
                callback_data="lang:en",
            ),
        ),
        (
            KeyboardButtonSpec(
                text=LANGUAGE_NATIVE_NAMES[Language.HI],
                callback_data="lang:hi",
            ),
        ),
        (
            KeyboardButtonSpec(
                text=LANGUAGE_NATIVE_NAMES[Language.MR],
                callback_data="lang:mr",
            ),
        ),
    )


def category_keyboard(
    categories: Sequence[CategoryOption],
    language: Language,
) -> KeyboardMarkupSpec:
    """Inline keyboard listing active configurable categories."""
    return tuple(
        (
            KeyboardButtonSpec(
                text=cat.label_for(language),
                callback_data=encode_category_callback_data(cat.code),
            ),
        )
        for cat in categories
    )


def urgency_keyboard(language: Language) -> KeyboardMarkupSpec:
    """Inline keyboard for Low, Normal, High, Urgent selection."""
    labels = URGENCY_LABELS[language]
    return (
        (
            KeyboardButtonSpec(text=labels[UrgencyLevel.LOW], callback_data="urg:low"),
            KeyboardButtonSpec(text=labels[UrgencyLevel.NORMAL], callback_data="urg:normal"),
        ),
        (
            KeyboardButtonSpec(text=labels[UrgencyLevel.HIGH], callback_data="urg:high"),
            KeyboardButtonSpec(text=labels[UrgencyLevel.URGENT], callback_data="urg:urgent"),
        ),
    )


def solved_keyboard(language: Language, complaint_id: str) -> KeyboardMarkupSpec:
    """The two answers under the message that a problem is solved.

    The buttons carry the language of the message, so the reply comes in the same one.
    """
    labels = {
        Language.EN: ("✅ Yes, it is fixed", "❌ No, not fixed"),
        Language.HI: ("✅ हाँ, ठीक हो गया", "❌ नहीं, ठीक नहीं हुआ"),
        Language.MR: ("✅ हो, दुरुस्त झाले", "❌ नाही, दुरुस्त झाले नाही"),
    }[language]
    return (
        (KeyboardButtonSpec(text=labels[0], callback_data=f"fix:yes:{language}:{complaint_id}"),),
        (KeyboardButtonSpec(text=labels[1], callback_data=f"fix:no:{language}:{complaint_id}"),),
    )


# What the officer reads when a citizen says no on Telegram.
NOT_FIXED_REASONS: dict[Language, dict[str, str]] = {
    Language.EN: {
        "none": "Nothing was done",
        "part": "Only part of it is fixed",
        "back": "The problem came back",
    },
    Language.HI: {
        "none": "कोई काम नहीं हुआ",
        "part": "केवल कुछ हिस्सा ठीक हुआ",
        "back": "समस्या फिर से आ गई",
    },
    Language.MR: {
        "none": "काहीच काम झाले नाही",
        "part": "फक्त काही भाग दुरुस्त झाला",
        "back": "समस्या पुन्हा आली",
    },
}


def not_fixed_keyboard(language: Language, complaint_id: str) -> KeyboardMarkupSpec:
    """Ask why with one tap, so nobody has to type."""
    return tuple(
        (KeyboardButtonSpec(text=label, callback_data=f"fix:{key}:{language}:{complaint_id}"),)
        for key, label in NOT_FIXED_REASONS[language].items()
    )


def confirmation_keyboard(language: Language) -> KeyboardMarkupSpec:
    """Inline keyboard for Confirm submission, Edit details, and Cancel submission."""
    labels = {
        Language.EN: ("✅ Yes, send it", "✏️ Change something", "Cancel"),
        Language.HI: ("✅ हाँ, भेज दें", "✏️ कुछ बदलना है", "रद्द करें"),
        Language.MR: ("✅ हो, पाठवा", "✏️ काही बदलायचं आहे", "रद्द करा"),
    }[language]
    return (
        (KeyboardButtonSpec(text=labels[0], callback_data="action:confirm"),),
        (
            KeyboardButtonSpec(text=labels[1], callback_data="action:edit"),
            KeyboardButtonSpec(text=labels[2], callback_data="action:cancel"),
        ),
    )


def edit_menu_keyboard(language: Language) -> KeyboardMarkupSpec:
    """Inline keyboard allowing targeted edits before confirmation."""
    labels = {
        Language.EN: (
            "The problem",
            "Type",
            "The place",
            "Urgency",
            "Language",
            "Go back",
        ),
        Language.HI: (
            "विवरण",
            "श्रेणी",
            "स्थान",
            "तात्कालिकता",
            "भाषा",
            "समीक्षा पर वापस जाएं",
        ),
        Language.MR: (
            "वर्णन",
            "श्रेणी",
            "ठिकाण",
            "तातडी",
            "भाषा",
            "पडताळणीकडे परत जा",
        ),
    }[language]
    return (
        (
            KeyboardButtonSpec(text=labels[0], callback_data="edit:description"),
            KeyboardButtonSpec(text=labels[1], callback_data="edit:category"),
        ),
        (
            KeyboardButtonSpec(text=labels[2], callback_data="edit:location"),
            KeyboardButtonSpec(text=labels[3], callback_data="edit:urgency"),
        ),
        (
            KeyboardButtonSpec(text=labels[4], callback_data="edit:language"),
            KeyboardButtonSpec(text=labels[5], callback_data="edit:back"),
        ),
    )
