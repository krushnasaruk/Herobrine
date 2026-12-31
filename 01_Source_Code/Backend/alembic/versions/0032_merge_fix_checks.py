"""Join the neighbours' fix checks with the sign-in and completion photo changes.

Revision ID: 0032_merge_fix_checks
Revises: 0029_fix_checks, 0031_completion_public_photos
Create Date: 2026-12-31
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0032_merge_fix_checks"
down_revision: str | Sequence[str] | None = ("0029_fix_checks", "0031_completion_public_photos")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Both parents already made their tables."""


def downgrade() -> None:
    """Nothing to undo here."""
