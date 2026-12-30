"""Let a citizen account sign in with Google instead of a phone number and password.

Revision ID: 0029_google_citizen_accounts
Revises: 0028_community_photos_follows
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0029_google_citizen_accounts"
down_revision: str | Sequence[str] | None = "0028_community_photos_follows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "citizen_accounts"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("google_sub", sa.String(255)))
    op.alter_column(_TABLE, "phone", existing_type=sa.String(16), nullable=True)
    op.alter_column(_TABLE, "password_hash", existing_type=sa.String(255), nullable=True)
    op.create_unique_constraint("uq_citizen_accounts_google_sub", _TABLE, ["google_sub"])
    op.create_check_constraint(
        "phone_with_password", _TABLE, "(phone IS NULL) = (password_hash IS NULL)"
    )
    op.create_check_constraint(
        "has_sign_in_method", _TABLE, "phone IS NOT NULL OR google_sub IS NOT NULL"
    )


def downgrade() -> None:
    """Google-only accounts have no place in the older schema, so they are deleted."""
    op.drop_constraint("has_sign_in_method", _TABLE, type_="check")
    op.drop_constraint("phone_with_password", _TABLE, type_="check")
    op.execute("DELETE FROM citizen_accounts WHERE phone IS NULL")
    op.drop_constraint("uq_citizen_accounts_google_sub", _TABLE, type_="unique")
    op.alter_column(_TABLE, "password_hash", existing_type=sa.String(255), nullable=False)
    op.alter_column(_TABLE, "phone", existing_type=sa.String(16), nullable=False)
    op.drop_column(_TABLE, "google_sub")
