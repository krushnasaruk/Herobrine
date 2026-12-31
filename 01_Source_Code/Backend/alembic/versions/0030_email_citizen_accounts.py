"""Let a citizen account sign in with an email address and a password.

Revision ID: 0030_email_citizen_accounts
Revises: 0029_google_citizen_accounts
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030_email_citizen_accounts"
down_revision: str | Sequence[str] | None = "0029_google_citizen_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "citizen_accounts"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("email", sa.String(254)))
    op.create_unique_constraint("uq_citizen_accounts_email", _TABLE, ["email"])
    op.create_check_constraint("lowercase_email", _TABLE, "email = lower(email)")
    op.drop_constraint("phone_with_password", _TABLE, type_="check")
    op.drop_constraint("has_sign_in_method", _TABLE, type_="check")
    op.create_check_constraint(
        "login_with_password",
        _TABLE,
        "(phone IS NOT NULL OR email IS NOT NULL) = (password_hash IS NOT NULL)",
    )
    op.create_check_constraint(
        "has_sign_in_method",
        _TABLE,
        "phone IS NOT NULL OR email IS NOT NULL OR google_sub IS NOT NULL",
    )


def downgrade() -> None:
    """Email-only accounts have no place in the older schema, so they are deleted."""
    op.drop_constraint("has_sign_in_method", _TABLE, type_="check")
    op.drop_constraint("login_with_password", _TABLE, type_="check")
    op.execute("DELETE FROM citizen_accounts WHERE phone IS NULL AND google_sub IS NULL")
    op.execute("UPDATE citizen_accounts SET password_hash = NULL WHERE phone IS NULL")
    op.create_check_constraint(
        "phone_with_password", _TABLE, "(phone IS NULL) = (password_hash IS NULL)"
    )
    op.create_check_constraint(
        "has_sign_in_method", _TABLE, "phone IS NOT NULL OR google_sub IS NOT NULL"
    )
    op.drop_constraint("lowercase_email", _TABLE, type_="check")
    op.drop_constraint("uq_citizen_accounts_email", _TABLE, type_="unique")
    op.drop_column(_TABLE, "email")
