"""Work order and department webhook payloads shared by staff routes and agent tools."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class WorkOrderCreateRequest(BaseModel):
    """Typed request to create and dispatch a department work order."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=255)
    instructions: str = Field(min_length=5, max_length=4000)
    priority: str = Field(default="normal", pattern="^(low|normal|high|urgent)$")
    assigned_officer_id: str | None = Field(default=None, max_length=128)
    target_department: str | None = Field(default=None, max_length=64)
    incident_id: UUID | None = None
    due_at: AwareDatetime | None = None
    mandatory: bool = False
    requires_evidence: bool = False
    prerequisites: list[UUID] = Field(default_factory=list, max_length=20)
    idempotency_key: str | None = Field(default=None, max_length=160)


class ChangeWorkTask(BaseModel):
    """One step on a field task: progress, verification, transfer or a new prerequisite."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["progress", "verify", "transfer", "add_prerequisite"]
    reason: str = Field(min_length=3, max_length=1000)
    department_code: str | None = None
    prerequisite_id: UUID | None = None
    evidence_id: UUID | None = None


class TaskState(BaseModel):
    """Where a field task stands and what still blocks it."""

    status: str
    blocked_by: list[UUID]
    mandatory: bool
    due_at: datetime | None
    transfer_frozen: bool
    department_code: str
    assigned_officer_id: str | None


class WorkOrderResponse(BaseModel):
    """Persisted work order record."""

    work_order_id: UUID
    work_order_ref: str
    complaint_id: str
    department_code: str
    assigned_officer_id: str | None = None
    title: str
    instructions: str
    status: str
    priority: str
    created_by: str
    is_mock_dispatch: bool = True
    dispatched_at: datetime | None = None
    task_state: TaskState | None = None
    created_at: datetime


class WebhookDeliveryResponse(BaseModel):
    """Persisted webhook delivery, including whether it only went to the simulator."""

    delivery_id: UUID
    complaint_id: str
    department_code: str
    event_type: str
    endpoint_url: str
    delivery_status: str
    is_simulated: bool = False
    attempt_count: int
    max_attempts: int = 3
    http_status: int | None = None
    error_code: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    delivered_at: datetime | None = None
