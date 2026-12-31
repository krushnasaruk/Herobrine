"""Join the agent runtime migrations with the citizen, voice and task plan migrations.

Both lines started from 0015 and touch different tables or columns, so nothing changes here.

Revision ID: 0025_merge_agent_heads
Revises: 0024_merge_heads, 0017_complaint_ai_summary
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0025_merge_agent_heads"
down_revision: str | Sequence[str] | None = (
    "0024_merge_heads",
    "0017_complaint_ai_summary",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nothing to change: this revision only joins two lines."""


def downgrade() -> None:
    """Nothing to change: this revision only splits the lines again."""
