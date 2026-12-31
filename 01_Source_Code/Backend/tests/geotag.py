"""What a phone sends with the photo of a finished repair."""

from __future__ import annotations

from datetime import UTC, datetime


def geotag(
    latitude: float = 19.1601, longitude: float = 77.3102, *, at: datetime | None = None
) -> dict[str, str]:
    return {
        "X-Device-Latitude": str(latitude),
        "X-Device-Longitude": str(longitude),
        "X-Device-Accuracy-M": "9",
        "X-Device-Captured-At": (at or datetime.now(UTC)).isoformat(),
    }
