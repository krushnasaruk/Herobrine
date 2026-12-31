"""Authenticated role-filtered real-time event broker with bounded replay for reconnects."""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.logging import APP_LOGGER_NAME
from app.core.security import ActorContext
from app.interfaces.clock import Clock
from app.models.enums import CanonicalRole, Channel, Role
from app.models.phase8 import RealtimeEvent

if TYPE_CHECKING:
    from app.database.engine import DatabaseManager

_realtime_logger = logging.getLogger(f"{APP_LOGGER_NAME}.realtime")


def actor_can_receive_event(actor: ActorContext, event: RealtimeEvent) -> bool:
    """Enforce zero cross-citizen or unauthorized event leakage per subscriber."""
    if isinstance(actor.role, CanonicalRole):
        # Senior officers and the collector only hear about what is addressed to them.
        return actor.actor_id in event.target_actor_ids

    if event.target_roles and actor.role not in event.target_roles:
        return False

    if actor.role == Role.STUDENT:
        # Citizens only ever receive events explicitly addressed to their actor/channel identity.
        if (
            event.originating_channel is not None
            and actor.channel is not None
            and event.originating_channel != actor.channel
        ):
            return False
        candidate_refs = {actor.actor_id}
        if actor.channel_user_ref:
            candidate_refs.add(actor.channel_user_ref)
        if not bool(set(event.target_actor_ids) & candidate_refs):
            return False
        return not (
            actor.scoped_complaint_id
            and (event.complaint_id is None or event.complaint_id != actor.scoped_complaint_id)
        )

    if actor.role in {Role.OFFICER, Role.SUPERVISOR} and actor.department_code:
        # Department-scoped officers/supervisors must never receive untagged or cross-dept events
        # unless directly addressed to their actor_id.
        if actor.actor_id in event.target_actor_ids:
            return True
        if (
            not event.department_code
            or event.department_code.lower() != actor.department_code.lower()
        ):
            return False

    return actor.role in {Role.OFFICER, Role.SUPERVISOR, Role.ADMIN}


@dataclass
class _Subscriber:
    actor: ActorContext
    queue: asyncio.Queue[RealtimeEvent]


class RealtimeEventBroker:
    """Cross-process-capable async pub/sub event bus with sequence tracking and reconnect replay."""

    def __init__(
        self,
        *,
        clock: Clock,
        max_history: int = 250,
        db_manager: DatabaseManager | None = None,
        poll_interval_seconds: float = 1.5,
    ) -> None:
        self._clock = clock
        self._db = db_manager
        self._poll_interval = max(0.5, float(poll_interval_seconds))
        self._instance_id = f"re-{secrets.token_hex(4)}" if db_manager is not None else "evt"
        self._history: deque[RealtimeEvent] = deque(maxlen=max(max_history, 10))
        self._seen_event_ids: deque[str] = deque(maxlen=500)
        self._subscribers: dict[int, _Subscriber] = {}
        self._tickets: dict[str, tuple[ActorContext, float]] = {}
        self._next_seq = 0
        self._next_sub_id = 0
        self._last_relay_seq: int | None = None
        self._relay_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    async def initialize_cursor(self) -> None:
        """Capture current PostgreSQL realtime_events watermark when DB relay is enabled."""
        if self._db is None or self._last_relay_seq is not None:
            return
        from app.database.tables import realtime_events_table

        try:
            async with self._db.session_scope() as (session, _):
                max_seq = (
                    await session.execute(
                        select(func.coalesce(func.max(realtime_events_table.c.seq), 0))
                    )
                ).scalar_one()
                self._last_relay_seq = int(max_seq or 0)
        except Exception as exc:
            _realtime_logger.warning(
                "Could not initialize PostgreSQL realtime watermark cleanly",
                extra={"context": {"error_type": type(exc).__name__}},
            )

    async def aclose(self) -> None:
        """Cancel background cross-process relay polling loop on shutdown."""
        task = self._relay_task
        self._relay_task = None
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def _persist_event(self, event: RealtimeEvent) -> None:
        if self._db is None:
            return
        from app.database.tables import realtime_events_table

        stmt = (
            pg_insert(realtime_events_table)
            .values(
                event_id=event.event_id,
                event_type=event.event_type,
                complaint_id=event.complaint_id,
                department_code=event.department_code,
                originating_channel=(
                    event.originating_channel.value
                    if event.originating_channel is not None
                    else None
                ),
                incident_id=event.incident_id,
                target_roles=[r.value for r in event.target_roles],
                target_actor_ids=list(event.target_actor_ids),
                payload=event.payload,
                created_at=event.timestamp,
            )
            .on_conflict_do_nothing(index_elements=[realtime_events_table.c.event_id])
        )
        try:
            async with self._db.session_scope() as (session, _):
                await session.execute(stmt)
        except (SQLAlchemyError, OSError, TimeoutError, Exception) as exc:
            _realtime_logger.warning(
                "Realtime event outbox persistence skipped cleanly",
                extra={"context": {"error_type": type(exc).__name__}},
            )

    async def _poll_cross_process_events_once(self) -> None:
        if self._db is None:
            return
        from app.database.tables import realtime_events_table

        if self._last_relay_seq is None:
            await self.initialize_cursor()
            if self._last_relay_seq is None:
                return

        cursor = self._last_relay_seq
        stmt = (
            select(realtime_events_table)
            .where(realtime_events_table.c.seq > cursor)
            .order_by(realtime_events_table.c.seq.asc())
            .limit(50)
        )
        try:
            async with self._db.session_scope() as (session, _):
                rows = (await session.execute(stmt)).mappings().all()
        except Exception as exc:
            _realtime_logger.warning(
                "Cross-process realtime relay query failed transiently",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            return

        if not rows:
            return

        for row in rows:
            row_seq = int(row["seq"])
            self._last_relay_seq = max(self._last_relay_seq or 0, row_seq)
            ev_id = str(row["event_id"])
            if ev_id in self._seen_event_ids:
                continue

            raw_roles = row["target_roles"] or []
            parsed_roles: list[Role] = []
            for r_val in raw_roles:
                with suppress(ValueError):
                    parsed_roles.append(Role(str(r_val)))

            raw_ch = row["originating_channel"]
            parsed_ch: Channel | None = None
            if raw_ch:
                with suppress(ValueError):
                    parsed_ch = Channel(str(raw_ch))

            created_at = row["created_at"]
            if isinstance(created_at, datetime) and created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=UTC)

            async with self._lock:
                self._next_seq += 1
                seq = self._next_seq
                event = RealtimeEvent(
                    event_id=ev_id,
                    sequence=seq,
                    event_type=str(row["event_type"]),
                    timestamp=created_at,
                    complaint_id=str(row["complaint_id"]) if row["complaint_id"] else None,
                    department_code=(
                        str(row["department_code"]) if row["department_code"] else None
                    ),
                    originating_channel=parsed_ch,
                    incident_id=str(row["incident_id"]) if row["incident_id"] else None,
                    target_roles=tuple(parsed_roles),
                    target_actor_ids=tuple(str(a) for a in (row["target_actor_ids"] or ())),
                    payload=dict(row["payload"] or {}),
                )
                self._seen_event_ids.append(ev_id)
                self._history.append(event)
                subscribers = list(self._subscribers.values())

            for sub in subscribers:
                if actor_can_receive_event(sub.actor, event):
                    if sub.queue.full():
                        with suppress(asyncio.QueueEmpty):
                            sub.queue.get_nowait()
                    sub.queue.put_nowait(event)

    async def _relay_loop(self) -> None:
        while self._subscribers:
            await asyncio.sleep(self._poll_interval)
            if not self._subscribers:
                break
            await self._poll_cross_process_events_once()

    async def issue_stream_ticket(
        self,
        actor: ActorContext,
        *,
        ttl_seconds: float = 60.0,
    ) -> str:
        """Issue a short-lived single-use stream ticket avoiding JWT exposure in URLs."""
        now_mono = time.monotonic()
        ticket = secrets.token_urlsafe(32)
        async with self._lock:
            expired = [k for k, (_, exp) in self._tickets.items() if exp <= now_mono]
            for k in expired:
                self._tickets.pop(k, None)
            self._tickets[ticket] = (actor, now_mono + max(ttl_seconds, 5.0))
        return ticket

    async def consume_stream_ticket(self, ticket: str) -> ActorContext | None:
        """Validate and atomically consume a single-use stream ticket."""
        cleaned = ticket.strip()
        if not cleaned:
            return None
        now_mono = time.monotonic()
        async with self._lock:
            entry = self._tickets.pop(cleaned, None)
        if entry is None:
            return None
        actor, expires_at = entry
        return actor if now_mono <= expires_at else None

    async def publish(
        self,
        *,
        event_type: str,
        complaint_id: str | None = None,
        department_code: str | None = None,
        originating_channel: Channel | None = None,
        incident_id: str | None = None,
        target_roles: tuple[Role, ...] = (Role.OFFICER, Role.SUPERVISOR, Role.ADMIN),
        target_actor_ids: tuple[str, ...] = (),
        payload: dict[str, Any] | None = None,
    ) -> RealtimeEvent:
        """Broadcast a sanitized event to authorized subscribers, persist to DB, and store."""
        async with self._lock:
            self._next_seq += 1
            seq = self._next_seq
            ev_id = f"evt-{seq}" if self._db is None else f"{self._instance_id}-{seq}"
            event = RealtimeEvent(
                event_id=ev_id,
                sequence=seq,
                event_type=event_type,
                timestamp=self._clock.now_utc(),
                complaint_id=complaint_id,
                department_code=department_code,
                originating_channel=originating_channel,
                incident_id=incident_id,
                target_roles=target_roles,
                target_actor_ids=target_actor_ids,
                payload=dict(payload or {}),
            )
            self._seen_event_ids.append(ev_id)
            self._history.append(event)
            subscribers = list(self._subscribers.values())

        for sub in subscribers:
            if actor_can_receive_event(sub.actor, event):
                if sub.queue.full():
                    with suppress(asyncio.QueueEmpty):
                        sub.queue.get_nowait()
                sub.queue.put_nowait(event)
        if self._db is not None:
            await self._persist_event(event)
        return event

    @staticmethod
    def _parse_last_event_seq(last_event_id: str | None) -> int:
        if not last_event_id:
            return 0
        raw = last_event_id.strip()
        if raw.startswith("evt-"):
            raw = raw.removeprefix("evt-")
        try:
            return max(int(raw), 0)
        except ValueError:
            return 0

    @asynccontextmanager
    async def subscribe(
        self,
        *,
        actor: ActorContext,
        last_event_id: str | None = None,
    ) -> AsyncIterator[tuple[tuple[RealtimeEvent, ...], asyncio.Queue[RealtimeEvent]]]:
        """Subscribe atomically and return deduplicated missed replay events > Last-Event-ID."""
        if self._db is not None and self._last_relay_seq is None:
            await self.initialize_cursor()
        min_seq = self._parse_last_event_seq(last_event_id)
        queue: asyncio.Queue[RealtimeEvent] = asyncio.Queue(maxsize=200)
        async with self._lock:
            self._next_sub_id += 1
            sub_id = self._next_sub_id
            self._subscribers[sub_id] = _Subscriber(actor=actor, queue=queue)
            replay = tuple(
                ev
                for ev in self._history
                if ev.sequence > min_seq and actor_can_receive_event(actor, ev)
            )
            if self._db is not None and (self._relay_task is None or self._relay_task.done()):
                self._relay_task = asyncio.create_task(self._relay_loop())
        try:
            yield replay, queue
        finally:
            stop_task: asyncio.Task[None] | None = None
            async with self._lock:
                self._subscribers.pop(sub_id, None)
                if not self._subscribers and self._relay_task is not None:
                    stop_task = self._relay_task
                    self._relay_task = None
            if stop_task is not None and not stop_task.done():
                stop_task.cancel()
                with suppress(asyncio.CancelledError):
                    await stop_task
