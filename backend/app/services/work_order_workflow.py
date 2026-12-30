"""Rules for dependent field tasks sharing the existing work-order registry."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import RowMapping, and_, func, insert, or_, select, update

from app.core.errors import AuthorizationError, ConflictError, NotFoundError, ValidationAppError
from app.core.security import ActorContext
from app.database.engine import DatabaseManager
from app.database.tables import (
    complaint_execution_evidence_table,
    complaints_table,
    department_officers_table,
    departments_table,
    incident_complaints_table,
)
from app.database.tables import work_order_dependencies_table as dependencies
from app.database.tables import work_order_events_table as events
from app.database.tables import work_orders_table as orders
from app.interfaces.clock import Clock
from app.models.enums import CanonicalRole
from app.schemas.work_orders import ChangeWorkTask, TaskState

_PLAN_LOCK = 811_263_592
_SUPERVISORS = {CanonicalRole.LOCAL_SUPERVISOR, CanonicalRole.SYSTEM_ADMIN}


class WorkOrderWorkflow:
    def __init__(self, db: DatabaseManager, clock: Clock) -> None:
        self._db = db
        self._clock = clock

    async def find_owner(self, department_code: str, *, supervisor: bool = False) -> str | None:
        """Pick the department's available officer with the fewest open tasks.

        Supervisors come last for ordinary work and are the only choice when one must step in.
        """
        officers = department_officers_table
        open_tasks = (
            select(func.count())
            .select_from(orders)
            .where(
                orders.c.assigned_officer_id == officers.c.officer_id,
                orders.c.status.notin_(["completed", "cancelled"]),
            )
            .correlate(officers)
            .scalar_subquery()
        )
        query = select(officers.c.officer_id).where(
            officers.c.department_code == department_code.strip().lower(),
            officers.c.is_active.is_(True),
        )
        if supervisor:
            query = query.where(officers.c.is_supervisor.is_(True)).order_by(
                officers.c.is_available.desc(), officers.c.officer_id
            )
        else:
            query = query.where(officers.c.is_available.is_(True)).order_by(
                officers.c.is_supervisor, open_tasks, officers.c.officer_id
            )
        async with self._db.session_scope() as (session, _):
            owner: str | None = await session.scalar(query.limit(1))
        return owner

    async def open_plan(
        self, complaint_id: str, *, incident_id: UUID | None, mandatory: bool
    ) -> None:
        """Lock the complaint's task plan inside the caller's transaction and check it."""
        async with self._db.advisory_lock(_PLAN_LOCK), self._db.session_scope() as (session, _):
            if incident_id is not None:
                await self.validate_incident(complaint_id, incident_id)
            status_now = await session.scalar(
                select(complaints_table.c.status)
                .where(complaints_table.c.complaint_id == complaint_id)
                .with_for_update()
            )
            if mandatory and status_now in {"resolved", "closed", "resolution_proposed"}:
                raise ConflictError("Reopen the complaint before adding mandatory work.")

    async def validate_incident(self, complaint_id: str, incident_id: UUID) -> None:
        table = incident_complaints_table
        async with self._db.session_scope() as (session, _):
            linked = await session.scalar(
                select(table.c.id).where(
                    table.c.complaint_id == complaint_id,
                    table.c.incident_id == incident_id,
                )
            )
        if linked is None:
            raise ValidationAppError("The incident is not linked to this complaint.")

    async def require_complete(self, complaint_id: str) -> None:
        linked_incidents = select(incident_complaints_table.c.incident_id).where(
            incident_complaints_table.c.complaint_id == complaint_id,
        )
        query = (
            select(orders.c.work_order_id)
            .where(
                or_(
                    orders.c.complaint_id == complaint_id,
                    orders.c.incident_id.in_(linked_incidents),
                ),
                orders.c.mandatory.is_(True),
                orders.c.status != "completed",
            )
            .limit(1)
        )
        async with self._db.session_scope() as (session, _):
            pending = await session.scalar(query)
        if pending is not None:
            raise ConflictError(
                "Complete all mandatory work orders first.", code="tasks_incomplete"
            )

    async def complaint_of(self, task_id: UUID) -> str:
        return str((await self._get(task_id))["complaint_id"])

    async def get_state(self, task_id: UUID, actor: ActorContext) -> TaskState:
        async with self._db.read_session():
            task = await self._get(task_id)
            self._authorize(actor, task)
            return await self._state(task)

    @staticmethod
    def _authorize(actor: ActorContext, task: RowMapping) -> None:
        if (
            actor.canonical_role is not CanonicalRole.SYSTEM_ADMIN
            and actor.department_code
            and actor.department_code.lower() != task["department_code"]
        ):
            raise AuthorizationError("This task belongs to another department.")

    async def _get(self, task_id: UUID, *, lock: bool = False) -> RowMapping:
        query = select(orders).where(orders.c.work_order_id == task_id)
        if lock:
            query = query.with_for_update()
        async with self._db.session_scope() as (session, _):
            task = (await session.execute(query)).mappings().one_or_none()
        if task is None:
            raise NotFoundError("Work task not found.")
        return task

    async def _state(self, task: RowMapping) -> TaskState:
        async with self._db.session_scope() as (session, _):
            blocked = list(
                (
                    await session.execute(
                        select(dependencies.c.prerequisite_id)
                        .join(orders, orders.c.work_order_id == dependencies.c.prerequisite_id)
                        .where(
                            dependencies.c.task_id == task["work_order_id"],
                            orders.c.status != "completed",
                        )
                    )
                ).scalars()
            )
        status = str(task["status"])
        if blocked and status not in {"completed", "cancelled"}:
            status = "blocked"
        return TaskState(
            status=status,
            blocked_by=blocked,
            mandatory=task["mandatory"],
            due_at=task["due_at"],
            department_code=task["department_code"],
            transfer_frozen=task["transfer_frozen"],
            assigned_officer_id=task["assigned_officer_id"],
        )

    async def add_dependencies(self, task_id: UUID, prerequisites: list[UUID]) -> None:
        if not prerequisites:
            return
        async with self._db.transaction(), self._db.advisory_lock(_PLAN_LOCK):
            task = await self._get(task_id)
            if task["status"] in {"completed", "cancelled"}:
                raise ConflictError("Finished tasks cannot gain prerequisites.")
            same_parent = (
                orders.c.incident_id == task["incident_id"]
                if task["incident_id"] is not None
                else and_(
                    orders.c.complaint_id == task["complaint_id"], orders.c.incident_id.is_(None)
                )
            )
            async with self._db.session_scope() as (session, _):
                sibling_ids = set(
                    (
                        await session.execute(select(orders.c.work_order_id).where(same_parent))
                    ).scalars()
                )
                if not set(prerequisites).issubset(sibling_ids) or task_id in prerequisites:
                    raise ValidationAppError("Prerequisites must be other tasks of the same plan.")
                active_edges = (
                    await session.execute(
                        select(dependencies).where(dependencies.c.task_id.in_(sibling_ids))
                    )
                ).mappings()
                graph: dict[UUID, set[UUID]] = {}
                for edge in active_edges:
                    graph.setdefault(edge["task_id"], set()).add(edge["prerequisite_id"])
                graph.setdefault(task_id, set())
                for required in prerequisites:
                    stack = [required]
                    seen = set()
                    while stack:
                        current = stack.pop()
                        if current == task_id:
                            raise ConflictError("Task dependency would create a cycle.")
                        if current not in seen:
                            seen.add(current)
                            stack.extend(graph.get(current, ()))
                    if required not in graph[task_id]:
                        await session.execute(
                            insert(dependencies).values(
                                task_id=task_id,
                                prerequisite_id=required,
                            )
                        )
                        graph[task_id].add(required)

    async def change(
        self, task_id: UUID, actor: ActorContext, payload: ChangeWorkTask
    ) -> TaskState:
        async with self._db.transaction(), self._db.advisory_lock(_PLAN_LOCK):
            task = await self._get(task_id, lock=True)
            self._authorize(actor, task)
            if task["status"] in {"completed", "cancelled"}:
                raise ConflictError("This work task is already finished.")
            if payload.action != "progress" and actor.canonical_role not in _SUPERVISORS:
                raise AuthorizationError("A supervisor must verify, transfer or configure work.")
            state = await self._state(task)
            now = self._clock.now_utc()
            values: dict[str, object] = {"updated_at": now}
            target = state.department_code
            if payload.action == "add_prerequisite":
                if payload.prerequisite_id is None:
                    raise ValidationAppError("Select a prerequisite.")
                await self.add_dependencies(task_id, [payload.prerequisite_id])
            elif payload.action in {"progress", "verify"}:
                if state.blocked_by:
                    raise ConflictError("Finish the prerequisite tasks before changing progress.")
                if payload.action == "verify":
                    if actor.actor_id in {task["assigned_officer_id"], task["created_by"]}:
                        raise AuthorizationError("A separate reviewer must verify task completion.")
                    if task["requires_evidence"]:
                        await self._require_evidence(task["complaint_id"], payload.evidence_id)
                    values.update(status="completed", completed_at=now)
                else:
                    values["status"] = "in_progress"
            else:
                target = (payload.department_code or "").strip().lower()
                async with self._db.session_scope() as (session, _):
                    valid = await session.scalar(
                        select(departments_table.c.id).where(
                            departments_table.c.department_code == target,
                            departments_table.c.is_active.is_(True),
                        )
                    )
                    if valid is None or target == state.department_code:
                        raise ValidationAppError("Select a different active department.")
                    if state.transfer_frozen:
                        raise ConflictError(
                            "A senior officer must intervene before further transfer."
                        )
                    previous = (
                        (
                            await session.execute(
                                select(events)
                                .where(
                                    events.c.task_id == task_id,
                                    events.c.action.in_(["transfer", "progress"]),
                                )
                                .order_by(events.c.id.desc())
                                .limit(1)
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if (
                        previous is not None
                        and previous["action"] == "transfer"
                        and (previous["previous_department"] == target)
                    ):
                        senior = await self.find_owner(state.department_code, supervisor=True)
                        values.update(transfer_frozen=True, assigned_officer_id=senior)
                        target = state.department_code
                    else:
                        values.update(
                            department_code=target,
                            assigned_officer_id=await self.find_owner(target),
                        )
            async with self._db.session_scope() as (session, _):
                changed = (
                    (
                        await session.execute(
                            update(orders)
                            .where(
                                orders.c.work_order_id == task_id,
                            )
                            .values(**values)
                            .returning(*orders.c)
                        )
                    )
                    .mappings()
                    .one()
                )
                await session.execute(
                    insert(events).values(
                        task_id=task_id,
                        action=payload.action,
                        actor_id=actor.actor_id,
                        reason=payload.reason,
                        previous_department=state.department_code,
                        new_department=target,
                        created_at=now,
                    )
                )
                return await self._state(changed)

    async def reroute_for_policy(
        self,
        *,
        complaint_id: str,
        previous_department: str | None,
        new_department: str,
        actor_id: str,
        policy_version: str,
    ) -> int:
        """Move eligible open, unfrozen work orders in place when policy changes routing."""
        target = new_department.strip().lower()
        prev = previous_department.strip().lower() if previous_department else None
        if not target or prev == target:
            return 0
        now = self._clock.now_utc()
        async with self._db.session_scope() as (session, _):
            filters = [
                orders.c.complaint_id == complaint_id,
                orders.c.status.notin_(["completed", "cancelled"]),
                orders.c.transfer_frozen.is_(False),
                orders.c.department_code != target,
            ]
            if prev is not None:
                filters.append(orders.c.department_code == prev)
            eligible = (
                (await session.execute(select(orders).where(*filters).with_for_update()))
                .mappings()
                .all()
            )
            for row in eligible:
                old_dept = str(row["department_code"])
                await session.execute(
                    update(orders)
                    .where(orders.c.work_order_id == row["work_order_id"])
                    .values(
                        department_code=target,
                        assigned_officer_id=await self.find_owner(target),
                        updated_at=now,
                    )
                )
                await session.execute(
                    insert(events).values(
                        task_id=row["work_order_id"],
                        action="policy_reroute",
                        actor_id=actor_id,
                        reason=f"Policy {policy_version} changed complaint routing.",
                        previous_department=old_dept,
                        new_department=target,
                        created_at=now,
                    )
                )
            return len(eligible)

    async def _require_evidence(self, complaint_id: str, evidence_id: UUID | None) -> None:
        evidence = complaint_execution_evidence_table
        async with self._db.session_scope() as (session, _):
            found = await session.scalar(
                select(evidence.c.evidence_id).where(
                    evidence.c.complaint_id == complaint_id,
                    evidence.c.evidence_id == evidence_id,
                )
            )
        if found is None:
            raise ConflictError("Supply evidence from this complaint before verifying the task.")
