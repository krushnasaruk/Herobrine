"""Work orders, mock webhook sink/delivery history, priority breakdown, and AI resolution draft."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import desc, select, true, update
from sqlalchemy.dialects.postgresql import insert

from app.ai.sentiment import PriorityBreakdown, SentimentAnalyzer, compute_priority_breakdown
from app.api.dependencies import (
    get_app_settings,
    get_audit_sink,
    get_clock,
    get_complaint_repository,
    get_container,
    get_historical_retrieval_service,
    get_master_data_repository,
    require_roles,
)
from app.core.config import Settings
from app.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationAppError,
)
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.database.tables import (
    complaints_table,
    department_webhook_deliveries_table,
    policy_decisions_table,
    work_orders_table,
)
from app.historical.services.retrieval_service import HistoricalRetrievalService
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.master_data import MasterDataRepository
from app.models.audit import AuditEntry
from app.models.enums import ActorType, Role, SentimentLabel
from app.models.ids import parse_complaint_id
from app.services.work_order_workflow import ChangeWorkTask, TaskState, WorkOrderWorkflow

router = APIRouter(tags=["work_orders_and_webhooks"])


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
    """Persisted mock webhook delivery attempt."""

    delivery_id: UUID
    complaint_id: str
    department_code: str
    event_type: str
    endpoint_url: str
    delivery_status: str
    attempt_count: int
    http_status: int | None = None
    error_code: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    delivered_at: datetime | None = None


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
    is_ai_generated: bool = False
    model: str | None = None
    confidence: float | None = None
    source: str = "deterministic_template"
    proposed_summary: str
    recommended_steps: list[str]
    precedent_refs: list[str] = Field(default_factory=list)
    requires_supervisor_closure: bool = False
    disclaimer: str


class PriorityBreakdownResponse(BaseModel):
    """Explainable priority breakdown using severity, urgency, sentiment, and population."""

    complaint_id: str
    sentiment_label: SentimentLabel | None = None
    sentiment_confidence: float | None = None
    breakdown: PriorityBreakdown


_IN_MEMORY_WORK_ORDERS: dict[str, list[tuple[str, str, WorkOrderResponse]]] = {}
_IN_MEMORY_WEBHOOK_DELIVERIES: list[tuple[str, WebhookDeliveryResponse]] = []


def _canonical_id(raw_id: str) -> str:
    parse_complaint_id(raw_id)
    return raw_id.strip().upper()


def _enforce_dept_scope(actor: ActorContext, complaint_dept: str | None) -> None:
    if (
        actor.role == Role.OFFICER
        and actor.department_code
        and complaint_dept
        and complaint_dept.lower() != actor.department_code.lower()
    ):
        raise AuthorizationError(
            "Officer cannot access complaints outside their assigned department.",
            code="department_scope_violation",
        )


async def _dispatch_mock_webhook(
    *,
    container: Any,
    complaint_id: str,
    department_code: str,
    event_type: str,
    endpoint_url: str,
    payload: dict[str, Any],
    idempotency_key: str,
    now: datetime,
) -> WebhookDeliveryResponse:
    db = container.database_manager
    delivery_id = uuid4()
    if db is not None:
        async with db.session_scope() as (session, _):
            existing = (
                (
                    await session.execute(
                        select(department_webhook_deliveries_table).where(
                            department_webhook_deliveries_table.c.idempotency_key == idempotency_key
                        )
                    )
                )
                .mappings()
                .first()
            )
            if existing is not None:
                return WebhookDeliveryResponse(
                    delivery_id=existing["delivery_id"],
                    complaint_id=existing["complaint_id"],
                    department_code=existing["department_code"],
                    event_type=existing["event_type"],
                    endpoint_url=existing["endpoint_url"],
                    delivery_status=existing["delivery_status"],
                    attempt_count=existing["attempt_count"],
                    http_status=existing["http_status"],
                    error_code=existing["error_code"],
                    payload=dict(existing["payload"] or {}),
                    created_at=existing["created_at"],
                    delivered_at=existing["delivered_at"],
                )
            stmt = (
                department_webhook_deliveries_table.insert()
                .values(
                    delivery_id=delivery_id,
                    complaint_id=complaint_id,
                    department_code=department_code,
                    event_type=event_type,
                    endpoint_url=endpoint_url,
                    delivery_status="delivered",
                    attempt_count=1,
                    max_attempts=3,
                    http_status=200,
                    error_code=None,
                    idempotency_key=idempotency_key,
                    payload=payload,
                    created_at=now,
                    updated_at=now,
                    delivered_at=now,
                )
                .returning(*department_webhook_deliveries_table.c)
            )
            row = (await session.execute(stmt)).mappings().one()
            return WebhookDeliveryResponse(
                delivery_id=row["delivery_id"],
                complaint_id=row["complaint_id"],
                department_code=row["department_code"],
                event_type=row["event_type"],
                endpoint_url=row["endpoint_url"],
                delivery_status=row["delivery_status"],
                attempt_count=row["attempt_count"],
                http_status=row["http_status"],
                error_code=row["error_code"],
                payload=dict(row["payload"] or {}),
                created_at=row["created_at"],
                delivered_at=row["delivered_at"],
            )

    for existing_key, item in _IN_MEMORY_WEBHOOK_DELIVERIES:
        if existing_key == idempotency_key:
            return item
    resp = WebhookDeliveryResponse(
        delivery_id=delivery_id,
        complaint_id=complaint_id,
        department_code=department_code,
        event_type=event_type,
        endpoint_url=endpoint_url,
        delivery_status="delivered",
        attempt_count=1,
        http_status=200,
        error_code=None,
        payload=payload,
        created_at=now,
        delivered_at=now,
    )
    _IN_MEMORY_WEBHOOK_DELIVERIES.insert(0, (idempotency_key, resp))
    return resp


@router.post(
    "/staff/complaints/{complaint_id}/work-orders",
    response_model=WorkOrderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_work_order(
    complaint_id: str,
    payload: WorkOrderCreateRequest,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    master_data_repo: Annotated[MasterDataRepository, Depends(get_master_data_repository)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> WorkOrderResponse:
    """Create a department work order and dispatch an observable mock webhook event."""
    cid = _canonical_id(complaint_id)
    container = get_container(request)
    record = await container.complaint_workflow_service.enforce_complaint_department_scope(
        actor, cid
    )

    if payload.target_department and actor.role not in {Role.SUPERVISOR, Role.ADMIN}:
        raise AuthorizationError("Only a supervisor or admin can select a task department.")
    dept_code = (
        (payload.target_department or "").strip().lower()
        or record.assigned_department_code
        or actor.department_code
        or "d001"
    )
    dept = await master_data_repo.get_department(dept_code)
    if payload.target_department and (dept is None or not dept.is_active):
        raise ValidationAppError("Task department must be active.")
    effective = await container.policy_service.case_runtime(cid)
    endpoint_url = (
        dept.mock_webhook_endpoint
        if dept is not None and dept.mock_webhook_endpoint
        else f"mock://webhook/{dept_code.upper()}"
    )
    now = clock.now_utc()
    wo_id = uuid4()
    wo_ref = f"WO-{now.year}-{wo_id.hex[:8].upper()}"
    requested_key = payload.idempotency_key or str(wo_id)
    encoded_scope = json.dumps(["work_order_create", cid, requested_key]).encode()
    idem_key = f"wo:{hashlib.sha256(encoded_scope).hexdigest()}"
    data = payload.model_dump(mode="json", exclude={"idempotency_key"})
    data.update(title=payload.title.strip(), instructions=payload.instructions.strip())
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    db = container.database_manager

    if db is None and any(
        (
            payload.mandatory,
            payload.requires_evidence,
            payload.prerequisites,
            payload.incident_id,
        )
    ):
        raise ServiceUnavailableError("Task plans require PostgreSQL persistence.")

    if db is not None:
        workflow = WorkOrderWorkflow(db, clock)
        async with (
            db.transaction(),
            db.advisory_lock(811_263_592),
            db.session_scope() as (session, _),
        ):
            if payload.incident_id is not None:
                await workflow.validate_incident(cid, payload.incident_id)
            status_now = await session.scalar(
                select(complaints_table.c.status)
                .where(
                    complaints_table.c.complaint_id == cid,
                )
                .with_for_update()
            )
            if payload.mandatory and status_now in {"resolved", "closed", "resolution_proposed"}:
                raise ConflictError("Reopen the complaint before adding mandatory work.")
            if payload.idempotency_key:
                legacy = (
                    (
                        await session.execute(
                            select(work_orders_table).where(
                                work_orders_table.c.complaint_id == cid,
                                work_orders_table.c.idempotency_key == payload.idempotency_key,
                                work_orders_table.c.request_digest.is_(None),
                            )
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if legacy is not None:
                    if (
                        legacy["title"] != data["title"]
                        or legacy["instructions"] != data["instructions"]
                        or legacy["priority"] != data["priority"]
                        or (
                            payload.assigned_officer_id is not None
                            and legacy["assigned_officer_id"] != payload.assigned_officer_id
                        )
                    ):
                        raise ConflictError("Idempotency key already used for different work.")
                    return WorkOrderResponse.model_validate(legacy)
            stmt = (
                insert(work_orders_table)
                .values(
                    work_order_id=wo_id,
                    work_order_ref=wo_ref,
                    complaint_id=cid,
                    department_code=dept_code,
                    assigned_officer_id=payload.assigned_officer_id or record.assigned_officer_id,
                    title=data["title"],
                    instructions=data["instructions"],
                    status="dispatched",
                    priority=payload.priority,
                    created_by=actor.actor_id,
                    is_mock_dispatch=True,
                    idempotency_key=idem_key,
                    request_digest=digest,
                    incident_id=payload.incident_id,
                    due_at=payload.due_at
                    or (effective.due_at if effective else record.created_at + timedelta(days=7)),
                    mandatory=payload.mandatory,
                    requires_evidence=payload.requires_evidence,
                    dispatched_at=now,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(
                    index_elements=[work_orders_table.c.idempotency_key],
                    index_where=work_orders_table.c.idempotency_key.is_not(None),
                )
                .returning(*work_orders_table.c)
            )
            row = (await session.execute(stmt)).mappings().one_or_none()
            if row is None:
                winner = (
                    (
                        await session.execute(
                            select(work_orders_table).where(
                                work_orders_table.c.idempotency_key == idem_key,
                                work_orders_table.c.complaint_id == cid,
                            )
                        )
                    )
                    .mappings()
                    .one()
                )
                if winner["request_digest"] != digest:
                    raise ConflictError("Idempotency key already used for different work.")
                return WorkOrderResponse.model_validate(winner)
            await workflow.add_dependencies(wo_id, payload.prerequisites)
            wo_resp = WorkOrderResponse.model_validate(row)
            await _record_dispatch(
                container, audit_sink, actor, wo_resp, endpoint_url, idem_key, now
            )
            return wo_resp
    else:
        existing_list = _IN_MEMORY_WORK_ORDERS.setdefault(cid, [])
        for existing_key, existing_digest, existing_wo in existing_list:
            if existing_key == idem_key:
                if existing_digest != digest:
                    raise ConflictError("Idempotency key already used for different work.")
                return existing_wo
        wo_resp = WorkOrderResponse(
            work_order_id=wo_id,
            work_order_ref=wo_ref,
            complaint_id=cid,
            department_code=dept_code,
            assigned_officer_id=payload.assigned_officer_id or record.assigned_officer_id,
            title=payload.title.strip(),
            instructions=payload.instructions.strip(),
            status="dispatched",
            priority=payload.priority,
            created_by=actor.actor_id,
            is_mock_dispatch=True,
            dispatched_at=now,
            created_at=now,
        )
        existing_list.insert(0, (idem_key, digest, wo_resp))

    await _record_dispatch(container, audit_sink, actor, wo_resp, endpoint_url, idem_key, now)
    return wo_resp


async def _record_dispatch(
    container: Any,
    audit_sink: AuditSink,
    actor: ActorContext,
    wo_resp: WorkOrderResponse,
    endpoint_url: str,
    idem_key: str,
    now: datetime,
) -> None:
    cid = wo_resp.complaint_id
    dept_code = wo_resp.department_code
    await _dispatch_mock_webhook(
        container=container,
        complaint_id=cid,
        department_code=dept_code,
        event_type="work_order_dispatched",
        endpoint_url=endpoint_url,
        payload={
            "work_order_ref": wo_resp.work_order_ref,
            "title": wo_resp.title,
            "priority": wo_resp.priority,
            "department_code": dept_code,
        },
        idempotency_key=f"wh:{idem_key}",
        now=now,
    )
    await audit_sink.record(
        AuditEntry(
            complaint_id=cid,
            actor_type=ActorType.USER,
            actor_id=actor.actor_id,
            action="work_order_dispatched",
            timestamp=now,
            reason=f"Work order {wo_resp.work_order_ref} dispatched to {dept_code}.",
            request_id=request_id_var.get(),
            metadata={
                "work_order_ref": wo_resp.work_order_ref,
                "department_code": dept_code,
                "priority": wo_resp.priority,
                "mock_webhook_endpoint": endpoint_url,
            },
        )
    )


@router.get(
    "/staff/complaints/{complaint_id}/work-orders",
    response_model=list[WorkOrderResponse],
)
async def list_work_orders(
    complaint_id: str,
    request: Request,
    clock: Annotated[Clock, Depends(get_clock)],
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
) -> list[WorkOrderResponse]:
    """List work orders for a complaint."""
    cid = _canonical_id(complaint_id)
    case_scope = True
    try:
        await get_container(request).complaint_workflow_service.enforce_complaint_department_scope(
            actor,
            cid,
        )
    except AuthorizationError:
        if not actor.department_code:
            raise
        case_scope = False

    db = get_container(request).database_manager
    if db is not None:
        workflow = WorkOrderWorkflow(db, clock)
        async with db.session_scope() as (session, _):
            rows = (
                (
                    await session.execute(
                        select(work_orders_table)
                        .where(
                            work_orders_table.c.complaint_id == cid,
                            (work_orders_table.c.department_code == actor.department_code)
                            if not case_scope
                            else true(),
                        )
                        .order_by(desc(work_orders_table.c.created_at))
                    )
                )
                .mappings()
                .all()
            )
            return [
                WorkOrderResponse(
                    task_state=(await workflow.get_state(r["work_order_id"], actor))
                    if actor.role == Role.ADMIN
                    or not actor.department_code
                    or actor.department_code == r["department_code"]
                    else None,
                    work_order_id=r["work_order_id"],
                    work_order_ref=r["work_order_ref"],
                    complaint_id=r["complaint_id"],
                    department_code=r["department_code"],
                    assigned_officer_id=r["assigned_officer_id"],
                    title=r["title"],
                    instructions=r["instructions"],
                    status=r["status"],
                    priority=r["priority"],
                    created_by=r["created_by"],
                    is_mock_dispatch=r["is_mock_dispatch"],
                    dispatched_at=r["dispatched_at"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]
    return [
        wo
        for _, _, wo in _IN_MEMORY_WORK_ORDERS.get(cid, [])
        if case_scope or wo.department_code == actor.department_code
    ]


@router.patch("/staff/work-orders/{task_id}", response_model=TaskState)
async def change_work_task(
    task_id: UUID,
    payload: ChangeWorkTask,
    request: Request,
    actor: Annotated[
        ActorContext, Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN))
    ],
    clock: Annotated[Clock, Depends(get_clock)],
) -> TaskState:
    db = get_container(request).database_manager
    if db is None:
        raise ServiceUnavailableError("Task plans require PostgreSQL persistence.")
    return await WorkOrderWorkflow(db, clock).change(task_id, actor, payload)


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
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    complaint_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[WebhookDeliveryResponse]:
    """List mock webhook delivery attempts for inspection in dashboard/admin."""
    db = get_container(request).database_manager
    dept_filter = actor.department_code if actor.role != Role.ADMIN else None
    if db is not None:
        async with db.session_scope() as (session, _):
            stmt = select(department_webhook_deliveries_table)
            if complaint_id:
                stmt = stmt.where(
                    department_webhook_deliveries_table.c.complaint_id
                    == _canonical_id(complaint_id)
                )
            if dept_filter:
                stmt = stmt.where(
                    department_webhook_deliveries_table.c.department_code == dept_filter
                )
            rows = (
                (
                    await session.execute(
                        stmt.order_by(desc(department_webhook_deliveries_table.c.created_at)).limit(
                            limit
                        )
                    )
                )
                .mappings()
                .all()
            )
            return [
                WebhookDeliveryResponse(
                    delivery_id=r["delivery_id"],
                    complaint_id=r["complaint_id"],
                    department_code=r["department_code"],
                    event_type=r["event_type"],
                    endpoint_url=r["endpoint_url"],
                    delivery_status=r["delivery_status"],
                    attempt_count=r["attempt_count"],
                    http_status=r["http_status"],
                    error_code=r["error_code"],
                    payload=dict(r["payload"] or {}),
                    created_at=r["created_at"],
                    delivered_at=r["delivered_at"],
                )
                for r in rows
            ]
    items = [resp for _, resp in _IN_MEMORY_WEBHOOK_DELIVERIES]
    if complaint_id:
        cid = _canonical_id(complaint_id)
        items = [i for i in items if i.complaint_id == cid]
    if dept_filter:
        items = [i for i in items if i.department_code == dept_filter]
    return items[:limit]


@router.post(
    "/staff/webhooks/deliveries/{delivery_id}/retry",
    response_model=WebhookDeliveryResponse,
)
async def retry_webhook_delivery(
    delivery_id: UUID,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    clock: Annotated[Clock, Depends(get_clock)],
) -> WebhookDeliveryResponse:
    """Retry a webhook delivery to the mock sink and record updated attempt count."""
    now = clock.now_utc()
    db = get_container(request).database_manager
    if db is not None:
        async with db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        update(department_webhook_deliveries_table)
                        .where(
                            department_webhook_deliveries_table.c.delivery_id == delivery_id,
                            (
                                department_webhook_deliveries_table.c.department_code
                                == actor.department_code
                            )
                            if actor.department_code and actor.role != Role.ADMIN
                            else true(),
                        )
                        .values(
                            delivery_status="delivered",
                            attempt_count=department_webhook_deliveries_table.c.attempt_count + 1,
                            http_status=200,
                            error_code=None,
                            updated_at=now,
                            delivered_at=now,
                        )
                        .returning(*department_webhook_deliveries_table.c)
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise NotFoundError("Webhook delivery not found.", code="delivery_not_found")
            return WebhookDeliveryResponse(
                delivery_id=row["delivery_id"],
                complaint_id=row["complaint_id"],
                department_code=row["department_code"],
                event_type=row["event_type"],
                endpoint_url=row["endpoint_url"],
                delivery_status=row["delivery_status"],
                attempt_count=row["attempt_count"],
                http_status=row["http_status"],
                error_code=row["error_code"],
                payload=dict(row["payload"] or {}),
                created_at=row["created_at"],
                delivered_at=row["delivered_at"],
            )
    for idx, (k, item) in enumerate(_IN_MEMORY_WEBHOOK_DELIVERIES):
        if item.delivery_id == delivery_id:
            updated = item.model_copy(
                update={
                    "delivery_status": "delivered",
                    "attempt_count": item.attempt_count + 1,
                    "http_status": 200,
                    "delivered_at": now,
                }
            )
            _IN_MEMORY_WEBHOOK_DELIVERIES[idx] = (k, updated)
            return updated
    raise NotFoundError("Webhook delivery not found.", code="delivery_not_found")


@router.get(
    "/complaints/{complaint_id}/priority",
    response_model=PriorityBreakdownResponse,
)
async def get_complaint_priority(
    complaint_id: str,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    complaint_repo: Annotated[ComplaintRepository, Depends(get_complaint_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> PriorityBreakdownResponse:
    """Return explainable priority breakdown (severity, urgency, sentiment, population)."""
    cid = _canonical_id(complaint_id)
    record = await complaint_repo.get_by_id(cid)
    if record is None:
        raise NotFoundError(f"Complaint '{cid}' not found.", code="complaint_not_found")
    _enforce_dept_scope(actor, record.assigned_department_code)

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
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    retrieval_service: Annotated[
        HistoricalRetrievalService, Depends(get_historical_retrieval_service)
    ],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> AIResolutionDraftResponse:
    """Generate an AI-proposed resolution draft for officer review (never auto-closes)."""
    cid = _canonical_id(complaint_id)
    container = get_container(request)
    record = await container.complaint_workflow_service.enforce_complaint_department_scope(
        actor, cid
    )
    decisions = await container.policy_repository.list_decisions_for_complaint(cid)
    is_sensitive = any(d.sensitive or d.identity_hiding_required for d in decisions)

    evidence = await retrieval_service.retrieve_evidence(
        query_text=record.description,
        actor_id=actor.actor_id,
        category_code=record.category_code,
        complaint_id=cid,
        sensitive_mode=is_sensitive,
        request_id=request_id_var.get(),
    )
    precedent_refs = (
        [str(c.historical_case_id) for c in evidence.results[:3]] if evidence.results else []
    )
    dept_label = record.assigned_department_code or "assigned department"

    steps = [
        f"Arrange inspection with {dept_label}.",
        "Record the observed issue, the corrective work and the inspection result.",
        "Attach verified evidence before submitting a resolution for citizen confirmation.",
    ]
    if is_sensitive:
        steps.append("A supervisor must sign off after citizen confirmation.")
    summary = "Record what was verified on site and what corrective work was completed."
    now = clock.now_utc()
    await audit_sink.record(
        AuditEntry(
            complaint_id=cid,
            actor_type=ActorType.USER,
            actor_id=actor.actor_id,
            component_id="ai_resolution_assistant",
            action="resolution_checklist_prepared",
            timestamp=now,
            reason="Prepared an inspection checklist with precedent references.",
            request_id=request_id_var.get(),
            metadata={
                "precedent_count": len(precedent_refs),
                "requires_supervisor_closure": is_sensitive,
            },
        )
    )
    return AIResolutionDraftResponse(
        complaint_id=cid,
        proposed_summary=summary,
        recommended_steps=steps,
        precedent_refs=precedent_refs,
        requires_supervisor_closure=is_sensitive,
        disclaimer=(
            "Checklist only. Verify the work before proposing resolution. "
            "sensitive cases cannot be auto-closed."
        ),
    )
