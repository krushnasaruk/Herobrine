"""Storage contract for durable agent jobs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Protocol

from app.core.errors import ConflictError
from app.models.agent_jobs import AgentJobRecord


class AgentJobLeaseLostError(ConflictError):
    """Another worker took the job over, so this one must stop without saving anything."""

    def __init__(self) -> None:
        super().__init__("The job is no longer held by this worker.", code="agent_job_lease_lost")


class AgentJobRepository(Protocol):
    """Queue with at most one holder per job; a dead holder's lease simply runs out."""

    async def enqueue(self, job: AgentJobRecord) -> AgentJobRecord:
        """Store the job, or return the one already queued under the same key."""
        ...

    async def claim_next(self, *, now: datetime, lease: timedelta) -> AgentJobRecord | None:
        """Take the oldest due job, including one whose previous holder stopped responding."""
        ...

    async def save_checkpoint(
        self,
        job: AgentJobRecord,
        checkpoint: Mapping[str, Any],
        *,
        now: datetime,
        lease: timedelta,
    ) -> None:
        """Store finished steps and extend the lease; raises AgentJobLeaseLostError if lost."""
        ...

    async def finish(self, job: AgentJobRecord, *, now: datetime) -> None:
        """Mark the job done; raises AgentJobLeaseLostError if lost."""
        ...

    async def release(
        self,
        job: AgentJobRecord,
        *,
        error_code: str,
        retry_at: datetime | None,
        now: datetime,
    ) -> None:
        """Give the job back for a later try, or mark it failed when retry_at is None."""
        ...

    async def list_for_complaint(self, complaint_id: str) -> Sequence[AgentJobRecord]:
        """Return every job of a complaint, oldest first."""
        ...

    async def list_for_complaints(self, complaint_ids: Sequence[str]) -> Sequence[AgentJobRecord]:
        """Return the jobs of several complaints in one read."""
        ...

    async def unfinished_complaint_ids(self, *, since: datetime) -> frozenset[str]:
        """Return complaints queued since then whose job is still waiting or running."""
        ...
