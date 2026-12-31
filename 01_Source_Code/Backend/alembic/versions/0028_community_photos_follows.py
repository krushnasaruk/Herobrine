"""Store reviewed community photos and where to notify followers.

Revision ID: 0028_community_photos_follows
Revises: 0027_proof_constraint_names
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0028_community_photos_follows"
down_revision: str | Sequence[str] | None = "0027_proof_constraint_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "incident_community_interactions"
_OLD_KINDS = "kind IN ('vote', 'confirm', 'comment', 'flag', 'follow')"
_NEW_KINDS = "kind IN ('vote', 'confirm', 'comment', 'flag', 'follow', 'photo')"


def upgrade() -> None:
    op.add_column(_TABLE, sa.Column("recipient_ref", sa.String(128)))
    op.add_column(_TABLE, sa.Column("notified_status", sa.String(32)))
    op.add_column(_TABLE, sa.Column("photo", sa.LargeBinary()))
    op.drop_constraint("valid_kind", _TABLE, type_="check")
    op.create_check_constraint("valid_kind", _TABLE, _NEW_KINDS)
    op.create_check_constraint(
        "recipient_only_while_following",
        _TABLE,
        "recipient_ref IS NULL OR (kind = 'follow' AND state = 'active')",
    )
    op.create_check_constraint(
        "photo_only_until_removed",
        _TABLE,
        "(photo IS NOT NULL) = (kind = 'photo' AND state <> 'removed')",
    )


def downgrade() -> None:
    """Community photos have no place in the older schema, so they are deleted."""
    op.drop_constraint("photo_only_until_removed", _TABLE, type_="check")
    op.drop_constraint("recipient_only_while_following", _TABLE, type_="check")
    op.execute("DELETE FROM incident_community_interactions WHERE kind = 'photo'")
    op.drop_constraint("valid_kind", _TABLE, type_="check")
    op.create_check_constraint("valid_kind", _TABLE, _OLD_KINDS)
    op.drop_column(_TABLE, "photo")
    op.drop_column(_TABLE, "notified_status")
    op.drop_column(_TABLE, "recipient_ref")
