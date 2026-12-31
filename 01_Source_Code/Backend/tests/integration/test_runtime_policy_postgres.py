"""Runtime policy activation against a disposable PostgreSQL database."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select, update

from app.database.tables import work_order_events_table, work_orders_table
from app.models.enums import Role
from tests.integration.test_execution_review_postgres import _headers
from tests.integration.test_execution_review_postgres import execution_client as execution_client

_BUNDLES = "/api/v1/policy/bundles"


def synthetic_bundle(
    version: str, *, evidence_mode: str = "none", department: str = "D001"
) -> dict[str, str | bool]:
    """Model the organizer CSV headers with an isolated synthetic road category."""
    header = (
        "category_id,category,subcategory,responsible_department_id,responsible_department,"
        "default_assignee,sla_days,sensitive,identity_hiding,default_priority,"
        "auto_resolution_allowed,policy_note,required_fields"
    )
    row = f"C001,Synthetic Roads,Potholes,{department},Synthetic Works,Duty Officer,4,False,False,"
    row += "HIGH,True,"
    row += "Synthetic policy,landmark"
    if version == "V3":
        header += ",evidence_mode"
        row += f"|access_blocked,{evidence_mode}"
    second_department = (
        "D002,Synthetic Bridges,Bridge repair,District-wide,Demo,"
        "bridges@example.invalid,Mock,MOCK-WEBHOOK-D002,False,Synthetic fixture\n"
    )
    return {
        "version": version,
        "activate": True,
        "departments_csv": (
            "department_id,department_name,service_scope,jurisdiction_type,jurisdiction_mapping,"
            "contact_email_demo,contact_channel,mock_webhook_id,is_real_contact,notes\n"
            "D001,Synthetic Works,Road repair,District-wide,Demo,"
            "roads@example.invalid,Mock,MOCK-WEBHOOK-D001,False,Synthetic fixture\n"
            + (second_department if department == "D002" else "")
        ),
        "categories_csv": f"{header}\n{row}\n",
        "local_rules_csv": (
            "category_id,taluka,department_id,sla_days,require_review\n"
            "C001,Demo Taluka,D001,3,False\n"
        ),
        "fields_csv": (
            "field_id,prompt,type,constraint\n"
            "landmark,Nearest public landmark,text,\n"
            "access_blocked,Is access blocked?,boolean,\n"
        ),
    }


def test_concurrent_activation_reconciles_case_once(execution_client: TestClient) -> None:
    client = execution_client
    admin = _headers("policy-test-admin", Role.ADMIN)
    owner = _headers("policy-test-citizen", Role.STUDENT)
    v2 = client.post(_BUNDLES, headers=admin, json=synthetic_bundle("V2"))
    assert v2.is_success, v2.text
    created = client.post(
        "/api/v1/complaints",
        headers=owner,
        json={
            "originating_channel": "web",
            "channel_user_ref": "policy-test-citizen",
            "language": "en",
            "category_code": "c001",
            "description": "Synthetic pothole near the public library entrance.",
            "location": "Demo area",
            "urgency": "normal",
            "confirmed_by_submitter": True,
            "policy_answers": {"landmark": "Public library"},
        },
    )
    assert created.status_code == 201, created.text
    case = created.json()
    cid = case["complaint_id"]
    task_path = f"/api/v1/staff/complaints/{cid}/work-orders"
    request = {
        "title": "Repair pothole",
        "instructions": "Inspect and repair the damaged road surface.",
        "idempotency_key": "synthetic-policy-task",
    }
    assert client.post(task_path, headers=admin, json=request).status_code == 403
    supervisor = _headers("policy-test-supervisor", Role.SUPERVISOR, "d001")
    task = client.post(task_path, headers=supervisor, json=request)
    assert task.status_code == 201, task.text
    work_order_id = task.json()["work_order_id"]
    v3 = synthetic_bundle("V3")
    start = Barrier(2)

    def activate() -> Response:
        start.wait(timeout=5)
        return client.post(_BUNDLES, headers=admin, json=v3)

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(activate) for _ in range(2)]
        responses = [item.result(timeout=15) for item in pending]

    assert all(response.is_success for response in responses), [r.text for r in responses]
    assert sorted(response.json()["reconciled_cases"] for response in responses) == [0, 1]
    active = client.get(f"{_BUNDLES}/active", headers=admin).json()
    assert active["version"] == "V3"
    assert all(response.json()["digest"] == active["digest"] for response in responses)
    versions = client.get("/api/v1/policy/versions", headers=admin)
    assert versions.is_success, versions.text
    assert [item["version"] for item in versions.json()["items"] if item["is_active"]] == ["V3"]

    detail = f"/api/v1/citizen/complaints/{cid}"
    before = client.get(detail, headers=owner).json()
    assert before["complaint_id"] == cid
    assert before["created_at"] == case["created_at"]
    assert before["effective_policy"]["version"] == "V3"
    assert before["effective_policy"]["missing"] == ["access_blocked"]
    answer = client.patch(
        f"{detail}/policy-answers", headers=owner, json={"answers": {"access_blocked": False}}
    )
    assert answer.is_success, answer.text
    assert answer.json()["missing"] == []
    replay = client.post(_BUNDLES, headers=admin, json=v3)
    assert replay.is_success and replay.json()["reconciled_cases"] == 0
    assert client.get(detail, headers=owner).json()["effective_policy"]["missing"] == []
    changed = client.post(
        _BUNDLES, headers=admin, json=synthetic_bundle("V3", evidence_mode="officer_note")
    )
    assert changed.status_code == 409
    assert client.get(f"{_BUNDLES}/active", headers=admin).json() == active
    retried_task = client.post(task_path, headers=supervisor, json=request)
    assert retried_task.is_success, retried_task.text
    assert retried_task.json()["work_order_id"] == work_order_id
    assert [row["work_order_id"] for row in client.get(task_path, headers=admin).json()] == [
        work_order_id
    ]


def test_policy_change_moves_open_work_to_the_new_department(
    execution_client: TestClient,
) -> None:
    """Open tasks follow the complaint; frozen and finished tasks stay where they are."""
    client = execution_client
    admin = _headers("policy-test-admin", Role.ADMIN)
    owner = _headers("policy-test-citizen", Role.STUDENT)
    db = client.app.state.container.database_manager
    portal = client.portal
    assert portal is not None
    assert client.post(_BUNDLES, headers=admin, json=synthetic_bundle("V2")).is_success
    created = client.post(
        "/api/v1/complaints",
        headers=owner,
        json={
            "originating_channel": "web",
            "channel_user_ref": "policy-test-citizen",
            "language": "en",
            "category_code": "c001",
            "description": "Synthetic pothole on the bridge near the library.",
            "location": "Demo area",
            "urgency": "normal",
            "confirmed_by_submitter": True,
            "policy_answers": {"landmark": "Public library"},
        },
    )
    assert created.status_code == 201, created.text
    cid = created.json()["complaint_id"]
    path = f"/api/v1/staff/complaints/{cid}/work-orders"

    def order(key: str) -> str:
        response = client.post(
            path,
            headers=_headers("policy-test-supervisor", Role.SUPERVISOR, "d001"),
            json={
                "title": f"Task {key}",
                "instructions": "Inspect and repair the damaged road surface.",
                "idempotency_key": key,
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["department_code"] == "d001"
        return str(response.json()["work_order_id"])

    open_task, frozen, finished = order("open"), order("frozen"), order("finished")

    async def prepare() -> None:
        async with db.session_scope() as (session, _):
            for task, values in (
                (open_task, {"assigned_officer_id": "officer-of-d001"}),
                (frozen, {"transfer_frozen": True}),
                (finished, {"status": "completed"}),
            ):
                await session.execute(
                    update(work_orders_table)
                    .where(work_orders_table.c.work_order_id == task)
                    .values(**values)
                )

    async def moves() -> list[tuple[str, str, str]]:
        table = work_order_events_table
        async with db.session_scope() as (session, _):
            rows = await session.execute(
                select(table.c.task_id, table.c.previous_department, table.c.new_department).where(
                    table.c.action == "policy_reroute"
                )
            )
            return [(str(row[0]), row[1], row[2]) for row in rows]

    portal.call(prepare)
    v3 = synthetic_bundle("V3", department="D002")
    changed = client.post(_BUNDLES, headers=admin, json=v3)
    assert changed.is_success, changed.text
    assert changed.json()["reconciled_cases"] == 1

    tasks = {row["work_order_id"]: row for row in client.get(path, headers=admin).json()}
    assert {task: tasks[task]["department_code"] for task in (open_task, frozen, finished)} == {
        open_task: "d002",
        frozen: "d001",
        finished: "d001",
    }
    assert tasks[open_task]["task_state"]["assigned_officer_id"] is None
    assert portal.call(moves) == [(open_task, "d001", "d002")]
    assert client.post(_BUNDLES, headers=admin, json=v3).is_success
    assert portal.call(moves) == [(open_task, "d001", "d002")]


def test_pol03_and_pol04_reroute_work_orders_and_publish_realtime_event(
    execution_client: TestClient,
) -> None:
    """POL-03 reroutes eligible open work orders in place; POL-04 publishes realtime event."""
    from uuid import UUID

    from sqlalchemy import select

    from app.database.tables import (
        realtime_events_table,
        work_order_events_table,
        work_orders_table,
    )

    client = execution_client
    admin = _headers("pol03-admin", Role.ADMIN)
    officer_a = _headers("pol03-officer-a", Role.OFFICER, "d001")
    supervisor = _headers("pol03-supervisor", Role.SUPERVISOR, "d001")
    owner = _headers("pol03-citizen", Role.STUDENT)

    v2 = synthetic_bundle("V2")
    v2["departments_csv"] = str(v2["departments_csv"]) + (
        "D002,Synthetic New Dept,Road repair,District-wide,Demo,"
        "new@example.invalid,Mock,MOCK-WEBHOOK-D002,False,Synthetic fixture\n"
    )
    assert client.post(_BUNDLES, headers=admin, json=v2).is_success

    created = client.post(
        "/api/v1/complaints",
        headers=owner,
        json={
            "originating_channel": "web",
            "channel_user_ref": "pol03-citizen",
            "language": "en",
            "category_code": "c001",
            "description": "Synthetic pothole for reroute verification.",
            "location": "Demo area",
            "urgency": "normal",
            "confirmed_by_submitter": True,
            "policy_answers": {"landmark": "Clock tower"},
        },
    )
    assert created.status_code == 201, created.text
    cid = created.json()["complaint_id"]
    tasks_url = f"/api/v1/staff/complaints/{cid}/work-orders"

    open_task = client.post(
        tasks_url,
        headers=supervisor,
        json={
            "title": "Open reroutable task",
            "instructions": "Repair damaged road section.",
            "target_department": "d001",
            "idempotency_key": "pol03-open",
        },
    )
    frozen_task = client.post(
        tasks_url,
        headers=supervisor,
        json={
            "title": "Frozen task",
            "instructions": "Awaiting senior intervention.",
            "target_department": "d001",
            "idempotency_key": "pol03-frozen",
        },
    )
    done_task = client.post(
        tasks_url,
        headers=supervisor,
        json={
            "title": "Completed task",
            "instructions": "Already completed work.",
            "target_department": "d001",
            "idempotency_key": "pol03-done",
        },
    )
    assert open_task.status_code == 201
    assert frozen_task.status_code == 201
    assert done_task.status_code == 201

    open_id = UUID(open_task.json()["work_order_id"])
    frozen_id = UUID(frozen_task.json()["work_order_id"])
    done_id = UUID(done_task.json()["work_order_id"])

    db = client.app.state.container.database_manager
    portal = client.portal
    assert db is not None and portal is not None

    async def mark_frozen_and_done() -> None:
        from sqlalchemy import update

        async with db.session_scope() as (session, _):
            await session.execute(
                update(work_orders_table)
                .where(work_orders_table.c.work_order_id == frozen_id)
                .values(transfer_frozen=True, assigned_officer_id="pol03-senior")
            )
            await session.execute(
                update(work_orders_table)
                .where(work_orders_table.c.work_order_id == done_id)
                .values(status="completed")
            )

    portal.call(mark_frozen_and_done)

    # Invalid V3 bundle must NOT change active policy or publish policy.bundle_activated.
    bad_v3 = synthetic_bundle("V3")
    bad_v3["categories_csv"] = "bad,header\n1,2\n"
    bad_res = client.post(_BUNDLES, headers=admin, json=bad_v3)
    assert not bad_res.is_success

    # Valid V3 bundle reroutes C001 from D001 -> D002.
    v3 = synthetic_bundle("V3")
    v3["departments_csv"] = v2["departments_csv"]
    v3["categories_csv"] = str(v3["categories_csv"]).replace(
        "D001,Synthetic Works", "D002,Synthetic New Dept"
    )
    v3["local_rules_csv"] = str(v3["local_rules_csv"]).replace("D001", "D002")
    activated = client.post(_BUNDLES, headers=admin, json=v3)
    assert activated.is_success, activated.text
    assert activated.json()["reconciled_cases"] == 1

    # Verify DB state: open moved to d002 with policy_reroute event; frozen/done untouched.
    async def inspect_db() -> tuple[dict[UUID, tuple[str, str | None]], list[str], list[str]]:
        async with db.session_scope() as (session, _):
            rows = (
                (
                    await session.execute(
                        select(
                            work_orders_table.c.work_order_id,
                            work_orders_table.c.department_code,
                            work_orders_table.c.assigned_officer_id,
                        ).where(work_orders_table.c.complaint_id == cid)
                    )
                )
                .mappings()
                .all()
            )
            states = {
                r["work_order_id"]: (str(r["department_code"]), r["assigned_officer_id"])
                for r in rows
            }
            ev_actions = list(
                (
                    await session.execute(
                        select(work_order_events_table.c.action).where(
                            work_order_events_table.c.task_id == open_id
                        )
                    )
                )
                .scalars()
                .all()
            )
            rt_events = list(
                (
                    await session.execute(
                        select(realtime_events_table.c.event_type).where(
                            realtime_events_table.c.event_type == "policy.bundle_activated"
                        )
                    )
                )
                .scalars()
                .all()
            )
            return states, ev_actions, rt_events

    states, ev_actions, rt_events = portal.call(inspect_db)
    assert states[open_id] == ("d002", None)
    assert states[frozen_id] == ("d001", "pol03-senior")
    assert states[done_id][0] == "d001"
    assert "policy_reroute" in ev_actions
    # V2 + V3 activated -> 2 policy.bundle_activated events (failed V3 published none).
    assert len(rt_events) == 2

    # Cross-department officer A cannot modify the rerouted task now owned by d002.
    assert (
        client.patch(
            f"/api/v1/staff/work-orders/{open_id}",
            headers=officer_a,
            json={"action": "progress", "reason": "Unauthorized stale dept update."},
        ).status_code
        == 403
    )
    # Unrelated department officer sees zero tasks on this complaint (no cross-dept leakage).
    officer_other = _headers("pol03-officer-other", Role.OFFICER, "d999")
    other_list = client.get(tasks_url, headers=officer_other)
    assert other_list.status_code == 200 and other_list.json() == []
