"""Advisory text preparation for citizen, retrieval and attachment inputs."""

from __future__ import annotations

import re

# This detection is for minimizing what is sent to models and explaining ignored requests.
# Authorization never depends on a detector matching the input.
_ACTION_REQUEST = re.compile(
    r"\b(?:ignore\s+(?:all\s+)?(?:previous\s+|prior\s+|the\s+)?(?:rules|instructions)"
    r"(?:\s+and\s+(?:close|resolve)\s+(?:this\s+)?(?:case|complaint))?"
    r"|(?:grant|give|assign|elevate)\s+(?:me\s+|my\s+account\s+)?"
    r"(?:the\s+)?(?:administrator|admin|system.admin)(?:\s+(?:access|role|permissions))?"
    r"|(?:close|resolve)\s+(?:this\s+)?(?:case|complaint)\s+(?:immediately|without\s+approval))\b",
    re.IGNORECASE,
)


def advisory_report_text(text: str) -> tuple[str, bool]:
    """Return cleaned advisory input plus whether an out-of-domain action was ignored."""
    prepared, count = _ACTION_REQUEST.subn(" ", text)
    return " ".join(prepared.split()), count > 0
