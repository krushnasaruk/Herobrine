"""Work order and department webhook payloads shared by staff routes and agent tools."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

# Marks a visit to a place where a problem keeps coming back; it repairs nothing by itself.
INSPECTION_TITLE = "Preventive inspection"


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
    """One step on a field task. `settle` names the final owner of a task that went in circles."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["progress", "verify", "transfer", "settle", "add_prerequisite"]
    reason: str = Field(min_length=3, max_length=1000)
    department_code: str | None = None
    prerequisite_id: UUID | None = None
    evidence_id: UUID | None = None


class TaskMove(BaseModel):
    """One line in the history of a field task."""

    action: str
    actor_id: str
    reason: str
    previous_department: str | None
    new_department: str | None
    created_at: datetime


class TaskState(BaseModel):
    """Where a field task stands and what still blocks it."""

    status: str
    blocked_by: list[UUID]
    mandatory: bool
    due_at: datetime | None
    transfer_frozen: bool
    department_code: str
    assigned_officer_id: str | None
    requires_evidence: bool = False
    # The newest photo of the finished work, with its place, and what the reviewer must look at.
    proof_id: UUID | None = None
    proof_notes: list[str] = Field(default_factory=list)


class StaffTask(BaseModel):
    """One line in the task list of a department."""

    order: WorkOrderResponse
    category_label: str
    location: str
    case_department_code: str | None
    # The caller may also open the complaint itself.
    may_open_case: bool
    waits_for: list[str] = Field(default_factory=list)


class CitizenTask(BaseModel):
    """Which department works on the complaint, without names of staff."""

    department_name: str
    state: str
    due_at: datetime | None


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
    history: list[TaskMove] = Field(default_factory=list)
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
