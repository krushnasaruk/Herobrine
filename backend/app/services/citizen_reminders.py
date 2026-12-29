"""Schedule durable reminders while an explicit citizen response is pending."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Select, case, func, or_, select, true

from app.database.engine import DatabaseManager
from app.database.tables import (
    audit_logs_table,
    complaint_communications_table,
    complaint_runtime_policies_table,
    complaints_table,
)
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.models.audit import AuditEntry
from app.models.enums import ActorType, Channel, Language, NotificationEventType
from app.models.phase8 import NotificationRecord
from app.notifications.service import UnifiedNotificationService
from app.services.policy_service import PolicyService

_REMINDER = "citizen_reminder_scheduled"


def waiting_for_citizen() -> Select[Any]:
    """Select one current response requirement per open complaint."""
    c = complaints_table
    policy = complaint_runtime_policies_table
    communications = complaint_communications_table
    runtime = (
        select(policy.c.applied_at, policy.c.effective)
        .where(policy.c.complaint_id == c.c.complaint_id)
        .order_by(policy.c.applied_at.desc(), policy.c.policy_version.desc())
        .limit(1)
        .lateral()
    )
    clarification = (
        select(func.max(communications.c.created_at))
        .where(
            communications.c.complaint_id == c.c.complaint_id,
            communications.c.entry_type == "clarification_request",
        )
        .correlate(c)
        .scalar_subquery()
    )
    missing = or_(
        func.jsonb_array_length(runtime.c.effective["missing"]) > 0,
        func.jsonb_array_length(runtime.c.effective["invalid"]) > 0,
    )
    proposed = c.c.status == "resolution_proposed"
    clarify = (c.c.status == "clarification_requested") & clarification.is_not(None)
    return (
        select(
            c,
            runtime.c.effective.label("runtime_policy"),
            case(
                (proposed, c.c.resolution_proposed_at),
                (clarify, clarification),
                (missing, runtime.c.applied_at),
            ).label("waiting_since"),
            case(
                (proposed, "resolution"),
                (clarify, "clarification"),
                else_="policy_answers",
            ).label("waiting_for"),
        )
        .outerjoin(runtime, true())
        .where(
            c.c.status.in_(
                [
                    "awaiting_review",
                    "under_review",
                    "clarification_requested",
                    "resolution_proposed",
                    "reopened",
                ]
            )
        )
    )


class CitizenReminders:
    def __init__(
        self,
        *,
        db: DatabaseManager,
        clock: Clock,
        cadence: timedelta,
        policy: PolicyService,
        notifications: UnifiedNotificationService,
        audit: AuditSink,
    ) -> None:
        self._db = db
        self._clock = clock
        self._cadence = cadence
        self._policy = policy
        self._notifications = notifications
        self._audit = audit

    def _due(self, now: datetime) -> Select[Any]:
        waiting = waiting_for_citizen().subquery()
        audit = audit_logs_table
        cutoff = now - self._cadence
        already_scheduled = (
            select(audit.c.id)
            .where(
                audit.c.entity_id == waiting.c.complaint_id,
                audit.c.action == _REMINDER,
                audit.c.created_at > cutoff,
                audit.c.created_at >= waiting.c.waiting_since,
                audit.c.metadata["waiting_for"].astext == waiting.c.waiting_for,
            )
            .exists()
        )
        return select(waiting).where(waiting.c.waiting_since <= cutoff, ~already_scheduled)

    async def still_relevant(self, notice: NotificationRecord) -> bool:
        key = notice.idempotency_key or ""
        if not key.startswith("citizen-reminder:"):
            return True
        waiting = waiting_for_citizen().subquery()
        async with self._db.session_scope() as (session, _):
            current = (
                await session.execute(
                    select(waiting.c.waiting_for, waiting.c.waiting_since).where(
                        waiting.c.complaint_id == notice.complaint_id
                    )
                )
            ).one_or_none()
        if current is None or current.waiting_since is None:
            return False
        anchor = int(current.waiting_since.timestamp() * 1_000_000)
        return key.startswith(
            f"citizen-reminder:{notice.complaint_id}:{current.waiting_for}:{anchor}:"
        )

    async def sweep(self) -> int:
        now = self._clock.now_utc()
        due = self._due(now).subquery()
        async with self._db.session_scope() as (session, _):
            candidates = (
                await session.scalars(
                    select(due.c.complaint_id)
                    .order_by(due.c.waiting_since, due.c.complaint_id)
                    .limit(50)
                )
            ).all()

        queued = 0
        for cid in candidates:
            async with self._db.transaction():
                # Same lock order as activation. Re-read after claims or citizen updates.
                await self._policy.lock_runtime_version()
                async with self._db.session_scope() as (session, _):
                    await session.execute(
                        select(complaints_table.c.complaint_id)
                        .where(complaints_table.c.complaint_id == cid)
                        .with_for_update()
                    )
                    item = (
                        (await session.execute(select(due).where(due.c.complaint_id == cid)))
                        .mappings()
                        .one_or_none()
                    )
                if item is None:
                    continue
                kind = item["waiting_for"]
                slot = (now - item["waiting_since"]) // self._cadence
                anchor = int(item["waiting_since"].timestamp() * 1_000_000)
                key = f"citizen-reminder:{cid}:{kind}:{anchor}:{slot}"
                notices = await self._notifications.notify_event(
                    event_type=(
                        NotificationEventType.RESOLUTION_PROPOSED
                        if kind == "resolution"
                        else NotificationEventType.CLARIFICATION_REQUESTED
                    ),
                    recipient_user_ref=item["channel_user_key"],
                    originating_channel=Channel(item["channel"]),
                    language=Language(item["language"]),
                    complaint_id=cid,
                    category_code=item["category_code"],
                    status_label=item["status"],
                    idempotency_prefix=key,
                    queue_only=True,
                )
                await self._audit.record(
                    AuditEntry(
                        complaint_id=cid,
                        action=_REMINDER,
                        actor_type=ActorType.SYSTEM,
                        actor_id="system:citizen_reminders",
                        timestamp=now,
                        metadata={"waiting_for": kind, "queued_channels": len(notices)},
                    )
                )
                queued += int(bool(notices))
        return queued
