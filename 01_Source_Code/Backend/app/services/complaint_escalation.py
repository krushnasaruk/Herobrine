"""Persist deterministic escalation levels and deliver retryable staff notifications."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, Integer, RowMapping, Select, cast, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.logging import APP_LOGGER_NAME
from app.core.security import ActorContext
from app.database.engine import DatabaseManager
from app.database.tables import complaint_escalations_table as events
from app.database.tables import (
    complaint_runtime_policies_table,
    complaints_table,
    department_officers_table,
    user_assignments_table,
)
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, CanonicalRole, NotificationChannel, NotificationEventType
from app.notifications.service import UnifiedNotificationService
from app.notifications.templates import deadline_missed_text
from app.services.authorization_service import (
    ComplaintAccessAction,
    HierarchicalAuthorizationService,
)
from app.services.citizen_reminders import waiting_for_citizen
from app.services.policy_service import PolicyService
from app.services.routing_service import JurisdictionRoutingService

_logger = logging.getLogger(f"{APP_LOGGER_NAME}.escalation")

_URGENT_SILENCE = "urgent_citizen_silence"
_OPEN = (
    "awaiting_review",
    "under_review",
    "clarification_requested",
    "resolution_proposed",
    "reopened",
)


class ComplaintEscalation:
    def __init__(
        self,
        db: DatabaseManager,
        complaints: ComplaintRepository,
        policy: PolicyService,
        auth: HierarchicalAuthorizationService,
        notifications: UnifiedNotificationService,
        audit: AuditSink,
        clock: Clock,
        routing: JurisdictionRoutingService | None = None,
    ) -> None:
        self.db = db
        self._routing = routing
        self._complaints = complaints
        self._policy = policy
        self._auth = auth
        self._notifications = notifications
        self._audit = audit
        self._clock = clock

    async def lock(self, complaint_id: str) -> None:
        async with self.db.session_scope() as (session, _):
            await session.execute(
                select(complaints_table.c.complaint_id)
                .where(
                    complaints_table.c.complaint_id == complaint_id,
                )
                .with_for_update()
            )

    async def _latest(self, complaint_id: str) -> RowMapping | None:
        async with self.db.session_scope() as (session, _):
            return (
                (
                    await session.execute(
                        select(events)
                        .where(events.c.complaint_id == complaint_id)
                        .order_by(events.c.sequence.desc())
                        .limit(1)
                    )
                )
                .mappings()
                .one_or_none()
            )

    async def level(self, complaint_id: str) -> int:
        """How far above the officer the complaint is: 0 means that it is still with them."""
        latest = await self._latest(complaint_id)
        return int(latest["level"]) if latest is not None else 0

    async def _owner(self, record: ComplaintRecord, level: int) -> str | None:
        async with self.db.session_scope() as (session, _):
            if level == 3:
                return None
            role = CanonicalRole.LOCAL_SUPERVISOR if level == 1 else CanonicalRole.AUTHORITY_HEAD
            assignments = user_assignments_table
            candidates = (
                (
                    await session.execute(
                        select(assignments.c.user_actor_id)
                        .where(
                            assignments.c.canonical_role == role.value,
                            assignments.c.is_active.is_(True),
                        )
                        .distinct()
                        .order_by(assignments.c.user_actor_id)
                    )
                )
                .scalars()
                .all()
            )
            unit_id = record.administrative_unit_id
            if unit_id is None and record.assigned_office_id is None and self._routing is not None:
                # Finds who is responsible for the place; it gives nobody new access.
                unit_id = await self._routing.infer_unit(record.location)
            for actor_id in candidates:
                if await self._auth.can_access_complaint(
                    ActorContext(actor_id=actor_id, role=role),
                    action=ComplaintAccessAction.MANAGE,
                    complaint_unit_id=unit_id,
                    complaint_office_id=record.assigned_office_id,
                    complaint_department_code=record.assigned_department_code,
                ):
                    return str(actor_id)
            if level == 1 and record.assigned_department_code:
                officers = department_officers_table
                candidate: str | None = await session.scalar(
                    select(officers.c.officer_id)
                    .where(
                        officers.c.department_code == record.assigned_department_code,
                        officers.c.is_active.is_(True),
                        officers.c.is_available.is_(True),
                        officers.c.is_supervisor.is_(True),
                    )
                    .order_by(officers.c.officer_id)
                    .limit(1)
                )
                return candidate
            return None

    async def advance(self, complaint_id: str, trigger: str, trigger_key: str) -> bool:
        async with self.db.transaction():
            urgent_silence = trigger == _URGENT_SILENCE
            if urgent_silence:
                await self._policy.lock_runtime_version()
            await self.lock(complaint_id)
            record = await self._complaints.get_by_id(complaint_id)
            if record is None or record.status.value not in _OPEN:
                return False
            active = await self._policy.case_runtime(complaint_id)
            if active is None:
                return False
            previous = await self._latest(complaint_id)
            level = int(previous["level"]) + 1 if previous is not None else 1
            if level > 3:
                return False
            if urgent_silence:
                waiting = self._urgent_waits(self._clock.now_utc()).subquery()
                async with self.db.session_scope() as (session, _):
                    still_waiting = await session.scalar(
                        select(waiting.c.complaint_id).where(waiting.c.complaint_id == complaint_id)
                    )
                if still_waiting is None or trigger_key != _URGENT_SILENCE:
                    return False
                level = 3
            due: datetime = previous["due_at"] if previous is not None else active.due_at
            now = self._clock.now_utc()
            if trigger == "deadline_missed" and (
                now < due or trigger_key != f"due:{due.isoformat()}"
            ):
                return False
            if urgent_silence:
                owner = await self._owner(record, 2) or await self._owner(record, 1)
            else:
                owner = await self._owner(record, level)
            next_due = (
                now + timedelta(hours=active.escalation_hours[level - 1]) if level < 3 else None
            )
            async with self.db.session_scope() as (session, _):
                wrote = await session.scalar(
                    insert(events)
                    .values(
                        complaint_id=complaint_id,
                        trigger_key=trigger_key,
                        trigger_reason=trigger,
                        level=level,
                        previous_owner=record.assigned_officer_id,
                        owner_id=owner,
                        original_due_at=(
                            previous["original_due_at"] if previous else active.due_at
                        ),
                        previous_due_at=due,
                        due_at=next_due,
                        created_at=now,
                    )
                    .on_conflict_do_nothing(
                        index_elements=[events.c.complaint_id, events.c.trigger_key],
                    )
                    .returning(events.c.sequence)
                )
                if wrote is None:
                    return False
                await session.execute(
                    update(complaints_table)
                    .where(
                        complaints_table.c.complaint_id == complaint_id,
                    )
                    .values(
                        assigned_officer_id=owner,
                        assigned_at=now,
                        updated_at=now,
                        version=complaints_table.c.version + 1,
                    )
                )
            await self._audit.record(
                AuditEntry(
                    complaint_id=complaint_id,
                    actor_id="system:complaint_escalation",
                    actor_type=ActorType.SYSTEM,
                    action="complaint_escalation_advanced",
                    timestamp=now,
                    metadata={"trigger": trigger, "level": level, "routed": bool(owner)},
                )
            )
            return True

    @staticmethod
    def _urgent_waits(now: datetime) -> Select[Any]:
        waiting = waiting_for_citizen().subquery()
        first_window_hours = cast(waiting.c.runtime_policy["escalation_hours"][0].astext, Integer)
        first_window = func.make_interval(0, 0, 0, 0, first_window_hours)
        in_human_review = (
            select(events.c.sequence)
            .where(
                events.c.complaint_id == waiting.c.complaint_id,
                events.c.level == 3,
            )
            .exists()
        )
        return select(waiting.c.complaint_id, waiting.c.waiting_since).where(
            waiting.c.urgency == "urgent",
            waiting.c.waiting_since + first_window <= now,
            ~in_human_review,
        )

    async def sweep(self) -> int:
        now = self._clock.now_utc()
        urgent = self._urgent_waits(now).subquery()
        async with self.db.session_scope() as (session, _):
            urgent_ids = (
                await session.scalars(
                    select(urgent.c.complaint_id)
                    .order_by(urgent.c.waiting_since, urgent.c.complaint_id)
                    .limit(50)
                )
            ).all()
        advanced = 0
        failures: list[Exception] = []

        async def try_advance(complaint_id: str, trigger: str, trigger_key: str) -> None:
            """One broken complaint must not stop the ones behind it."""
            nonlocal advanced
            try:
                advanced += await self.advance(complaint_id, trigger, trigger_key)
            except Exception as exc:
                failures.append(exc)
                _logger.error(
                    "Complaint escalation failed",
                    extra={
                        "context": {
                            "complaint_id": complaint_id,
                            "error_type": type(exc).__name__,
                        }
                    },
                )

        for complaint_id in urgent_ids:
            await try_advance(complaint_id, _URGENT_SILENCE, _URGENT_SILENCE)

        policy = complaint_runtime_policies_table
        complaint = complaints_table
        active_deadline = (
            select(cast(policy.c.effective["due_at"].astext, DateTime(timezone=True)))
            .where(policy.c.complaint_id == complaint.c.complaint_id)
            .order_by(policy.c.applied_at.desc(), policy.c.policy_version.desc())
            .limit(1)
            .correlate(complaint)
            .scalar_subquery()
        )
        stage_deadline = (
            select(events.c.due_at)
            .where(events.c.complaint_id == complaint.c.complaint_id)
            .order_by(events.c.sequence.desc())
            .limit(1)
            .correlate(complaint)
            .scalar_subquery()
        )
        stage_level = (
            select(events.c.level)
            .where(events.c.complaint_id == complaint.c.complaint_id)
            .order_by(events.c.sequence.desc())
            .limit(1)
            .correlate(complaint)
            .scalar_subquery()
        )
        due = func.coalesce(stage_deadline, active_deadline)
        async with self.db.session_scope() as (session, _):
            candidates = (
                await session.execute(
                    select(complaint.c.complaint_id, due)
                    .where(
                        complaint.c.status.in_(_OPEN), func.coalesce(stage_level, 0) < 3, due <= now
                    )
                    .order_by(due, complaint.c.complaint_id)
                    .limit(50)
                )
            ).all()
        for complaint_id, deadline in candidates:
            await try_advance(complaint_id, "deadline_missed", f"due:{deadline.isoformat()}")
        await self.deliver_pending()
        if failures:
            raise failures[0]
        return advanced

    async def deliver_pending(self) -> None:
        async with self.db.transaction(), self.db.session_scope() as (session, _):
            pending = (
                (
                    await session.execute(
                        select(events)
                        .where(events.c.notification_state == "pending")
                        .order_by(events.c.sequence)
                        .limit(25)
                        .with_for_update(skip_locked=True)
                    )
                )
                .mappings()
                .all()
            )
            for event in pending:
                complaint = await self._complaints.get_by_id(event["complaint_id"])
                if complaint is None:
                    continue
                queue = {
                    1: "supervisor-queue",
                    2: "senior-officer-queue",
                    3: "human-intervention-queue",
                }[event["level"]]
                sent = await self._notifications.notify_event(
                    event_type=NotificationEventType.ESCALATION,
                    recipient_user_ref=event["owner_id"] or queue,
                    originating_channel=complaint.originating_channel,
                    complaint_id=complaint.complaint_id,
                    category_code=complaint.category_code,
                    department_code=complaint.assigned_department_code,
                    idempotency_prefix=f"escalation-event:{event['sequence']}",
                    target_channels=(NotificationChannel.IN_APP,),
                    force_sensitive_redaction=True,
                )
                if event["trigger_reason"] == "deadline_missed":
                    # Sent by the worker's next retry, so no provider is called while rows are held.
                    await self._notifications.notify_event(
                        event_type=NotificationEventType.SLA_WARNING,
                        recipient_user_ref=complaint.channel_user_ref,
                        originating_channel=complaint.originating_channel,
                        language=complaint.language,
                        complaint_id=complaint.complaint_id,
                        category_code=complaint.category_code,
                        status_label=complaint.status.value,
                        detail_summary=deadline_missed_text(complaint.language, event["due_at"]),
                        idempotency_prefix=f"citizen-late:{event['sequence']}",
                        queue_only=True,
                    )
                if sent:
                    await session.execute(
                        update(events)
                        .where(
                            events.c.sequence == event["sequence"],
                        )
                        .values(notification_state="queued")
                    )
