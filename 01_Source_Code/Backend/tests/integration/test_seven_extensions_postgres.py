"""Gaps found while checking the seven required extensions, closed on real PostgreSQL."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "Other_Files" / "scripts"))

from seed_demo_staff import SENIOR_OFFICER, seed_demo_staff
from seed_nanded_hierarchy import (
    apply_official_localities,
    apply_synthetic_seed_to_repo,
    build_synthetic_nanded_seed,
)

from app.core.security import create_signed_token
from app.database.tables import (
    complaint_incident_proofs_table,
    notifications_table,
)
from app.infrastructure.postgres_hierarchy_repository import (
    PostgresHierarchyRepository,
)
from app.models.enums import Role
from app.worker import run_worker_iteration
from tests.integration.test_complaint_escalation_postgres import (
    clock_client as clock_client,
)
from tests.integration.test_execution_review_postgres import (
    _TEST_SIGNING_SECRET,
    _headers,
)
from tests.integration.test_runtime_policy_postgres import synthetic_bundle
from tests.unit.test_photo_checks import _jpeg, _scene

pytestmark = pytest.mark.integration


def _submit(client: TestClient, citizen: str, location: str) -> dict[str, object]:
    created = client.post(
        "/api/v1/complaints",
        headers=_headers(citizen, Role.STUDENT),
        json={
            "originating_channel": "web",
            "channel_user_ref": citizen,
            "category_code": "c001",
            "language": "en",
            "urgency": "normal",
            "description": "Synthetic report of a large pothole that damages vehicles.",
            "location": location,
            "confirmed_by_submitter": True,
            "policy_answers": {"landmark": "Library"},
        },
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


def _steps_at(
    client: TestClient, clock: Path, complaint_id: str, moment: datetime
) -> list[dict[str, object]]:
    """Move the demo clock, run the worker once and read the case's escalation history."""
    clock.write_text(moment.isoformat())
    assert client.portal is not None
    client.portal.call(run_worker_iteration, client.app.state.container)  # type: ignore[attr-defined]
    token = create_signed_token(
        actor_id="extension-admin",
        role=Role.ADMIN,
        signing_secret=_TEST_SIGNING_SECRET,
        now=moment,
    )
    answer = client.get(
        f"/api/v1/staff/complaints/{complaint_id}/escalations",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert answer.is_success, answer.text
    return list(answer.json()["items"])


def _seed(client: TestClient) -> tuple[dict[str, int], dict[str, int]]:
    db = client.app.state.container.database_manager  # type: ignore[attr-defined]

    async def run() -> tuple[dict[str, int], dict[str, int]]:
        repo = PostgresHierarchyRepository(db)
        await apply_synthetic_seed_to_repo(repo, *build_synthetic_nanded_seed())
        await apply_official_localities(repo)
        planned = await seed_demo_staff(db, dry_run=True)
        assert await seed_demo_staff(db, dry_run=False) == planned
        return planned, await seed_demo_staff(db, dry_run=False)

    assert client.portal is not None
    return client.portal.call(run)


def test_demo_staff_own_tasks_loops_and_escalations(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    container = client.app.state.container  # type: ignore[attr-defined]
    portal = client.portal
    assert portal is not None
    admin = _headers("extension-admin", Role.ADMIN)
    bundle = synthetic_bundle("V2")
    bundle["departments_csv"] = str(bundle["departments_csv"]) + (
        "D002,Synthetic Water,Water repair,District-wide,Demo,"
        "water@example.invalid,Mock,MOCK-WEBHOOK-D002,False,Synthetic fixture\n"
    )
    applied = client.post("/api/v1/policy/bundles", headers=admin, json=bundle)
    assert applied.is_success, applied.text
    first, again = _seed(client)
    assert first["staff"] == 2 * first["departments"] >= 4
    assert first["assignments"] == 83
    assert (again["staff"], again["assignments"]) == (0, 0)

    case = _submit(client, "extension-citizen", "Station road, Loha")
    cid = case["complaint_id"]
    sup_d001 = _headers("DEMO-SUPERVISOR-D001", Role.SUPERVISOR, "d001")
    created = client.post(
        f"/api/v1/staff/complaints/{cid}/work-orders",
        headers=sup_d001,
        json={
            "title": "Fill the pothole",
            "instructions": "Fill the pothole and level it with the road.",
            "target_department": "d001",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["assigned_officer_id"] == "DEMO-OFFICER-D001"
    task = f"/api/v1/staff/work-orders/{created.json()['work_order_id']}"
    sup_d002 = _headers("DEMO-SUPERVISOR-D002", Role.SUPERVISOR, "d002")
    move = {"action": "transfer", "department_code": "d002", "reason": "Water comes first."}
    handed = client.patch(task, headers=sup_d001, json=move)
    assert handed.is_success, handed.text
    assert handed.json()["assigned_officer_id"] == "DEMO-OFFICER-D002"
    back = {**move, "department_code": "d001"}
    frozen = client.patch(task, headers=sup_d002, json=back)
    assert frozen.json()["transfer_frozen"] is True
    assert frozen.json()["assigned_officer_id"] == "DEMO-SUPERVISOR-D002"
    assert client.patch(task, headers=sup_d002, json=back).status_code == 409

    async def alerts() -> list[str]:
        table = notifications_table
        async with container.database_manager.session_scope() as (session, _):
            rows = await session.scalars(
                select(table.c.recipient_user_ref).where(
                    table.c.complaint_id == cid, table.c.event_type == "escalation"
                )
            )
            return list(rows)

    assert portal.call(alerts) == ["DEMO-SUPERVISOR-D002"]

    officer = _headers("DEMO-OFFICER-D001", Role.OFFICER, "d001")
    proposal = {"resolution_summary": "The pothole was filled."}
    proposed = client.post(
        f"/api/v1/complaints/{cid}/propose-resolution", headers=officer, json=proposal
    )
    assert proposed.is_success, proposed.text
    disputed = client.post(
        f"/api/v1/citizen/complaints/{cid}/resolution/dispute",
        headers=_headers("extension-citizen", Role.STUDENT),
        json={"reason": "The pothole is still there. Please check."},
    )
    assert disputed.is_success, disputed.text
    trail = f"/api/v1/staff/complaints/{cid}/escalations"
    steps = client.get(trail, headers=admin).json()["items"]
    steps = _steps_at(client, clock, str(cid), datetime.fromisoformat(steps[0]["due_at"]))
    # Nobody chose an area: "Loha" in the text leads to the district's senior officer.
    assert steps[-1]["owner_id"] == SENIOR_OFFICER
    assert case["complaint_id"] == cid


def test_unknown_area_goes_to_the_human_queue_not_to_a_guess(
    clock_client: tuple[TestClient, Path],
) -> None:
    client, clock = clock_client
    admin = _headers("extension-admin", Role.ADMIN)
    assert client.post(
        "/api/v1/policy/bundles", headers=admin, json=synthetic_bundle("V2")
    ).is_success
    _seed(client)
    cid = _submit(client, "extension-citizen", "Near the big tree")["complaint_id"]
    start = datetime.fromisoformat(clock.read_text())
    first = _steps_at(client, clock, str(cid), start + timedelta(days=10))
    assert [step["owner_id"] for step in first] == ["DEMO-SUPERVISOR-D001"]
    second = _steps_at(client, clock, str(cid), datetime.fromisoformat(str(first[0]["due_at"])))
    assert second[-1]["level"] == 2
    assert second[-1]["owner_id"] is None
    assert second[-1]["human_intervention_required"] is True


def test_reused_photos_are_found_across_cases(clock_client: tuple[TestClient, Path]) -> None:
    client, _ = clock_client
    db = client.app.state.container.database_manager  # type: ignore[attr-defined]
    admin = _headers("extension-admin", Role.ADMIN)
    assert client.post(
        "/api/v1/policy/bundles", headers=admin, json=synthetic_bundle("V2")
    ).is_success
    officer = _headers("extension-photo-officer", Role.OFFICER, "d001")
    before, after = _jpeg(_scene(21)), _jpeg(_scene(21, repaired=True))

    def review(cid: object, photos: dict[str, bytes]) -> dict[str, object]:
        began = client.post(
            f"/api/v1/complaints/{cid}/status",
            headers=officer,
            json={"status": "under_review", "reason": "Start the field work."},
        )
        assert began.is_success, began.text
        base = f"/api/v1/staff/complaints/{cid}/execution"
        for role, content in photos.items():
            sent = client.put(
                f"{base}/evidence/{uuid4()}",
                params={"role": role},
                headers={
                    **officer,
                    "X-Evidence-Filename": f"{role}.jpg",
                    "Content-Type": "image/jpeg",
                },
                content=content,
            )
            assert sent.is_success, sent.text
        path = f"{base}/reviews/{uuid4()}"
        body = {"resolution_summary": "The road crew filled the pothole."}
        submitted = client.put(path, headers=officer, json=body)
        assert submitted.is_success, submitted.text
        assert client.put(path, headers=officer, json=body).json() == submitted.json()
        return dict(submitted.json()["assessment"])

    first = _submit(client, "extension-photo-a", "Station road, Nanded")["complaint_id"]
    honest = review(first, {"repair_before": before, "repair_after": after})
    assert honest["inconsistencies"] == []

    second = _submit(client, "extension-photo-b", "Old market, Nanded")["complaint_id"]
    copied = review(second, {"repair_before": _jpeg(_scene(22)), "repair_after": after})
    assert copied["verdict"] == "suspicious"
    assert "photo_reused_from_another_case" in copied["inconsistencies"]  # type: ignore[operator]
    assert any(str(first) in line for line in copied["details"])  # type: ignore[attr-defined]

    third = _submit(client, "extension-photo-c", "Bridge road, Nanded")["complaint_id"]
    original = _jpeg(_scene(23))

    async def add_citizen_photo() -> None:
        import hashlib

        async with db.session_scope() as (session, _):
            await session.execute(
                insert(complaint_incident_proofs_table).values(
                    proof_id=UUID(int=1),
                    complaint_id=third,
                    originating_channel="web",
                    uploader_ref="extension-photo-c",
                    media_kind="photo",
                    filename="problem.jpg",
                    media_type="image/jpeg",
                    byte_count=len(original),
                    sha256=hashlib.sha256(original).hexdigest(),
                    decoded_analysis={},
                    content=original,
                )
            )

    assert client.portal is not None
    client.portal.call(add_citizen_photo)
    fake = review(third, {"repair_before": _jpeg(_scene(24)), "repair_after": original})
    assert "after_photo_matches_original_complaint" in fake["inconsistencies"]  # type: ignore[operator]

