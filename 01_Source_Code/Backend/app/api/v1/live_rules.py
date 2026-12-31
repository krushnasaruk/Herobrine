"""The rules in force, for everybody, and what they just did, for staff."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import select, union_all

from app.api.dependencies import get_container, require_canonical_roles
from app.core.security import ActorContext
from app.database.tables import audit_logs_table, work_order_events_table, work_orders_table
from app.models.enums import CanonicalRole
from app.policy.live import LiveRules, LiveVersion, live_categories, rule_changes
from app.policy.runtime import RuntimeBundle

router = APIRouter(tags=["live-rules"])

# What each required extension writes when it acts, by its number in the organizers' document.
_EXTENSION_OF = {
    "runtime_policy_activated": 1,
    "runtime_policy_case_reconciled": 1,
    "untrusted_instruction_ignored": 2,
    "work_order_dispatched": 3,
    "transfer": 3,
    "settle": 3,
    "policy_reroute": 3,
    "complaint_transfer_loop_stopped": 3,
    "task_proof_added": 4,
    "resolution_proof_requested_again": 4,
    "resolution_review_policy_accepted": 4,
    "citizen_reminder_scheduled": 5,
    "hotspot_inspection_sent": 6,
    "complaint_escalation_advanced": 7,
}
_TASK_STEPS = ("transfer", "settle", "policy_reroute")


@router.get("/policy/live", response_model=LiveRules)
async def live_rules(request: Request) -> LiveRules:
    """Return the active rules and how they differ from the version before them."""
    container = get_container(request)
    rows, _ = await container.policy_service.list_versions(limit=20)
    active = next((row for row in rows if row.is_active), None)
    data = active.configuration.get("runtime_bundle") if active is not None else None
    versions = [
        LiveVersion(version=row.version, effective_at=row.effective_at, active=row.is_active)
        for row in rows
    ]
    if active is None or data is None:
        return LiveRules(version="V1", versions=versions)
    names = {
        row.category_code: row.subcategory_name or row.category_name
        for row in await container.master_data_repository.list_grievance_categories(
            active_only=False, limit=500
        )
    }
    bundle = RuntimeBundle.model_validate(data)
    earlier = [
        row
        for row in rows
        if row.configuration.get("runtime_bundle") is not None and row.version < active.version
    ]
    previous = max(earlier, key=lambda row: row.version, default=None)
    categories = live_categories(bundle, names)
    return LiveRules(
        version=active.version,
        digest=bundle.digest,
        effective_at=active.effective_at,
        previous_version=previous.version if previous is not None else None,
        department_count=len(bundle.departments),
        categories=categories,
        changes=(
            rule_changes(
                live_categories(
                    RuntimeBundle.model_validate(previous.configuration["runtime_bundle"]), names
                ),
                categories,
            )
            if previous is not None
            else []
        ),
        versions=versions,
    )


class LiveVersionMark(BaseModel):
    version: str
    digest: str | None = None


@router.get("/policy/live/version", response_model=LiveVersionMark)
async def live_version(request: Request) -> LiveVersionMark:
    """Return only the version, so that open pages can cheaply see that the rules changed."""
    bundle = await get_container(request).policy_service.runtime_bundle()
    if bundle is None:
        return LiveVersionMark(version="V1")
    return LiveVersionMark(version=bundle.version, digest=bundle.digest)


class LiveEvent(BaseModel):
    extension: int
    action: str
    complaint_id: str | None
    detail: str | None
    actor_type: str
    at: datetime


@router.get("/staff/live-activity", response_model=list[LiveEvent])
async def live_activity(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(
                CanonicalRole.LOCAL_OFFICER,
                CanonicalRole.LOCAL_SUPERVISOR,
                CanonicalRole.AUTHORITY_HEAD,
                CanonicalRole.COLLECTOR,
                CanonicalRole.SYSTEM_ADMIN,
            )
        ),
    ],
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
) -> list[LiveEvent]:
    """List what the seven extensions did last, only for cases that the caller may see."""
    container = get_container(request)
    db = container.database_manager
    if db is None:
        return []
    audit, moves, tasks = audit_logs_table, work_order_events_table, work_orders_table
    combined = union_all(
        select(
            audit.c.action,
            audit.c.entity_id.label("complaint_id"),
            audit.c.reason.label("detail"),
            audit.c.actor_type,
            audit.c.created_at.label("at"),
        ).where(audit.c.action.in_([key for key in _EXTENSION_OF if key not in _TASK_STEPS])),
        select(
            moves.c.action,
            tasks.c.complaint_id,
            (moves.c.previous_department + " > " + moves.c.new_department + ": " + moves.c.reason),
            tasks.c.status,
            moves.c.created_at,
        )
        .join(tasks, tasks.c.work_order_id == moves.c.task_id)
        .where(moves.c.action.in_(_TASK_STEPS)),
    ).subquery()
    async with db.session_scope() as (session, _):
        rows = (
            (await session.execute(select(combined).order_by(combined.c.at.desc()).limit(200)))
            .mappings()
            .all()
        )
    seen = await container.complaint_workflow_service.visible_cases(
        actor, list({row["complaint_id"] for row in rows if row["complaint_id"]})
    )
    return [
        LiveEvent(
            extension=_EXTENSION_OF[row["action"]],
            action=row["action"],
            complaint_id=row["complaint_id"],
            detail=row["detail"],
            actor_type="user" if row["action"] in _TASK_STEPS else row["actor_type"],
            at=row["at"],
        )
        for row in rows
        if row["complaint_id"] is None or row["complaint_id"] in seen
    ][:limit]
