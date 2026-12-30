"""Store neighbours' answers to "Is it really fixed?".

Revision ID: 0029_fix_checks
Revises: 0028_community_photos_follows
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0029_fix_checks"
down_revision: str | Sequence[str] | None = "0028_community_photos_follows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "complaint_fix_checks",
        sa.Column("complaint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("citizen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_fixed", sa.Boolean(), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("complaint_id", "citizen_id", name="pk_complaint_fix_checks"),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.id"],
            name="fk_complaint_fix_checks_complaint_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["citizen_id"],
            ["citizen_accounts.id"],
            name="fk_complaint_fix_checks_citizen_id",
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    op.drop_table("complaint_fix_checks")
