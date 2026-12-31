"""Shared cases, task photos, live rules, late notices and hotspot visits on real PostgreSQL."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app.database.tables import (
    administrative_units_table,
    complaints_table,
    department_officers_table,
    notifications_table,
)
from app.models.enums import Role
from app.worker import run_worker_iteration
from tests.geotag import geotag
from tests.integration.test_complaint_escalation_postgres import clock_client as clock_client
from tests.integration.test_execution_review_postgres import _PDF, _headers
from tests.integration.test_runtime_policy_postgres import synthetic_bundle
from tests.unit.test_photo_checks import _jpeg, _scene

pytestmark = pytest.mark.integration

ADMIN = "shared-admin"
BOTH = "The water pipeline is leaking and the damaged road has a deep pothole."


def _rules(client: TestClient, version: str = "V2", mode: str = "before_after") -> None:
    """Roads for potholes, Water for leaks and Lights for exposed wires, which are protected."""
    bundle = synthetic_bundle(version, evidence_mode=mode)
    bundle["departments_csv"] = str(bundle["departments_csv"]) + "".join(
        f"D00{n},Synthetic {name},{name} repair,District-wide,Demo,"
        f"{name.lower()}@example.invalid,Mock,MOCK-WEBHOOK-D00{n},False,Synthetic fixture\n"
        for n, name in ((2, "Water"), (3, "Lights"))
    )
    lines = str(bundle["categories_csv"]).splitlines()
    first = lines[1].split(",")
    header = lines[0].split(",")

    def category(code: str, name: str, department: str, protected: bool) -> str:
        row = dict(zip(header, first, strict=True))
        row.update(
            category_id=code,
            subcategory=name,
            responsible_department_id=department,
            sensitive=str(protected),
            identity_hiding=str(protected),
            auto_resolution_allowed=str(not protected),
        )
        return ",".join(row.values())

    lines += [
        category("C003", "Pipeline leakage", "D002", False),
        category("C010", "Exposed wire", "D003", True),
    ]
    bundle["categories_csv"] = "\n".join(lines) + "\n"
    applied = client.post(
        "/api/v1/policy/bundles", headers=_headers(ADMIN, Role.ADMIN), json=bundle
    )
    assert applied.is_success, applied.text


def _submit(client: TestClient, citizen: str, text: str, place: str = "Station road") -> str:
    created = client.post(
        "/api/v1/complaints",
        headers=_headers(citizen, Role.STUDENT),
        json={
            "originating_channel": "web",
            "channel_user_ref": citizen,
            "category_code": "c001",
            "language": "en",
            "urgency": "normal",
            "description": text,
            "location": place,
            "confirmed_by_submitter": True,
            "policy_answers": {"landmark": "Library"},
        },
    )
    assert created.status_code == 201, created.text
    return str(created.json()["complaint_id"])


def test_one_case_is_shared_in_order_and_each_part_needs_a_geotag(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    _rules(client)
    head = _headers("roads-head", Role.SUPERVISOR, "d001")
    cid = _submit(client, "shared-citizen", BOTH)
    plan_path = f"/api/v1/staff/complaints/{cid}/department-plan"

    plan = client.get(plan_path, headers=head).json()
    assert [(t["department_code"], t["after"]) for t in plan["tasks"]] == [
        ("d001", ["d002"]),
        ("d002", []),
    ]
    assert client.get(plan_path, headers=_headers("x", Role.OFFICER, "d001")).status_code == 403
    first = client.post(plan_path, headers=head)
    assert first.is_success, first.text
    again = client.post(plan_path, headers=head)
    assert {o["work_order_id"] for o in again.json()} == {
        o["work_order_id"] for o in first.json()
    }
    task = {o["department_code"]: f"/api/v1/staff/work-orders/{o['work_order_id']}" for o in
            first.json()}

    # The Water officer may not open the case, but finds the part of their department.
    water = _headers("water-officer", Role.OFFICER, "d002")
    water_head = _headers("water-head", Role.SUPERVISOR, "d002")
    assert client.get(f"/api/v1/staff/complaints/{cid}", headers=water).status_code == 403
    [mine] = client.get("/api/v1/staff/tasks", headers=water).json()
    assert (mine["may_open_case"], mine["waits_for"]) == (False, [])
    [roads] = client.get("/api/v1/staff/tasks", headers=head).json()
    assert roads["waits_for"] == ["Synthetic Water"]
    assert roads["order"]["task_state"]["status"] == "blocked"

    now = datetime.fromisoformat(clock.read_text())
    photo = {**water, "Content-Type": "image/jpeg"}
    proof = f"{task['d002']}/proof/{uuid4()}"
    refused = client.put(proof, headers=photo, content=_jpeg(_scene(41)))
    assert refused.status_code == 422
    assert "no location" in refused.json()["details"]["resend"][0]
    verify = {"action": "verify", "reason": "The photo shows the repaired pipe."}
    assert client.patch(task["d002"], headers=water_head, json=verify).status_code == 409
    sent = client.put(proof, headers={**photo, **geotag(at=now)}, content=_jpeg(_scene(41)))
    assert sent.is_success, sent.text
    # The road still waits, so nobody can prove it yet.
    early = client.put(
        f"{task['d001']}/proof/{uuid4()}",
        headers={**head, "Content-Type": "image/jpeg", **geotag(at=now)},
        content=_jpeg(_scene(42)),
    )
    assert early.status_code == 409
    assert client.get(f"{task['d002']}/proof", headers=water).content == _jpeg(_scene(41))
    roads_officer = _headers("roads-officer", Role.OFFICER, "d003")
    assert client.get(f"{task['d002']}/proof", headers=roads_officer).status_code == 403
    done = client.patch(task["d002"], headers=water_head, json=verify)
    assert done.json()["status"] == "completed"
    [roads] = client.get("/api/v1/staff/tasks", headers=head).json()
    assert roads["waits_for"] == [] and roads["order"]["task_state"]["status"] != "blocked"

    shown = client.get(
        f"/api/v1/citizen/complaints/{cid}", headers=_headers("shared-citizen", Role.STUDENT)
    ).json()["work"]
    assert (shown[0]["department_name"], shown[0]["state"]) == (
        "Synthetic Water", "completed",
    )


def test_a_new_complaint_is_split_without_a_person(clock_client: tuple[TestClient, Path]) -> None:
    client, clock = clock_client
    _rules(client)
    cid = _submit(client, "auto-citizen", BOTH)
    container = client.app.state.container  # type: ignore[attr-defined]
    assert client.portal is not None
    # The clock stands still in tests, and the newest rule decision needs a later time.
    clock.write_text((datetime.fromisoformat(clock.read_text()) + timedelta(seconds=5)).isoformat())
    client.portal.call(container.post_submission_workflow.run_due)
    orders = client.get(
        f"/api/v1/staff/complaints/{cid}/work-orders",
        headers=_headers("roads-head", Role.SUPERVISOR, "d001"),
    ).json()
    states = {o["department_code"]: o["task_state"]["status"] for o in orders}
    assert set(states) == {"d001", "d002"}
    assert states["d001"] == "blocked" and states["d002"] != "blocked"


def test_a_protected_part_is_never_assigned_by_the_system(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, _ = clock_client
    _rules(client)
    cid = _submit(client, "wire-citizen", "A pothole is here and an exposed wire hangs above it.")
    plan = client.get(
        f"/api/v1/staff/complaints/{cid}/department-plan",
        headers=_headers("roads-head", Role.SUPERVISOR, "d001"),
    ).json()
    assert plan["protected"] == ["Synthetic Roads: Exposed wire"]
    assert [t["department_code"] for t in plan["tasks"]] == ["d001"]


def test_a_circle_of_three_departments_is_stopped(clock_client: tuple[TestClient, Path]) -> None:
    client, _ = clock_client
    _rules(client)
    head = _headers("roads-head", Role.SUPERVISOR, "d001")
    cid = _submit(client, "circle-citizen", BOTH)
    created = client.post(
        f"/api/v1/staff/complaints/{cid}/work-orders",
        headers=head,
        json={
            "title": "Find the owner",
            "instructions": "Inspect the place first.",
            "target_department": "d001",
        },
    ).json()
    path = f"/api/v1/staff/work-orders/{created['work_order_id']}"

    def move(source: str, target: str) -> dict[str, Any]:
        answer = client.patch(
            path,
            headers=_headers(f"officer-{source}", Role.OFFICER, source),
            json={"action": "transfer", "department_code": target, "reason": "Not our work."},
        )
        assert answer.is_success, answer.text
        return dict(answer.json())

    assert move("d001", "d002")["transfer_frozen"] is False
    assert move("d002", "d003")["transfer_frozen"] is False
    stopped = move("d003", "d001")
    assert (stopped["transfer_frozen"], stopped["department_code"]) == (True, "d003")
    [order] = client.get(
        f"/api/v1/staff/complaints/{cid}/work-orders", headers=head
    ).json()
    assert [step["new_department"] for step in order["history"]] == ["d002", "d003", "d003"]


def test_unclear_proof_is_asked_for_again_and_then_goes_to_a_person(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    _rules(client)
    officer = _headers("proof-officer", Role.OFFICER, "d001")
    cid = _submit(client, "proof-citizen", "A deep pothole damages vehicles here.")
    base = f"/api/v1/staff/complaints/{cid}/execution"
    assert client.post(
        f"/api/v1/complaints/{cid}/status",
        headers=officer,
        json={"status": "under_review", "reason": "Start the field work."},
    ).is_success

    def send(seed: int, tag: dict[str, str]) -> dict[str, Any]:
        uploaded = client.put(
            f"{base}/evidence/{uuid4()}?role=repair_after",
            headers={
                **officer, **tag, "X-Evidence-Filename": "a.jpg", "Content-Type": "image/jpeg",
            },
            content=_jpeg(_scene(seed, repaired=True)),
        )
        assert uploaded.is_success, uploaded.text
        answer = client.put(
            f"{base}/reviews/{uuid4()}",
            headers=officer,
            json={"resolution_summary": "The road crew filled the pothole."},
        )
        assert answer.is_success, answer.text
        return dict(answer.json())

    for seed in (51, 52):
        asked = send(seed, {})
        assert (asked["decision"], asked["reviewed_by"]) == (
            "changes_requested", "system:proof_check",
        )
        assert len(asked["assessment"]["resend"]) == 2
        # A gap is a question, not an accusation.
        assert asked["assessment"]["inconsistencies"] == []
    now = datetime.fromisoformat(clock.read_text())
    assert send(53, geotag(at=now))["decision"] is None

    other = _submit(client, "proof-citizen-2", "Another pothole damages vehicles here.")
    base = base.replace(cid, other)
    assert client.post(
        f"/api/v1/complaints/{other}/status",
        headers=officer,
        json={"status": "under_review", "reason": "Start the field work."},
    ).is_success
    assert [send(seed, {})["decision"] for seed in (54, 55, 56)] == [
        "changes_requested", "changes_requested", None,
    ]


def test_no_complaint_is_solved_without_a_photo(clock_client: tuple[TestClient, Path]) -> None:
    client, _ = clock_client
    _rules(client)
    workflow = client.app.state.container.complaint_workflow_service  # type: ignore[attr-defined]
    workflow._photo_proof_required = True
    officer = _headers("photo-officer", Role.OFFICER, "d001")
    cid = _submit(client, "photo-citizen", "A deep pothole damages vehicles here.")
    start = {"status": "under_review", "reason": "Start the field work."}
    status = f"/api/v1/complaints/{cid}/status"
    assert client.post(status, headers=officer, json=start).is_success
    done = {"resolution_summary": "The road crew filled the pothole."}
    direct = client.post(
        f"/api/v1/complaints/{cid}/propose-resolution", headers=officer, json=done
    )
    assert (direct.status_code, direct.json()["code"]) == (409, "photo_required")
    skip = {"status": "resolution_proposed", "reason": "Done."}
    assert client.post(status, headers=officer, json=skip).json()["code"] == "photo_required"
    base = f"/api/v1/staff/complaints/{cid}/execution"
    pdf = client.put(
        f"{base}/evidence/{uuid4()}?role=general",
        headers={**officer, "X-Evidence-Filename": "a.pdf", "Content-Type": "application/pdf"},
        content=_PDF,
    )
    assert pdf.is_success, pdf.text
    refused = client.put(f"{base}/reviews/{uuid4()}", headers=officer, json=done)
    assert refused.status_code == 422
    assert refused.json()["details"]["missing"] == ["repair_after"]


def test_a_missed_deadline_gives_a_new_one_and_tells_the_citizen_once(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    _rules(client)
    cid = _submit(client, "late-citizen", "A deep pothole damages vehicles here.")
    container = client.app.state.container  # type: ignore[attr-defined]
    portal = client.portal
    assert portal is not None
    start = datetime.fromisoformat(clock.read_text())
    clock.write_text((start + timedelta(days=10)).isoformat())
    for _ in range(2):
        portal.call(run_worker_iteration, container)

    async def told() -> list[str]:
        table = notifications_table
        async with container.database_manager.session_scope() as (session, _):
            return list(
                await session.scalars(
                    select(table.c.body).where(
                        table.c.complaint_id == cid,
                        table.c.event_type == "sla_warning",
                        table.c.recipient_user_ref == "late-citizen",
                    )
                )
            )

    [message] = portal.call(told)
    assert "The new deadline is" in message


def test_everybody_sees_the_live_rules_and_what_changed(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, _ = clock_client
    assert client.get("/api/v1/policy/live").json()["version"] == "V1"
    _rules(client)
    _rules(client, "V3", "before_after")
    live = client.get("/api/v1/policy/live").json()
    assert (live["version"], live["previous_version"]) == ("V3", "V2")
    assert client.get("/api/v1/policy/live/version").json() == {
        "version": "V3", "digest": live["digest"],
    }
    pothole = next(c for c in live["categories"] if c["category_code"] == "c001")
    assert pothole["department_name"] and pothole["questions"]
    assert all(change["before"] != change["after"] for change in live["changes"])
    bad = synthetic_bundle("V4")
    bad["categories_csv"] = "category_id\nC001\n"
    refused = client.post(
        "/api/v1/policy/bundles", headers=_headers(ADMIN, Role.ADMIN), json=bad
    )
    assert refused.status_code == 422
    assert client.get("/api/v1/policy/live").json()["version"] == "V3"
    feed = client.get("/api/v1/staff/live-activity", headers=_headers(ADMIN, Role.ADMIN)).json()
    assert feed[0]["extension"] == 1
    assert client.get("/api/v1/staff/live-activity").status_code == 401


def test_a_hotspot_gets_one_inspection_officer(clock_client: tuple[TestClient, Path]) -> None:
    client, clock = clock_client
    _rules(client)
    head = _headers("roads-head", Role.SUPERVISOR, "d001")
    db = client.app.state.container.database_manager  # type: ignore[attr-defined]
    portal = client.portal
    assert portal is not None
    unit_id = uuid4()

    async def seed_area() -> None:
        async with db.session_scope() as (session, _):
            await session.execute(
                insert(administrative_units_table).values(
                    id=unit_id, unit_code="TEST-WARD-1", name="Shivaji Chowk", unit_type="district",
                    source_version="hotspot-test",
                )
            )
            await session.execute(
                insert(department_officers_table).values(
                    officer_id="roads-inspector",
                    display_name="Synthetic Inspector",
                    department_code="d001",
                    source_version="hotspot-test",
                )
            )

    async def repaired(cid: str, at: datetime) -> None:
        async with db.session_scope() as (session, _):
            await session.execute(
                complaints_table.update()
                .where(complaints_table.c.complaint_id == cid)
                .values(
                    status="closed",
                    created_at=at - timedelta(days=1),
                    administrative_unit_id=unit_id,
                    resolution_proposed_at=at,
                    citizen_resolution_confirmed_at=at,
                )
            )

    async def place(cid: str) -> None:
        async with db.session_scope() as (session, _):
            await session.execute(
                complaints_table.update()
                .where(complaints_table.c.complaint_id == cid)
                .values(administrative_unit_id=unit_id)
            )

    portal.call(seed_area)
    start = datetime.fromisoformat(clock.read_text())
    old = _submit(client, "spot-a", "A deep pothole damages vehicles.", "Shivaji Chowk")
    portal.call(repaired, old, start - timedelta(days=2))
    new = _submit(client, "spot-b", "The pothole came back after rain.", "Shivaji Chowk")
    portal.call(place, new)

    [spot] = client.get("/api/v1/staff/hotspots", headers=head).json()
    assert (spot["complaint_id"], spot["may_send"]) == (new, True)
    order = {"subject_key": spot["trend"]["subject_key"]}
    send = "/api/v1/staff/hotspots/inspections"
    officer = _headers("roads-officer", Role.OFFICER, "d001")
    assert client.post(send, headers=officer, json=order).status_code == 403
    visit = client.post(send, headers=head, json=order).json()["inspection"]
    assert visit["assigned_officer_id"] == "roads-inspector"
    assert old in visit["instructions"] and new in visit["instructions"]
    assert visit["task_state"]["requires_evidence"] is True
    again = client.post(send, headers=head, json=order).json()["inspection"]
    assert again["work_order_id"] == visit["work_order_id"]
    # A visit never keeps the citizen's own case open.
    assert visit["task_state"]["mandatory"] is False
