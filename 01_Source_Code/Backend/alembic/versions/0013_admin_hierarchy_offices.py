"""Additive migration adding administrative_units, offices, user_assignments, and complaint FKs.

Revision ID: 0013_admin_hierarchy_offices
Revises: 0012_work_orders_and_indexes
Create Date: 2026-12-28 05:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0013_admin_hierarchy_offices"
down_revision: str | Sequence[str] | None = "0012_work_orders_and_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create administrative hierarchy tables and add nullable FK columns to complaints."""
    op.create_table(
        "administrative_units",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("unit_type", sa.String(length=32), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source_version", sa.String(length=64), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_administrative_units"),
        sa.UniqueConstraint("unit_code", name="uq_administrative_units_unit_code"),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["administrative_units.id"],
            name="fk_admin_units_parent_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "char_length(btrim(unit_code)) >= 2",
            name="unit_code_min_length",
        ),
        sa.CheckConstraint(
            "char_length(btrim(name)) > 0",
            name="name_nonempty",
        ),
        sa.CheckConstraint(
            "unit_type IN ("
            "'district', 'taluka', 'gram_panchayat', 'village', "
            "'urban_local_body', 'municipal_zone', 'ward'"
            ")",
            name="valid_unit_type",
        ),
        sa.CheckConstraint(
            "parent_id IS NULL OR parent_id <> id",
            name="no_self_parent",
        ),
        sa.CheckConstraint(
            "unit_type <> 'district' OR parent_id IS NULL",
            name="district_is_root",
        ),
        sa.CheckConstraint(
            "char_length(btrim(source_version)) > 0",
            name="source_version_nonempty",
        ),
    )
    op.create_index(
        "ix_administrative_units_parent_id",
        "administrative_units",
        ["parent_id"],
    )
    op.create_index(
        "ix_administrative_units_type_active",
        "administrative_units",
        ["unit_type", "is_active"],
    )

    op.create_table(
        "offices",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("office_code", sa.String(length=64), nullable=False),
        sa.Column("office_name", sa.String(length=180), nullable=False),
        sa.Column("office_type", sa.String(length=48), nullable=False),
        sa.Column("administrative_unit_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("department_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source_version", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_offices"),
        sa.UniqueConstraint("office_code", name="uq_offices_office_code"),
        sa.ForeignKeyConstraint(
            ["administrative_unit_id"],
            ["administrative_units.id"],
            name="fk_offices_admin_unit_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["departments.id"],
            name="fk_offices_department_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "char_length(btrim(office_code)) >= 2",
            name="office_code_min_length",
        ),
        sa.CheckConstraint(
            "char_length(btrim(office_name)) > 0",
            name="office_name_nonempty",
        ),
        sa.CheckConstraint(
            "office_type IN ("
            "'collectorate', 'zilla_parishad', 'bdo_office', 'gram_panchayat_office', "
            "'ulb_hq', 'municipal_zone_office', 'municipal_dept_office', "
            "'district_dept_office', 'system_office'"
            ")",
            name="valid_office_type",
        ),
        sa.CheckConstraint(
            "char_length(btrim(source_version)) > 0",
            name="source_version_nonempty",
        ),
    )
    op.create_index("ix_offices_admin_unit", "offices", ["administrative_unit_id"])
    op.create_index("ix_offices_department_id", "offices", ["department_id"])
    op.create_index("ix_offices_type_active", "offices", ["office_type", "is_active"])

    # Referential integrity from user_actor_id to a persistent user-account table is
    # deferred to a later PR once database-backed user identity storage exists.
    op.create_table(
        "user_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_actor_id", sa.String(length=128), nullable=False),
        sa.Column("canonical_role", sa.String(length=32), nullable=False),
        sa.Column("designation", sa.String(length=120), nullable=True),
        sa.Column("office_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("jurisdiction_unit_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "effective_from",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_assignments"),
        sa.ForeignKeyConstraint(
            ["office_id"],
            ["offices.id"],
            name="fk_user_assignments_office_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["jurisdiction_unit_id"],
            ["administrative_units.id"],
            name="fk_user_assignments_jurisdiction_unit_id",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "char_length(btrim(user_actor_id)) > 0",
            name="actor_id_nonempty",
        ),
        sa.CheckConstraint(
            "canonical_role IN ("
            "'local_officer', 'local_supervisor', 'authority_head', 'collector'"
            ")",
            name="valid_assignable_role",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="effective_window_valid",
        ),
    )
    op.create_index(
        "ix_user_assignments_single_primary",
        "user_assignments",
        ["user_actor_id"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE AND is_primary IS TRUE"),
    )
    op.create_index(
        "ix_user_assignments_active_pair",
        "user_assignments",
        ["user_actor_id", "office_id", "canonical_role"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE"),
    )
    op.create_index(
        "ix_user_assignments_office_active",
        "user_assignments",
        ["office_id", "is_active"],
    )
    op.create_index(
        "ix_user_assignments_unit_active",
        "user_assignments",
        ["jurisdiction_unit_id", "is_active"],
    )

    # Additive nullable FK columns on complaints; preserve all existing rows without backfill.
    op.add_column(
        "complaints",
        sa.Column("administrative_unit_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "complaints",
        sa.Column("assigned_office_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_complaints_admin_unit_id",
        "complaints",
        "administrative_units",
        ["administrative_unit_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_complaints_assigned_office_id",
        "complaints",
        "offices",
        ["assigned_office_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_complaints_administrative_unit_id",
        "complaints",
        ["administrative_unit_id"],
    )
    op.create_index(
        "ix_complaints_assigned_office_id",
        "complaints",
        ["assigned_office_id"],
    )


def downgrade() -> None:
    """Drop complaints hierarchy FKs and PR2 tables cleanly without touching 0001-0009 data."""
    op.drop_index("ix_complaints_assigned_office_id", table_name="complaints")
    op.drop_index("ix_complaints_administrative_unit_id", table_name="complaints")
    op.drop_constraint("fk_complaints_assigned_office_id", "complaints", type_="foreignkey")
    op.drop_constraint("fk_complaints_admin_unit_id", "complaints", type_="foreignkey")
    op.drop_column("complaints", "assigned_office_id")
    op.drop_column("complaints", "administrative_unit_id")

    op.drop_index("ix_user_assignments_unit_active", table_name="user_assignments")
    op.drop_index("ix_user_assignments_office_active", table_name="user_assignments")
    op.drop_index("ix_user_assignments_active_pair", table_name="user_assignments")
    op.drop_index("ix_user_assignments_single_primary", table_name="user_assignments")
    op.drop_table("user_assignments")

    op.drop_index("ix_offices_type_active", table_name="offices")
    op.drop_index("ix_offices_department_id", table_name="offices")
    op.drop_index("ix_offices_admin_unit", table_name="offices")
    op.drop_table("offices")

    op.drop_index("ix_administrative_units_type_active", table_name="administrative_units")
    op.drop_index("ix_administrative_units_parent_id", table_name="administrative_units")
    op.drop_table("administrative_units")
