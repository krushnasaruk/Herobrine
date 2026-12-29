"""Join the voice and citizen app migrations with the incident community migrations.

Both lines started from 0015. They touch different tables, so no schema change is needed here.

Revision ID: 0024_merge_heads
Revises: 0017_citizen_community, 0023_incident_community
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0024_merge_heads"
down_revision: str | Sequence[str] | None = (
    "0017_citizen_community",
    "0023_incident_community",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nothing to change: this revision only joins two lines."""


def downgrade() -> None:
    """Nothing to change: this revision only splits the lines again."""
