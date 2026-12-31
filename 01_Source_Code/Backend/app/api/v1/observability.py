"""RBAC-protected API endpoints for the AI Operations & Neural Network Observatory."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.api.dependencies import get_container, require_roles
from app.core.errors import AuthorizationError, NotFoundError
from app.core.security import ActorContext
from app.models.enums import Role
from app.models.ids import parse_complaint_id
from app.schemas.observability import (
    ExecutionDetailResponse,
    ExecutionListResponse,
    ObservatoryTopologyResponse,
)

router = APIRouter(prefix="/observability", tags=["observability"])


def _require_observability_access(actor: ActorContext) -> None:
    # Block department-scoped non-admins to prevent cross-department trace replay.
    if actor.role != Role.ADMIN and actor.department_code is not None:
        raise AuthorizationError(
            "Department-scoped accounts are not permitted to access AI observability traces."
        )


@router.get("/topology", response_model=ObservatoryTopologyResponse)
async def get_observatory_topology(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.SUPERVISOR, Role.ADMIN)),
    ],
) -> ObservatoryTopologyResponse:
    """Return real system graph nodes, edges, and live component telemetry."""
    _require_observability_access(actor)
    container = get_container(request)
    return await container.observability_service.get_topology()


@router.get("/executions", response_model=ExecutionListResponse)
async def list_observatory_executions(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.SUPERVISOR, Role.ADMIN)),
    ],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    complaint_id: Annotated[str | None, Query()] = None,
) -> ExecutionListResponse:
    """List recent correlated AI and complaint workflow executions."""
    _require_observability_access(actor)
    container = get_container(request)
    return await container.observability_service.list_executions(
        limit=limit,
        complaint_id=complaint_id,
    )


@router.get("/executions/{execution_id}", response_model=ExecutionDetailResponse)
async def get_observatory_execution_detail(
    execution_id: str,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.SUPERVISOR, Role.ADMIN)),
    ],
) -> ExecutionDetailResponse:
    """Retrieve complete span timeline and active graph path for one execution."""
    _require_observability_access(actor)
    container = get_container(request)
    return await container.observability_service.get_execution_detail(execution_id)


class PublicAuditItem(BaseModel):
    """Redacted audit event safe for public judging trace inspection."""

    actor_type: str
    action: str
    timestamp: datetime
    reason_code: str


class PublicExecutionItem(BaseModel):
    """Execution state without internal identifiers or provider payloads."""

    status: Literal["completed", "failed", "running", "recorded"]
    span_count: int
    started_at: datetime


class PublicPolicySummary(BaseModel):
    """Sanitized deterministic policy gate summary."""

    is_sensitive: bool
    identity_hiding_required: bool
    requires_human_review: bool
    route_type: str
    reason_code: str
    policy_version: str | None = None


class PublicComplaintTraceResponse(BaseModel):
    """Read-only public trace view with PII and secrets strictly redacted."""

    complaint_id: str
    status: str
    category_code: str
    category_label: str
    assigned_department_code: str | None = None
    created_at: datetime
    updated_at: datetime
    redacted_for_privacy: bool = True
    policy_summary: PublicPolicySummary | None = None
    ai_audit_events: list[PublicAuditItem] = Field(default_factory=list)
    executions: list[PublicExecutionItem] = Field(default_factory=list)


@router.get(
    "/public/complaints/{complaint_id}",
    response_model=PublicComplaintTraceResponse,
)
async def get_public_complaint_trace(
    complaint_id: str,
    request: Request,
) -> PublicComplaintTraceResponse:
    """Public read-only trace view for judging with strict PII/secret redaction."""
    parse_complaint_id(complaint_id)
    cid = complaint_id.strip().upper()
    container = get_container(request)
    record = await container.complaint_repository.get_by_id(cid)
    if record is None:
        raise NotFoundError(f"Complaint '{cid}' not found.", code="complaint_not_found")

    decisions = await container.policy_repository.list_decisions_for_complaint(cid)
    if not decisions or any(d.sensitive or d.identity_hiding_required for d in decisions):
        raise NotFoundError("No public trace is available.")

    latest = decisions[0]
    needs_review = any(d.requires_human_review for d in decisions)
    policy_summary = PublicPolicySummary(
        is_sensitive=False,
        identity_hiding_required=False,
        requires_human_review=needs_review,
        route_type="human_review" if needs_review else "auto_eligible",
        reason_code="human_review_required" if needs_review else "automatic_routing_eligible",
        policy_version=latest.policy_version,
    )
    public_actions = {
        "complaint_submitted": "citizen_submission_recorded",
        "policy_evaluated": "deterministic_policy_evaluated",
        "complaint_assigned": "assignment_recorded",
        "resolution_proposed": "awaiting_citizen_confirmation",
        "resolution_confirmed": "citizen_confirmation_recorded",
        "complaint_reopened": "complaint_reopened",
    }
    audits = await container.audit_sink.list_entries(complaint_id=cid)
    audit_items = [
        PublicAuditItem(
            actor_type=a.actor_type.value,
            action=a.action,
            timestamp=a.timestamp,
            reason_code=public_actions[a.action],
        )
        for a in audits
        if a.action in public_actions
    ]
    executions = await container.observability_service.list_executions(limit=10, complaint_id=cid)
    execution_items = [
        PublicExecutionItem(
            status=(
                "completed"
                if item.status in {"completed", "success"}
                else "failed"
                if item.status in {"failed", "error"}
                else "running"
                if item.status == "running"
                else "recorded"
            ),
            span_count=item.span_count,
            started_at=item.started_at,
        )
        for item in executions.items
    ]

    return PublicComplaintTraceResponse(
        complaint_id=record.complaint_id,
        status=record.status.value,
        category_code=record.category_code,
        category_label=record.category_label,
        assigned_department_code=record.assigned_department_code,
        created_at=record.created_at,
        updated_at=record.updated_at,
        redacted_for_privacy=True,
        policy_summary=policy_summary,
        ai_audit_events=audit_items,
        executions=execution_items,
    )
