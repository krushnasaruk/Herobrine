"""PostgreSQL regression for task dependencies and the complaint closure gate."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app.database.tables import department_officers_table, work_order_events_table
from app.models.enums import Role
from tests.integration.test_execution_review_postgres import _headers
from tests.integration.test_execution_review_postgres import execution_client as execution_client
from tests.integration.test_runtime_policy_postgres import synthetic_bundle


def test_only_verified_prerequisites_unlock_dependent_work(execution_client: TestClient) -> None:
    client = execution_client
    author = _headers("task-officer", Role.OFFICER)
    verifier = _headers("task-supervisor", Role.SUPERVISOR)
    complaint = client.post(
        "/api/v1/complaints",
        headers=author,
        json={
            "originating_channel": "web",
            "channel_user_ref": "synthetic-task-citizen",
            "language": "en",
            "category_code": "hostel_dining",
            "urgency": "normal",
            "description": "Synthetic testing report about a broken pipe and road.",
            "location": "Demo ward",
            "confirmed_by_submitter": True,
        },
    )
    assert complaint.status_code == 201, complaint.text
    cid = complaint.json()["complaint_id"]
    base = f"/api/v1/staff/complaints/{cid}/work-orders"

    def create(title: str, prerequisites: list[str]) -> str:
        created = client.post(
            base,
            headers=author,
            json={
                "title": title,
                "instructions": "Perform the requested field work.",
                "mandatory": True,
                "prerequisites": prerequisites,
                "idempotency_key": str(uuid4()),
            },
        )
        assert created.status_code == 201, created.text
        return str(created.json()["work_order_id"])

    water = create("Repair water line", [])
    light = create("Inspect streetlight", [])
    road = create("Fill damaged road", [water])
    action = {"action": "verify", "reason": "Verified the field operation."}
    assert (
        client.patch(f"/api/v1/staff/work-orders/{road}", json=action, headers=verifier).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/v1/staff/work-orders/{water}",
            headers=verifier,
            json={
                "action": "add_prerequisite",
                "reason": "Cycle must be rejected.",
                "prerequisite_id": road,
            },
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/v1/staff/work-orders/{light}", json=action, headers=verifier
        ).status_code
        == 200
    )
    proposal = f"/api/v1/complaints/{cid}/propose-resolution"
    summary = {"resolution_summary": "All work has been verified."}
    assert client.post(proposal, headers=author, json=summary).status_code == 409
    assert (
        client.patch(
            f"/api/v1/staff/work-orders/{water}", json=action, headers=verifier
        ).status_code
        == 200
    )
    assert (
        client.patch(f"/api/v1/staff/work-orders/{road}", json=action, headers=verifier).status_code
        == 200
    )
    assert client.post(proposal, headers=author, json=summary).status_code == 200


def test_return_transfer_freezes_task_for_supervisor(execution_client: TestClient) -> None:
    client = execution_client
    admin = _headers("transfer-admin", Role.ADMIN)
    officer_b = _headers("transfer-officer-b", Role.OFFICER, "d002")
    supervisor_a = _headers("transfer-supervisor-a", Role.SUPERVISOR, "d001")
    supervisor_b = _headers("transfer-supervisor-b", Role.SUPERVISOR, "d002")
    bundle = synthetic_bundle("V2")
    bundle["departments_csv"] = str(bundle["departments_csv"]) + (
        "D002,Synthetic Water,Water repair,District-wide,Demo,"
        "water@example.invalid,Mock,MOCK-WEBHOOK-D002,False,Synthetic fixture\n"
    )
    activated = client.post("/api/v1/policy/bundles", headers=admin, json=bundle)
    assert activated.is_success, activated.text
    db = client.app.state.container.database_manager
    portal = client.portal
    assert db is not None and portal is not None

    async def seed_supervisor() -> None:
        async with db.session_scope() as (session, _):
            await session.execute(
                insert(department_officers_table).values(
                    officer_id="transfer-supervisor-b",
                    display_name="Synthetic Receiving Supervisor",
                    department_code="d002",
                    is_supervisor=True,
                    source_version="transfer-test",
                )
            )

    portal.call(seed_supervisor)
    case = client.post(
        "/api/v1/complaints",
        headers=admin,
        json={
            "originating_channel": "web",
            "channel_user_ref": "synthetic-transfer-citizen",
            "language": "en",
            "category_code": "hostel_dining",
            "urgency": "normal",
            "description": "Synthetic testing report about a water leak over a damaged path.",
            "location": "Demo ward",
            "confirmed_by_submitter": True,
        },
    )
    assert case.status_code == 201, case.text
    cid = case.json()["complaint_id"]
    orders = f"/api/v1/staff/complaints/{cid}/work-orders"
    new_task = {
        "title": "Inspect leak on the path",
        "instructions": "Inspect the water supply and the adjacent path.",
        "target_department": "d001",
    }
    assert client.post(orders, headers=admin, json=new_task).status_code == 403
    assert (
        client.post(f"/api/v1/staff/complaints/{cid}/auto-assign", headers=admin).status_code == 403
    )
    # The case itself belongs to a third department, so a supervisor of all departments plans it.
    planner = _headers("transfer-planner", Role.SUPERVISOR)
    created = client.post(orders, headers=planner, json=new_task)
    assert created.status_code == 201, created.text
    task_id = UUID(created.json()["work_order_id"])
    task = f"/api/v1/staff/work-orders/{task_id}"
    handoff = {"action": "transfer", "department_code": "d002", "reason": "Inspect water supply."}
    transferred = client.patch(task, headers=supervisor_a, json=handoff)
    assert transferred.is_success, transferred.text
    assert transferred.json()["department_code"] == "d002"
    assert transferred.json()["transfer_frozen"] is False

    return_request = {**handoff, "department_code": "d001", "reason": "Return for path repair."}
    assert client.patch(task, headers=supervisor_a, json=return_request).status_code == 403
    # The officer of the receiving department may hand work on, but not back in a circle.
    loop = client.patch(task, headers=officer_b, json=return_request)
    assert loop.is_success, loop.text
    assert loop.json()["transfer_frozen"] is True
    assert loop.json()["department_code"] == "d002"
    assert loop.json()["assigned_officer_id"] == "transfer-supervisor-b"
    assert client.patch(task, headers=supervisor_b, json=return_request).status_code == 409

    async def history() -> list[tuple[str, str, str]]:
        events = work_order_events_table
        async with db.session_scope() as (session, _):
            rows = await session.execute(
                select(events.c.actor_id, events.c.previous_department, events.c.new_department)
                .where(events.c.task_id == task_id, events.c.action == "transfer")
                .order_by(events.c.id)
            )
            return [(row.actor_id, row.previous_department, row.new_department) for row in rows]

    assert portal.call(history) == [
        ("transfer-supervisor-a", "d001", "d002"),
        ("transfer-officer-b", "d002", "d002"),
    ]
    visible = client.get(orders, headers=supervisor_b)
    assert visible.is_success, visible.text
    assert len(visible.json()) == 1
    assert visible.json()[0]["work_order_id"] == str(task_id)
    assert visible.json()[0]["task_state"]["transfer_frozen"] is True
    # Only a supervisor ends the circle, and that decision is final.
    settle = {"action": "settle", "department_code": "d001", "reason": "Path work comes first."}
    assert client.patch(task, headers=officer_b, json=settle).status_code == 403
    settled = client.patch(task, headers=supervisor_b, json=settle)
    assert settled.is_success, settled.text
    assert (settled.json()["department_code"], settled.json()["transfer_frozen"]) == ("d001", False)
    again = client.patch(task, headers=supervisor_a, json=handoff)
    assert again.json()["transfer_frozen"] is True


def test_work_order_idempotency_concurrency_conflict_and_case_scope(
    execution_client: TestClient,
) -> None:
    """Identical retries return one ID/dispatch; altered payload conflicts; other case isolated."""
    from concurrent.futures import ThreadPoolExecutor

    client = execution_client
    author = _headers("idem-officer", Role.OFFICER)

    def submit_complaint(tag: str) -> str:
        res = client.post(
            "/api/v1/complaints",
            headers=author,
            json={
                "originating_channel": "web",
                "channel_user_ref": f"synthetic-idem-citizen-{tag}",
                "language": "en",
                "category_code": "hostel_dining",
                "urgency": "normal",
                "description": f"Synthetic idempotency complaint {tag}.",
                "location": "Demo ward",
                "confirmed_by_submitter": True,
            },
        )
        assert res.status_code == 201, res.text
        return str(res.json()["complaint_id"])

    cid_a = submit_complaint("a")
    cid_b = submit_complaint("b")
    shared_key = f"wo-key-{uuid4()}"
    body = {
        "title": "Flush main pipe",
        "instructions": "Flush and pressure-test the main pipe line.",
        "mandatory": True,
        "idempotency_key": shared_key,
    }

    def post_once(cid: str, payload: dict[str, object]):
        return client.post(
            f"/api/v1/staff/complaints/{cid}/work-orders",
            headers=author,
            json=payload,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(post_once, cid_a, body) for _ in range(2)]
        responses = [f.result() for f in futures]

    assert all(r.status_code == 201 for r in responses), [r.text for r in responses]
    assert responses[0].json()["work_order_id"] == responses[1].json()["work_order_id"]

    listed_a = client.get(f"/api/v1/staff/complaints/{cid_a}/work-orders", headers=author)
    assert listed_a.is_success, listed_a.text
    assert len(listed_a.json()) == 1

    # Reusing the same key on the same complaint with altered payload must conflict (409).
    altered = {**body, "title": "Completely different task"}
    conflict_res = post_once(cid_a, altered)
    assert conflict_res.status_code == 409, conflict_res.text

    # Reusing the same key on a different complaint has independent scope and succeeds.
    other_case_res = post_once(cid_b, body)
    assert other_case_res.status_code == 201, other_case_res.text
    assert other_case_res.json()["complaint_id"] == cid_b
    assert other_case_res.json()["work_order_id"] != responses[0].json()["work_order_id"]
