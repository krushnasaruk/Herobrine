"""Add complaint_feedback table for post-closure citizen ratings.

Revision ID: 0014_complaint_feedback
Revises: 0013_admin_hierarchy_offices
Create Date: 2026-12-29 07:50:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0014_complaint_feedback"
down_revision: str | Sequence[str] | None = "0013_admin_hierarchy_offices"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create complaint_feedback table with 1-per-complaint uniqueness."""
    op.create_table(
        "complaint_feedback",
        sa.Column("feedback_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("complaint_id", sa.String(length=16), nullable=False),
        sa.Column("citizen_user_ref", sa.String(length=128), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "reason_tags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "low_rating_signal",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.complaint_id"],
            name="fk_complaint_feedback_complaint_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("feedback_id", name="pk_complaint_feedback"),
        sa.UniqueConstraint("complaint_id", name="uq_complaint_feedback_complaint_id"),
        sa.CheckConstraint("rating >= 1 AND rating <= 5", name="rating"),
    )


def downgrade() -> None:
    """Drop complaint_feedback table."""
    op.drop_table("complaint_feedback")
