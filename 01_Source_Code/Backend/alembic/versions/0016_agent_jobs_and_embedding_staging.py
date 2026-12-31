"""Add the durable agent job queue and the staging area for re-embedding.

Revision ID: 0016_agent_jobs_and_staging
Revises: 0015_realtime_events
Create Date: 2026-12-30 09:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0016_agent_jobs_and_staging"
down_revision: str | Sequence[str] | None = "0015_realtime_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PGVECTOR_DIMENSIONS = 384


def _timestamp(name: str) -> sa.Column[Any]:
    return sa.Column(
        name, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    )


def upgrade() -> None:
    """Create agent_jobs and embedding_staging without touching any existing table."""
    op.create_table(
        "agent_jobs",
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_type", sa.String(length=64), nullable=False),
        sa.Column("complaint_id", sa.String(length=16), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default=sa.text("'pending'")
        ),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("5")),
        _timestamp("run_after"),
        sa.Column("lease_token", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "checkpoint",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("job_id", name="pk_agent_jobs"),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.complaint_id"],
            name="fk_agent_jobs_complaint_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("idempotency_key", name="uq_agent_jobs_idempotency_key"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed')",
            name="valid_agent_job_status",
        ),
        sa.CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="valid_agent_job_attempts"),
    )
    op.create_index("ix_agent_jobs_due", "agent_jobs", ["status", "run_after"])
    op.create_index("ix_agent_jobs_complaint", "agent_jobs", ["complaint_id"])

    op.create_table(
        "embedding_staging",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_kind", sa.String(length=16), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=False),
        sa.Column("embedding", Vector(PGVECTOR_DIMENSIONS), nullable=False),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_embedding_staging"),
        sa.UniqueConstraint(
            "target_kind", "target_id", "embedding_model", name="uq_embedding_staging_target_model"
        ),
        sa.CheckConstraint(
            "target_kind IN ('historical', 'complaint')", name="valid_staging_target_kind"
        ),
        sa.CheckConstraint(
            f"embedding_dimensions = {PGVECTOR_DIMENSIONS}", name="valid_staging_dimensions"
        ),
    )


def downgrade() -> None:
    """Drop the two tables added by this revision."""
    op.drop_table("embedding_staging")
    op.drop_index("ix_agent_jobs_complaint", table_name="agent_jobs")
    op.drop_index("ix_agent_jobs_due", table_name="agent_jobs")
    op.drop_table("agent_jobs")
