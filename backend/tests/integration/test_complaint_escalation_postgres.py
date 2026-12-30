"""Exercise the real worker and durable escalation history with a shared demo clock."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pgserver.postgres_server import get_server
from pydantic import SecretStr
from sqlalchemy import insert, select

from alembic import command
from app.core.config import Settings
from app.core.security import create_signed_token
from app.database.tables import (
    administrative_units_table,
    complaint_escalations_table,
    department_officers_table,
    notifications_table,
    offices_table,
    user_assignments_table,
)
from app.main import create_app
from app.models.enums import Environment, Role
from app.worker import run_worker_iteration
from tests.integration.test_execution_review_postgres import _TEST_SIGNING_SECRET, _headers
from tests.integration.test_phase8_e2e_postgres import _make_alembic_config
from tests.integration.test_runtime_policy_postgres import synthetic_bundle

pytestmark = pytest.mark.integration


@pytest.fixture
def clock_client(tmp_path: Path) -> Iterator[tuple[TestClient, Path]]:
    clock = tmp_path / "clock.txt"
    clock.write_text(datetime.now(UTC).isoformat())
    server = get_server(str(tmp_path / "postgres"))
    try:
        dsn = server.get_uri()
        command.upgrade(_make_alembic_config(dsn), "head")
        settings = Settings.for_testing(
            environment=Environment.DEVELOPMENT,
            persistence_backend="postgres",
            database_url=dsn,
            demo_clock_file=str(clock),
            auth_signing_secret=SecretStr(_TEST_SIGNING_SECRET),
            prediction_enabled=False,
            duplicate_detection_enabled=False,
        )
        with TestClient(create_app(settings=settings)) as client:
            yield client, clock
    finally:
        server.cleanup()


def test_dispute_and_deadline_advance_to_scoped_owners_once(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    container = client.app.state.container
    portal = client.portal
    assert portal is not None
    admin = _headers("synthetic-escalation-admin", Role.ADMIN)
    citizen = _headers("synthetic-escalation-citizen", Role.STUDENT)
    bundle = client.post("/api/v1/policy/bundles", headers=admin, json=synthetic_bundle("V2"))
    assert bundle.is_success, bundle.text
    district, urban, office = uuid4(), uuid4(), uuid4()
    supervisor, senior, duty = "synthetic-supervisor", "synthetic-senior", "synthetic-duty"

    async def seed() -> None:
        async with container.database_manager.session_scope() as (session, _):
            for uid, kind, parent in [
                (district, "district", None),
                (urban, "urban_local_body", district),
            ]:
                await session.execute(
                    insert(administrative_units_table).values(
                        id=uid,
                        unit_type=kind,
                        parent_id=parent,
                        unit_code=f"demo_{kind}",
                        name=f"Demo {kind}",
                        is_synthetic=True,
                        source_version="test",
                    )
                )
            await session.execute(
                insert(offices_table).values(
                    id=office,
                    office_code="demo_hq",
                    office_name="Demo HQ",
                    office_type="ulb_hq",
                    administrative_unit_id=urban,
                    is_synthetic=True,
                    source_version="test",
                )
            )
            await session.execute(
                insert(user_assignments_table).values(
                    user_actor_id=senior,
                    canonical_role="authority_head",
                    office_id=office,
                    jurisdiction_unit_id=urban,
                    effective_from=container.clock.now_utc() - timedelta(days=1),
                )
            )
            await session.execute(
                insert(department_officers_table).values(
                    officer_id=supervisor,
                    display_name="Synthetic Supervisor",
                    department_code="d001",
                    is_supervisor=True,
                    source_version="test",
                )
            )

    portal.call(seed)
    created = client.post(
        "/api/v1/complaints",
        headers=citizen,
        json={
            "originating_channel": "web",
            "channel_user_ref": "synthetic-escalation-citizen",
            "category_code": "c001",
            "language": "en",
            "urgency": "normal",
            "description": "Synthetic complaint about an unrepaired pothole by the library.",
            "location": "Demo ward",
            "administrative_unit_id": str(urban),
            "confirmed_by_submitter": True,
            "policy_answers": {"landmark": "Library"},
        },
    )
    assert created.is_success, created.text
    case = created.json()
    cid = case["complaint_id"]
    staff_path = f"/api/v1/complaints/{cid}"
    citizen_path = f"/api/v1/citizen/complaints/{cid}"
    choice = {"department_code": "d001", "officer_id": duty, "reason": "Synthetic duty officer."}
    # An administrator runs the system and never assigns a case.
    assert client.post(f"{staff_path}/assign", headers=admin, json=choice).status_code == 403
    assigned = client.post(
        f"{staff_path}/assign",
        headers=_headers(supervisor, Role.SUPERVISOR, "d001"),
        json=choice,
    )
    assert assigned.is_success, assigned.text
    duty_h = _headers(duty, Role.OFFICER, "d001")
    proposed = client.post(
        f"{staff_path}/propose-resolution",
        headers=duty_h,
        json={"resolution_summary": "A synthetic repair was reported."},
    )
    assert proposed.is_success, proposed.text
    original = client.get(citizen_path, headers=citizen).json()
    dispute = f"{citizen_path}/resolution/dispute"
    reason = {"reason": "The pothole remains. Please inspect the repair again."}
    reopened = client.post(dispute, headers=citizen, json=reason)
    assert reopened.is_success, reopened.text
    assert reopened.json()["status"] == "reopened"
    assert client.post(dispute, headers=citizen, json=reason).status_code == 409

    async def history() -> tuple[list, list]:
        async with container.database_manager.session_scope() as (session, _):
            events = (
                (
                    await session.execute(
                        select(complaint_escalations_table)
                        .where(complaint_escalations_table.c.complaint_id == cid)
                        .order_by(complaint_escalations_table.c.sequence)
                    )
                )
                .mappings()
                .all()
            )
            notices = (
                (
                    await session.execute(
                        select(notifications_table).where(
                            notifications_table.c.complaint_id == cid,
                            notifications_table.c.event_type == "escalation",
                        )
                    )
                )
                .mappings()
                .all()
            )
            return list(events), list(notices)

    initial, _ = portal.call(history)
    assert len(initial) == 1 and initial[0]["owner_id"] == supervisor
    assert initial[0]["previous_owner"] == duty
    assert initial[0]["original_due_at"] == datetime.fromisoformat(original["sla_due_at"])
    clock.write_text(initial[0]["due_at"].isoformat())
    assert portal.call(run_worker_iteration, container)["complaints_escalated"] == 1
    assert portal.call(run_worker_iteration, container)["complaints_escalated"] == 0
    events, notifications = portal.call(history)
    assert [(row["trigger_reason"], row["owner_id"]) for row in events] == [
        ("citizen_dispute", supervisor),
        ("deadline_missed", senior),
    ]
    assert events[1]["previous_owner"] == supervisor
    assert events[1]["previous_due_at"] == initial[0]["due_at"]
    assert events[1]["original_due_at"] == initial[0]["original_due_at"]
    assert {row["notification_state"] for row in events} == {"queued"}
    assert sorted(row["recipient_user_ref"] for row in notifications) == sorted(
        [supervisor, senior]
    )

    def renewed(actor_id: str, role: Role, department: str | None = None) -> dict[str, str]:
        token = create_signed_token(
            actor_id=actor_id,
            role=role,
            signing_secret=_TEST_SIGNING_SECRET,
            department_code=department,
            now=container.clock.now_utc(),
        )
        return {"Authorization": f"Bearer {token}"}

    # Staff see who holds the case; the citizen sees the steps but no staff identity.
    fresh = renewed("synthetic-escalation-citizen", Role.STUDENT)
    staff_view = f"/api/v1/staff/complaints/{cid}/escalations"
    seen_by_staff = client.get(staff_view, headers=renewed(supervisor, Role.SUPERVISOR, "d001"))
    assert seen_by_staff.is_success, seen_by_staff.text
    assert [row["owner_id"] for row in seen_by_staff.json()["items"]] == [supervisor, senior]
    outsider = renewed("other-supervisor", Role.SUPERVISOR, "d999")
    assert client.get(staff_view, headers=outsider).status_code == 403
    assert client.get(staff_view, headers=fresh).status_code == 403
    seen_by_citizen = client.get(f"{citizen_path}/escalations", headers=fresh)
    assert seen_by_citizen.is_success, seen_by_citizen.text
    assert [row["trigger_reason"] for row in seen_by_citizen.json()["items"]] == [
        "citizen_dispute",
        "deadline_missed",
    ]
    assert not any(name in seen_by_citizen.text for name in (supervisor, senior, duty))
    stranger = renewed("another-citizen", Role.STUDENT)
    assert client.get(f"{citizen_path}/escalations", headers=stranger).status_code == 403

    fetched = client.get(citizen_path, headers=fresh)
    assert fetched.is_success, fetched.text
    remaining = fetched.json()
    assert remaining["complaint_id"] == cid
    assert remaining["created_at"] == case["created_at"]
    assert remaining["status"] == "reopened"

    # SLA-02: Citizen escalations endpoint hides private staff identities.
    cit_esc = client.get(f"{citizen_path}/escalations", headers=fresh)
    assert cit_esc.is_success, cit_esc.text
    assert len(cit_esc.json()["items"]) == 2
    assert supervisor not in cit_esc.text
    assert senior not in cit_esc.text
    assert cit_esc.json()["latest"]["effective_due_at"] is not None

    # SLA-02: Staff escalations endpoint returns full owner history and blocks wrong dept.
    staff_token = create_signed_token(
        actor_id=supervisor,
        role=Role.SUPERVISOR,
        department_code="d001",
        signing_secret=_TEST_SIGNING_SECRET,
        now=container.clock.now_utc(),
    )
    wrong_dept_token = create_signed_token(
        actor_id="other-dept-sup",
        role=Role.SUPERVISOR,
        department_code="d999",
        signing_secret=_TEST_SIGNING_SECRET,
        now=container.clock.now_utc(),
    )
    staff_esc = client.get(
        f"/api/v1/staff/complaints/{cid}/escalations",
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert staff_esc.is_success, staff_esc.text
    assert [i["owner_id"] for i in staff_esc.json()["items"]] == [supervisor, senior]
    assert (
        client.get(
            f"/api/v1/staff/complaints/{cid}/escalations",
            headers={"Authorization": f"Bearer {wrong_dept_token}"},
        ).status_code
        == 403
    )
