"""Accept phone calls as a complaint channel.

Revision ID: 0016_voice_channel
Revises: 0015_realtime_events
Create Date: 2026-12-29 12:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0016_voice_channel"
down_revision: str | Sequence[str] | None = "0015_realtime_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHANNEL_COLUMNS: tuple[tuple[str, str], ...] = (
    ("complaints", "channel"),
    ("conversation_sessions", "channel"),
    ("webhook_events", "channel"),
    ("notification_preferences", "channel"),
    ("citizen_verification_challenges", "originating_channel"),
)


def _replace_checks(channels: str) -> None:
    for table, column in _CHANNEL_COLUMNS:
        name = op.f(f"ck_{table}_valid_channel")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"{column} IN ({channels})")


def upgrade() -> None:
    """Allow the voice channel wherever a channel is stored."""
    _replace_checks("'telegram', 'whatsapp', 'web', 'api', 'voice'")


def downgrade() -> None:
    """Remove the voice channel. Fails, and changes nothing, while voice rows exist."""
    _replace_checks("'telegram', 'whatsapp', 'web', 'api'")
