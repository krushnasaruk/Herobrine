"""Add complaint_incident_proofs table for citizen photo, video, and audio proofs.

Revision ID: 0026_citizen_incident_proofs
Revises: 0025_merge_agent_heads
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0026_citizen_incident_proofs"
down_revision: str | Sequence[str] | None = "0025_merge_agent_heads"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create additive complaint_incident_proofs table for multimodal citizen evidence."""
    op.create_table(
        "complaint_incident_proofs",
        sa.Column("proof_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "complaint_id",
            sa.String(length=16),
            sa.ForeignKey(
                "complaints.complaint_id",
                name="fk_incident_proofs_complaint_id",
                ondelete="CASCADE",
            ),
            nullable=True,
        ),
        sa.Column("draft_session_key", sa.String(length=160), nullable=True),
        sa.Column("originating_channel", sa.String(length=32), nullable=False),
        sa.Column("uploader_ref", sa.String(length=128), nullable=False),
        sa.Column("external_file_id", sa.String(length=255), nullable=True),
        sa.Column("media_kind", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=160), nullable=False),
        sa.Column("media_type", sa.String(length=64), nullable=False),
        sa.Column("byte_count", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column(
            "decode_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "decoded_analysis",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("preview_jpeg", sa.LargeBinary(), nullable=True),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("decoded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "complaint_id IS NOT NULL OR draft_session_key IS NOT NULL",
            name="ck_incident_proofs_owner_anchor",
        ),
        sa.CheckConstraint(
            "media_kind IN ('photo', 'video', 'audio')",
            name="ck_incident_proofs_media_kind",
        ),
        sa.CheckConstraint(
            "decode_status IN ('pending', 'decoded', 'partial', 'failed')",
            name="ck_incident_proofs_decode_status",
        ),
        sa.CheckConstraint(
            "octet_length(content) BETWEEN 1 AND 15728640",
            name="ck_incident_proofs_content_size",
        ),
    )
    op.create_index(
        "ix_incident_proofs_complaint_uploaded",
        "complaint_incident_proofs",
        ["complaint_id", "uploaded_at"],
    )
    op.create_index(
        "ix_incident_proofs_draft_key",
        "complaint_incident_proofs",
        ["draft_session_key", "uploaded_at"],
    )


def downgrade() -> None:
    """Drop complaint_incident_proofs table and indexes."""
    op.drop_index("ix_incident_proofs_draft_key", table_name="complaint_incident_proofs")
    op.drop_index("ix_incident_proofs_complaint_uploaded", table_name="complaint_incident_proofs")
    op.drop_table("complaint_incident_proofs")
