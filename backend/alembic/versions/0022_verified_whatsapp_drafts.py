"""Store expiring links, verified grants and evidence bound to WhatsApp drafts.

Revision ID: 0022_verified_whatsapp_drafts
Revises: 0021_complaint_escalations
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0022_verified_whatsapp_drafts"
down_revision = "0021_complaint_escalations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verified_whatsapp_drafts",
        sa.Column("draft_key", sa.String(128), primary_key=True),
        sa.Column("channel_user_ref", sa.String(128), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("redeemed_at", sa.DateTime(timezone=True)),
        sa.Column("grant_hash", sa.String(64), unique=True),
        sa.Column("grant_expires_at", sa.DateTime(timezone=True)),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "attachments",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column("complaint_id", sa.String(16)),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.complaint_id"]),
    )


def downgrade() -> None:
    op.drop_table("verified_whatsapp_drafts")
