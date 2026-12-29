"""Persistence for case projections derived from immutable runtime bundles."""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.database.engine import DatabaseManager
from app.database.tables import (
    complaint_assignments_table,
    complaint_runtime_policies_table,
    complaints_table,
    department_officers_table,
)
from app.models.complaint import ComplaintRecord
from app.models.enums import ComplaintStatus
from app.policy.runtime import PolicyAnswer, RuntimeDecision

_ACTIVATION_LOCK = 1_284_923_672
_OPEN = (
    ComplaintStatus.AWAITING_REVIEW,
    ComplaintStatus.UNDER_REVIEW,
    ComplaintStatus.CLARIFICATION_REQUESTED,
    ComplaintStatus.RESOLUTION_PROPOSED,
    ComplaintStatus.REOPENED,
)


class PostgreSQLRuntimePolicyRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    async def lock_version(self) -> None:
        async with self._db.session_scope() as (session, _):
            await session.execute(select(func.pg_advisory_xact_lock(_ACTIVATION_LOCK)))

    async def open_cases(self, categories: set[str]) -> list[str]:
        async with self._db.session_scope() as (session, _):
            query = (
                select(complaints_table.c.complaint_id)
                .where(
                    complaints_table.c.status.in_([status.value for status in _OPEN]),
                    complaints_table.c.category_code.in_(categories),
                )
                .order_by(complaints_table.c.complaint_id)
                .with_for_update()
            )
            return list((await session.execute(query)).scalars())

    async def read(
        self,
        complaint_id: str,
        *,
        lock: bool = False,
    ) -> tuple[RuntimeDecision, dict[str, PolicyAnswer]] | None:
        table = complaint_runtime_policies_table
        query = (
            select(table)
            .where(table.c.complaint_id == complaint_id)
            .order_by(table.c.applied_at.desc(), table.c.policy_version.desc())
            .limit(1)
        )
        if lock:
            query = query.with_for_update()
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(query)).mappings().one_or_none()
            if row is None:
                return None
            return (
                RuntimeDecision.model_validate(row["effective"]),
                cast(dict[str, PolicyAnswer], row["answers"]),
            )

    async def save(
        self,
        complaint_id: str,
        decision: RuntimeDecision,
        answers: dict[str, PolicyAnswer],
        now: datetime,
    ) -> bool:
        table = complaint_runtime_policies_table
        statement = (
            insert(table)
            .values(
                complaint_id=complaint_id,
                policy_version=decision.version,
                effective=decision.model_dump(mode="json"),
                answers=answers,
                applied_at=now,
            )
            .on_conflict_do_nothing(index_elements=[table.c.complaint_id, table.c.policy_version])
            .returning(table.c.complaint_id)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(statement)).scalar_one_or_none() is not None

    async def save_answers(
        self,
        complaint_id: str,
        decision: RuntimeDecision,
        answers: dict[str, PolicyAnswer],
    ) -> None:
        table = complaint_runtime_policies_table
        async with self._db.session_scope() as (session, _):
            await session.execute(
                update(table)
                .where(
                    table.c.complaint_id == complaint_id,
                    table.c.policy_version == decision.version,
                )
                .values(effective=decision.model_dump(mode="json"), answers=answers)
            )

    async def assign(
        self,
        complaint_id: str,
        decision: RuntimeDecision,
        office_id: UUID | None,
        now: datetime,
    ) -> str | None:
        officer = department_officers_table
        eligible = (
            select(officer.c.officer_id)
            .where(
                officer.c.department_code == decision.department,
                officer.c.is_active.is_(True),
                officer.c.is_available.is_(True),
                officer.c.is_supervisor.is_(False),
                or_(
                    officer.c.taluka.is_(None),
                    func.lower(officer.c.taluka) == (decision.taluka or "").casefold(),
                ),
            )
            .order_by(officer.c.officer_id)
            .limit(1)
        )
        async with self._db.session_scope() as (session, _):
            officer_id: str | None = (await session.execute(eligible)).scalar_one_or_none()
            await session.execute(
                update(complaints_table)
                .where(
                    complaints_table.c.complaint_id == complaint_id,
                )
                .values(
                    assigned_department_code=decision.department,
                    assigned_officer_id=officer_id,
                    assigned_office_id=office_id,
                    assigned_at=now,
                    updated_at=now,
                    version=complaints_table.c.version + 1,
                )
            )
            return officer_id

    async def record_assignment(
        self,
        record: ComplaintRecord,
        decision: RuntimeDecision,
        officer_id: str | None,
        decision_id: UUID,
        now: datetime,
    ) -> None:
        async with self._db.session_scope() as (session, _):
            await session.execute(
                insert(complaint_assignments_table).values(
                    complaint_id=record.complaint_id,
                    previous_department_code=record.assigned_department_code,
                    new_department_code=decision.department,
                    previous_officer_id=record.assigned_officer_id,
                    new_officer_id=officer_id,
                    assignment_source="automatic_policy",
                    routing_status="assigned" if officer_id else "awaiting_officer",
                    reason="Organizer runtime policy activation",
                    actor_type="system",
                    actor_id="system:runtime_policy",
                    policy_decision_id=decision_id,
                    idempotency_key=f"runtime-policy:{record.complaint_id}:{decision.version}",
                    metadata={"version": decision.version},
                    created_at=now,
                )
            )
