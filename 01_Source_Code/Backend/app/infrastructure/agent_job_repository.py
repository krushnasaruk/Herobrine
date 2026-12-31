"""In-memory and PostgreSQL stores for durable agent jobs."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import ServiceUnavailableError
from app.database.engine import DatabaseManager
from app.database.tables import agent_jobs_table
from app.interfaces.agent_jobs import AgentJobLeaseLostError
from app.models.agent_jobs import AgentJobRecord


def _is_due(job: AgentJobRecord, now: datetime) -> bool:
    if job.status == "pending":
        return job.run_after <= now
    return (
        job.status == "running" and job.lease_expires_at is not None and job.lease_expires_at <= now
    )


class InMemoryAgentJobRepository:
    """Queue for memory mode and tests; it follows the same lease rules as PostgreSQL."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._jobs: dict[UUID, AgentJobRecord] = {}

    async def enqueue(self, job: AgentJobRecord) -> AgentJobRecord:
        async with self._lock:
            for existing in self._jobs.values():
                if existing.idempotency_key == job.idempotency_key:
                    return existing
            self._jobs[job.job_id] = job
            return job

    async def claim_next(self, *, now: datetime, lease: timedelta) -> AgentJobRecord | None:
        async with self._lock:
            due = [job for job in self._jobs.values() if _is_due(job, now)]
            if not due:
                return None
            job = min(due, key=lambda item: (item.run_after, item.created_at))
            claimed = replace(
                job,
                status="running",
                attempts=job.attempts + 1,
                lease_token=uuid4(),
                lease_expires_at=now + lease,
                checkpoint=copy.deepcopy(job.checkpoint),
                updated_at=now,
            )
            self._jobs[job.job_id] = claimed
            return claimed

    async def _change(self, job: AgentJobRecord, **changes: Any) -> None:
        async with self._lock:
            current = self._jobs.get(job.job_id)
            if (
                current is None
                or current.status != "running"
                or current.lease_token != job.lease_token
            ):
                raise AgentJobLeaseLostError
            self._jobs[job.job_id] = replace(current, **changes)

    async def save_checkpoint(
        self,
        job: AgentJobRecord,
        checkpoint: Mapping[str, Any],
        *,
        now: datetime,
        lease: timedelta,
    ) -> None:
        await self._change(
            job,
            checkpoint=copy.deepcopy(dict(checkpoint)),
            lease_expires_at=now + lease,
            updated_at=now,
        )

    async def finish(self, job: AgentJobRecord, *, now: datetime) -> None:
        await self._change(
            job,
            status="succeeded",
            lease_token=None,
            lease_expires_at=None,
            last_error_code=None,
            completed_at=now,
            updated_at=now,
        )

    async def release(
        self,
        job: AgentJobRecord,
        *,
        error_code: str,
        retry_at: datetime | None,
        now: datetime,
    ) -> None:
        await self._change(
            job,
            status="failed" if retry_at is None else "pending",
            lease_token=None,
            lease_expires_at=None,
            run_after=retry_at or job.run_after,
            last_error_code=error_code[:64],
            completed_at=now if retry_at is None else None,
            updated_at=now,
        )

    async def list_for_complaint(self, complaint_id: str) -> Sequence[AgentJobRecord]:
        async with self._lock:
            return tuple(
                sorted(
                    (j for j in self._jobs.values() if j.complaint_id == complaint_id),
                    key=lambda item: item.created_at,
                )
            )

    async def list_for_complaints(self, complaint_ids: Sequence[str]) -> Sequence[AgentJobRecord]:
        wanted = set(complaint_ids)
        async with self._lock:
            return tuple(j for j in self._jobs.values() if j.complaint_id in wanted)

    async def unfinished_complaint_ids(self, *, since: datetime) -> frozenset[str]:
        async with self._lock:
            return frozenset(
                j.complaint_id
                for j in self._jobs.values()
                if j.status in {"pending", "running"} and j.created_at >= since
            )


def _row_to_job(row: Any) -> AgentJobRecord:
    return AgentJobRecord(
        job_id=row["job_id"],
        job_type=row["job_type"],
        complaint_id=row["complaint_id"],
        idempotency_key=row["idempotency_key"],
        status=row["status"],
        attempts=row["attempts"],
        max_attempts=row["max_attempts"],
        run_after=row["run_after"],
        lease_token=row["lease_token"],
        lease_expires_at=row["lease_expires_at"],
        checkpoint=dict(row["checkpoint"] or {}),
        correlation_id=row["correlation_id"],
        last_error_code=row["last_error_code"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
    )


def _unavailable(exc: Exception) -> ServiceUnavailableError:
    _ = exc
    return ServiceUnavailableError(
        "The agent job queue is temporarily unavailable.", code="database_unavailable"
    )


class PostgreSQLAgentJobRepository:
    """Durable queue; workers skip rows that another worker is claiming."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self._db = db_manager

    async def enqueue(self, job: AgentJobRecord) -> AgentJobRecord:
        table = agent_jobs_table
        stmt = (
            pg_insert(table)
            .values(
                job_id=job.job_id,
                job_type=job.job_type,
                complaint_id=job.complaint_id,
                idempotency_key=job.idempotency_key,
                max_attempts=job.max_attempts,
                run_after=job.run_after,
                checkpoint=job.checkpoint,
                correlation_id=job.correlation_id[:64] if job.correlation_id else None,
                created_at=job.created_at,
                updated_at=job.updated_at,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
        try:
            async with self._db.session_scope() as (session, _):
                await session.execute(stmt)
                row = (
                    (
                        await session.execute(
                            select(table).where(table.c.idempotency_key == job.idempotency_key)
                        )
                    )
                    .mappings()
                    .one()
                )
                return _row_to_job(row)
        except SQLAlchemyError as exc:
            raise _unavailable(exc) from exc

    async def claim_next(self, *, now: datetime, lease: timedelta) -> AgentJobRecord | None:
        table = agent_jobs_table
        due = (
            select(table.c.job_id)
            .where(
                or_(
                    and_(table.c.status == "pending", table.c.run_after <= now),
                    and_(table.c.status == "running", table.c.lease_expires_at <= now),
                )
            )
            .order_by(table.c.run_after, table.c.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        try:
            async with self._db.session_scope() as (session, _):
                job_id = (await session.execute(due)).scalar_one_or_none()
                if job_id is None:
                    return None
                row = (
                    (
                        await session.execute(
                            update(table)
                            .where(table.c.job_id == job_id)
                            .values(
                                status="running",
                                attempts=table.c.attempts + 1,
                                lease_token=uuid4(),
                                lease_expires_at=now + lease,
                                updated_at=now,
                            )
                            .returning(*table.c)
                        )
                    )
                    .mappings()
                    .one()
                )
                return _row_to_job(row)
        except SQLAlchemyError as exc:
            raise _unavailable(exc) from exc

    async def _change(self, job: AgentJobRecord, **values: Any) -> None:
        table = agent_jobs_table
        try:
            async with self._db.session_scope() as (session, _):
                changed = (
                    await session.execute(
                        update(table)
                        .where(
                            table.c.job_id == job.job_id,
                            table.c.status == "running",
                            table.c.lease_token == job.lease_token,
                        )
                        .values(**values)
                        .returning(table.c.job_id)
                    )
                ).scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise _unavailable(exc) from exc
        if changed is None:
            raise AgentJobLeaseLostError

    async def save_checkpoint(
        self,
        job: AgentJobRecord,
        checkpoint: Mapping[str, Any],
        *,
        now: datetime,
        lease: timedelta,
    ) -> None:
        await self._change(
            job, checkpoint=dict(checkpoint), lease_expires_at=now + lease, updated_at=now
        )

    async def finish(self, job: AgentJobRecord, *, now: datetime) -> None:
        await self._change(
            job,
            status="succeeded",
            lease_token=None,
            lease_expires_at=None,
            last_error_code=None,
            completed_at=now,
            updated_at=now,
        )

    async def release(
        self,
        job: AgentJobRecord,
        *,
        error_code: str,
        retry_at: datetime | None,
        now: datetime,
    ) -> None:
        await self._change(
            job,
            status="failed" if retry_at is None else "pending",
            lease_token=None,
            lease_expires_at=None,
            run_after=retry_at or job.run_after,
            last_error_code=error_code[:64],
            completed_at=now if retry_at is None else None,
            updated_at=now,
        )

    async def list_for_complaint(self, complaint_id: str) -> Sequence[AgentJobRecord]:
        table = agent_jobs_table
        try:
            async with self._db.session_scope() as (session, _):
                rows = (
                    (
                        await session.execute(
                            select(table)
                            .where(table.c.complaint_id == complaint_id)
                            .order_by(table.c.created_at)
                        )
                    )
                    .mappings()
                    .all()
                )
                return tuple(_row_to_job(row) for row in rows)
        except SQLAlchemyError as exc:
            raise _unavailable(exc) from exc

    async def list_for_complaints(self, complaint_ids: Sequence[str]) -> Sequence[AgentJobRecord]:
        if not complaint_ids:
            return ()
        table = agent_jobs_table
        try:
            async with self._db.session_scope() as (session, _):
                rows = await session.execute(
                    select(table).where(table.c.complaint_id.in_(complaint_ids))
                )
                return tuple(_row_to_job(row) for row in rows.mappings().all())
        except SQLAlchemyError as exc:
            raise _unavailable(exc) from exc

    async def unfinished_complaint_ids(self, *, since: datetime) -> frozenset[str]:
        table = agent_jobs_table
        try:
            async with self._db.session_scope() as (session, _):
                ids = await session.execute(
                    select(table.c.complaint_id).where(
                        table.c.status.in_(("pending", "running")), table.c.created_at >= since
                    )
                )
                return frozenset(ids.scalars().all())
        except SQLAlchemyError as exc:
            raise _unavailable(exc) from exc
