"""A durable background job that one worker at a time carries through to the end."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

AgentJobStatus = Literal["pending", "running", "succeeded", "failed"]

POST_SUBMISSION_JOB = "post_submission"


def post_submission_key(complaint_id: str) -> str:
    """One complaint has one post-submission job, however often it is queued."""
    return f"{POST_SUBMISSION_JOB}:{complaint_id}"


@dataclass(frozen=True, slots=True)
class AgentJobRecord:
    """Queue entry whose checkpoint holds the result of every finished step."""

    job_type: str
    complaint_id: str
    idempotency_key: str
    run_after: datetime
    created_at: datetime
    updated_at: datetime
    job_id: UUID = field(default_factory=uuid4)
    status: AgentJobStatus = "pending"
    attempts: int = 0
    max_attempts: int = 5
    lease_token: UUID | None = None
    lease_expires_at: datetime | None = None
    checkpoint: dict[str, Any] = field(default_factory=dict)
    correlation_id: str | None = None
    last_error_code: str | None = None
    completed_at: datetime | None = None
