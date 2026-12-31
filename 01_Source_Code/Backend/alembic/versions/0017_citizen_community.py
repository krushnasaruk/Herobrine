"""Add citizen accounts, public complaints, votes and photos taken on the spot.

Revision ID: 0017_citizen_community
Revises: 0016_voice_channel
Create Date: 2026-12-30 09:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0017_citizen_community"
down_revision: str | Sequence[str] | None = "0016_voice_channel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp(name: str) -> sa.Column[datetime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    )


def _complaint_and_citizen(table: str) -> list[sa.schema.SchemaItem]:
    return [
        sa.Column("complaint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("citizen_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.id"],
            name=f"fk_{table}_complaint_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["citizen_id"],
            ["citizen_accounts.id"],
            name=f"fk_{table}_citizen_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("complaint_id", "citizen_id", name=f"pk_{table}"),
    ]


def upgrade() -> None:
    """Create the community tables. Every existing complaint stays private."""
    op.create_table(
        "citizen_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("phone", sa.String(length=16), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("home_unit_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("failed_logins", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.ForeignKeyConstraint(
            ["home_unit_id"],
            ["administrative_units.id"],
            name="fk_citizen_accounts_home_unit_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_citizen_accounts"),
        sa.UniqueConstraint("phone", name="uq_citizen_accounts_phone"),
        sa.CheckConstraint("phone ~ '^\\+91[6-9][0-9]{9}$'", name="valid_phone"),
    )
    op.add_column(
        "complaints",
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index(
        "ix_complaints_public_area",
        "complaints",
        ["administrative_unit_id", "created_at"],
        postgresql_where=sa.text("is_public"),
    )
    op.create_table(
        "complaint_votes",
        *_complaint_and_citizen("complaint_votes"),
        sa.Column("value", sa.SmallInteger(), nullable=False),
        _timestamp("created_at"),
        _timestamp("updated_at"),
        sa.CheckConstraint("value IN (-1, 1)", name="valid_value"),
    )
    op.create_table(
        "complaint_photos",
        sa.Column("complaint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("accuracy_m", sa.Float(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        _timestamp("received_at"),
        sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hidden_by", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.id"],
            name="fk_complaint_photos_complaint_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("complaint_id", name="pk_complaint_photos"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="valid_latitude"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="valid_longitude"),
        sa.CheckConstraint("accuracy_m >= 0", name="valid_accuracy"),
    )
    op.create_table(
        "complaint_photo_flags",
        *_complaint_and_citizen("complaint_photo_flags"),
        _timestamp("created_at"),
    )


def downgrade() -> None:
    """Remove accounts, votes, photos and the public marking."""
    op.drop_table("complaint_photo_flags")
    op.drop_table("complaint_photos")
    op.drop_table("complaint_votes")
    op.drop_index("ix_complaints_public_area", table_name="complaints")
    op.drop_column("complaints", "is_public")
    op.drop_table("citizen_accounts")
