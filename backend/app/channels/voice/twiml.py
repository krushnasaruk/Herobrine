"""Small TwiML builders for the phone call flow."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal
from xml.etree import ElementTree as ET

from app.models.enums import Language

# Speech recognition locale and text-to-speech voice per language.
LOCALES: dict[Language, str] = {
    Language.EN: "en-IN",
    Language.HI: "hi-IN",
    Language.MR: "mr-IN",
}
VOICES: dict[Language, str] = {
    Language.EN: "Google.en-IN-Wavenet-A",
    Language.HI: "Google.hi-IN-Wavenet-A",
    Language.MR: "Google.mr-IN-Wavenet-A",
}

Spoken = tuple[Language, str]
Listen = Literal["dtmf", "speech", "dtmf speech"]


def _say(parent: ET.Element, lines: Sequence[Spoken]) -> None:
    for language, text in lines:
        say = ET.SubElement(
            parent, "Say", {"language": LOCALES[language], "voice": VOICES[language]}
        )
        say.text = text


def _render(root: ET.Element) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(root, encoding="unicode")


def ask(
    lines: Sequence[Spoken],
    *,
    action_url: str,
    listen_for: Listen,
    language: Language = Language.EN,
) -> str:
    """Speak, then post the caller's key press or recognised speech to action_url."""
    root = ET.Element("Response")
    attributes = {
        "input": listen_for,
        "action": action_url,
        "method": "POST",
        "timeout": "6",
        "actionOnEmptyResult": "true",
    }
    if "dtmf" in listen_for:
        attributes["numDigits"] = "1"
    if "speech" in listen_for:
        attributes["language"] = LOCALES[language]
        attributes["speechTimeout"] = "3"
    _say(ET.SubElement(root, "Gather", attributes), lines)
    return _render(root)


def hold(lines: Sequence[Spoken], *, next_url: str) -> str:
    """Speak, then fetch next_url without waiting for the caller."""
    root = ET.Element("Response")
    _say(root, lines)
    ET.SubElement(root, "Redirect", {"method": "POST"}).text = next_url
    return _render(root)


def hang_up(lines: Sequence[Spoken]) -> str:
    """Speak, then end the call."""
    root = ET.Element("Response")
    _say(root, lines)
    ET.SubElement(root, "Hangup")
    return _render(root)
