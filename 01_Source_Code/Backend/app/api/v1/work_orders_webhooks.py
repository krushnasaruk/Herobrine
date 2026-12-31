"""Work orders, mock webhook sink/delivery history, priority breakdown, and AI resolution draft."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from app.ai.resolution_draft import EvidenceNote
from app.ai.sentiment import PriorityBreakdown, SentimentAnalyzer, compute_priority_breakdown
from app.api.dependencies import (
    get_app_settings,
    get_audit_sink,
    get_clock,
    get_complaint_workflow_service,
    get_container,
    get_historical_retrieval_service,
    get_policy_repository,
    require_canonical_roles,
)
from app.core.config import Settings
from app.core.errors import AuthorizationError, ServiceUnavailableError
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.database.tables import policy_decisions_table
from app.historical.services.retrieval_service import HistoricalRetrievalService
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.policy import PolicyRepository
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, CanonicalRole, SentimentLabel
from app.models.ids import parse_complaint_id
from app.schemas.work_orders import (
    ChangeWorkTask,
    StaffTask,
    TaskState,
    WebhookDeliveryResponse,
    WorkOrderCreateRequest,
    WorkOrderResponse,
)
from app.services.authorization_service import ComplaintAccessAction
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.department_plan import DepartmentPlan, DepartmentPlanService

router = APIRouter(tags=["work_orders_and_webhooks"])


class MockWebhookSinkRequest(BaseModel):
    """Payload accepted by the local mock webhook sink receiver."""

    event_id: str | None = None
    complaint_id: str
    department_code: str
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)


class MockWebhookSinkResponse(BaseModel):
    """Acknowledgement returned by the mock webhook sink."""

    received: bool = True
    sink: str = "takrarsetu_mock_webhook_sink"
    event_id: str
    http_status: int = 200
    received_at: datetime


class AIResolutionDraftResponse(BaseModel):
    """AI-proposed resolution draft (never auto-closes; requires human & citizen confirmation)."""

    complaint_id: str
    is_ai_generated: bool
    # Empty for the fixed checklist, which no model wrote.
    model: str | None = None
    source: str = "deterministic_template"
    # The model gives no trustworthy score for a draft, so none is invented.
    confidence: float | None = None
    proposed_summary: str
    recommended_steps: list[str]
    evidence_notes: list[EvidenceNote] = Field(default_factory=list)
    precedent_refs: list[str] = Field(default_factory=list)
    requires_supervisor_closure: bool = False
    disclaimer: str


class PriorityBreakdownResponse(BaseModel):
    """Explainable priority breakdown using severity, urgency, sentiment, and population."""

    complaint_id: str
    sentiment_label: SentimentLabel | None = None
    sentiment_confidence: float | None = None
    breakdown: PriorityBreakdown


def _canonical_id(raw_id: str) -> str:
    parse_complaint_id(raw_id)
    return raw_id.strip().upper()


_WORK_ORDER_STAFF = require_canonical_roles(
    CanonicalRole.LOCAL_OFFICER,
    CanonicalRole.LOCAL_SUPERVISOR,
    CanonicalRole.SYSTEM_ADMIN,
)


@router.post(
    "/staff/complaints/{complaint_id}/work-orders",
    response_model=WorkOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_work_order(
    complaint_id: str,
    payload: WorkOrderCreateRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(_WORK_ORDER_STAFF)],
) -> WorkOrderResponse:
    """Create a department work order and report the true state of its dispatch."""
    container = get_container(request)
    record = await container.complaint_workflow_service.enforce_complaint_department_scope(
        actor, _canonical_id(complaint_id), action=ComplaintAccessAction.MANAGE
    )
    if payload.target_department and actor.canonical_role is not CanonicalRole.LOCAL_SUPERVISOR:
        raise AuthorizationError("Only a supervisor can select a task department.")
    result = await container.work_order_service.create_and_dispatch(
        record,
        payload,
        department_code=(
            (payload.target_department or "").strip().lower()
            or record.assigned_department_code
            or actor.department_code
            or "d001"
        ),
        actor_id=actor.actor_id,
        request_id=request_id_var.get(),
    )
    return result.order


@router.get(
    "/staff/complaints/{complaint_id}/work-orders",
    response_model=list[WorkOrderResponse],
)
async def list_work_orders(
    complaint_id: str,
    request: Request,
    actor: Annotated[ActorContext, Depends(_WORK_ORDER_STAFF)],
) -> list[WorkOrderResponse]:
    """List a complaint's work orders; another department sees only its own tasks."""
    cid = _canonical_id(complaint_id)
    container = get_container(request)
    own_tasks_only = None
    try:
        await container.complaint_workflow_service.enforce_complaint_department_scope(
            actor, cid, action=ComplaintAccessAction.VIEW
        )
    except AuthorizationError:
        if not actor.department_code:
            raise
        own_tasks_only = actor.department_code
    return list(
        await container.work_order_service.list_work_orders(
            cid, actor=actor, department_code=own_tasks_only
        )
    )


@router.patch("/staff/work-orders/{task_id}", response_model=TaskState)
async def change_work_task(
    task_id: UUID,
    payload: ChangeWorkTask,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR)
        ),
    ],
) -> TaskState:
    """Record progress, verify, transfer or link one field task."""
    container = get_container(request)
    workflow = container.complaint_workflow_service
    complaint_id = await container.work_order_service.complaint_of_task(task_id)
    await workflow.enforce_change_without_department(actor, complaint_id)
    if (
        payload.action == "transfer"
        and actor.canonical_role is CanonicalRole.LOCAL_OFFICER
        and complaint_id
        and await workflow.is_protected_case(complaint_id)
    ):
        raise AuthorizationError("Only a supervisor can move the work of a protected case.")
    return await container.work_order_service.change_task(task_id, actor, payload)


@router.get("/staff/tasks", response_model=list[StaffTask])
async def list_department_tasks(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR)
        ),
    ],
) -> list[StaffTask]:
    """List the open tasks of the caller's department, also for cases another one leads."""
    container = get_container(request)
    orders = await container.work_order_service.list_open(
        actor.department_code.strip().lower() if actor.department_code else None
    )
    names = {
        department.department_code: department.department_name
        for department in await container.master_data_repository.list_departments(
            active_only=False, limit=500
        )
    }
    return await container.complaint_workflow_service.describe_tasks(actor, orders, names)


async def _plan_for(
    complaint_id: str, request: Request, actor: ActorContext
) -> tuple[ComplaintRecord, DepartmentPlanService, DepartmentPlan]:
    container = get_container(request)
    record = await container.complaint_workflow_service.enforce_complaint_department_scope(
        actor, _canonical_id(complaint_id), action=ComplaintAccessAction.MANAGE
    )
    plans = container.department_plans
    if plans is None or not plans.available:
        raise ServiceUnavailableError("Task plans require PostgreSQL persistence.")
    return record, plans, await plans.build(record, await plans.suggest(record))


_PLANNER = require_canonical_roles(CanonicalRole.LOCAL_SUPERVISOR)


@router.get("/staff/complaints/{complaint_id}/department-plan", response_model=DepartmentPlan)
async def preview_department_plan(
    complaint_id: str, request: Request, actor: Annotated[ActorContext, Depends(_PLANNER)]
) -> DepartmentPlan:
    """Show which departments the complaint needs and who must finish first."""
    return (await _plan_for(complaint_id, request, actor))[2]


@router.post(
    "/staff/complaints/{complaint_id}/department-plan", response_model=list[WorkOrderResponse]
)
async def apply_department_plan(
    complaint_id: str, request: Request, actor: Annotated[ActorContext, Depends(_PLANNER)]
) -> list[WorkOrderResponse]:
    """Create one linked task for each department. A repeat adds nothing."""
    record, plans, plan = await _plan_for(complaint_id, request, actor)
    return await plans.apply(
        record, plan, actor_id=actor.actor_id, request_id=request_id_var.get()
    )


@router.post("/webhooks/mock-sink", response_model=MockWebhookSinkResponse)
async def receive_mock_webhook(
    payload: MockWebhookSinkRequest,
    clock: Annotated[Clock, Depends(get_clock)],
) -> MockWebhookSinkResponse:
    """Observable mock webhook sink receiver for department & work-order events."""
    return MockWebhookSinkResponse(
        received=True,
        event_id=payload.event_id or str(uuid4()),
        http_status=200,
        received_at=clock.now_utc(),
    )


@router.get(
    "/staff/webhooks/deliveries",
    response_model=list[WebhookDeliveryResponse],
)
async def list_webhook_deliveries(
    request: Request,
    actor: Annotated[ActorContext, Depends(_WORK_ORDER_STAFF)],
    complaint_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[WebhookDeliveryResponse]:
    """List mock webhook delivery attempts for inspection in dashboard/admin."""
    deliveries = await get_container(request).work_order_service.list_deliveries(
        complaint_id=_canonical_id(complaint_id) if complaint_id else None,
        department_code=(
            actor.department_code
            if actor.canonical_role is not CanonicalRole.SYSTEM_ADMIN
            else None
        ),
        limit=limit,
    )
    return list(deliveries)


@router.post(
    "/staff/webhooks/deliveries/{delivery_id}/retry",
    response_model=WebhookDeliveryResponse,
)
async def retry_webhook_delivery(
    delivery_id: UUID,
    request: Request,
    actor: Annotated[ActorContext, Depends(_WORK_ORDER_STAFF)],
) -> WebhookDeliveryResponse:
    """Send an undelivered event again and record its true outcome."""
    container = get_container(request)
    await container.complaint_workflow_service.enforce_change_without_department(
        actor, await container.work_order_service.complaint_of_delivery(delivery_id)
    )
    return await container.work_order_service.retry_delivery(
        delivery_id,
        actor_id=actor.actor_id,
        department_scope=(
            actor.department_code
            if actor.canonical_role is not CanonicalRole.SYSTEM_ADMIN
            else None
        ),
        request_id=request_id_var.get(),
    )


@router.get(
    "/complaints/{complaint_id}/priority",
    response_model=PriorityBreakdownResponse,
)
async def get_complaint_priority(
    complaint_id: str,
    request: Request,
    actor: Annotated[ActorContext, Depends(_WORK_ORDER_STAFF)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> PriorityBreakdownResponse:
    """Return explainable priority breakdown (severity, urgency, sentiment, population)."""
    cid = _canonical_id(complaint_id)
    record = await workflow_service.enforce_complaint_department_scope(
        actor, cid, action=ComplaintAccessAction.VIEW
    )

    sentiment_label = record.sentiment_label
    sentiment_conf = record.sentiment_confidence
    if sentiment_label is None:
        res = SentimentAnalyzer(settings=settings, clock=clock).analyze(record.description)
        if res is not None:
            sentiment_label = res.label
            sentiment_conf = res.confidence

    is_sensitive = False
    db = get_container(request).database_manager
    if db is not None:
        async with db.session_scope() as (session, _):
            pol = (
                await session.execute(
                    select(policy_decisions_table.c.sensitive)
                    .where(policy_decisions_table.c.complaint_id == cid)
                    .order_by(desc(policy_decisions_table.c.created_at))
                    .limit(1)
                )
            ).scalar_one_or_none()
            is_sensitive = bool(pol)

    breakdown = compute_priority_breakdown(
        urgency=record.urgency,
        sentiment=sentiment_label,
        text=record.description,
        is_sensitive=is_sensitive,
    )
    return PriorityBreakdownResponse(
        complaint_id=cid,
        sentiment_label=sentiment_label,
        sentiment_confidence=sentiment_conf,
        breakdown=breakdown,
    )


@router.post(
    "/staff/complaints/{complaint_id}/ai-resolution-draft",
    response_model=AIResolutionDraftResponse,
)
async def generate_ai_resolution_draft(
    complaint_id: str,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR)
        ),
    ],
    retrieval_service: Annotated[
        HistoricalRetrievalService, Depends(get_historical_retrieval_service)
    ],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    policy_repo: Annotated[PolicyRepository, Depends(get_policy_repository)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> AIResolutionDraftResponse:
    """Generate an AI-proposed resolution draft for officer review (never auto-closes)."""
    cid = _canonical_id(complaint_id)
    container = get_container(request)
    record = await container.complaint_workflow_service.enforce_complaint_department_scope(
        actor, cid
    )
    decisions = await policy_repo.list_decisions_for_complaint(cid)
    # Without a stored decision the case is treated as sensitive.
    is_sensitive = not decisions or any(
        d.sensitive or d.identity_hiding_required for d in decisions
    )

    evidence = await retrieval_service.retrieve_evidence(
        query_text=record.description,
        actor_id=actor.actor_id,
        category_code=record.category_code,
        complaint_id=cid,
        sensitive_mode=is_sensitive,
        request_id=request_id_var.get(),
    )
    draft = await container.resolution_draft_service.draft(
        record, evidence, sensitive=is_sensitive
    )
    await audit_sink.record(
        AuditEntry(
            complaint_id=cid,
            actor_type=ActorType.AI_SYSTEM if draft.is_ai_generated else ActorType.SYSTEM,
            actor_id=(
                "ai_system:resolution_assistant"
                if draft.is_ai_generated
                else "system:resolution_template"
            ),
            component_id="ai_resolution_assistant",
            action="ai_resolution_draft_generated",
            timestamp=clock.now_utc(),
            reason=(
                "Drafted a resolution for officer review with the configured model."
                if draft.is_ai_generated
                else "Offered a fixed template because the model was not used."
            ),
            request_id=request_id_var.get(),
            metadata={
                "model": draft.model,
                "fallback_code": draft.fallback_code,
                "precedent_count": len(evidence.results),
                "unsupported_notes_removed": draft.unsupported_notes_removed,
                "requires_supervisor_closure": is_sensitive,
            },
        )
    )
    label = "[AI-Generated Draft]" if draft.is_ai_generated else "[Template]"
    return AIResolutionDraftResponse(
        complaint_id=cid,
        is_ai_generated=draft.is_ai_generated,
        model=draft.model if draft.is_ai_generated else None,
        source="shared_model" if draft.is_ai_generated else "deterministic_template",
        proposed_summary=f"{label} {draft.output.proposed_summary}",
        recommended_steps=[
            *draft.output.recommended_steps,
            *(["Sensitive case: supervisor sign-off is mandatory."] if is_sensitive else []),
        ],
        evidence_notes=list(draft.output.evidence_notes),
        precedent_refs=[hit.historical_case_id for hit in evidence.results[:3]],
        requires_supervisor_closure=is_sensitive,
        disclaimer=(
            "AI-generated draft only. Check every statement before you use it; the citizen "
            "confirms the result, and sensitive cases cannot be auto-closed."
            if draft.is_ai_generated
            else "The AI model was not used for this case. This is a fixed template to fill in."
        ),
    )
