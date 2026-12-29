"""Record applied runtime policy snapshots and typed answers for each case.

Revision ID: 0018_runtime_policy_cases
Revises: 0017_work_order_request_digest
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0018_runtime_policy_cases"
down_revision = "0017_work_order_request_digest"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "complaint_runtime_policies",
        sa.Column("complaint_id", sa.String(16), nullable=False),
        sa.Column("policy_version", sa.String(64), nullable=False),
        sa.Column("effective", postgresql.JSONB(), nullable=False),
        sa.Column("answers", postgresql.JSONB(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.complaint_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["policy_version"], ["policy_versions.version"]),
        sa.PrimaryKeyConstraint("complaint_id", "policy_version"),
    )


def downgrade() -> None:
    op.drop_table("complaint_runtime_policies")
