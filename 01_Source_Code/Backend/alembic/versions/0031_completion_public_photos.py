"""Add complaint_completion_photos table for sanitized public completion proofs.

Revision ID: 0031_completion_public_photos
Revises: 0030_email_citizen_accounts
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0031_completion_public_photos"
down_revision: str | Sequence[str] | None = "0030_email_citizen_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "complaint_completion_photos",
        sa.Column(
            "complaint_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "complaints.id",
                name="fk_complaint_completion_photos_complaint_id",
                ondelete="CASCADE",
            ),
            primary_key=True,
        ),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("review_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hidden_by", sa.String(128), nullable=True),
        sa.CheckConstraint("octet_length(image) BETWEEN 1 AND 5242880", name="image_size"),
    )


def downgrade() -> None:
    op.drop_table("complaint_completion_photos")
