"""Authorized officer dashboard & citizen grievance tracking/dispute endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.container import ServiceContainer
from app.api.dependencies import (
    get_complaint_workflow_service,
    get_container,
    require_canonical_roles,
    require_roles,
)
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.models.complaint import ComplaintRecord
from app.models.enums import CanonicalRole, Channel, ComplaintStatus, Role
from app.policy.runtime import RuntimeDecision
from app.schemas.phase8 import (
    AssignComplaintRequest,
    ChangeComplaintStatusRequest,
    CitizenClarificationSubmitRequest,
    CitizenComplaintDetailResponse,
    CitizenComplaintListResponse,
    CitizenComplaintSummaryItem,
    CitizenDisputeResolutionRequest,
    CitizenPolicyAnswersRequest,
    ComplaintCommunicationResponse,
    EscalateComplaintRequest,
    InternalNoteRequest,
    OfficerDashboardSummaryResponse,
    ProposeResolutionRequest,
    RequestClarificationRequest,
    StaffComplaintDetailResponse,
    StaffComplaintListItemResponse,
    StaffComplaintListResponse,
    TransferRightResponse,
)
from app.schemas.work_orders import CitizenTask
from app.services.authorization_service import ComplaintAccessAction
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.filing_progress import FilingResponse

staff_router = APIRouter(tags=["officer-dashboard"])
citizen_router = APIRouter(prefix="/citizen", tags=["citizen-tracking"])


_STAFF_READ_ROLES = require_canonical_roles(
    CanonicalRole.LOCAL_OFFICER,
    CanonicalRole.LOCAL_SUPERVISOR,
    CanonicalRole.AUTHORITY_HEAD,
    CanonicalRole.COLLECTOR,
    CanonicalRole.SYSTEM_ADMIN,
)
_STAFF_DECISION_ROLES = require_canonical_roles(
    CanonicalRole.LOCAL_OFFICER,
    CanonicalRole.LOCAL_SUPERVISOR,
    CanonicalRole.AUTHORITY_HEAD,
    CanonicalRole.COLLECTOR,
)


@staff_router.get("/staff/dashboard/summary", response_model=OfficerDashboardSummaryResponse)
async def get_officer_dashboard_summary(
    actor: Annotated[ActorContext, Depends(_STAFF_READ_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> OfficerDashboardSummaryResponse:
    """Return live operational KPI summary counts scoped to caller privileges."""
    summary = await workflow_service.get_dashboard_summary(actor)
    return OfficerDashboardSummaryResponse.from_summary(summary)


@staff_router.get("/staff/complaints", response_model=StaffComplaintListResponse)
async def list_staff_complaints(
    actor: Annotated[ActorContext, Depends(_STAFF_READ_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    category_code: Annotated[str | None, Query(max_length=64)] = None,
    department_code: Annotated[str | None, Query(max_length=64)] = None,
    complaint_status: Annotated[ComplaintStatus | None, Query(alias="status")] = None,
    urgency: Annotated[str | None, Query(max_length=16)] = None,
    originating_channel: Annotated[Channel | None, Query()] = None,
    sla_state: Annotated[str | None, Query(max_length=32)] = None,
    requires_human_review: Annotated[bool | None, Query()] = None,
    incident_linked: Annotated[bool | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> StaffComplaintListResponse:
    """Search and filter grievance queue for officers, supervisors, and admins."""
    items = await workflow_service.list_staff_complaints(
        actor,
        search=search,
        category_code=category_code,
        department_code=department_code,
        status=complaint_status,
        urgency=urgency,
        originating_channel=originating_channel,
        sla_state=sla_state,
        requires_human_review=requires_human_review,
        incident_linked=incident_linked,
        created_after=date_from,
        created_before=date_to,
        limit=limit,
        offset=offset,
        action=ComplaintAccessAction.VIEW,
    )
    return StaffComplaintListResponse(
        items=[StaffComplaintListItemResponse.from_item(i) for i in items],
        limit=limit,
        offset=offset,
    )


@staff_router.get("/staff/filing", response_model=FilingResponse)
async def list_complaints_being_filed(
    actor: Annotated[
        ActorContext,
        Depends(require_canonical_roles(CanonicalRole.COLLECTOR, CanonicalRole.SYSTEM_ADMIN)),
    ],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> FilingResponse:
    """Newest complaints and how far each of the six agents is with them."""
    return await workflow_service.list_filing(actor, limit=limit)


@staff_router.get("/staff/complaints/{complaint_id}", response_model=StaffComplaintDetailResponse)
async def get_staff_complaint_detail(
    complaint_id: str,
    actor: Annotated[ActorContext, Depends(_STAFF_READ_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
    include_rag: Annotated[bool, Query()] = True,
) -> StaffComplaintDetailResponse:
    """Retrieve complete operational workspace view for an authorized staff member."""
    detail = await workflow_service.get_staff_complaint_detail(
        actor,
        complaint_id,
        include_rag=include_rag,
    )
    return StaffComplaintDetailResponse.from_detail(detail)


@staff_router.get(
    "/staff/complaints/{complaint_id}/transfer", response_model=TransferRightResponse
)
async def get_transfer_right(
    complaint_id: str,
    actor: Annotated[ActorContext, Depends(_STAFF_READ_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> TransferRightResponse:
    """Say whether the caller may move this complaint to another department."""
    return TransferRightResponse.model_validate(
        await workflow_service.transfer_right(actor, complaint_id)
    )


@staff_router.post(
    "/complaints/{complaint_id}/assign",
    response_model=CitizenComplaintSummaryItem,
)
async def assign_complaint(
    complaint_id: str,
    payload: AssignComplaintRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(_STAFF_READ_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> CitizenComplaintSummaryItem:
    """Assign complaint to a department and/or officer cleanly with audit and notification."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    updated = await workflow_service.assign_complaint(
        actor,
        complaint_id=complaint_id,
        department_code=payload.department_code,
        officer_id=payload.officer_id,
        reason=payload.reason,
        request_id=req_id,
    )
    return CitizenComplaintSummaryItem.from_record(updated)


@staff_router.post(
    "/complaints/{complaint_id}/status",
    response_model=CitizenComplaintSummaryItem,
)
async def change_complaint_status(
    complaint_id: str,
    payload: ChangeComplaintStatusRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(_STAFF_DECISION_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> CitizenComplaintSummaryItem:
    """Update complaint lifecycle status respecting sensitive human sign-off rules."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    updated = await workflow_service.change_status(
        actor,
        complaint_id=complaint_id,
        new_status=payload.status,
        reason=payload.reason,
        request_id=req_id,
    )
    return CitizenComplaintSummaryItem.from_record(updated)


@staff_router.post(
    "/complaints/{complaint_id}/notes",
    response_model=ComplaintCommunicationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_complaint_internal_note(
    complaint_id: str,
    payload: InternalNoteRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(_STAFF_DECISION_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> ComplaintCommunicationResponse:
    """Record a confidential staff-only internal note."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    saved = await workflow_service.add_internal_note(
        actor,
        complaint_id=complaint_id,
        body=payload.body,
        request_id=req_id,
    )
    return ComplaintCommunicationResponse.from_record(saved)


@staff_router.post(
    "/complaints/{complaint_id}/request-clarification",
    response_model=ComplaintCommunicationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def request_complaint_clarification(
    complaint_id: str,
    payload: RequestClarificationRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(_STAFF_DECISION_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> ComplaintCommunicationResponse:
    """Send a citizen-visible clarification request and update complaint status."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    saved = await workflow_service.request_clarification(
        actor,
        complaint_id=complaint_id,
        question=payload.question,
        request_id=req_id,
    )
    return ComplaintCommunicationResponse.from_record(saved)


@staff_router.post(
    "/complaints/{complaint_id}/propose-resolution",
    response_model=CitizenComplaintSummaryItem,
)
async def propose_complaint_resolution(
    complaint_id: str,
    payload: ProposeResolutionRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(_STAFF_DECISION_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> CitizenComplaintSummaryItem:
    """Propose a resolution awaiting citizen confirmation or dispute."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    updated = await workflow_service.propose_resolution(
        actor,
        complaint_id=complaint_id,
        resolution_summary=payload.resolution_summary,
        request_id=req_id,
    )
    return CitizenComplaintSummaryItem.from_record(updated)


@staff_router.post(
    "/complaints/{complaint_id}/escalate",
    response_model=ComplaintCommunicationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def escalate_complaint_to_supervisor(
    complaint_id: str,
    payload: EscalateComplaintRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(_STAFF_DECISION_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> ComplaintCommunicationResponse:
    """Escalate grievance for supervisor attention with audit and alert."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    saved = await workflow_service.escalate_complaint(
        actor,
        complaint_id=complaint_id,
        reason=payload.reason,
        request_id=req_id,
    )
    return ComplaintCommunicationResponse.from_record(saved)


@citizen_router.get("/complaints", response_model=CitizenComplaintListResponse)
async def list_citizen_complaints(
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.STUDENT)),
    ],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CitizenComplaintListResponse:
    """List authenticated citizen's own complaints across intake channels."""
    records = await workflow_service.list_citizen_complaints(actor, limit=limit, offset=offset)
    return CitizenComplaintListResponse(
        items=[CitizenComplaintSummaryItem.from_record(r) for r in records]
    )


@citizen_router.get("/complaints/{complaint_id}", response_model=CitizenComplaintDetailResponse)
async def get_citizen_complaint_detail(
    complaint_id: str,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.STUDENT)),
    ],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> CitizenComplaintDetailResponse:
    """Retrieve citizen-safe complaint status and permitted updates strictly owned by caller."""
    rec, updates = await workflow_service.get_citizen_complaint_detail(actor, complaint_id)
    container = get_container(request)
    dept_name: str | None = None
    if rec.assigned_department_code:
        dept = await container.master_data_repository.get_department(rec.assigned_department_code)
        if dept is not None:
            dept_name = dept.department_name
    effective = await container.policy_service.case_runtime(rec.complaint_id)
    sla_hours = effective.sla_days * 24 if effective is not None else 168
    if effective is None:
        cats = await container.master_data_repository.list_by_category_code(
            rec.category_code,
            active_only=True,
        )
        if cats and cats[0].default_sla_days:
            sla_hours = cats[0].default_sla_days * 24
    sla_due_at = (
        effective.due_at
        if effective is not None
        else rec.created_at
        + timedelta(
            hours=sla_hours,
        )
    )
    return CitizenComplaintDetailResponse.from_pair(
        rec,
        updates,
        assigned_department_name=dept_name,
        sla_hours=sla_hours,
        sla_due_at=sla_due_at,
    ).model_copy(
        update={"effective_policy": effective, "work": await _shared_work(container, rec, actor)}
    )


async def _shared_work(
    container: ServiceContainer, record: ComplaintRecord, actor: ActorContext
) -> list[CitizenTask]:
    """Show the citizen how far each department is when several share the case."""
    orders = [
        order
        for order in await container.work_order_service.list_work_orders(
            record.complaint_id, actor=actor
        )
        if order.task_state is not None and order.task_state.mandatory
    ]
    codes = {order.department_code for order in orders}
    if len(codes) < 2 or await container.complaint_workflow_service.is_protected_case(
        record.complaint_id
    ):
        return []
    names = {}
    for code in codes:
        department = await container.master_data_repository.get_department(code)
        names[code] = department.department_name if department is not None else code.upper()
    return [
        CitizenTask(
            department_name=names[order.department_code],
            state=order.task_state.status,
            due_at=order.task_state.due_at,
        )
        for order in reversed(orders)
        if order.task_state is not None
    ]


@citizen_router.patch(
    "/complaints/{complaint_id}/policy-answers",
    response_model=RuntimeDecision,
)
async def save_policy_answers(
    complaint_id: str,
    payload: CitizenPolicyAnswersRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.STUDENT))],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> RuntimeDecision:
    record, _ = await workflow_service.get_citizen_complaint_detail(actor, complaint_id)
    return await get_container(request).policy_service.save_runtime_answers(
        record,
        payload.answers,
        actor_id=actor.actor_id,
    )


@citizen_router.post(
    "/complaints/{complaint_id}/clarify",
    response_model=CitizenComplaintSummaryItem,
)
async def submit_citizen_clarification(
    complaint_id: str,
    payload: CitizenClarificationSubmitRequest,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.STUDENT)),
    ],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> CitizenComplaintSummaryItem:
    """Respond to an active clarification request on an owned complaint."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    updated = await workflow_service.submit_citizen_clarification(
        actor,
        complaint_id=complaint_id,
        response_text=payload.response_text,
        request_id=req_id,
    )
    return CitizenComplaintSummaryItem.from_record(updated)


@citizen_router.post(
    "/complaints/{complaint_id}/resolution/confirm",
    response_model=CitizenComplaintSummaryItem,
)
async def confirm_complaint_resolution(
    complaint_id: str,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.STUDENT)),
    ],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> CitizenComplaintSummaryItem:
    """Citizen confirms proposed resolution (sensitive cases preserve supervisor sign-off)."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    updated = await workflow_service.citizen_confirm_resolution(
        actor,
        complaint_id=complaint_id,
        request_id=req_id,
    )
    return CitizenComplaintSummaryItem.from_record(updated)


@citizen_router.post(
    "/complaints/{complaint_id}/resolution/dispute",
    response_model=CitizenComplaintSummaryItem,
)
async def dispute_complaint_resolution(
    complaint_id: str,
    payload: CitizenDisputeResolutionRequest,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.STUDENT)),
    ],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> CitizenComplaintSummaryItem:
    """Citizen disputes resolution, atomically reopening grievance with audit & notice."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    updated = await workflow_service.citizen_dispute_resolution(
        actor,
        complaint_id=complaint_id,
        reason=payload.reason,
        request_id=req_id,
    )
    return CitizenComplaintSummaryItem.from_record(updated)


@staff_router.get("/staff/complaints/{complaint_id}/escalations")
async def list_staff_complaint_escalations(
    complaint_id: str,
    request: Request,
    actor: Annotated[ActorContext, Depends(_STAFF_READ_ROLES)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> dict[str, object]:
    """Return full escalation history and effective deadline for authorized staff."""
    from sqlalchemy import select

    from app.database.tables import complaint_escalations_table

    record = await workflow_service.enforce_complaint_department_scope(
        actor, complaint_id, action=ComplaintAccessAction.VIEW
    )
    db = get_container(request).database_manager
    if db is None:
        return {"complaint_id": record.complaint_id, "items": [], "latest": None}
    async with db.session_scope() as (session, _):
        rows = (
            (
                await session.execute(
                    select(complaint_escalations_table)
                    .where(complaint_escalations_table.c.complaint_id == record.complaint_id)
                    .order_by(complaint_escalations_table.c.sequence.asc())
                )
            )
            .mappings()
            .all()
        )
    items = [
        {
            "sequence": int(row["sequence"]),
            "level": int(row["level"]),
            "trigger_reason": str(row["trigger_reason"]),
            "previous_owner": row["previous_owner"],
            "owner_id": row["owner_id"],
            "original_due_at": row["original_due_at"].isoformat(),
            "previous_due_at": row["previous_due_at"].isoformat(),
            "due_at": row["due_at"].isoformat() if row["due_at"] else None,
            "human_intervention_required": int(row["level"]) >= 3 or row["owner_id"] is None,
            "created_at": row["created_at"].isoformat(),
        }
        for row in rows
    ]
    return {
        "complaint_id": record.complaint_id,
        "items": items,
        "latest": items[-1] if items else None,
    }


@citizen_router.get("/complaints/{complaint_id}/escalations")
async def list_citizen_complaint_escalations(
    complaint_id: str,
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.STUDENT))],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> dict[str, object]:
    """Return redacted escalation level and effective deadline without staff identities."""
    from sqlalchemy import select

    from app.database.tables import complaint_escalations_table

    record, _ = await workflow_service.get_citizen_complaint_detail(actor, complaint_id)
    db = get_container(request).database_manager
    if db is None:
        return {"complaint_id": record.complaint_id, "items": [], "latest": None}
    async with db.session_scope() as (session, _):
        rows = (
            (
                await session.execute(
                    select(complaint_escalations_table)
                    .where(complaint_escalations_table.c.complaint_id == record.complaint_id)
                    .order_by(complaint_escalations_table.c.sequence.asc())
                )
            )
            .mappings()
            .all()
        )
    items = [
        {
            "level": int(row["level"]),
            "trigger_reason": str(row["trigger_reason"]),
            "effective_due_at": row["due_at"].isoformat() if row["due_at"] else None,
            "original_due_at": row["original_due_at"].isoformat(),
            "awaiting_human_review": int(row["level"]) >= 3 or row["owner_id"] is None,
            "recorded_at": row["created_at"].isoformat(),
        }
        for row in rows
    ]
    return {
        "complaint_id": record.complaint_id,
        "items": items,
        "latest": items[-1] if items else None,
    }
