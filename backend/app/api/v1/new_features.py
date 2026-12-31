"""Phase 3, 6, 7, 8 endpoints: officer assignment, fair analytics, feedback, nearby issues."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, select, update

from app.api.dependencies import (
    get_audit_sink,
    get_clock,
    get_complaint_repository,
    get_complaint_workflow_service,
    get_container,
    require_canonical_roles,
    require_roles,
)
from app.core.errors import AuthorizationError, ConflictError, NotFoundError, ValidationAppError
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.database.tables import (
    administrative_units_table,
    complaint_assignments_table,
    complaint_feedback_table,
    complaints_table,
    department_officers_table,
    policy_decisions_table,
)
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.models.audit import AuditEntry
from app.models.enums import ActorType, CanonicalRole, ComplaintStatus, Role
from app.services.authorization_service import ComplaintAccessAction
from app.services.complaint_workflow_service import ComplaintWorkflowService

router = APIRouter(tags=["hierarchy_assignment_feedback_public"])

_IN_MEMORY_FEEDBACK: dict[str, dict[str, Any]] = {}


class EligibleOfficerItem(BaseModel):
    officer_id: str
    display_name: str
    department_code: str
    taluka: str | None = None
    active_workload: int
    max_active_workload: int
    utilization_ratio: float
    eligible: bool
    exclusion_reason: str | None = None


class DeterministicAssignResponse(BaseModel):
    complaint_id: str
    assigned: bool
    department_code: str
    assigned_officer_id: str | None = None
    routing_status: str
    explanation: str
    eligible_count: int
    candidates: list[EligibleOfficerItem] = Field(default_factory=list)


@router.get("/staff/officers/eligible", response_model=list[EligibleOfficerItem])
async def list_eligible_officers(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    department_code: Annotated[str | None, Query()] = None,
    category_code: Annotated[str | None, Query()] = None,
) -> list[EligibleOfficerItem]:
    """List officers with deterministic eligibility filtering and persisted workload counts."""
    target_dept = (department_code or actor.department_code or "").strip().lower()
    db = get_container(request).database_manager
    if db is None:
        return []

    async with db.session_scope() as (session, _):
        stmt = select(department_officers_table)
        if target_dept:
            stmt = stmt.where(department_officers_table.c.department_code == target_dept)
        officers = (await session.execute(stmt)).mappings().all()

        workload_rows = (
            await session.execute(
                select(
                    complaints_table.c.assigned_officer_id,
                    func.count(complaints_table.c.id).label("cnt"),
                )
                .where(
                    complaints_table.c.assigned_officer_id.is_not(None),
                    complaints_table.c.status.notin_(["resolved", "closed"]),
                )
                .group_by(complaints_table.c.assigned_officer_id)
            )
        ).all()
        workload_map = {str(r[0]): int(r[1]) for r in workload_rows if r[0]}

    results: list[EligibleOfficerItem] = []
    for off in officers:
        oid = str(off["officer_id"])
        active_wl = workload_map.get(oid, 0)
        max_wl = int(off["max_active_workload"])
        specs = [str(s).lower() for s in (off["category_specializations"] or [])]

        reason: str | None = None
        if not off["is_active"]:
            reason = "Officer is inactive."
        elif not off["is_available"]:
            reason = "Officer is currently unavailable."
        elif active_wl >= max_wl:
            reason = f"Capacity reached ({active_wl}/{max_wl})."
        elif category_code and specs and category_code.strip().lower() not in specs:
            reason = f"Category '{category_code}' not in officer specializations."

        results.append(
            EligibleOfficerItem(
                officer_id=oid,
                display_name=str(off["display_name"]),
                department_code=str(off["department_code"]),
                taluka=str(off["taluka"]) if off["taluka"] else None,
                active_workload=active_wl,
                max_active_workload=max_wl,
                utilization_ratio=round(active_wl / max(1, max_wl), 3),
                eligible=(reason is None),
                exclusion_reason=reason,
            )
        )

    results.sort(
        key=lambda x: (not x.eligible, x.utilization_ratio, x.active_workload, x.officer_id)
    )
    return results


@router.post(
    "/staff/complaints/{complaint_id}/auto-assign",
    response_model=DeterministicAssignResponse,
)
async def deterministic_auto_assign(
    complaint_id: str,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.SUPERVISOR)),
    ],
    workflow: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> DeterministicAssignResponse:
    """Give the case to the least busy officer of its area and department."""
    container = get_container(request)
    db = container.database_manager
    async with container.transaction_manager.transaction():
        record = await workflow.enforce_complaint_department_scope(
            actor, complaint_id, lock=True, action=ComplaintAccessAction.MANAGE
        )
        cid = record.complaint_id
        if record.status == ComplaintStatus.CLOSED:
            raise ConflictError("Closed complaints cannot be reassigned without reopening.")
        if not record.assigned_department_code:
            raise ConflictError(
                "Assign this complaint to a department before choosing an officer.",
                code="department_required",
            )
        dept_code = record.assigned_department_code.lower()
        now = clock.now_utc()
        candidates = await list_eligible_officers(
            request=request,
            actor=actor,
            department_code=dept_code,
            category_code=record.category_code,
        )
        routing = container.routing_service
        found = await routing.resolve_officer(
            administrative_unit_id=await routing.place_for_officer(
                record.administrative_unit_id, record.location
            ),
            assigned_office_id=record.assigned_office_id,
            department_code=dept_code,
        )
        eligible = [c for c in candidates if c.officer_id == found.officer_id]
        if not eligible and container.settings.allows_legacy_department_access:
            # Officers who never had a posting work by department alone.
            posted = {
                post.user_actor_id
                for post in await container.hierarchy_repository.list_user_assignments(
                    active_only=False
                )
            }
            eligible = [c for c in candidates if c.eligible and c.officer_id not in posted]

        if not eligible:
            reason = found.reason
            if db is not None:
                async with db.session_scope() as (session, _):
                    await session.execute(
                        update(complaints_table)
                        .where(complaints_table.c.complaint_id == cid)
                        .values(
                            routing_status="awaiting_officer",
                            routing_failure_reason=reason,
                            updated_at=now,
                        )
                    )
            await audit_sink.record(
                AuditEntry(
                    complaint_id=cid,
                    actor_type=ActorType.SYSTEM,
                    actor_id=actor.actor_id,
                    action="auto_assign_no_eligible_officer",
                    timestamp=now,
                    reason=reason,
                    request_id=request_id_var.get(),
                    metadata={"department_code": dept_code, "candidate_count": len(candidates)},
                )
            )
            return DeterministicAssignResponse(
                complaint_id=cid,
                assigned=False,
                department_code=dept_code,
                assigned_officer_id=None,
                routing_status="awaiting_officer",
                explanation=reason,
                eligible_count=0,
                candidates=candidates,
            )

        chosen = eligible[0]
        explanation = (
            f"Selected {chosen.officer_id} ({chosen.display_name}) from {len(eligible)} eligible "
            f"officers in {dept_code} (workload "
            f"{chosen.active_workload}/{chosen.max_active_workload}, "
            f"ratio {chosen.utilization_ratio:.2f})."
        )
        result = DeterministicAssignResponse(
            complaint_id=cid,
            assigned=True,
            department_code=dept_code,
            assigned_officer_id=chosen.officer_id,
            routing_status="assigned",
            explanation=explanation,
            eligible_count=len(eligible),
            candidates=candidates,
        )
        if (
            record.assigned_officer_id == chosen.officer_id
            and record.routing_status == "assigned"
            and record.status != ComplaintStatus.AWAITING_REVIEW
        ):
            return result
        await workflow.assign_complaint(
            actor,
            complaint_id=cid,
            department_code=dept_code,
            officer_id=chosen.officer_id,
            reason=explanation,
            request_id=request_id_var.get(),
        )
        if db is not None:
            async with db.session_scope() as (session, _):
                await session.execute(
                    update(complaints_table)
                    .where(complaints_table.c.complaint_id == cid)
                    .values(routing_status="assigned", routing_failure_reason=None)
                )
                await session.execute(
                    complaint_assignments_table.insert().values(
                        assignment_id=uuid4(),
                        complaint_id=cid,
                        previous_department_code=record.assigned_department_code,
                        new_department_code=dept_code,
                        previous_officer_id=record.assigned_officer_id,
                        new_officer_id=chosen.officer_id,
                        assignment_source="automatic_policy",
                        routing_status="assigned",
                        reason=explanation,
                        actor_type=ActorType.SYSTEM.value,
                        actor_id=actor.actor_id,
                        created_at=now,
                    )
                )
    return result


# --- Phase 6: Fair Workload & Service-Performance Analytics ---


class FairWorkloadAnalyticsResponse(BaseModel):
    scope_department: str | None = None
    total_complaints: int
    open_complaints: int
    unassigned_complaints: int
    resolved_complaints: int
    reopened_complaints: int
    unassigned_rate: float
    reopen_rate: float
    avg_resolution_hours: float | None = None
    feedback_count: int
    avg_feedback_rating: float | None = None
    data_freshness: datetime
    methodology_note: str


@router.get("/analytics/fair-workload", response_model=FairWorkloadAnalyticsResponse)
async def get_fair_workload_analytics(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    clock: Annotated[Clock, Depends(get_clock)],
) -> FairWorkloadAnalyticsResponse:
    """Return fair, database-reconciled workload metrics with sample sizes & limitations."""
    now = clock.now_utc()
    dept_scope = actor.department_code if actor.role == Role.OFFICER else None
    db = get_container(request).database_manager
    if db is None:
        return FairWorkloadAnalyticsResponse(
            scope_department=dept_scope,
            total_complaints=0,
            open_complaints=0,
            unassigned_complaints=0,
            resolved_complaints=0,
            reopened_complaints=0,
            unassigned_rate=0.0,
            reopen_rate=0.0,
            avg_resolution_hours=None,
            feedback_count=0,
            avg_feedback_rating=None,
            data_freshness=now,
            methodology_note=(
                "Metrics require PostgreSQL persistence. Staff are never ranked by raw closures."
            ),
        )

    async with db.session_scope() as (session, _):
        c_stmt = select(complaints_table)
        if dept_scope:
            c_stmt = c_stmt.where(complaints_table.c.assigned_department_code == dept_scope)
        rows = (await session.execute(c_stmt)).mappings().all()
        fb_rows = (await session.execute(select(complaint_feedback_table))).mappings().all()

    total = len(rows)
    open_c = sum(1 for r in rows if r["status"] not in ("resolved", "closed"))
    unassigned = sum(
        1
        for r in rows
        if r["status"] not in ("resolved", "closed") and not r["assigned_officer_id"]
    )
    resolved = sum(1 for r in rows if r["status"] in ("resolved", "closed"))
    reopened = sum(1 for r in rows if int(r["dispute_count"] or 0) > 0)

    res_hours: list[float] = []
    for r in rows:
        if r["status"] in ("resolved", "closed") and r["updated_at"] and r["created_at"]:
            delta = (r["updated_at"] - r["created_at"]).total_seconds() / 3600.0
            if delta >= 0:
                res_hours.append(delta)

    ratings = [int(f["rating"]) for f in fb_rows]
    return FairWorkloadAnalyticsResponse(
        scope_department=dept_scope,
        total_complaints=total,
        open_complaints=open_c,
        unassigned_complaints=unassigned,
        resolved_complaints=resolved,
        reopened_complaints=reopened,
        unassigned_rate=round(unassigned / total, 3) if total else 0.0,
        reopen_rate=round(reopened / total, 3) if total else 0.0,
        avg_resolution_hours=round(sum(res_hours) / len(res_hours), 2) if res_hours else None,
        feedback_count=len(ratings),
        avg_feedback_rating=round(sum(ratings) / len(ratings), 2) if ratings else None,
        data_freshness=now,
        methodology_note=(
            "Calculated from persisted PostgreSQL records. Excludes raw staff rankings; "
            "reports sample sizes and insufficient-data states honestly."
        ),
    )


# --- Phase 7: Citizen Resolution Feedback & Ratings ---


class FeedbackCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=2000)
    reason_tags: list[str] = Field(default_factory=list, max_length=5)


class FeedbackResponse(BaseModel):
    feedback_id: UUID
    complaint_id: str
    rating: int
    comment: str | None = None
    reason_tags: list[str] = Field(default_factory=list)
    low_rating_signal: bool
    created_at: datetime


@router.post(
    "/citizen/complaints/{complaint_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_citizen_feedback(
    complaint_id: str,
    payload: FeedbackCreateRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.STUDENT))],
    complaint_repo: Annotated[ComplaintRepository, Depends(get_complaint_repository)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> FeedbackResponse:
    """Submit one post-closure citizen rating without silently altering complaint status."""
    cid = complaint_id.strip().upper()
    record = await complaint_repo.get_by_id(cid)
    if record is None:
        raise NotFoundError(f"Complaint '{cid}' not found.", code="complaint_not_found")
    if record.channel_user_ref != actor.actor_id and not actor.is_caller(
        record.originating_channel.value, record.channel_user_ref
    ):
        raise AuthorizationError(
            "You can only submit feedback for your own complaint.",
            code="ownership_required",
        )
    if record.status not in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}:
        raise ValidationAppError(
            "Feedback is only available after the complaint is resolved or closed.",
            code="feedback_not_eligible",
        )

    now = clock.now_utc()
    fb_id = uuid4()
    low_signal = payload.rating <= 2
    cleaned_comment = payload.comment.strip() if payload.comment else None
    tags = [t.strip()[:48] for t in payload.reason_tags if t.strip()]

    db = get_container(request).database_manager
    if db is not None:
        async with db.session_scope() as (session, _):
            existing = (
                await session.execute(
                    select(complaint_feedback_table).where(
                        complaint_feedback_table.c.complaint_id == cid
                    )
                )
            ).first()
            if existing is not None:
                raise ConflictError(
                    "Feedback has already been submitted for this complaint.",
                    code="feedback_already_submitted",
                )
            await session.execute(
                complaint_feedback_table.insert().values(
                    feedback_id=fb_id,
                    complaint_id=cid,
                    citizen_user_ref=actor.actor_id,
                    rating=payload.rating,
                    comment=cleaned_comment,
                    reason_tags=tags,
                    low_rating_signal=low_signal,
                    created_at=now,
                    updated_at=now,
                )
            )
    else:
        if cid in _IN_MEMORY_FEEDBACK:
            raise ConflictError(
                "Feedback has already been submitted for this complaint.",
                code="feedback_already_submitted",
            )
        _IN_MEMORY_FEEDBACK[cid] = {
            "feedback_id": fb_id,
            "complaint_id": cid,
            "rating": payload.rating,
            "comment": cleaned_comment,
            "reason_tags": tags,
            "low_rating_signal": low_signal,
            "created_at": now,
        }

    await audit_sink.record(
        AuditEntry(
            complaint_id=cid,
            actor_type=ActorType.USER,
            actor_id=actor.actor_id,
            action="citizen_feedback_submitted",
            timestamp=now,
            reason=f"Citizen rated resolution {payload.rating}/5.",
            request_id=request_id_var.get(),
            metadata={"rating": payload.rating, "low_rating_signal": low_signal},
        )
    )
    return FeedbackResponse(
        feedback_id=fb_id,
        complaint_id=cid,
        rating=payload.rating,
        comment=cleaned_comment,
        reason_tags=tags,
        low_rating_signal=low_signal,
        created_at=now,
    )


@router.get(
    "/citizen/complaints/{complaint_id}/feedback",
    response_model=FeedbackResponse | None,
)
async def get_citizen_feedback(
    complaint_id: str,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_canonical_roles(
            CanonicalRole.CITIZEN, CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR
        )),
    ],
    workflow: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> FeedbackResponse | None:
    """Retrieve citizen feedback for an authorized caller."""
    if actor.canonical_role is CanonicalRole.CITIZEN:
        record, _ = await workflow.get_citizen_complaint_detail(actor, complaint_id)
    else:
        record = await workflow.enforce_complaint_department_scope(actor, complaint_id)
    cid = record.complaint_id

    db = get_container(request).database_manager
    if db is not None:
        async with db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        select(complaint_feedback_table).where(
                            complaint_feedback_table.c.complaint_id == cid
                        )
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            return FeedbackResponse(
                feedback_id=row["feedback_id"],
                complaint_id=row["complaint_id"],
                rating=int(row["rating"]),
                comment=row["comment"],
                reason_tags=list(row["reason_tags"] or []),
                low_rating_signal=bool(row["low_rating_signal"]),
                created_at=row["created_at"],
            )
    item = _IN_MEMORY_FEEDBACK.get(cid)
    return FeedbackResponse(**item) if item else None


# --- Phase 8: Privacy-Protected Nearby Civic Issues Projection ---


class PublicNearbyIssueAggregate(BaseModel):
    """Allowlisted public issue aggregate (no PII, no exact addresses, no coordinates)."""

    area_label: str
    category_label: str
    public_status: str
    issue_count: int
    reporting_period: str
    note: str = "Citizen-reported aggregate (under verification); minimum threshold enforced."


class PublicNearbyIssuesResponse(BaseModel):
    min_aggregation_threshold: int = 3
    gis_map_enabled: bool = False
    disabled_reason: str | None = None
    items: list[PublicNearbyIssueAggregate] = Field(default_factory=list)


@router.get("/public/nearby-issues", response_model=PublicNearbyIssuesResponse)
async def list_public_nearby_issues(
    request: Request,
    category_code: Annotated[str | None, Query()] = None,
) -> PublicNearbyIssuesResponse:
    """Return privacy-protected area-level aggregates (min count >= 3, sensitive excluded)."""
    min_threshold = 3
    db = get_container(request).database_manager
    if db is None:
        return PublicNearbyIssuesResponse(
            min_aggregation_threshold=min_threshold,
            gis_map_enabled=False,
            disabled_reason="Public issue aggregation requires PostgreSQL persistence.",
            items=[],
        )

    async with db.session_scope() as (session, _):
        sensitive_ids = select(policy_decisions_table.c.complaint_id).where(
            and_(
                policy_decisions_table.c.complaint_id.is_not(None),
                (policy_decisions_table.c.sensitive.is_(True))
                | (policy_decisions_table.c.identity_hiding_required.is_(True)),
            )
        )
        confirmed_policy = select(policy_decisions_table.c.complaint_id).where(
            policy_decisions_table.c.complaint_id == complaints_table.c.complaint_id
        )
        stmt = select(
            complaints_table.c.administrative_unit_id,
            complaints_table.c.category_label,
            complaints_table.c.status,
            complaints_table.c.created_at,
        ).where(
            complaints_table.c.complaint_id.notin_(sensitive_ids),
            complaints_table.c.channel_identity_verified.is_(True),
            complaints_table.c.administrative_unit_id.is_not(None),
            confirmed_policy.exists(),
        )
        if category_code:
            stmt = stmt.where(complaints_table.c.category_code == category_code.strip().lower())
        rows = (await session.execute(stmt)).mappings().all()
        units = {
            unit["id"]: unit
            for unit in (
                await session.execute(
                    select(administrative_units_table).where(administrative_units_table.c.is_active)
                )
            ).mappings()
        }

    buckets: dict[tuple[str, str, str], list[datetime]] = {}
    for r in rows:
        unit = units.get(r["administrative_unit_id"])
        seen = set()
        while unit is not None and unit["unit_type"] not in {
            "district",
            "taluka",
            "urban_local_body",
        }:
            if unit["id"] in seen:
                unit = None
                break
            seen.add(unit["id"])
            unit = units.get(unit["parent_id"])
        if unit is None:
            continue
        area = str(unit["name"])
        cat = str(r["category_label"])
        pub_status = "Resolved" if r["status"] in ("resolved", "closed") else "Active / In Progress"
        buckets.setdefault((area, cat, pub_status), []).append(r["created_at"])

    items: list[PublicNearbyIssueAggregate] = []
    for (area, cat, pub_status), dates in buckets.items():
        if len(dates) < min_threshold:
            continue
        latest = max(dates)
        items.append(
            PublicNearbyIssueAggregate(
                area_label=area,
                category_label=cat,
                public_status=pub_status,
                issue_count=len(dates),
                reporting_period=latest.strftime("%Y-%m"),
            )
        )

    items.sort(key=lambda x: (-x.issue_count, x.area_label))
    reason = (
        None
        if items
        else (
            "No non-sensitive civic issue groups currently meet the minimum privacy "
            f"aggregation threshold ({min_threshold}+ reports in an area)."
        )
    )
    return PublicNearbyIssuesResponse(
        min_aggregation_threshold=min_threshold,
        gis_map_enabled=False,
        disabled_reason=reason,
        items=items,
    )
