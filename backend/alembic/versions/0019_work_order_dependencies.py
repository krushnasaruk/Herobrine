"""Associate existing work orders with incident task plans and prerequisites.

Revision ID: 0019_work_order_dependencies
Revises: 0018_runtime_policy_cases
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0019_work_order_dependencies"
down_revision = "0018_runtime_policy_cases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "work_orders",
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_work_order_incident",
        "work_orders",
        "incidents",
        ["incident_id"],
        ["incident_id"],
    )
    op.add_column("work_orders", sa.Column("due_at", sa.DateTime(timezone=True)))
    for name in ("mandatory", "requires_evidence", "transfer_frozen"):
        op.add_column(
            "work_orders",
            sa.Column(
                name,
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )
    op.create_table(
        "work_order_dependencies",
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("prerequisite_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.PrimaryKeyConstraint("task_id", "prerequisite_id"),
        sa.ForeignKeyConstraint(["task_id"], ["work_orders.work_order_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["prerequisite_id"], ["work_orders.work_order_id"]),
        sa.CheckConstraint("task_id <> prerequisite_id", name="distinct_tasks"),
    )
    op.create_table(
        "work_order_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.String(128), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("previous_department", sa.String(64)),
        sa.Column("new_department", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["work_orders.work_order_id"], ondelete="CASCADE"),
    )
    op.create_index("ix_work_order_event_task", "work_order_events", ["task_id", "id"])


def downgrade() -> None:
    op.drop_table("work_order_events")
    op.drop_table("work_order_dependencies")
    op.drop_constraint("fk_work_order_incident", "work_orders", type_="foreignkey")
    for name in ("incident_id", "due_at", "mandatory", "requires_evidence", "transfer_frozen"):
        op.drop_column("work_orders", name)
