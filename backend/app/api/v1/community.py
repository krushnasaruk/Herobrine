"""Privacy-filtered community interactions on the existing civic incident registry."""

from __future__ import annotations

import hmac
import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Select, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.api.dependencies import get_container, get_optional_actor, require_roles
from app.core.errors import AuthorizationError, NotFoundError, ServiceUnavailableError
from app.core.security import ActorContext
from app.core.untrusted_report import advisory_report_text
from app.database.tables import (
    administrative_units_table,
    complaints_table,
    grievance_categories_table,
    incident_complaints_table,
    incidents_table,
    policy_decisions_table,
)
from app.database.tables import incident_community_interactions_table as interactions
from app.models.audit import AuditEntry
from app.models.enums import ActorType, Role

router = APIRouter(prefix="/community", tags=["civic community"])
_PRIVATE_TEXT = re.compile(r"\S+@\S+|(?:\+?\d[\s.-]?){7,}|https?://\S+", re.IGNORECASE)


class PublicIncident(BaseModel):
    incident_id: UUID
    reference: str
    category: str
    area: str
    status: str
    last_reported_at: datetime
    department: str | None
    reports: int
    votes: int
    confirmations: int


class CommunityAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["vote", "confirm", "follow", "comment", "flag"]
    active: bool = True
    text: str | None = Field(default=None, max_length=500)
    operation_id: UUID | None = None


class PublicComment(BaseModel):
    id: UUID
    participant: str
    text: str
    created_at: datetime


def _eligible() -> Select[Any]:
    policy = policy_decisions_table
    complaint = complaints_table
    link = incident_complaints_table
    unit = administrative_units_table
    observed_policy = (
        select(policy.c.decision_id)
        .where(
            policy.c.complaint_id == complaint.c.complaint_id,
        )
        .correlate(complaint)
        .exists()
    )
    protected = (
        select(policy.c.decision_id)
        .where(
            policy.c.complaint_id == complaint.c.complaint_id,
            or_(policy.c.sensitive.is_(True), policy.c.identity_hiding_required.is_(True)),
        )
        .correlate(complaint)
        .exists()
    )
    unsafe_link = (
        select(link.c.id)
        .join(complaint, complaint.c.complaint_id == link.c.complaint_id)
        .where(
            link.c.incident_id == incidents_table.c.incident_id,
            or_(
                complaint.c.channel_identity_verified.is_not(True),
                complaint.c.administrative_unit_id.is_(None),
                protected,
                ~observed_policy,
            ),
        )
        .correlate(incidents_table)
        .exists()
    )
    return (
        select(
            incidents_table.c.incident_id,
            incidents_table.c.incident_reference.label("reference"),
            func.min(grievance_categories_table.c.category_name).label("category"),
            func.min(unit.c.name).label("area"),
            incidents_table.c.status,
            incidents_table.c.last_reported_at,
            func.min(complaint.c.assigned_department_code).label("department"),
            func.count(func.distinct(complaint.c.complaint_id)).label("reports"),
        )
        .join(link, link.c.incident_id == incidents_table.c.incident_id)
        .join(complaint, complaint.c.complaint_id == link.c.complaint_id)
        .join(unit, unit.c.id == complaint.c.administrative_unit_id)
        .join(
            grievance_categories_table,
            and_(
                grievance_categories_table.c.category_code == incidents_table.c.category_code,
                grievance_categories_table.c.is_active.is_(True),
            ),
        )
        .where(
            ~unsafe_link,
            unit.c.is_active.is_(True),
            unit.c.unit_type.in_(["district", "taluka", "urban_local_body"]),
        )
        .group_by(
            incidents_table.c.incident_id,
            incidents_table.c.incident_reference,
            incidents_table.c.status,
            incidents_table.c.last_reported_at,
        )
    )


def _participant(request: Request, actor: ActorContext | None, incident: UUID) -> str:
    if (
        actor is None
        or actor.role != Role.STUDENT
        or actor.channel != "whatsapp"
        or "community:participate" not in actor.scopes
        or not actor.actor_id.startswith("verified-whatsapp:")
    ):
        raise AuthorizationError("Verify WhatsApp ownership before participating.")
    signing = get_container(request).settings.auth_signing_secret
    if signing is None:
        raise ServiceUnavailableError("Community sessions are unavailable.")
    return hmac.digest(
        signing.get_secret_value().encode(),
        f"community:{incident}:{actor.actor_id}".encode(),
        "sha256",
    ).hex()


@router.get("/feed")
async def public_feed(
    request: Request,
    view: Literal["nearby", "trending", "unresolved", "resolved"] = "nearby",
    area: Annotated[str | None, Query(max_length=80)] = None,
    category: Annotated[str | None, Query(max_length=80)] = None,
) -> list[PublicIncident]:
    db = get_container(request).database_manager
    if db is None:
        return []
    visible = _eligible().subquery()
    vote = (
        select(func.count())
        .where(
            interactions.c.incident_id == visible.c.incident_id,
            interactions.c.kind == "vote",
            interactions.c.state == "active",
        )
        .scalar_subquery()
    )
    confirms = (
        select(func.count())
        .where(
            interactions.c.incident_id == visible.c.incident_id,
            interactions.c.kind == "confirm",
            interactions.c.state == "active",
        )
        .scalar_subquery()
    )
    query = select(visible, vote.label("votes"), confirms.label("confirmations"))
    if area:
        query = query.where(func.lower(visible.c.area).contains(area.casefold(), autoescape=True))
    if category:
        query = query.where(
            func.lower(visible.c.category).contains(
                category.casefold(),
                autoescape=True,
            )
        )
    if view == "resolved":
        query = query.where(visible.c.status.in_(["resolved", "closed"]))
    elif view == "unresolved":
        query = query.where(visible.c.status.in_(["open", "monitoring"]))
    query = query.order_by(
        *(
            order
            for order in (
                vote.desc() if view == "trending" else None,
                visible.c.last_reported_at.desc(),
            )
            if order is not None
        )
    ).limit(50)
    async with db.session_scope() as (session, _):
        return [
            PublicIncident.model_validate(row) for row in (await session.execute(query)).mappings()
        ]


@router.get("/incidents/{incident_id}/comments")
async def list_comments(incident_id: UUID, request: Request) -> list[PublicComment]:
    db = get_container(request).database_manager
    if db is None:
        return []
    async with db.session_scope() as (session, _):
        visible = await session.scalar(
            _eligible().where(incidents_table.c.incident_id == incident_id)
        )
        if not visible:
            raise NotFoundError("Public incident not found.")
        rows = (
            await session.execute(
                select(interactions)
                .where(
                    interactions.c.incident_id == incident_id,
                    interactions.c.kind == "comment",
                    interactions.c.state == "active",
                )
                .order_by(interactions.c.created_at.desc())
                .limit(50)
            )
        ).mappings()
        return [
            PublicComment(
                id=row["id"],
                participant=f"Resident {row['participant'][:8]}",
                text=row["content"],
                created_at=row["created_at"],
            )
            for row in rows
        ]


@router.post("/incidents/{incident_id}/interactions")
async def interact(
    incident_id: UUID,
    payload: CommunityAction,
    request: Request,
    actor: Annotated[ActorContext | None, Depends(get_optional_actor)],
) -> dict[str, str]:
    participant = _participant(request, actor, incident_id)
    container = get_container(request)
    db = container.database_manager
    if db is None:
        raise ServiceUnavailableError("Community interactions require PostgreSQL.")
    content, flagged = advisory_report_text(payload.text or "")
    content = _PRIVATE_TEXT.sub("[private details removed]", content)
    if payload.kind == "comment" and (not content or payload.operation_id is None):
        raise AuthorizationError("Provide a civic comment and a request ID.")
    if payload.kind == "flag":
        content = "citizen_requested_moderation"
    state = (
        "pending"
        if payload.kind in {"comment", "flag"}
        else ("active" if payload.active else "removed")
    )
    key = str(payload.operation_id) if payload.kind == "comment" else "once"
    async with db.transaction(), db.session_scope() as (session, _):
        if not await session.scalar(
            _eligible().where(incidents_table.c.incident_id == incident_id)
        ):
            raise NotFoundError("Public incident not found.")
        if payload.kind == "confirm" and actor is not None:
            reference = actor.actor_id.removeprefix("verified-whatsapp:")
            existing_reporter = await session.scalar(
                select(incident_complaints_table.c.id)
                .join(
                    complaints_table,
                    complaints_table.c.complaint_id == incident_complaints_table.c.complaint_id,
                )
                .where(
                    incident_complaints_table.c.incident_id == incident_id,
                    complaints_table.c.channel_user_key == reference,
                )
                .limit(1)
            )
            if existing_reporter is not None:
                raise AuthorizationError("Independent confirmation must come from another citizen.")
        stmt = insert(interactions).values(
            id=uuid4(),
            incident_id=incident_id,
            participant=participant,
            kind=payload.kind,
            operation_key=key,
            content=content,
            state=state,
            created_at=container.clock.now_utc(),
        )
        index = [
            interactions.c.incident_id,
            interactions.c.participant,
            interactions.c.kind,
            interactions.c.operation_key,
        ]
        if payload.kind in {"comment", "flag"}:
            stmt = stmt.on_conflict_do_nothing(index_elements=index)
        else:
            stmt = stmt.on_conflict_do_update(index_elements=index, set_={"state": state})
        wrote = await session.scalar(stmt.returning(interactions.c.id))
        if wrote is not None and (payload.kind in {"comment", "flag"} or flagged):
            await container.audit_sink.record(
                AuditEntry(
                    actor_type=ActorType.USER,
                    actor_id=f"community:{participant[:12]}",
                    action="community_moderation_queued",
                    timestamp=container.clock.now_utc(),
                    metadata={
                        "incident_id": str(incident_id),
                        "interaction_id": str(wrote),
                        "instruction_ignored": flagged,
                        "kind": payload.kind,
                    },
                )
            )
    return {"state": state}


@router.get("/moderation")
async def pending_moderation(
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.ADMIN))],
) -> list[dict[str, str | None]]:
    db = get_container(request).database_manager
    if db is None:
        return []
    async with db.session_scope() as (session, _):
        rows = (
            await session.execute(
                select(interactions)
                .where(
                    interactions.c.state == "pending",
                )
                .order_by(interactions.c.created_at.asc())
                .limit(50)
            )
        ).mappings()
        return [{"id": str(row["id"]), "kind": row["kind"], "text": row["content"]} for row in rows]


class ModerationDecision(BaseModel):
    decision: Literal["approve", "hide", "dismiss"]
    reason: Literal["public_safe", "identity_risk", "spam", "insufficient_evidence"]


@router.patch("/moderation/{item_id}")
async def moderate(
    item_id: UUID,
    payload: ModerationDecision,
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.ADMIN))],
) -> dict[str, str]:
    container = get_container(request)
    db = container.database_manager
    if db is None:
        raise ServiceUnavailableError("Community moderation requires PostgreSQL.")
    state = "active" if payload.decision == "approve" else "removed"
    async with db.transaction(), db.session_scope() as (session, _):
        query = update(interactions).where(
            interactions.c.id == item_id,
            interactions.c.state == "pending",
        )
        if state == "active":
            query = query.where(interactions.c.kind == "comment")
        changed = await session.scalar(query.values(state=state).returning(interactions.c.id))
        if changed is None:
            raise NotFoundError("Pending moderation item not found.")
        await container.audit_sink.record(
            AuditEntry(
                actor_id=actor.actor_id,
                actor_type=ActorType.USER,
                action="community_moderation_decided",
                timestamp=container.clock.now_utc(),
                metadata={"reason_code": payload.reason, "item_id": str(item_id), "state": state},
            )
        )
    return {"state": state}


class PublicTimelineEvent(BaseModel):
    kind: str
    summary: str
    timestamp: datetime


@router.get("/incidents/{incident_id}/timeline", response_model=list[PublicTimelineEvent])
async def public_incident_timeline(
    incident_id: UUID,
    request: Request,
) -> list[PublicTimelineEvent]:
    """Return structured privacy-safe lifecycle events (raw evidence bytes remain staff-only)."""
    db = get_container(request).database_manager
    if db is None:
        return []
    async with db.session_scope() as (session, _):
        row = (
            (
                await session.execute(
                    _eligible().where(incidents_table.c.incident_id == incident_id)
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise NotFoundError("Public incident not found.")
        approved_comments = (
            (
                await session.execute(
                    select(interactions.c.created_at)
                    .where(
                        interactions.c.incident_id == incident_id,
                        interactions.c.kind == "comment",
                        interactions.c.state == "active",
                    )
                    .order_by(interactions.c.created_at.asc())
                    .limit(20)
                )
            )
            .scalars()
            .all()
        )
    events = [
        PublicTimelineEvent(
            kind="incident_reported",
            summary=f"{int(row['reports'])} citizen report(s) linked in {row['area']}.",
            timestamp=row["last_reported_at"],
        ),
        PublicTimelineEvent(
            kind="status",
            summary=f"Current status: {row['status']}. Raw evidence remains private.",
            timestamp=row["last_reported_at"],
        ),
    ]
    for ts in approved_comments:
        events.append(
            PublicTimelineEvent(
                kind="comment_approved",
                summary="Moderator approved a community update.",
                timestamp=ts,
            )
        )
    events.sort(key=lambda item: item.timestamp)
    return events


@router.get("/my-follows")
async def list_my_follows(
    request: Request,
    actor: Annotated[ActorContext | None, Depends(get_optional_actor)],
) -> list[dict[str, str]]:
    """Return the verified citizen's active followed incidents (honors unfollow immediately)."""
    if (
        actor is None
        or actor.role != Role.STUDENT
        or actor.channel != "whatsapp"
        or "community:participate" not in actor.scopes
        or not actor.actor_id.startswith("verified-whatsapp:")
    ):
        raise AuthorizationError("Verify WhatsApp ownership before viewing followed incidents.")
    signing = get_container(request).settings.auth_signing_secret
    if signing is None:
        raise ServiceUnavailableError("Community sessions are unavailable.")
    db = get_container(request).database_manager
    if db is None:
        return []
    visible = _eligible().subquery()
    async with db.session_scope() as (session, _):
        candidates = (await session.execute(select(visible))).mappings().all()
        followed_rows = []
        for row in candidates:
            inc_id = row["incident_id"]
            participant = hmac.digest(
                signing.get_secret_value().encode(),
                f"community:{inc_id}:{actor.actor_id}".encode(),
                "sha256",
            ).hex()
            active = await session.scalar(
                select(interactions.c.id).where(
                    interactions.c.incident_id == inc_id,
                    interactions.c.participant == participant,
                    interactions.c.kind == "follow",
                    interactions.c.state == "active",
                )
            )
            if active is not None:
                followed_rows.append(
                    {
                        "incident_id": str(inc_id),
                        "reference": str(row["reference"]),
                        "area": str(row["area"]),
                        "status": str(row["status"]),
                    }
                )
    return followed_rows
