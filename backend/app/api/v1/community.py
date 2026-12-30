"""Privacy-filtered community interactions on the existing civic incident registry."""

from __future__ import annotations

import asyncio
import hmac
import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.api.dependencies import get_container, get_optional_actor, require_roles
from app.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.core.photos import MAX_PHOTO_BYTES, clean_photo
from app.core.security import ActorContext
from app.core.untrusted_report import advisory_report_text
from app.database.tables import complaints_table, incident_complaints_table, incidents_table
from app.database.tables import incident_community_interactions_table as interactions
from app.models.audit import AuditEntry
from app.models.enums import ActorType, Role
from app.services.community_follows import public_incidents

router = APIRouter(prefix="/community", tags=["civic community"])
_MODERATED = or_(
    interactions.c.state == "pending",
    and_(interactions.c.kind == "photo", interactions.c.state == "active"),
)
_MAX_PHOTOS_PER_CITIZEN = 3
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


def _verified_ref(actor: ActorContext | None) -> str:
    if (
        actor is None
        or actor.role != Role.STUDENT
        or actor.channel != "whatsapp"
        or "community:participate" not in actor.scopes
        or not actor.actor_id.startswith("verified-whatsapp:")
    ):
        raise AuthorizationError("Verify WhatsApp ownership before participating.")
    return actor.actor_id.removeprefix("verified-whatsapp:")


def _participant(request: Request, user_ref: str, incident: UUID) -> str:
    signing = get_container(request).settings.auth_signing_secret
    if signing is None:
        raise ServiceUnavailableError("Community sessions are unavailable.")
    return hmac.digest(
        signing.get_secret_value().encode(),
        f"community:{incident}:verified-whatsapp:{user_ref}".encode(),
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
    visible = public_incidents().subquery()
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
            public_incidents().where(incidents_table.c.incident_id == incident_id)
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
    user_ref = _verified_ref(actor)
    participant = _participant(request, user_ref, incident_id)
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
        incident = (
            (
                await session.execute(
                    public_incidents().where(incidents_table.c.incident_id == incident_id)
                )
            )
            .mappings()
            .first()
        )
        if incident is None:
            raise NotFoundError("Public incident not found.")
        following = payload.kind == "follow" and payload.active
        notice = {
            "recipient_ref": user_ref if following else None,
            "notified_status": incident["status"] if following else None,
        }
        if payload.kind == "confirm":
            existing_reporter = await session.scalar(
                select(incident_complaints_table.c.id)
                .join(
                    complaints_table,
                    complaints_table.c.complaint_id == incident_complaints_table.c.complaint_id,
                )
                .where(
                    incident_complaints_table.c.incident_id == incident_id,
                    complaints_table.c.channel_user_key == user_ref,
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
            **notice,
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
            stmt = stmt.on_conflict_do_update(index_elements=index, set_={"state": state, **notice})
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


@router.post("/incidents/{incident_id}/photos")
async def submit_photo(
    incident_id: UUID,
    request: Request,
    actor: Annotated[ActorContext | None, Depends(get_optional_actor)],
    photo: Annotated[UploadFile, File()],
    operation_id: Annotated[UUID, Form()],
) -> dict[str, str]:
    """Queue a photo for review. Only its pixels are kept, never the original file."""
    participant = _participant(request, _verified_ref(actor), incident_id)
    container = get_container(request)
    db = container.database_manager
    if db is None:
        raise ServiceUnavailableError("Community photos require PostgreSQL.")
    image = await asyncio.to_thread(clean_photo, await photo.read(MAX_PHOTO_BYTES + 1))
    async with db.transaction(), db.session_scope() as (session, _):
        if not await session.scalar(
            public_incidents().where(incidents_table.c.incident_id == incident_id)
        ):
            raise NotFoundError("Public incident not found.")
        earlier = await session.scalar(
            select(func.count()).where(
                interactions.c.incident_id == incident_id,
                interactions.c.participant == participant,
                interactions.c.kind == "photo",
                interactions.c.operation_key != str(operation_id),
            )
        )
        if (earlier or 0) >= _MAX_PHOTOS_PER_CITIZEN:
            raise ConflictError("You have already sent three photos of this issue.")
        wrote = await session.scalar(
            insert(interactions)
            .values(
                id=uuid4(),
                incident_id=incident_id,
                participant=participant,
                kind="photo",
                operation_key=str(operation_id),
                state="pending",
                photo=image,
                created_at=container.clock.now_utc(),
            )
            .on_conflict_do_nothing(
                index_elements=[
                    interactions.c.incident_id,
                    interactions.c.participant,
                    interactions.c.kind,
                    interactions.c.operation_key,
                ]
            )
            .returning(interactions.c.id)
        )
        if wrote is not None:
            await container.audit_sink.record(
                AuditEntry(
                    actor_type=ActorType.USER,
                    actor_id=f"community:{participant[:12]}",
                    action="community_moderation_queued",
                    timestamp=container.clock.now_utc(),
                    metadata={
                        "incident_id": str(incident_id),
                        "interaction_id": str(wrote),
                        "kind": "photo",
                    },
                )
            )
    return {"state": "pending"}


class PublicPhoto(BaseModel):
    id: UUID
    created_at: datetime


@router.get("/incidents/{incident_id}/photos")
async def list_photos(incident_id: UUID, request: Request) -> list[PublicPhoto]:
    """List approved photos of a public incident, newest first."""
    db = get_container(request).database_manager
    if db is None:
        return []
    visible = public_incidents().subquery()
    async with db.session_scope() as (session, _):
        rows = await session.execute(
            select(interactions.c.id, interactions.c.created_at)
            .join(visible, visible.c.incident_id == interactions.c.incident_id)
            .where(
                interactions.c.incident_id == incident_id,
                interactions.c.kind == "photo",
                interactions.c.state == "active",
            )
            .order_by(interactions.c.created_at.desc())
            .limit(20)
        )
        return [PublicPhoto.model_validate(row) for row in rows.mappings()]


def _photo_response(image: bytes | None) -> Response:
    if image is None:
        raise NotFoundError("Photo not found.", code="photo_not_found")
    # Never cached, so a photo that a moderator removes is gone at once.
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/photos/{photo_id}")
async def get_photo(photo_id: UUID, request: Request) -> Response:
    """Return an approved photo while its incident is public."""
    db = get_container(request).database_manager
    if db is None:
        return _photo_response(None)
    visible = public_incidents().subquery()
    async with db.session_scope() as (session, _):
        return _photo_response(
            await session.scalar(
                select(interactions.c.photo)
                .join(visible, visible.c.incident_id == interactions.c.incident_id)
                .where(interactions.c.id == photo_id, interactions.c.state == "active")
            )
        )


@router.get("/moderation/{item_id}/photo")
async def get_moderation_photo(
    item_id: UUID,
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.ADMIN))],
) -> Response:
    """Show a moderator the photo that waits for a decision."""
    db = get_container(request).database_manager
    if db is None:
        return _photo_response(None)
    async with db.session_scope() as (session, _):
        return _photo_response(
            await session.scalar(select(interactions.c.photo).where(interactions.c.id == item_id))
        )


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
                select(
                    interactions.c.id,
                    interactions.c.kind,
                    interactions.c.content,
                    interactions.c.state,
                )
                .where(_MODERATED)
                # Waiting items first, then published photos, which can still be taken down.
                .order_by(interactions.c.state.desc(), interactions.c.created_at.asc())
                .limit(50)
            )
        ).mappings()
        return [
            {
                "id": str(row["id"]),
                "kind": row["kind"],
                "text": row["content"],
                "state": row["state"],
            }
            for row in rows
        ]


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
        query = update(interactions).where(interactions.c.id == item_id, _MODERATED)
        if state == "active":
            query = query.where(
                interactions.c.kind.in_(["comment", "photo"]), interactions.c.state == "pending"
            )
        else:
            query = query.values(photo=None)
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


_APPROVED_SUMMARY = {
    "comment": "Moderator approved a community update.",
    "photo": "Moderator approved a community photo.",
}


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
                    public_incidents().where(incidents_table.c.incident_id == incident_id)
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise NotFoundError("Public incident not found.")
        approved = (
            await session.execute(
                select(interactions.c.kind, interactions.c.created_at)
                .where(
                    interactions.c.incident_id == incident_id,
                    interactions.c.kind.in_(list(_APPROVED_SUMMARY)),
                    interactions.c.state == "active",
                )
                .order_by(interactions.c.created_at.asc())
                .limit(20)
            )
        ).all()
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
    for kind, created_at in approved:
        events.append(
            PublicTimelineEvent(
                kind=f"{kind}_approved", summary=_APPROVED_SUMMARY[kind], timestamp=created_at
            )
        )
    events.sort(key=lambda item: item.timestamp)
    return events


class FollowedIncident(BaseModel):
    incident_id: UUID
    reference: str
    area: str
    status: str
    # The caller's own complaints in this incident. No other citizen sees them.
    my_complaints: list[str]


@router.get("/my-follows")
async def list_my_follows(
    request: Request,
    response: Response,
    actor: Annotated[ActorContext | None, Depends(get_optional_actor)],
) -> list[FollowedIncident]:
    """Return the verified citizen's active followed incidents (honors unfollow immediately)."""
    user_ref = _verified_ref(actor)
    response.headers["Cache-Control"] = "private, no-store"
    db = get_container(request).database_manager
    if db is None:
        return []
    async with db.session_scope() as (session, _):
        visible = {
            row["incident_id"]: row
            for row in (await session.execute(public_incidents())).mappings()
        }
        followed = (
            await session.scalars(
                select(interactions.c.incident_id).where(
                    interactions.c.participant.in_(
                        [_participant(request, user_ref, incident) for incident in visible]
                    ),
                    interactions.c.kind == "follow",
                    interactions.c.state == "active",
                )
            )
        ).all()
        own: dict[UUID, list[str]] = {}
        for incident, complaint in await session.execute(
            select(incident_complaints_table.c.incident_id, complaints_table.c.complaint_id)
            .join(
                complaints_table,
                complaints_table.c.complaint_id == incident_complaints_table.c.complaint_id,
            )
            .where(
                incident_complaints_table.c.incident_id.in_(followed),
                complaints_table.c.channel == "whatsapp",
                complaints_table.c.channel_user_key == user_ref,
            )
            .order_by(complaints_table.c.created_at)
        ):
            own.setdefault(incident, []).append(complaint)
    return [
        FollowedIncident.model_validate({**visible[key], "my_complaints": own.get(key, [])})
        for key in followed
    ]
