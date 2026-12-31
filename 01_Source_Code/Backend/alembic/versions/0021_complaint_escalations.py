"""Persist uniquely triggered complaint escalation and notification progress.

Revision ID: 0021_complaint_escalations
Revises: 0020_evidence_verification
"""

import sqlalchemy as sa

from alembic import op

revision = "0021_complaint_escalations"
down_revision = "0020_evidence_verification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "complaint_escalations",
        sa.Column("sequence", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("complaint_id", sa.String(16), nullable=False),
        sa.Column("trigger_key", sa.String(160), nullable=False),
        sa.Column("trigger_reason", sa.String(32), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("previous_owner", sa.String(128)),
        sa.Column("owner_id", sa.String(128)),
        sa.Column("original_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notification_state", sa.String(16), nullable=False, server_default="pending"),
        sa.UniqueConstraint("complaint_id", "trigger_key"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.complaint_id"], ondelete="CASCADE"),
        sa.CheckConstraint("level BETWEEN 1 AND 3", name="valid_level"),
    )
    op.create_index(
        "ix_complaint_escalation_history",
        "complaint_escalations",
        ["complaint_id", "sequence"],
    )


def downgrade() -> None:
    op.drop_table("complaint_escalations")
