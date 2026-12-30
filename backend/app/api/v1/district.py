"""District view for the collector and senior officers, and location checks for staff."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import (
    get_complaint_workflow_service,
    get_container,
    require_canonical_roles,
)
from app.core.errors import ServiceUnavailableError
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.models.audit import AuditEntry
from app.models.enums import (
    ActorType,
    CanonicalRole,
    CommunicationEntryType,
    CommunicationVisibility,
    NotificationChannel,
    NotificationEventType,
)
from app.models.phase8 import ComplaintCommunicationRecord
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.district_overview import DistrictOverview
from app.services.location_signals import LocationSignals

router = APIRouter(tags=["district"])

SeniorActor = Annotated[
    ActorContext,
    Depends(require_canonical_roles(CanonicalRole.COLLECTOR, CanonicalRole.AUTHORITY_HEAD)),
]


class CaseCounts(BaseModel):
    """How many complaints, how many still open, late or escalated."""

    total: int
    open: int
    late: int
    escalated: int


class NamedCounts(CaseCounts):
    """Counts of one taluka, town or department."""

    name: str
    reopened: int = 0


class LevelCount(BaseModel):
    """Open cases at one escalation level; level 0 was never escalated."""

    level: int
    cases: int


class ChainStep(BaseModel):
    """One level of the administration."""

    title: str
    role: str
    offices: int
    people: int


class DistrictCase(BaseModel):
    """One case in the list that needs attention."""

    complaint_id: str
    category_label: str
    status: str
    area: str
    department_name: str
    owner_id: str | None
    level: int
    due_at: datetime | None
    late: bool
    sensitive: bool
    dispute_count: int = 0
    pending_supervisor_review: bool = False


class DistrictOverviewResponse(BaseModel):
    """Everything on the district page."""

    scope: str
    generated_at: datetime
    totals: CaseCounts
    levels: list[LevelCount]
    areas: list[NamedCounts]
    departments: list[NamedCounts]
    attention: list[DistrictCase]
    chain: list[ChainStep]
    pending_supervisor_reviews: int = 0
    pending_sensitive_reviews: int = 0
    repeatedly_reopened_count: int = 0
    recurring_areas: list[NamedCounts] = Field(default_factory=list)
    reopened_cases: list[DistrictCase] = Field(default_factory=list)


class EscalationStep(BaseModel):
    """One recorded hand-over to a higher level."""

    level: int
    trigger_reason: str
    previous_owner: str | None
    owner_id: str | None
    due_at: datetime | None
    created_at: datetime


class SeniorInstruction(BaseModel):
    """An instruction a senior role left on a case."""

    author_actor_id: str
    body: str
    created_at: datetime


class DistrictCaseResponse(DistrictCase):
    """One case for a senior role. Who reported it is never included."""

    description: str
    created_at: datetime
    urgency: str
    channel: str
    steps: list[EscalationStep]
    instructions: list[SeniorInstruction]


class InstructionRequest(BaseModel):
    """What the responsible officer should do."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=10, max_length=1000)


class LocationSignalItem(BaseModel):
    """One location finding."""

    code: str
    detail: str
    related: list[str]


class LocationSignalsResponse(BaseModel):
    """Findings of one complaint."""

    signals: list[LocationSignalItem]


class FlaggedLocation(BaseModel):
    """A recent complaint whose location should be checked."""

    complaint_id: str
    category_label: str
    status: str
    location: str
    created_at: datetime
    signals: list[LocationSignalItem]


class FlaggedLocationsResponse(BaseModel):
    """Recent complaints with location findings."""

    items: list[FlaggedLocation]


def get_district_overview(request: Request) -> DistrictOverview:
    """Provide the district view, which exists only on PostgreSQL."""
    container = get_container(request)
    if container.database_manager is None:
        raise ServiceUnavailableError("The district view needs PostgreSQL.", code="needs_postgres")
    return DistrictOverview(
        container.database_manager,
        container.hierarchy_repository,
        container.authorization_service,
        container.clock,
    )


def get_location_signals(request: Request) -> LocationSignals:
    """Provide the location checks, which exist only on PostgreSQL."""
    container = get_container(request)
    if container.database_manager is None:
        raise ServiceUnavailableError("Location checks need PostgreSQL.", code="needs_postgres")
    return LocationSignals(container.database_manager, container.hierarchy_repository)


Overview = Annotated[DistrictOverview, Depends(get_district_overview)]
Signals = Annotated[LocationSignals, Depends(get_location_signals)]


@router.get("/district/overview", response_model=DistrictOverviewResponse)
async def district_overview(actor: SeniorActor, overview: Overview) -> dict[str, Any]:
    """Counts, late cases and the chain of command for the caller's own area."""
    return await overview.overview(actor)


@router.get("/district/complaints/{complaint_id}", response_model=DistrictCaseResponse)
async def district_case(
    complaint_id: str, actor: SeniorActor, overview: Overview
) -> dict[str, Any]:
    """One case in the caller's area, with its escalation steps."""
    return await overview.case(actor, complaint_id.strip().upper())


@router.post(
    "/district/complaints/{complaint_id}/instructions",
    response_model=DistrictCaseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def give_instruction(
    complaint_id: str,
    payload: InstructionRequest,
    actor: SeniorActor,
    overview: Overview,
    request: Request,
) -> dict[str, Any]:
    """Tell the responsible officer what to do. Status, owner and deadline stay as they are."""
    container = get_container(request)
    case = await overview.case(actor, complaint_id.strip().upper())
    record = await container.complaint_repository.get_by_id(case["complaint_id"])
    assert record is not None and container.database_manager is not None  # noqa: S101
    now = container.clock.now_utc()
    note = ComplaintCommunicationRecord(
        id=uuid4(),
        complaint_id=record.complaint_id,
        entry_type=CommunicationEntryType.INTERNAL_NOTE,
        visibility=CommunicationVisibility.STAFF_ONLY,
        author_actor_type=ActorType.USER,
        author_actor_id=actor.actor_id,
        body=payload.text,
        metadata={"kind": "senior_instruction", "role": actor.role.value},
        created_at=now,
    )
    async with container.database_manager.transaction():
        await container.communication_repository.add_entry(note)
        await container.audit_sink.record(
            AuditEntry(
                complaint_id=record.complaint_id,
                actor_type=ActorType.USER,
                actor_id=actor.actor_id,
                action="senior_instruction_given",
                timestamp=now,
                reason=payload.text,
                request_id=request_id_var.get(),
                metadata={"communication_id": str(note.id), "role": actor.role.value},
            )
        )
    await container.notification_service.notify_event(
        event_type=NotificationEventType.ESCALATION,
        recipient_user_ref=record.assigned_officer_id or "supervisor-queue",
        originating_channel=record.originating_channel,
        complaint_id=record.complaint_id,
        category_code=record.category_code,
        department_code=record.assigned_department_code,
        status_label=record.status.value,
        idempotency_prefix=f"instruction:{note.id}",
        target_channels=(NotificationChannel.IN_APP,),
        force_sensitive_redaction=case["sensitive"],
    )
    return await overview.case(actor, record.complaint_id)


@router.get(
    "/staff/complaints/{complaint_id}/location-signals", response_model=LocationSignalsResponse
)
async def complaint_location_signals(
    complaint_id: str,
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(
                CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR
            )
        ),
    ],
    signals: Signals,
    workflow: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> dict[str, Any]:
    """Location findings of one complaint in the caller's department."""
    record = await workflow.enforce_complaint_department_scope(actor, complaint_id)
    found = await signals.for_complaint(record.complaint_id)
    # A department-scoped officer learns that there are others, not which ones.
    show_ids = actor.department_code is None
    return {
        "signals": [
            {
                "code": item.code,
                "detail": item.detail,
                "related": list(item.related) if show_ids else [],
            }
            for item in found
        ]
    }


@router.get("/staff/location-signals", response_model=FlaggedLocationsResponse)
async def recent_location_signals(
    actor: Annotated[
        ActorContext,
        Depends(require_canonical_roles(CanonicalRole.LOCAL_SUPERVISOR)),
    ],
    signals: Signals,
    request: Request,
) -> dict[str, Any]:
    """Complaints of the last 30 days whose location a person should check."""
    department = actor.department_code.strip().lower() if actor.department_code else None
    now = get_container(request).clock.now_utc()
    return {"items": await signals.recent(now=now, department=department)}
