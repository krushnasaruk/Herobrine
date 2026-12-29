"""Store verified citizen interactions on canonical incidents.

Revision ID: 0023_incident_community
Revises: 0022_verified_whatsapp_drafts
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0023_incident_community"
down_revision = "0022_verified_whatsapp_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incident_community_interactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("participant", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("operation_key", sa.String(64), nullable=False),
        sa.Column("content", sa.Text()),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.incident_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("incident_id", "participant", "kind", "operation_key"),
        sa.CheckConstraint(
            "kind IN ('vote', 'confirm', 'comment', 'flag', 'follow')",
            name="valid_kind",
        ),
        sa.CheckConstraint("state IN ('active','pending','removed')", name="valid_state"),
    )
    op.create_index(
        "ix_community_incident",
        "incident_community_interactions",
        ["incident_id", "kind"],
    )


def downgrade() -> None:
    op.drop_table("incident_community_interactions")
