"""Add staff evidence and supervisory resolution review.

Revision ID: 0016_resolution_review
Revises: 0015_realtime_events
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0016_resolution_review"
down_revision = "0015_realtime_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "complaint_execution_evidence",
        sa.Column("complaint_id", sa.String(16), nullable=False),
        sa.Column("evidence_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.String(160), nullable=False),
        sa.Column("media_type", sa.String(32), nullable=False),
        sa.Column("uploaded_by", sa.String(128), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.complaint_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("complaint_id", "evidence_id"),
        sa.CheckConstraint(
            "octet_length(content) BETWEEN 1 AND 5242880",
            name="content_size",
        ),
        sa.CheckConstraint(
            "media_type IN ('image/jpeg', 'image/png', 'application/pdf')",
            name="media_type",
        ),
    )
    op.create_table(
        "complaint_resolution_reviews",
        sa.Column("sequence", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("complaint_id", sa.String(16), nullable=False),
        sa.Column("review_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submitted_by", sa.String(128), nullable=False),
        sa.Column("resolution_summary", sa.Text(), nullable=False),
        sa.Column("evidence_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("complaint_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decision", sa.String(24)),
        sa.Column("reviewed_by", sa.String(128)),
        sa.Column("remarks", sa.Text()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.complaint_id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("complaint_id", "review_id"),
        sa.CheckConstraint("cardinality(evidence_ids) > 0", name="evidence_present"),
        sa.CheckConstraint(
            "(decision IS NULL AND reviewed_by IS NULL AND remarks IS NULL "
            "AND reviewed_at IS NULL) OR "
            "(decision IS NOT NULL AND decision IN ('approved', 'changes_requested') "
            "AND reviewed_by IS NOT NULL AND reviewed_by <> submitted_by "
            "AND remarks IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="review_decision",
        ),
    )
    op.create_index(
        "ix_complaint_resolution_reviews_latest",
        "complaint_resolution_reviews",
        ["complaint_id", "sequence"],
    )
    op.create_index(
        "uq_complaint_resolution_reviews_pending",
        "complaint_resolution_reviews",
        ["complaint_id"],
        unique=True,
        postgresql_where=sa.text("decision IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("complaint_resolution_reviews")
    op.drop_table("complaint_execution_evidence")
