"""Verify reminder cadence, notification ownership, and explicit citizen confirmation."""

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app.core.security import create_signed_token
from app.database.tables import (
    complaint_escalations_table,
    complaints_table,
    department_officers_table,
    notifications_table,
)
from app.models.enums import Role
from app.services.citizen_reminders import CitizenReminders
from app.worker import run_worker_iteration
from tests.integration.test_complaint_escalation_postgres import clock_client as clock_client
from tests.integration.test_execution_review_postgres import _TEST_SIGNING_SECRET, _headers
from tests.integration.test_runtime_policy_postgres import synthetic_bundle


def citizen_headers(actor: str, now: datetime) -> dict[str, str]:
    token = create_signed_token(
        actor_id=actor,
        role=Role.STUDENT,
        signing_secret=_TEST_SIGNING_SECRET,
        now=now,
    )
    return {"Authorization": f"Bearer {token}"}


def submit(
    client: TestClient,
    *,
    owner: str,
    now: datetime,
    answers: dict[str, Any],
    urgency: str = "normal",
) -> str:
    result = client.post(
        "/api/v1/complaints",
        headers=citizen_headers(owner, now),
        json={
            "originating_channel": "web",
            "channel_user_ref": owner,
            "category_code": "c001",
            "language": "en",
            "urgency": urgency,
            "description": "Synthetic pothole near a public road.",
            "location": "Demo ward",
            "confirmed_by_submitter": True,
            "policy_answers": answers,
        },
    )
    assert result.is_success, result.text
    return str(result.json()["complaint_id"])


def test_reminders_follow_cadence_and_stop_on_verified_response(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    container = client.app.state.container
    portal = client.portal
    assert portal is not None
    admin = _headers("synthetic-reminder-admin", Role.ADMIN)
    officer = _headers("synthetic-reminder-officer", Role.OFFICER, "d001")
    policy = client.post("/api/v1/policy/bundles", headers=admin, json=synthetic_bundle("V2"))
    assert policy.is_success, policy.text
    now = container.clock.now_utc()
    missing_owner, waiting_owner = "synthetic-missing-owner", "synthetic-confirm-owner"
    missing = submit(client, owner=missing_owner, now=now, answers={})
    waiting = submit(client, owner=waiting_owner, now=now, answers={"landmark": "Library"})
    case_path = f"/api/v1/complaints/{waiting}"
    proposed = client.post(
        f"{case_path}/propose-resolution",
        headers=officer,
        json={
            "resolution_summary": "The crew has submitted a synthetic repair report.",
        },
    )
    assert proposed.is_success, proposed.text

    async def sent() -> list:
        async with container.database_manager.session_scope() as (session, _):
            table = notifications_table
            rows = await session.execute(
                select(table)
                .where(
                    table.c.complaint_id.in_([missing, waiting]),
                    table.c.idempotency_key.startswith("citizen-reminder:"),
                )
                .order_by(table.c.created_at, table.c.complaint_id)
            )
            return list(rows.mappings())

    def sweep(hours: int) -> int:
        clock.write_text((now + timedelta(hours=hours)).isoformat())
        return portal.call(run_worker_iteration, container)["citizen_reminders_queued"]

    assert sweep(23) == 0
    assert sweep(24) == 2
    assert sweep(24) == 0
    assert sweep(47) == 0
    assert sweep(48) == 2
    reminders = portal.call(sent)
    assert len(reminders) == 4
    assert len({row["idempotency_key"] for row in reminders}) == 4
    assert {row["delivery_status"] for row in reminders} == {"sent"}
    assert {row["attempt_count"] for row in reminders} == {1}
    assert {(row["event_type"], row["recipient_user_ref"]) for row in reminders} == {
        ("clarification_requested", missing_owner),
        ("resolution_proposed", waiting_owner),
    }

    current = container.clock.now_utc()
    missing_path = f"/api/v1/citizen/complaints/{missing}"
    waiting_path = f"/api/v1/citizen/complaints/{waiting}"
    assert client.get(missing_path, headers=citizen_headers(missing_owner, current)).json()[
        "status"
    ] in {"awaiting_review", "under_review"}
    still_open = client.get(waiting_path, headers=citizen_headers(waiting_owner, current))
    assert still_open.json()["status"] == "resolution_proposed"
    renewed_supervisor = create_signed_token(
        actor_id="synthetic-reminder-supervisor",
        role=Role.SUPERVISOR,
        department_code="d001",
        signing_secret=_TEST_SIGNING_SECRET,
        now=current,
    )
    refused = client.post(
        f"{case_path}/status",
        headers={"Authorization": f"Bearer {renewed_supervisor}"},
        json={
            "status": "closed",
            "reason": "A deadline is not a citizen response.",
        },
    )
    assert refused.status_code == 409
    other = citizen_headers("wrong-reminder-owner", current)
    assert (
        client.patch(
            f"{missing_path}/policy-answers",
            headers=other,
            json={"answers": {"landmark": "Library"}},
        ).status_code
        == 403
    )
    provided = client.patch(
        f"{missing_path}/policy-answers",
        headers=citizen_headers(missing_owner, current),
        json={"answers": {"landmark": "Library"}},
    )
    assert provided.is_success and provided.json()["missing"] == []
    verified = client.post(
        f"{waiting_path}/resolution/confirm",
        headers=citizen_headers(waiting_owner, current),
    )
    assert verified.is_success, verified.text
    assert sweep(72) == 0
    assert len(portal.call(sent)) == 4


@pytest.mark.parametrize("has_supervisor", [True, False])
def test_urgent_silence_routes_once_and_does_not_close(
    clock_client: tuple[TestClient, Path],
    has_supervisor: bool,
) -> None:
    client, clock = clock_client
    container = client.app.state.container
    portal = client.portal
    assert portal is not None
    admin = _headers("urgent-policy-admin", Role.ADMIN)
    active = client.post("/api/v1/policy/bundles", headers=admin, json=synthetic_bundle("V2"))
    assert active.is_success, active.text
    supervisor = "urgent-department-supervisor"

    async def seed() -> None:
        async with container.database_manager.session_scope() as (session, _):
            await session.execute(
                insert(department_officers_table).values(
                    officer_id=supervisor,
                    display_name="Synthetic Urgent Review Supervisor",
                    department_code="d001",
                    is_supervisor=True,
                    source_version="urgent-test",
                )
            )

    if has_supervisor:
        portal.call(seed)
    now = container.clock.now_utc()
    owner = "urgent-citizen"
    silent = submit(
        client,
        owner=owner,
        now=now,
        answers={"landmark": "Library"},
        urgency="urgent",
    )
    answered = submit(
        client,
        owner="urgent-citizen-answered",
        now=now,
        answers={"landmark": "Library"},
        urgency="urgent",
    )
    normal = submit(client, owner="normal-citizen", now=now, answers={})
    officer = _headers("urgent-policy-officer", Role.OFFICER, "d001")
    for cid in [silent, answered]:
        proposed = client.post(
            f"/api/v1/complaints/{cid}/propose-resolution",
            headers=officer,
            json={
                "resolution_summary": "Synthetic field repair needs citizen verification.",
            },
        )
        assert proposed.is_success, proposed.text
    verified = client.post(
        f"/api/v1/citizen/complaints/{answered}/resolution/confirm",
        headers=citizen_headers("urgent-citizen-answered", now),
    )
    assert verified.is_success, verified.text

    def sweep(hours: int) -> int:
        clock.write_text((now + timedelta(hours=hours)).isoformat())
        return portal.call(run_worker_iteration, container)["complaints_escalated"]

    assert sweep(23) == 0
    assert sweep(24) == 1
    assert sweep(24) == 0
    assert sweep(48) == 0

    async def history() -> tuple[list, list, Any]:
        async with container.database_manager.session_scope() as (session, _):
            events = complaint_escalations_table
            flags = (
                (
                    await session.execute(
                        select(events).where(events.c.complaint_id.in_([silent, answered, normal]))
                    )
                )
                .mappings()
                .all()
            )
            notices = (
                (
                    await session.execute(
                        select(notifications_table).where(
                            notifications_table.c.complaint_id == silent,
                            notifications_table.c.event_type == "escalation",
                        )
                    )
                )
                .mappings()
                .all()
            )
            case = (
                (
                    await session.execute(
                        select(complaints_table).where(complaints_table.c.complaint_id == silent)
                    )
                )
                .mappings()
                .one()
            )
            return list(flags), list(notices), case

    flags, notices, case = portal.call(history)
    assert len(flags) == len(notices) == 1
    assert flags[0]["complaint_id"] == silent
    assert flags[0]["trigger_reason"] == "urgent_citizen_silence"
    assert flags[0]["level"] == 3
    assert flags[0]["due_at"] is None
    assert flags[0]["notification_state"] == "queued"
    assert flags[0]["owner_id"] == (supervisor if has_supervisor else None)
    assert case["assigned_officer_id"] == flags[0]["owner_id"]
    assert notices[0]["recipient_user_ref"] == (
        supervisor if has_supervisor else "human-intervention-queue"
    )
    assert notices[0]["delivery_status"] == "sent"
    assert case["status"] == "resolution_proposed"
    assert case["citizen_resolution_confirmed_at"] is None


def test_queued_reminder_is_skipped_after_verified_answer(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    container = client.app.state.container
    portal = client.portal
    assert portal is not None
    active = client.post(
        "/api/v1/policy/bundles",
        headers=_headers("reminder-policy-admin", Role.ADMIN),
        json=synthetic_bundle("V2"),
    )
    assert active.is_success, active.text
    now = container.clock.now_utc()
    owner = "synthetic-pending-notice-citizen"
    cid = submit(client, owner=owner, now=now, answers={})
    clock.write_text((now + timedelta(hours=24)).isoformat())
    reminders = CitizenReminders(
        db=container.database_manager,
        clock=container.clock,
        cadence=timedelta(hours=24),
        policy=container.policy_service,
        notifications=container.notification_service,
        audit=container.audit_sink,
    )
    assert portal.call(reminders.sweep) == 1
    response = client.patch(
        f"/api/v1/citizen/complaints/{cid}/policy-answers",
        headers=citizen_headers(owner, container.clock.now_utc()),
        json={"answers": {"landmark": "Library"}},
    )
    assert response.is_success, response.text
    assert portal.call(run_worker_iteration, container)["citizen_reminders_queued"] == 0

    async def delivery() -> tuple[str, int]:
        table = notifications_table
        async with container.database_manager.session_scope() as (session, _):
            row = (
                await session.execute(
                    select(table.c.delivery_status, table.c.attempt_count).where(
                        table.c.complaint_id == cid,
                        table.c.idempotency_key.startswith("citizen-reminder:"),
                    )
                )
            ).one()
            return row.delivery_status, row.attempt_count

    assert portal.call(delivery) == ("skipped", 0)
