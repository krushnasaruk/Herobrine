"""Let app accounts see and share the complaints they made by phone call.

contact_phone is not verified and not unique, because families share phones. public_unit_id is
separate from administrative_unit_id, which also decides which officers may open a case.

Revision ID: 0035_caller_complaints
Revises: 0034_firebase_citizens
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0035_caller_complaints"
down_revision: str | Sequence[str] | None = "0034_firebase_citizens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("citizen_accounts", sa.Column("contact_phone", sa.String(16)))
    op.create_check_constraint(
        "valid_contact_phone", "citizen_accounts", "contact_phone ~ '^91[6-9][0-9]{9}$'"
    )
    op.add_column("complaints", sa.Column("public_unit_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_complaints_public_unit_id",
        "complaints",
        "administrative_units",
        ["public_unit_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Shared phone-call complaints leave the feed, because their area is dropped."""
    op.drop_constraint("fk_complaints_public_unit_id", "complaints", type_="foreignkey")
    op.drop_column("complaints", "public_unit_id")
    op.drop_constraint("valid_contact_phone", "citizen_accounts", type_="check")
    op.drop_column("citizen_accounts", "contact_phone")
