"""Add realtime_events table for cross-process SSE synchronization and composite sort index.

Revision ID: 0015_realtime_events
Revises: 0014_complaint_feedback
Create Date: 2026-12-29 10:25:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015_realtime_events"
down_revision: str | Sequence[str] | None = "0014_complaint_feedback"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create realtime_events outbox table and descending complaint listing index."""
    op.create_table(
        "realtime_events",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("complaint_id", sa.String(length=16), nullable=True),
        sa.Column("department_code", sa.String(length=64), nullable=True),
        sa.Column("originating_channel", sa.String(length=32), nullable=True),
        sa.Column("incident_id", sa.String(length=64), nullable=True),
        sa.Column(
            "target_roles",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "target_actor_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("seq", name="pk_realtime_events"),
        sa.UniqueConstraint("event_id", name="uq_realtime_events_event_id"),
    )
    op.create_index("ix_realtime_events_created_at", "realtime_events", ["created_at"])
    op.create_index(
        "ix_complaints_created_id_desc",
        "complaints",
        [sa.text("created_at DESC"), sa.text("id DESC")],
    )


def downgrade() -> None:
    """Drop realtime_events table and descending complaint listing index."""
    op.drop_index("ix_complaints_created_id_desc", table_name="complaints")
    op.drop_index("ix_realtime_events_created_at", table_name="realtime_events")
    op.drop_table("realtime_events")
