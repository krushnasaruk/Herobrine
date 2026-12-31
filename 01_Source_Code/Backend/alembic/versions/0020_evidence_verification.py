"""Store evidence role, fingerprints and the review's active policy version.

Revision ID: 0020_evidence_verification
Revises: 0019_work_order_dependencies
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0020_evidence_verification"
down_revision = "0019_work_order_dependencies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "complaint_execution_evidence",
        sa.Column(
            "role",
            sa.String(32),
            nullable=False,
            server_default="general",
        ),
    )
    op.add_column(
        "complaint_execution_evidence",
        sa.Column(
            "verification",
            postgresql.JSONB(),
            nullable=True,
        ),
    )
    op.add_column("complaint_resolution_reviews", sa.Column("policy_version", sa.String(64)))
    op.add_column("complaint_resolution_reviews", sa.Column("assessment", postgresql.JSONB()))


def downgrade() -> None:
    op.drop_column("complaint_resolution_reviews", "assessment")
    op.drop_column("complaint_resolution_reviews", "policy_version")
    op.drop_column("complaint_execution_evidence", "verification")
    op.drop_column("complaint_execution_evidence", "role")
