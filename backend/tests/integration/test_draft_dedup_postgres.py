"""PostgreSQL integration tests for DUP-01 protected sibling filter & DUP-03 image scoring."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.database.tables import (
    administrative_units_table,
    complaints_table,
    incident_complaints_table,
    incidents_table,
    policy_decisions_table,
    policy_versions_table,
)
from app.historical.services.duplicate_detection_service import combine_image_and_text_score
from tests.integration.test_execution_review_postgres import execution_client as execution_client


def _decision_row(*, cid: str, sensitive: bool, now: datetime) -> dict[str, object]:
    candidate = {
        "department_code": "d001",
        "department_name": "Demo Works",
        "priority": 1,
        "jurisdiction": "District-wide",
        "is_primary": True,
    }
    return {
        "decision_id": uuid4(),
        "complaint_id": cid,
        "policy_version": "V1",
        "category_code": "hostel_dining",
        "confidence_input": 0.9,
        "confidence_threshold": 0.8,
        "sla_days": 5,
        "department_candidates": [candidate],
        "selected_department": candidate,
        "requires_human_review": sensitive,
        "identity_hiding_required": sensitive,
        "sensitive": sensitive,
        "auto_resolution_allowed": False,
        "permitted_actions": (
            ["request_human_review"] if sensitive else ["route_to_department"]
        ),
        "blocked_actions": ["auto_reject_complaint"],
        "decision_reasons": ["synthetic"],
        "requested_by_actor_id": "dup01-seed",
        "requested_by_actor_type": "user",
        "evaluated_by_component": "deterministic_policy_engine",
        "created_at": now,
    }


def test_dup01_protected_sibling_excluded_and_exact_fastpath_zero_embeddings(
    execution_client: TestClient,
) -> None:
    """DUP-01 filters out incidents with any sensitive sibling; exact hit uses 0 embeddings."""
    container = execution_client.app.state.container
    db = container.database_manager
    portal = execution_client.portal
    assert db is not None and portal is not None

    now = datetime.now(UTC)
    unit_ok = uuid4()
    unit_other = uuid4()
    inc_public = uuid4()
    inc_mixed = uuid4()
    cid_pub = "HF-2026-445566AA"
    cid_mix_ok = "HF-2026-445566AB"
    cid_mix_sens = "HF-2026-445566AC"
    exact_text = "Burst water main flooding the public market road."

    async def seed() -> None:
        async with db.session_scope() as (session, _):
            await session.execute(
                pg_insert(policy_versions_table)
                .values(
                    id=uuid4(),
                    version="V1",
                    configuration={
                        "confidence_threshold": 0.8,
                        "default_human_review": False,
                        "never_auto_reject": True,
                        "sensitive_requires_human_review": True,
                    },
                    effective_at=now,
                    created_at=now,
                    created_by="dup01-seed",
                    is_active=False,
                )
                .on_conflict_do_nothing(index_elements=["version"])
            )
            for uid, code, name in (
                (unit_ok, "dup01_taluka_a", "DUP01 Taluka A"),
                (unit_other, "dup01_taluka_b", "DUP01 Taluka B"),
            ):
                await session.execute(
                    insert(administrative_units_table).values(
                        id=uid,
                        unit_code=code,
                        name=name,
                        unit_type="taluka",
                        is_active=True,
                        is_synthetic=True,
                        source_version="dup01",
                        created_at=now,
                        updated_at=now,
                    )
                )
            for inc_id, ref in (
                (inc_public, "INC-DUP01-PUB"),
                (inc_mixed, "INC-DUP01-MIX"),
            ):
                await session.execute(
                    insert(incidents_table).values(
                        incident_id=inc_id,
                        incident_reference=ref,
                        title=f"Synthetic {ref}",
                        category_code="hostel_dining",
                        jurisdiction="Nanded",
                        status="open",
                        first_reported_at=now,
                        last_reported_at=now,
                        complaint_count=1,
                        created_at=now,
                        updated_at=now,
                    )
                )
            for cid, inc_id, sens in (
                (cid_pub, inc_public, False),
                (cid_mix_ok, inc_mixed, False),
                (cid_mix_sens, inc_mixed, True),
            ):
                await session.execute(
                    insert(complaints_table).values(
                        id=uuid4(),
                        complaint_id=cid,
                        channel="whatsapp",
                        channel_user_key=f"wa:{cid}",
                        channel_identity_verified=True,
                        language="en",
                        category_code="hostel_dining",
                        category_label="Hostel & Dining",
                        description=exact_text,
                        location="DUP01 Area",
                        administrative_unit_id=unit_ok,
                        urgency="normal",
                        status="under_review",
                        confirmed_by_submitter=True,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await session.execute(
                    insert(incident_complaints_table).values(
                        id=uuid4(),
                        incident_id=inc_id,
                        complaint_id=cid,
                        relationship_type="primary",
                        linking_reason="synthetic",
                        linked_by_actor="admin",
                        linked_at=now,
                    )
                )
                await session.execute(
                    insert(policy_decisions_table).values(
                        _decision_row(cid=cid, sensitive=sens, now=now)
                    )
                )

    portal.call(seed)

    # Exact match inside confirmed area uses 0 embeddings and excludes mixed protected incident.
    preview = portal.call(
        lambda: container.duplicate_detection_service.preview_draft(
            exact_text, "hostel_dining", unit_ok
        )
    )
    assert preview["embedding_calls"] == 0
    assert preview["exact_text_match"] is True
    refs = {row["reference"] for row in preview["candidates"]}
    assert refs == {"INC-DUP01-PUB"}

    # Different geography returns zero candidates.
    wrong_geo = portal.call(
        lambda: container.duplicate_detection_service.preview_draft(
            exact_text, "hostel_dining", unit_other
        )
    )
    assert wrong_geo["candidates"] == []

    # DUP-03: Image similarity boosts compatible scope only; ignored when incompatible.
    boosted, boosted_reasons = combine_image_and_text_score(
        text_score=0.70,
        compatible_location=True,
        compatible_category=True,
        within_time_window=True,
        draft_visual_hash="0000000000000000",
        candidate_visual_hash="0000000000000001",
    )
    assert boosted > 0.70 and "near_image_visual_match_d1" in boosted_reasons

    ignored, ignored_reasons = combine_image_and_text_score(
        text_score=0.30,
        compatible_location=False,
        compatible_category=True,
        within_time_window=True,
        draft_sha256="a" * 64,
        candidate_sha256="a" * 64,
    )
    assert ignored == 0.30 and "image_match_ignored_incompatible_scope" in ignored_reasons
