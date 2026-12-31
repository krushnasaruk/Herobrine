"""Department scope, lost updates, double sends and worker isolation on real PostgreSQL."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, update

from app.api.container import ServiceContainer
from app.core.errors import ConflictError
from app.core.security import ActorContext, create_signed_token
from app.database.tables import (
    audit_logs_table,
    complaint_assignments_table,
    complaint_escalations_table,
    complaint_feedback_table,
    complaints_table,
    department_officers_table,
    notifications_table,
    proactive_recommendations_table,
)
from app.models.enums import (
    Channel,
    ComplaintStatus,
    NotificationChannel,
    NotificationEventType,
    Role,
)
from app.models.phase8 import NotificationRecord
from app.services.community_follows import FollowNotices
from app.worker import run_worker_iteration
from tests.integration.test_complaint_escalation_postgres import (
    clock_client as clock_client,
)
from tests.integration.test_execution_review_postgres import _TEST_SIGNING_SECRET, _headers
from tests.integration.test_runtime_policy_postgres import synthetic_bundle

pytestmark = pytest.mark.integration

CITIZEN = "race-citizen"
SUPERVISOR = ActorContext(actor_id="race-supervisor", role=Role.SUPERVISOR, department_code="d001")


class Desk:
    """One API client with direct access to its database and clock."""

    def __init__(self, client: TestClient, clock: Path) -> None:
        self.client = client
        self.clock = clock
        self.container: ServiceContainer = client.app.state.container  # type: ignore[attr-defined]
        self.admin = _headers("race-admin", Role.ADMIN)

    def run(self, call: Callable[..., Awaitable[Any]], *args: Any) -> Any:
        assert self.client.portal is not None
        return self.client.portal.call(call, *args)

    def sql(self, statement: Any) -> list[dict[str, Any]]:
        async def execute() -> list[dict[str, Any]]:
            db = self.container.database_manager
            assert db is not None
            async with db.session_scope() as (session, _):
                result = await session.execute(statement)
                return [dict(r) for r in result.mappings()] if result.returns_rows else []

        rows: list[dict[str, Any]] = self.run(execute)
        return rows

    def count(self, table: Any, *where: Any) -> int:
        return int(
            self.sql(select(func.count().label("n")).select_from(table).where(*where))[0]["n"]
        )

    def submit(self) -> str:
        created = self.client.post(
            "/api/v1/complaints",
            headers=_headers(CITIZEN, Role.STUDENT),
            json={
                "originating_channel": "web",
                "channel_user_ref": CITIZEN,
                "category_code": "c001",
                "language": "en",
                "urgency": "normal",
                "description": "Synthetic report of a large pothole that damages vehicles.",
                "location": "Station road",
                "confirmed_by_submitter": True,
                "policy_answers": {"landmark": "Library"},
            },
        )
        assert created.status_code == 201, created.text
        return str(created.json()["complaint_id"])

    def put(self, complaint_id: str, **values: Any) -> None:
        self.sql(
            update(complaints_table)
            .where(complaints_table.c.complaint_id == complaint_id)
            .values(**values)
        )

    def row(self, complaint_id: str) -> dict[str, Any]:
        return self.sql(
            select(complaints_table).where(complaints_table.c.complaint_id == complaint_id)
        )[0]


@pytest.fixture
def desk(clock_client: tuple[TestClient, Path]) -> Desk:
    desk = Desk(*clock_client)
    applied = desk.client.post(
        "/api/v1/policy/bundles", headers=desk.admin, json=synthetic_bundle("V2")
    )
    assert applied.is_success, applied.text
    desk.sql(
        insert(department_officers_table).values(
            officer_id="officer-d001",
            display_name="Synthetic Officer",
            department_code="d001",
            is_supervisor=False,
            source_version="test",
        )
    )
    return desk


def test_auto_assign_obeys_the_rules_of_a_normal_assignment(desk: Desk) -> None:
    cid = desk.submit()
    url = f"/api/v1/staff/complaints/{cid}/auto-assign"
    outsider = _headers("supervisor-d999", Role.SUPERVISOR, "d999")
    insider = _headers("supervisor-d001", Role.SUPERVISOR, "d001")
    notices = notifications_table.c.event_type == "complaint_assigned"

    assert desk.client.post(url, headers=outsider).status_code == 403
    desk.put(cid, status="closed")
    assert desk.client.post(url, headers=insider).status_code == 409
    desk.put(cid, status="awaiting_review", assigned_department_code=None)
    assert desk.client.post(url, headers=desk.admin).status_code == 403
    # A supervisor of all departments sees a case that has none yet.
    undecided = desk.client.post(url, headers=_headers("supervisor-all", Role.SUPERVISOR))
    assert (undecided.status_code, undecided.json()["code"]) == (409, "department_required")
    untouched = desk.row(cid)
    assert untouched["status"] == "awaiting_review"
    assert untouched["assigned_department_code"] is untouched["assigned_officer_id"] is None
    assert desk.count(notifications_table, notices) == 0

    desk.put(cid, assigned_department_code="d001")
    assigned = desk.client.post(url, headers=insider)
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assigned_officer_id"] == "officer-d001"
    row = desk.row(cid)
    assert (row["status"], row["assigned_officer_id"], row["routing_status"]) == (
        "under_review",
        "officer-d001",
        "assigned",
    )
    assert desk.count(notifications_table, notices) >= 1
    history = complaint_assignments_table.c
    assert desk.sql(
        select(history.assignment_source, history.new_officer_id)
        .where(history.complaint_id == cid)
        .order_by(history.assignment_source)
    ) == [
        {"assignment_source": "automatic_policy", "new_officer_id": "officer-d001"},
        {"assignment_source": "unassigned_fallback", "new_officer_id": None},
    ]
    assignment_audit = audit_logs_table.c.action == "complaint_assigned"
    assert desk.count(audit_logs_table, assignment_audit) == 1
    assigned_notice_count = desk.count(notifications_table, notices)

    # A case that waits for the citizen's answer stays there.
    desk.put(cid, status="resolution_proposed")
    assert desk.client.post(url, headers=insider).status_code == 200
    assert desk.row(cid)["status"] == "resolution_proposed"
    assert desk.count(complaint_assignments_table, history.complaint_id == cid) == 2
    assert desk.count(audit_logs_table, assignment_audit) == 1
    assert desk.count(notifications_table, notices) == assigned_notice_count


def test_feedback_is_private_to_the_department(desk: Desk) -> None:
    cid = desk.submit()
    desk.sql(
        insert(complaint_feedback_table).values(
            complaint_id=cid, citizen_user_ref=CITIZEN, rating=2, comment="Private words"
        )
    )
    url = f"/api/v1/citizen/complaints/{cid}/feedback"
    for role in (Role.OFFICER, Role.SUPERVISOR):
        assert desk.client.get(url, headers=_headers("x", role, "d999")).status_code == 403
        assert desk.client.get(url, headers=_headers("y", role, "d001")).json()["rating"] == 2
    owned = desk.client.get(url, headers=_headers(CITIZEN, Role.STUDENT))
    assert owned.status_code == 200, owned.text
    assert owned.json()["rating"] == 2
    assert desk.client.get(url, headers=_headers("other", Role.STUDENT)).status_code == 403
    assert desk.client.get(url, headers=desk.admin).status_code == 403


@pytest.mark.parametrize("action", ["assign", "status", "ask", "answer"])
def test_a_waiting_change_sees_the_status_that_was_just_saved(desk: Desk, action: str) -> None:
    cid = desk.submit()
    desk.put(cid, status="resolution_proposed")
    workflow = desk.container.complaint_workflow_service
    citizen = ActorContext(actor_id=CITIZEN, role=Role.STUDENT)
    officer = ActorContext(actor_id="officer-d001", role=Role.OFFICER, department_code="d001")
    calls: dict[str, Callable[[], Awaitable[Any]]] = {
        "assign": lambda: workflow.assign_complaint(
            SUPERVISOR, complaint_id=cid, department_code="d001"
        ),
        "status": lambda: workflow.change_status(
            officer,
            complaint_id=cid,
            new_status=ComplaintStatus.UNDER_REVIEW,
            reason="Look again.",
        ),
        "ask": lambda: workflow.request_clarification(officer, complaint_id=cid, question="Where?"),
        "answer": lambda: workflow.submit_citizen_clarification(
            citizen, complaint_id=cid, response_text="Near the library."
        ),
    }

    async def race() -> Any:
        db = desk.container.database_manager
        assert db is not None
        saved = asyncio.Event()

        async def close_first() -> None:
            async with db.session_scope() as (session, _):
                await session.execute(
                    update(complaints_table)
                    .where(complaints_table.c.complaint_id == cid)
                    .values(status="closed")
                )
                saved.set()
                await asyncio.sleep(0.3)  # Commit only after the other request has started.

        async def late_request() -> Any:
            await saved.wait()
            return await calls[action]()

        return (await asyncio.gather(close_first(), late_request(), return_exceptions=True))[1]

    assert isinstance(desk.run(race), ConflictError)
    assert desk.row(cid)["status"] == "closed"


def test_a_message_is_sent_once_while_worker_and_a_repeat_run_beside_it(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = desk.container.notification_service
    sender = service._senders[NotificationChannel.IN_APP]
    send = sender.send
    sent: list[str] = []

    async def slow_send(record: NotificationRecord) -> Any:
        sent.append(str(record.notification_id))
        if len(sent) == 1:
            await service.retry_pending_notifications()
            await service.notify_event(
                event_type=record.event_type,
                recipient_user_ref=record.recipient_user_ref,
                originating_channel=Channel.WEB,
                complaint_id=record.complaint_id,
                idempotency_prefix=str(record.idempotency_key).rpartition(":")[0],
                target_channels=(NotificationChannel.IN_APP,),
            )
        return await send(record)

    monkeypatch.setattr(sender, "send", slow_send)
    desk.submit()
    assert sent
    assert len(sent) == len(set(sent))


def test_the_worker_sends_a_message_whose_sender_died(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = desk.container.notification_service
    sender = service._senders[NotificationChannel.IN_APP]
    send = sender.send

    async def die(_record: NotificationRecord) -> Any:
        raise asyncio.CancelledError

    async def notify() -> None:
        with pytest.raises(asyncio.CancelledError):
            await service.notify_event(
                event_type=NotificationEventType.STATUS_CHANGED,
                recipient_user_ref=CITIZEN,
                originating_channel=Channel.WEB,
                target_channels=(NotificationChannel.IN_APP,),
            )

    monkeypatch.setattr(sender, "send", die)
    desk.run(notify)
    monkeypatch.setattr(sender, "send", send)
    assert desk.run(service.retry_pending_notifications) == 0
    desk.clock.write_text((datetime.now(UTC) + timedelta(minutes=2)).isoformat())
    assert desk.run(service.retry_pending_notifications) == 1


def test_one_broken_step_or_complaint_does_not_stop_the_worker(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken, healthy = desk.submit(), desk.submit()
    desk.put(broken, created_at=datetime.now(UTC) - timedelta(days=1))
    desk.clock.write_text((datetime.now(UTC) + timedelta(days=60)).isoformat())
    escalation = desk.container.complaint_workflow_service._escalation
    assert escalation is not None
    advance = escalation.advance
    tried: list[str] = []

    async def advance_or_fail(complaint_id: str, trigger: str, trigger_key: str) -> bool:
        tried.append(complaint_id)
        if complaint_id == tried[0]:
            raise RuntimeError("broken complaint")
        return await advance(complaint_id, trigger, trigger_key)

    async def fail(_self: FollowNotices) -> int:
        raise RuntimeError("missing column")

    monkeypatch.setattr(escalation, "advance", advance_or_fail)
    monkeypatch.setattr(FollowNotices, "sweep", fail)

    # The failure is still reported, so the worker does not look healthy.
    with pytest.raises(RuntimeError, match="follow_notices, escalations"):
        desk.run(run_worker_iteration, desk.container)

    assert set(tried) == {broken, healthy}
    escalated = desk.sql(select(complaint_escalations_table.c.complaint_id))
    assert [r["complaint_id"] for r in escalated] == [c for c in tried if c != tried[0]]
    assert desk.count(proactive_recommendations_table) > 0


def test_a_reviewed_recommendation_returns_only_after_the_complaint_changed(desk: Desk) -> None:
    cid = desk.submit()
    table = proactive_recommendations_table
    base = "/api/v1/recommendations"

    def at(moment: datetime) -> dict[str, str]:
        desk.clock.write_text(moment.isoformat())
        token = create_signed_token(
            actor_id="race-admin", role=Role.ADMIN, signing_secret=_TEST_SIGNING_SECRET, now=moment
        )
        return {"Authorization": f"Bearer {token}"}

    now = datetime.now(UTC)
    first = desk.client.post(f"{base}/refresh", headers=at(now))
    assert first.is_success, first.text
    assert [r["target_id"] for r in first.json()["items"]] == [cid]

    later = at(now + timedelta(minutes=5))
    reviewed = desk.client.post(
        f"{base}/{first.json()['items'][0]['recommendation_id']}/review",
        headers=later,
        json={"decision": "dismissed"},
    )
    assert reviewed.is_success, reviewed.text
    for _ in range(2):
        assert desk.client.post(f"{base}/refresh", headers=later).json()["items"] == []
    assert desk.count(table) == 1

    desk.put(cid, updated_at=now + timedelta(minutes=10))
    again = desk.client.post(f"{base}/refresh", headers=at(now + timedelta(minutes=11)))
    assert [r["status"] for r in again.json()["items"]] == ["pending_review"]
    assert desk.count(table) == 2


def test_the_sweep_takes_open_complaints_oldest_first(desk: Desk) -> None:
    done, oldest, newest = desk.submit(), desk.submit(), desk.submit()
    now = datetime.now(UTC)
    desk.put(done, status="closed", created_at=now - timedelta(days=30))
    desk.put(oldest, created_at=now - timedelta(days=20))

    async def ids(limit: int) -> list[str]:
        repo = desk.container.prediction_repository
        return [c.complaint_id for c in await repo.list_complaints_in_review(limit=limit)]

    assert desk.run(ids, 1) == [oldest]
    assert desk.run(ids, 10) == [oldest, newest]
