"""Public incidents, and the notices for citizens who follow one."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, and_, case, func, or_, select, update

from app.database.engine import DatabaseManager
from app.database.tables import (
    administrative_units_table,
    complaints_table,
    grievance_categories_table,
    incident_complaints_table,
    incidents_table,
    policy_decisions_table,
)
from app.database.tables import incident_community_interactions_table as interactions
from app.interfaces.clock import Clock
from app.models.enums import Channel, NotificationEventType
from app.models.phase8 import NotificationRecord
from app.notifications.service import UnifiedNotificationService

_KEY = "community-follow"


def public_incidents() -> Select[Any]:
    """Select incidents that hold only verified, routine reports from a confirmed area."""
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
            # Nothing updates the stored status, so the reports themselves say when it is over.
            case(
                (func.bool_and(complaint.c.status.in_(["resolved", "closed"])), "resolved"),
                else_=incidents_table.c.status,
            ).label("status"),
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


class FollowNotices:
    """Tell followers when an incident is resolved or opened again."""

    def __init__(
        self,
        *,
        db: DatabaseManager,
        clock: Clock,
        notifications: UnifiedNotificationService,
    ) -> None:
        self._db = db
        self._clock = clock
        self._notifications = notifications

    @staticmethod
    def _active_follows() -> Select[Any]:
        visible = public_incidents().subquery()
        return (
            select(
                interactions.c.id,
                interactions.c.recipient_ref,
                interactions.c.notified_status,
                visible.c.reference,
                visible.c.category,
                visible.c.area,
                visible.c.status,
            )
            .join(visible, visible.c.incident_id == interactions.c.incident_id)
            .where(
                interactions.c.kind == "follow",
                interactions.c.state == "active",
                interactions.c.recipient_ref.is_not(None),
            )
        )

    async def sweep(self) -> int:
        """Queue one notice per follower for each change; delivery happens in the retry sweep."""
        follows = self._active_follows().subquery()
        async with self._db.session_scope() as (session, _):
            changed = (
                (
                    await session.execute(
                        select(follows)
                        .where(follows.c.notified_status != follows.c.status)
                        .order_by(follows.c.id)
                        .limit(100)
                    )
                )
                .mappings()
                .all()
            )
        queued = 0
        for row in changed:
            async with self._db.transaction():
                async with self._db.session_scope() as (session, _):
                    claimed = await session.scalar(
                        update(interactions)
                        .where(
                            interactions.c.id == row["id"],
                            interactions.c.state == "active",
                            interactions.c.notified_status == row["notified_status"],
                        )
                        .values(notified_status=row["status"])
                        .returning(interactions.c.id)
                    )
                if claimed is None:  # Unfollowed, or handled by another worker.
                    continue
                stamp = int(self._clock.now_utc().timestamp() * 1_000_000)
                notices = await self._notifications.notify_event(
                    event_type=NotificationEventType.STATUS_CHANGED,
                    recipient_user_ref=row["recipient_ref"],
                    originating_channel=Channel.WHATSAPP,
                    reference=row["reference"],
                    status_label="resolved" if row["status"] == "resolved" else "reopened",
                    detail_summary=f"{row['category']}, {row['area']}",
                    known_sensitive=False,
                    idempotency_prefix=f"{_KEY}:{row['id']}:{row['status']}:{stamp}",
                    queue_only=True,
                )
                queued += int(bool(notices))
        return queued

    async def still_relevant(self, notice: NotificationRecord) -> bool:
        """False once the citizen unfollowed, or the incident changed again or became private."""
        prefix, _, rest = (notice.idempotency_key or "").partition(":")
        if prefix != _KEY:
            return True
        follow_id, status, *_ = rest.split(":")
        follows = self._active_follows().subquery()
        async with self._db.session_scope() as (session, _):
            current = await session.scalar(
                select(follows.c.status).where(follows.c.id == follow_id)
            )
        return bool(current == status)
