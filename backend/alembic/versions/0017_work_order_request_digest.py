"""Bind work-order idempotency to the normalized request.

Revision ID: 0017_work_order_request_digest
Revises: 0016_resolution_review
"""

import sqlalchemy as sa

from alembic import op

revision = "0017_work_order_request_digest"
down_revision = "0016_resolution_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("work_orders", sa.Column("request_digest", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("work_orders", "request_digest")
