"""Link citizen accounts to Firebase users.

Accounts from before stay with their complaints, but nobody can sign in to them any more.

Revision ID: 0034_firebase_citizens
Revises: 0033_staff_accounts
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0034_firebase_citizens"
down_revision: str | Sequence[str] | None = "0033_staff_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "citizen_accounts"
_BEFORE = "phone IS NOT NULL OR email IS NOT NULL OR google_sub IS NOT NULL"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("firebase_uid", sa.String(128)))
    op.create_unique_constraint("uq_citizen_accounts_firebase_uid", _TABLE, ["firebase_uid"])
    op.drop_constraint("has_sign_in_method", _TABLE, type_="check")
    op.create_check_constraint(
        "has_sign_in_method", _TABLE, f"{_BEFORE} OR firebase_uid IS NOT NULL"
    )


def downgrade() -> None:
    """Firebase accounts have no place in the older schema, so they are deleted."""
    op.execute(f"DELETE FROM citizen_accounts WHERE NOT ({_BEFORE})")  # noqa: S608
    op.drop_constraint("has_sign_in_method", _TABLE, type_="check")
    op.create_check_constraint("has_sign_in_method", _TABLE, _BEFORE)
    op.drop_constraint("uq_citizen_accounts_firebase_uid", _TABLE, type_="unique")
    op.drop_column(_TABLE, "firebase_uid")
