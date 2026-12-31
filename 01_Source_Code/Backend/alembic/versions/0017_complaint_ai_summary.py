"""Keep the AI summary beside the citizen's own words.

Revision ID: 0017_complaint_ai_summary
Revises: 0016_agent_jobs_and_staging
Create Date: 2026-12-30 18:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0017_complaint_ai_summary"
down_revision: str | Sequence[str] | None = "0016_agent_jobs_and_staging"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add one nullable column; existing complaints simply have no summary."""
    op.add_column("complaints", sa.Column("ai_summary", sa.Text(), nullable=True))


def downgrade() -> None:
    """Drop the column added by this revision."""
    op.drop_column("complaints", "ai_summary")
