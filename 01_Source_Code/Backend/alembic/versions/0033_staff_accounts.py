"""Store the staff accounts that each level creates for the level below.

Revision ID: 0033_staff_accounts
Revises: 0032_merge_fix_checks
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0033_staff_accounts"
down_revision: str | Sequence[str] | None = "0032_merge_fix_checks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    now = sa.text("now()")
    op.create_table(
        "staff_accounts",
        sa.Column("username", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("canonical_role", sa.String(32), nullable=False),
        sa.Column(
            "must_change_password", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.PrimaryKeyConstraint("username", name="pk_staff_accounts"),
        sa.CheckConstraint("username ~ '^[a-z][a-z0-9._]{2,31}$'", name="valid_username"),
        sa.CheckConstraint("char_length(btrim(display_name)) > 0", name="display_name_nonempty"),
        sa.CheckConstraint(
            "canonical_role IN "
            "('local_officer', 'local_supervisor', 'authority_head', 'collector')",
            name="valid_staff_role",
        ),
    )


def downgrade() -> None:
    """The accounts are deleted. Postings and cases stay."""
    op.drop_table("staff_accounts")
