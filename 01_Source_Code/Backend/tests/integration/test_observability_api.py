"""Privacy and cross-role authorization regressions for observability, nearby, and policy APIs."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.database.tables import (
    administrative_units_table,
    complaints_table,
    policy_decisions_table,
    policy_versions_table,
)
from app.models.enums import Role
from tests.integration.test_execution_review_postgres import _headers
from tests.integration.test_execution_review_postgres import execution_client as execution_client


def _create_complaint(
    client: TestClient,
    *,
    category_code: str = "hostel_dining",
    description: str = "Synthetic public trace privacy narrative.",
    channel_user_ref: str = "secret-citizen-ref-999",
) -> str:
    officer = _headers("sec01-creator", Role.OFFICER)
    res = client.post(
        "/api/v1/complaints",
        headers=officer,
        json={
            "originating_channel": "web",
            "channel_user_ref": channel_user_ref,
            "language": "en",
            "category_code": category_code,
            "urgency": "normal",
            "description": description,
            "location": "Private street address 42",
            "confirmed_by_submitter": True,
        },
    )
    assert res.status_code == 201, res.text
    return str(res.json()["complaint_id"])


_DEPARTMENT = {
    "department_code": "d001",
    "department_name": "Synthetic Works",
    "jurisdiction": "Nanded",
    "priority": 1,
    "is_primary": True,
}


def _policy_decision_row(
    *,
    complaint_id: str,
    policy_version: str = "V1",
    category_code: str = "hostel_dining",
    sensitive: bool = False,
    confidence_input: float = 0.92,
    requested_by_actor_id: str = "sec01-creator",
    now: datetime,
) -> dict[str, object]:
    return {
        "decision_id": uuid4(),
        "complaint_id": complaint_id,
        "policy_version": policy_version,
        "category_code": category_code,
        "confidence_input": confidence_input,
        "confidence_threshold": 0.8,
        "sla_days": 5,
        "department_candidates": [_DEPARTMENT],
        "selected_department": _DEPARTMENT,
        "requires_human_review": sensitive,
        "identity_hiding_required": sensitive,
        "sensitive": sensitive,
        "auto_resolution_allowed": False,
        "permitted_actions": ["request_human_review"] if sensitive else ["route_to_department"],
        "blocked_actions": ["auto_reject_complaint"],
        "decision_reasons": ["sensitive_category"] if sensitive else ["routine_category"],
        "requested_by_actor_id": requested_by_actor_id,
        "requested_by_actor_type": "user",
        "evaluated_by_component": "deterministic_policy_engine",
        "created_at": now,
    }


def _policy_version_stmt(version: str, now: datetime):
    return (
        pg_insert(policy_versions_table)
        .values(
            id=uuid4(),
            version=version,
            configuration={
                "confidence_threshold": 0.8,
                "default_human_review": False,
                "never_auto_reject": True,
                "sensitive_requires_human_review": True,
            },
            effective_at=now,
            created_at=now,
            created_by="sec01-seed",
            # The app already activated its own version, and only one may be active.
            is_active=False,
        )
        .on_conflict_do_nothing(index_elements=["version"])
    )


def test_observability_staff_endpoints_enforce_role_and_department_scope(
    execution_client: TestClient,
) -> None:
    """Students, officers, and department-scoped supervisors cannot inspect global traces."""
    client = execution_client
    for role, dept in (
        (Role.STUDENT, None),
        (Role.OFFICER, None),
        (Role.OFFICER, "d001"),
        (Role.SUPERVISOR, "d001"),
    ):
        headers = _headers(f"sec01-{role.value}-{dept or 'all'}", role, dept)
        for path in ("/api/v1/observability/topology", "/api/v1/observability/executions"):
            res = client.get(path, headers=headers)
            assert res.status_code == 403, (role, dept, path, res.text)

    for role in (Role.SUPERVISOR, Role.ADMIN):
        headers = _headers(f"sec01-ok-{role.value}", role)
        topo = client.get("/api/v1/observability/topology", headers=headers)
        assert topo.status_code == 200, topo.text
        assert "nodes" in topo.json() and "edges" in topo.json()
        execs = client.get("/api/v1/observability/executions", headers=headers)
        assert execs.status_code == 200, execs.text
        assert "items" in execs.json()


def test_public_trace_and_nearby_exclude_sensitive_and_private_fields(
    execution_client: TestClient,
) -> None:
    """Public trace hides identity/narrative/sensitive cases; nearby enforces threshold >= 3."""
    client = execution_client
    db = client.app.state.container.database_manager
    portal = client.portal
    assert db is not None and portal is not None

    cid_public = _create_complaint(
        client,
        description="Broken pipe near public chowk 777.",
        channel_user_ref="private-user-identifier-777",
    )
    cid_sensitive = _create_complaint(
        client,
        description="Confidential harassment safety report 888.",
        channel_user_ref="private-user-identifier-888",
    )
    # Every submitted complaint gets a policy decision, so this one is written directly.
    cid_no_policy = "HF-2026-662222A9"

    now = datetime.now(UTC)
    taluka_id = uuid4()

    async def seed_policy_and_area() -> None:
        async with db.session_scope() as (session, _):
            await session.execute(_policy_version_stmt("V1", now))
            await session.execute(
                insert(administrative_units_table).values(
                    id=taluka_id,
                    unit_code="sec01_taluka",
                    name="SEC01 Public Taluka",
                    unit_type="taluka",
                    is_active=True,
                    is_synthetic=True,
                    source_version="sec01-test",
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.execute(
                insert(policy_decisions_table).values(
                    _policy_decision_row(
                        complaint_id=cid_public,
                        sensitive=False,
                        confidence_input=0.92,
                        now=now,
                    )
                )
            )
            await session.execute(
                insert(policy_decisions_table).values(
                    _policy_decision_row(
                        complaint_id=cid_sensitive,
                        sensitive=True,
                        confidence_input=0.95,
                        now=now,
                    )
                )
            )
            await session.execute(
                insert(complaints_table).values(
                    id=uuid4(),
                    complaint_id=cid_no_policy,
                    channel="web",
                    channel_user_key="private-user-identifier-999",
                    language="en",
                    category_code="hostel_dining",
                    category_label="Hostel & Dining",
                    description="Complaint without policy decision 999.",
                    location="Private street address 42",
                    urgency="normal",
                    status="awaiting_review",
                    confirmed_by_submitter=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            # Seed 2 verified routine cases in SEC01 Taluka (below threshold 3 -> hidden)
            for idx in range(2):
                cid = f"HF-2026-662222A{idx + 2}"
                await session.execute(
                    insert(complaints_table).values(
                        id=uuid4(),
                        complaint_id=cid,
                        channel="whatsapp",
                        channel_user_key=f"wa:nearby-{idx}",
                        channel_identity_verified=True,
                        language="en",
                        category_code="hostel_dining",
                        category_label="Hostel & Dining",
                        description=f"Private nearby report {idx}",
                        location=f"House number {idx}",
                        administrative_unit_id=taluka_id,
                        urgency="normal",
                        status="under_review",
                        confirmed_by_submitter=True,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await session.execute(
                    insert(policy_decisions_table).values(
                        _policy_decision_row(complaint_id=cid, sensitive=False, now=now)
                    )
                )

    portal.call(seed_policy_and_area)

    # Routine complaint with policy decision returns redacted allowlist only.
    public_res = client.get(f"/api/v1/observability/public/complaints/{cid_public}")
    assert public_res.status_code == 200, public_res.text
    raw_body = public_res.text
    data = public_res.json()
    assert data["complaint_id"] == cid_public
    assert data["redacted_for_privacy"] is True
    assert data["policy_summary"]["is_sensitive"] is False
    assert data["policy_summary"]["identity_hiding_required"] is False
    assert data["policy_summary"]["policy_version"] == "V1"
    for secret in (
        "private-user-identifier-777",
        "Broken pipe near public chowk 777",
        "Private street address 42",
    ):
        assert secret not in raw_body

    # Sensitive and policy-less complaints return 404 on the public trace.
    assert client.get(f"/api/v1/observability/public/complaints/{cid_sensitive}").status_code == 404
    assert client.get(f"/api/v1/observability/public/complaints/{cid_no_policy}").status_code == 404

    # Nearby issues endpoint hides groups with count < 3 and leaks no PII/addresses.
    below_res = client.get("/api/v1/public/nearby-issues")
    assert below_res.status_code == 200, below_res.text
    below = below_res.json()
    assert below["min_aggregation_threshold"] == 3
    assert below["gis_map_enabled"] is False
    assert not any(item["area_label"] == "SEC01 Public Taluka" for item in below["items"])
    assert "House number" not in below_res.text
    assert "private-user-identifier" not in below_res.text

    # Adding a 3rd verified non-sensitive complaint makes the aggregate visible.
    async def add_third_verified() -> None:
        cid = "HF-2026-662222A4"
        async with db.session_scope() as (session, _):
            await session.execute(
                insert(complaints_table).values(
                    id=uuid4(),
                    complaint_id=cid,
                    channel="whatsapp",
                    channel_user_key="wa:nearby-2",
                    channel_identity_verified=True,
                    language="en",
                    category_code="hostel_dining",
                    category_label="Hostel & Dining",
                    description="Private nearby report 2",
                    location="House number 2",
                    administrative_unit_id=taluka_id,
                    urgency="normal",
                    status="under_review",
                    confirmed_by_submitter=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.execute(
                insert(policy_decisions_table).values(
                    _policy_decision_row(complaint_id=cid, sensitive=False, now=now)
                )
            )

    portal.call(add_third_verified)
    at_res = client.get("/api/v1/public/nearby-issues")
    assert at_res.status_code == 200, at_res.text
    items = [item for item in at_res.json()["items"] if item["area_label"] == "SEC01 Public Taluka"]
    assert len(items) == 1
    assert items[0]["issue_count"] == 3
    assert "House number 2" not in at_res.text
    assert "Private nearby report 2" not in at_res.text


def test_policy_evaluate_existing_case_checks_scope_and_stored_facts(
    execution_client: TestClient,
) -> None:
    """Existing-case policy lookup rejects officers, mismatched facts, and masks actor IDs."""
    client = execution_client
    db = client.app.state.container.database_manager
    portal = client.portal
    assert db is not None and portal is not None

    cid = _create_complaint(client, category_code="hostel_dining")
    now = datetime.now(UTC)

    async def seed_decision() -> None:
        async with db.session_scope() as (session, _):
            await session.execute(_policy_version_stmt("V1", now))
            await session.execute(
                insert(policy_decisions_table).values(
                    _policy_decision_row(
                        complaint_id=cid,
                        category_code="hostel_dining",
                        sensitive=False,
                        confidence_input=0.9,
                        requested_by_actor_id="sensitive-owner-id",
                        now=now,
                    )
                )
            )

    portal.call(seed_decision)

    # Officer cannot inspect existing-case policy via /evaluate.
    officer_res = client.post(
        "/api/v1/policy/evaluate",
        headers=_headers("sec01-officer", Role.OFFICER, "d001"),
        json={"complaint_id": cid, "category_code": "hostel_dining"},
    )
    assert officer_res.status_code == 403, officer_res.text

    # Mismatched category or confidence is rejected for supervisor.
    sup_headers = _headers("sec01-sup", Role.SUPERVISOR)
    mismatch_cat = client.post(
        "/api/v1/policy/evaluate",
        headers=sup_headers,
        json={"complaint_id": cid, "category_code": "other_general"},
    )
    assert mismatch_cat.status_code == 422, mismatch_cat.text
    mismatch_conf = client.post(
        "/api/v1/policy/evaluate",
        headers=sup_headers,
        json={
            "complaint_id": cid,
            "category_code": "hostel_dining",
            "classification_confidence": 0.1,
        },
    )
    assert mismatch_conf.status_code == 422, mismatch_conf.text

    # Matching facts succeed with masked requested_by_actor_id and stored decision fields.
    ok_res = client.post(
        "/api/v1/policy/evaluate",
        headers=sup_headers,
        json={"complaint_id": cid, "category_code": "hostel_dining"},
    )
    assert ok_res.status_code == 200, ok_res.text
    body = ok_res.json()
    assert body["complaint_id"] == cid
    assert body["requested_by_actor_id"] != "sensitive-owner-id"
    assert body["policy_version"] == "V1"
