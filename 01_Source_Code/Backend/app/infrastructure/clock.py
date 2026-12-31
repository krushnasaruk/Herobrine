"""System clock adapter."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path


class SystemClock:
    """Default clock implementation backed by UTC system time."""

    def now_utc(self) -> datetime:
        """Return the current timezone-aware UTC datetime."""
        return datetime.now(UTC)


class SharedDemoClock:
    """Read a development-only ISO timestamp from a file shared by local processes."""

    def __init__(self, path: str) -> None:
        self._path = Path(path)

    def now_utc(self) -> datetime:
        instant = datetime.fromisoformat(
            self._path.read_text(encoding="utf-8").strip().replace("Z", "+00:00"),
        )
        if instant.tzinfo is None:
            raise ValueError("The demo clock requires a timezone-aware ISO timestamp.")
        return instant.astimezone(UTC)
