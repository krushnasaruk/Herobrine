"""Add work_orders table and complaint filter indexes."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0012_work_orders_and_indexes"
down_revision = "0011_assignment_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_complaints_assigned_officer", "complaints", ["assigned_officer_id"])
    op.create_index("ix_complaints_routing_status", "complaints", ["routing_status"])
    op.create_index("ix_complaints_category_code", "complaints", ["category_code"])
    op.create_index("ix_complaints_channel", "complaints", ["channel"])

    op.create_table(
        "work_orders",
        sa.Column("work_order_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("work_order_ref", sa.String(32), nullable=False),
        sa.Column(
            "complaint_id",
            sa.String(16),
            sa.ForeignKey(
                "complaints.complaint_id",
                name="fk_work_orders_complaint_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("department_code", sa.String(64), nullable=False),
        sa.Column("assigned_officer_id", sa.String(128), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'dispatched'"),
        ),
        sa.Column(
            "priority",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'normal'"),
        ),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column(
            "is_mock_dispatch",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("idempotency_key", sa.String(160), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("work_order_ref", name="uq_work_orders_ref"),
        sa.CheckConstraint(
            "status IN ('created', 'dispatched', 'in_progress', 'completed', 'cancelled')",
            name="valid_work_order_status",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')",
            name="valid_work_order_priority",
        ),
        sa.CheckConstraint("char_length(btrim(title)) > 0", name="wo_title_nonempty"),
        sa.CheckConstraint(
            "char_length(btrim(instructions)) > 0",
            name="wo_instructions_nonempty",
        ),
    )
    op.create_index(
        "ix_work_orders_complaint_created",
        "work_orders",
        ["complaint_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_work_orders_dept_status",
        "work_orders",
        ["department_code", "status", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_work_orders_idempotency",
        "work_orders",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_work_orders_idempotency", table_name="work_orders")
    op.drop_index("ix_work_orders_dept_status", table_name="work_orders")
    op.drop_index("ix_work_orders_complaint_created", table_name="work_orders")
    op.drop_table("work_orders")
    op.drop_index("ix_complaints_channel", table_name="complaints")
    op.drop_index("ix_complaints_category_code", table_name="complaints")
    op.drop_index("ix_complaints_routing_status", table_name="complaints")
    op.drop_index("ix_complaints_assigned_officer", table_name="complaints")
