"""Give the incident proof checks their conventional names.

Revision ID: 0027_proof_constraint_names
Revises: 0026_citizen_incident_proofs
Create Date: 2026-12-30
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0027_proof_constraint_names"
down_revision: str | Sequence[str] | None = "0026_citizen_incident_proofs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "complaint_incident_proofs"
_CHECKS = ("owner_anchor", "media_kind", "decode_status", "content_size")


def upgrade() -> None:
    """Remove the prefix that 0026 wrote twice. No rule and no row changes."""
    for name in _CHECKS:
        op.execute(
            f"ALTER TABLE {_TABLE} RENAME CONSTRAINT "
            f"ck_{_TABLE}_ck_incident_proofs_{name} TO ck_{_TABLE}_{name}"
        )


def downgrade() -> None:
    """Restore the names that 0026 created."""
    for name in _CHECKS:
        op.execute(
            f"ALTER TABLE {_TABLE} RENAME CONSTRAINT "
            f"ck_{_TABLE}_{name} TO ck_{_TABLE}_ck_incident_proofs_{name}"
        )
