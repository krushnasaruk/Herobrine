"""End-to-end PostgreSQL verification for the HIER-01..HIER-07 grievance hierarchy lifecycle."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pgserver.postgres_server import get_server
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import insert, select

from alembic import command
from app.api.container import ServiceContainer, build_default_container
from app.api.dependencies import get_firebase
from app.core.config import Settings
from app.core.security import create_signed_token
from app.database.tables import (
    complaint_assignments_table,
    complaint_completion_photos_table,
    complaints_table,
    department_officers_table,
    offices_table,
)
from app.main import create_app
from app.master_data.official_dataset import convert_categories, convert_departments
from app.models.enums import CanonicalRole, Environment, Role
from app.models.hierarchy import OfficeType
from app.schemas.master_data import MasterDataImportRequest
from tests.fake_firebase import FakeFirebase
from tests.unit.test_photo_checks import _jpeg, _scene

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
if str(ROOT_DIR / "Other_Files") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "Other_Files"))

from scripts.seed_nanded_hierarchy import (  # type: ignore[import-not-found]  # noqa: E402
    apply_synthetic_seed_to_repo,
    build_synthetic_nanded_seed,
)

pytestmark = pytest.mark.integration

_DATA_DIR = ROOT_DIR / "Database" / "datasets" / "official"
_SECRET = "hierarchy-e2e-signing-secret-0123456789abcdef"


def _read_official(name: str) -> str:
    return (_DATA_DIR / name).read_text(encoding="utf-8-sig")


def _headers(
    actor_id: str,
    role: Role | CanonicalRole,
    department_code: str | None = None,
) -> dict[str, str]:
    token = create_signed_token(
        actor_id=actor_id,
        role=role,
        signing_secret=_SECRET,
        department_code=department_code,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def hier_env(tmp_path: Path) -> Iterator[tuple[TestClient, dict[str, UUID]]]:
    server = get_server(str(tmp_path / "hier-e2e-pg"))
    try:
        dsn = server.get_uri()
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        cfg.set_main_option("sqlalchemy.url", dsn)
        command.upgrade(cfg, "head")

        settings = Settings.for_testing(
            environment=Environment.DEVELOPMENT,
            persistence_backend="postgres",
            database_url=dsn,
            auth_signing_secret=SecretStr(_SECRET),
            ai_provider="mock",
            embedding_provider="mock",
            prediction_enabled=False,
            duplicate_detection_enabled=False,
            rate_limit_enabled=False,
        )
        container: ServiceContainer = build_default_container(settings)

        async def _seed_master_and_hierarchy() -> dict[str, UUID]:
            assert container.database_manager is not None
            container.database_manager.initialize()
            try:
                imported = await container.master_data_service.validate_or_import(
                    MasterDataImportRequest(
                        departments_csv=convert_departments(
                            _read_official("department_directory.csv")
                        ),
                        categories_csv=convert_categories(
                            _read_official("grievance_category_master.csv")
                        ),
                        source_version="hier-e2e-v1",
                        dry_run=False,
                    ),
                    actor_id="SYS-ADMIN-SEED",
                )
                assert imported.valid
                units, offices = build_synthetic_nanded_seed()
                await apply_synthetic_seed_to_repo(container.hierarchy_repository, units, offices)

                unit_by_code = {u.unit_code: u.id for u in units}
                office_by_code = {o.office_code: o.id for o in offices}
                mdept_id = uuid4()
                async with container.database_manager.session_scope() as (session, _):
                    await session.execute(
                        insert(offices_table).values(
                            id=mdept_id,
                            office_code="off-mdept-nanded-zone-a",
                            office_name="Sample Municipal Zone A Dept Office",
                            office_type=OfficeType.MUNICIPAL_DEPT_OFFICE.value,
                            administrative_unit_id=unit_by_code["zone-nanded-sample-a"],
                            is_active=True,
                            is_synthetic=True,
                            source_version="hier-e2e-v1",
                        )
                    )
                    for oid, dept_code, sup in [
                        ("rural-officer-1", "d001", False),
                        ("rural-officer-2", "d001", False),
                        ("rural-supervisor-1", "d001", True),
                        ("urban-officer-1", "d017", False),
                        ("urban-officer-d001", "d001", False),
                        ("urban-supervisor-1", "d017", True),
                    ]:
                        await session.execute(
                            insert(department_officers_table).values(
                                officer_id=oid,
                                display_name=f"Synthetic {oid}",
                                department_code=dept_code,
                                is_supervisor=sup,
                                is_active=True,
                                is_available=True,
                                max_active_workload=20,
                                source_version="hier-e2e-v1",
                            )
                        )
                return {
                    **unit_by_code,
                    **office_by_code,
                    "off-mdept-nanded-zone-a": mdept_id,
                }
            finally:
                await container.aclose()

        ids = asyncio.run(_seed_master_and_hierarchy())
        with TestClient(create_app(settings=settings)) as client:
            yield client, ids
    finally:
        server.cleanup()


def _register_citizen_with_area(
    client: TestClient,
    *,
    phone: str,
    unit_id: UUID,
) -> dict[str, str]:
    firebase = FakeFirebase()
    firebase.register(f"{phone}@example.org", "strong password")
    app = cast(FastAPI, client.app)
    app.dependency_overrides[get_firebase] = lambda: firebase
    reg = client.post(
        "/api/v1/auth/firebase",
        json={"id_token": firebase.token(f"{phone}@example.org", "strong password")},
    )
    assert reg.status_code == 200, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    area = client.put(
        "/api/v1/citizen/profile/area",
        headers=headers,
        json={"unit_id": str(unit_id)},
    )
    assert area.status_code == 200, area.text
    return headers


def test_complete_grievance_hierarchy_rbac_routing_evidence_and_oversight(
    hier_env: tuple[TestClient, dict[str, UUID]],
) -> None:
    client, ids = hier_env
    container = client.app.state.container
    portal = client.portal
    assert portal is not None

    sys_admin = _headers("sys-admin-1", CanonicalRole.SYSTEM_ADMIN)

    # 1 & 2. Provision scoped hierarchy postings via SYSTEM_ADMIN API
    postings = [
        (
            "rural-officer-1",
            "local_officer",
            ids["off-gp-ardhapur-sample-01"],
            ids["gp-ardhapur-sample-01"],
        ),
        ("rural-supervisor-1", "local_supervisor", ids["off-bdo-ardhapur"], ids["tal-ardhapur"]),
        ("rural-head-1", "authority_head", ids["off-dist-nanded-zp"], ids["dist-nanded"]),
        (
            "urban-officer-1",
            "local_officer",
            ids["off-mdept-nanded-zone-a"],
            ids["zone-nanded-sample-a"],
        ),
        (
            "urban-officer-d001",
            "local_officer",
            ids["off-mdept-nanded-zone-a"],
            ids["zone-nanded-sample-a"],
        ),
        (
            "urban-supervisor-1",
            "local_supervisor",
            ids["off-zone-nanded-sample-a"],
            ids["zone-nanded-sample-a"],
        ),
        (
            "urban-head-1",
            "authority_head",
            ids["off-ulb-nanded-hq-01"],
            ids["ulb-nanded-sample-01"],
        ),
        ("collector-1", "collector", ids["off-dist-nanded-collectorate"], ids["dist-nanded"]),
    ]
    created_assignments: dict[str, str] = {}
    for actor_id, canonical_role, office_id, unit_id in postings:
        resp = client.post(
            "/api/v1/hierarchy/assignments",
            headers=sys_admin,
            json={
                "user_actor_id": actor_id,
                "canonical_role": canonical_role,
                "office_id": str(office_id),
                "jurisdiction_unit_id": str(unit_id),
            },
        )
        assert resp.status_code == 201, resp.text
        created_assignments[actor_id] = resp.json()["id"]

    unposted_officer = _headers("unposted-officer", CanonicalRole.LOCAL_OFFICER, "d001")
    rural_officer = _headers("rural-officer-1", CanonicalRole.LOCAL_OFFICER, "d001")
    rural_supervisor = _headers("rural-supervisor-1", CanonicalRole.LOCAL_SUPERVISOR, "d001")
    rural_head = _headers("rural-head-1", CanonicalRole.AUTHORITY_HEAD)
    urban_officer = _headers("urban-officer-1", CanonicalRole.LOCAL_OFFICER, "d017")
    urban_head = _headers("urban-head-1", CanonicalRole.AUTHORITY_HEAD)
    collector = _headers("collector-1", CanonicalRole.COLLECTOR)

    # Unposted staff cannot query district overview or enter scoped workspace
    assert client.get("/api/v1/district/overview", headers=unposted_officer).status_code == 403
    assert client.get("/api/v1/district/overview", headers=sys_admin).status_code == 403

    # 3. Citizen submits routine rural grievance with photo (sets coords + baseline)
    cit_rural = _register_citizen_with_area(
        client, phone="9876500001", unit_id=ids["vil-ardhapur-sample-01"]
    )
    now = datetime.now(UTC)
    before_bytes = _jpeg(_scene(31))
    after_matched_bytes = _jpeg(
        _scene(31, repaired=True),
        at=(19.1602, 77.3103),
        taken=now.strftime("%Y:%m:%d %H:%M:%S"),
    )

    rural_sub = client.post(
        "/api/v1/community/complaints",
        headers=cit_rural,
        data={
            "category_code": "c001",
            "description": "Large pothole near Sample Village 01 primary school road.",
            "urgency": "normal",
            "language": "en",
            "idempotency_key": f"e2e-rural-{uuid4()}",
            "is_public": "true",
            "latitude": "19.1600",
            "longitude": "77.3100",
            "accuracy_m": "12.0",
            "captured_at": now.isoformat(),
        },
        files={"photo": ("before_site.jpg", before_bytes, "image/jpeg")},
    )
    assert rural_sub.status_code == 201, rural_sub.text
    rural_cid = rural_sub.json()["complaint_id"]
    assert rural_sub.json()["is_public"] is True
    detail_rural = client.get(f"/api/v1/staff/complaints/{rural_cid}", headers=rural_officer)
    assert detail_rural.status_code == 200, detail_rural.text
    assert detail_rural.json()["routing_status"] == "assigned"

    # Unposted officer cannot view/manage rural_cid
    assert (
        client.get(
            f"/api/v1/staff/complaints/{rural_cid}/execution", headers=unposted_officer
        ).status_code
        == 403
    )
    # Urban officer cannot cross into rural jurisdiction complaint
    assert (
        client.get(
            f"/api/v1/staff/complaints/{rural_cid}/execution", headers=urban_officer
        ).status_code
        == 403
    )
    # SYSTEM_ADMIN cannot enter grievance execution workspace or propose resolution
    assert (
        client.get(f"/api/v1/staff/complaints/{rural_cid}/execution", headers=sys_admin).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/complaints/{rural_cid}/propose-resolution",
            headers=sys_admin,
            json={"resolution_summary": "Admin bypass attempt"},
        ).status_code
        == 403
    )

    # Verify DB persistence of officer assignment
    async def check_assignment(cid: str) -> tuple[str | None, str | None, int]:
        async with container.database_manager.session_scope() as (session, _):
            row = (
                await session.execute(
                    select(
                        complaints_table.c.assigned_officer_id,
                        complaints_table.c.routing_status,
                    ).where(complaints_table.c.complaint_id == cid)
                )
            ).one()
            assign_count = (
                await session.execute(
                    select(complaint_assignments_table.c.assignment_id).where(
                        complaint_assignments_table.c.complaint_id == cid
                    )
                )
            ).all()
            return row[0], row[1], len(assign_count)

    assigned_id, routing_status, assign_rows = portal.call(check_assignment, rural_cid)
    assert assigned_id == "rural-officer-1"
    assert routing_status == "assigned"
    assert assign_rows == 1

    # Out-of-scope reassignment rejected (cannot assign urban officer to rural GP complaint)
    out_of_scope_assign = client.post(
        f"/api/v1/complaints/{rural_cid}/assign",
        headers=rural_supervisor,
        json={
            "department_code": "d001",
            "officer_id": "urban-officer-d001",
            "reason": "Cross-jurisdiction assignment test.",
        },
    )
    assert out_of_scope_assign.status_code in {403, 422}
    assert out_of_scope_assign.json()["code"] == "target_officer_out_of_scope"

    # Collector CANNOT view routine unescalated/on-time complaint detail (purpose-bound guard)
    assert (
        client.get(f"/api/v1/district/complaints/{rural_cid}", headers=collector).status_code == 403
    )

    # 5. Routine complaint officer upload with GPS + citizen baseline -> deterministic auto-accept
    assert (
        client.post(
            f"/api/v1/complaints/{rural_cid}/status",
            headers=rural_officer,
            json={"status": "under_review", "reason": "Field crew began road patching."},
        ).status_code
        == 200
    )
    ev_upload = client.put(
        f"/api/v1/staff/complaints/{rural_cid}/execution/evidence/{uuid4()}",
        params={"role": "repair_after"},
        headers={
            **rural_officer,
            "X-Evidence-Filename": "repair_done.jpg",
            "Content-Type": "image/jpeg",
            "X-Device-Latitude": "19.1602",
            "X-Device-Longitude": "77.3103",
            "X-Device-Accuracy-M": "15.0",
            "X-Device-Captured-At": now.isoformat(),
            "X-Location-Consent": "true",
            "X-Work-Performed": "Filled%20and%20compacted%20bitumen%20patch",
            "X-Completion-At": now.isoformat(),
        },
        content=after_matched_bytes,
    )
    assert ev_upload.status_code == 200, ev_upload.text

    auto_review = client.put(
        f"/api/v1/staff/complaints/{rural_cid}/execution/reviews/{uuid4()}",
        headers=rural_officer,
        json={
            "resolution_summary": (
                "The pothole near Sample Village 01 primary school has been repaired."
            ),
            "work_performed": "Filled and compacted bitumen patch",
            "completion_at": now.isoformat(),
        },
    )
    assert auto_review.status_code == 200, auto_review.text
    rev_body = auto_review.json()
    assert rev_body["decision"] == "approved"
    assert rev_body["reviewed_by"] == "system:deterministic_policy"
    assert rev_body["assessment"]["policy_decision"] == "auto_accepted"
    assert rev_body["assessment"]["baseline_source"] == "citizen_original"

    # Citizen area feed shows that the fix awaits confirmation
    feed = client.get("/api/v1/community/area-feed", headers=cit_rural)
    assert feed.status_code == 200, feed.text
    matching_posts = [p for p in feed.json()["items"] if p["is_own"] is True]
    assert len(matching_posts) >= 1
    post = matching_posts[0]
    rural_post_id = post["post_id"]
    assert post["status"] == "resolution_proposed"
    assert post["has_completion_photo"] is False

    # Nobody and nothing checked this photo for faces or number plates, so neighbours get none.
    assert (
        client.get(
            f"/api/v1/community/posts/{rural_post_id}/completion-photo", headers=cit_rural
        ).status_code
        == 404
    )

    # 7 & 8. Citizen disputes -> reopens; re-proposes -> citizen confirms idempotently
    disputed = client.post(
        f"/api/v1/citizen/complaints/{rural_cid}/resolution/dispute",
        headers=cit_rural,
        json={"reason": "Edge of the patch sank again after water tanker passed."},
    )
    assert disputed.status_code == 200, disputed.text
    assert disputed.json()["status"] == "reopened"

    # Citizen cannot prematurely confirm a reopened complaint before re-proposal
    assert (
        client.post(
            f"/api/v1/citizen/complaints/{rural_cid}/resolution/confirm",
            headers=cit_rural,
        ).status_code
        == 409
    )

    # Re-open work -> move back to under_review -> submit review -> supervisor approves
    assert (
        client.post(
            f"/api/v1/complaints/{rural_cid}/status",
            headers=rural_officer,
            json={"status": "under_review", "reason": "Re-inspecting reopened road edge."},
        ).status_code
        == 200
    )
    recheck_rev_id = str(uuid4())
    recheck_sub = client.put(
        f"/api/v1/staff/complaints/{rural_cid}/execution/reviews/{recheck_rev_id}",
        headers=rural_officer,
        json={"resolution_summary": "Re-compacted edge and sealed drainage shoulder."},
    )
    assert recheck_sub.status_code == 200, recheck_sub.text
    assert recheck_sub.json()["decision"] is None
    assert recheck_sub.json()["assessment"]["policy_decision"] == "supervisor_review_required"

    sup_approve = client.put(
        f"/api/v1/staff/complaints/{rural_cid}/execution/reviews/{recheck_rev_id}/decision",
        headers=rural_supervisor,
        json={
            "decision": "approved",
            "remarks": "Verified drainage shoulder re-compaction.",
            "photo_may_be_public": True,
        },
    )
    assert sup_approve.status_code == 200, sup_approve.text
    assert sup_approve.json()["decision"] == "approved"
    # The supervisor checked the photo: neighbours see it, stripped of EXIF.
    pub_photo = client.get(
        f"/api/v1/community/posts/{rural_post_id}/completion-photo",
        headers=cit_rural,
    )
    assert pub_photo.status_code == 200
    assert pub_photo.headers["content-type"].startswith("image/jpeg")
    assert "no-store" in pub_photo.headers["cache-control"]
    decoded_pub = Image.open(BytesIO(pub_photo.content))
    assert not decoded_pub.info.get("exif")
    confirmed_1 = client.post(
        f"/api/v1/citizen/complaints/{rural_cid}/resolution/confirm",
        headers=cit_rural,
    )
    assert confirmed_1.status_code == 200
    first_confirm_status = confirmed_1.json()["status"]
    assert first_confirm_status in {"resolved", "under_review"}
    # Idempotent double-confirm click returns identical confirmed state cleanly
    confirmed_2 = client.post(
        f"/api/v1/citizen/complaints/{rural_cid}/resolution/confirm",
        headers=cit_rural,
    )
    assert confirmed_2.status_code == 200
    assert confirmed_2.json()["status"] == first_confirm_status
    if first_confirm_status == "under_review":
        assert (
            client.post(
                f"/api/v1/complaints/{rural_cid}/status",
                headers=rural_officer,
                json={"status": "resolved", "reason": "Officer cannot finalize sign-off."},
            ).status_code
            == 403
        )
        sup_final = client.post(
            f"/api/v1/complaints/{rural_cid}/status",
            headers=rural_supervisor,
            json={
                "status": "resolved",
                "reason": "Supervisor final sign-off after citizen confirm.",
            },
        )
        assert sup_final.status_code == 200
        assert sup_final.json()["status"] == "resolved"

    # 6. Sensitive / exception complaint -> human review & redacted collector oversight
    cit_urban = _headers("cit-urban-sensitive", Role.STUDENT)
    sens_sub = client.post(
        "/api/v1/complaints",
        headers=cit_urban,
        json={
            "originating_channel": "web",
            "channel_user_ref": "cit-urban-sensitive",
            "category_code": "c017",
            "description": "Confidential harassment report near Sample Municipal Zone A lane.",
            "urgency": "high",
            "language": "en",
            "location": "Sample Municipal Zone A",
            "administrative_unit_id": str(ids["ward-nanded-sample-01"]),
            "confirmed_by_submitter": True,
        },
    )
    assert sens_sub.status_code == 201, sens_sub.text
    sens_cid = sens_sub.json()["complaint_id"]
    # Sensitive complaint is NEVER public on community feed
    assert (
        client.get(
            f"/api/v1/public/complaints/{sens_cid}/trace",
        )
        .json()
        .get("redacted_for_privacy", True)
        is True
    )

    # Officer moves sensitive case to under_review -> routes to LocalSupervisor
    assert (
        client.post(
            f"/api/v1/complaints/{sens_cid}/status",
            headers=urban_officer,
            json={"status": "under_review", "reason": "Verified confidential field action."},
        ).status_code
        == 200
    )
    sens_ev = client.put(
        f"/api/v1/staff/complaints/{sens_cid}/execution/evidence/{uuid4()}",
        params={"role": "general"},
        headers={
            **urban_officer,
            "X-Evidence-Filename": "inspection_note.pdf",
            "Content-Type": "application/pdf",
        },
        content=b"%PDF-1.4\nConfidential field check\n%%EOF",
    )
    assert sens_ev.status_code == 200, sens_ev.text
    sens_rev = client.put(
        f"/api/v1/staff/complaints/{sens_cid}/execution/reviews/{uuid4()}",
        headers=urban_officer,
        json={"resolution_summary": "Patrol and lighting check completed."},
    )
    assert sens_rev.status_code == 200, sens_rev.text
    assert sens_rev.json()["decision"] is None
    assert sens_rev.json()["assessment"]["policy_decision"] == "supervisor_review_required"

    # 9 & 10. Authority Head branch isolation & Collector aggregate + redacted sensitive detail
    urban_overview = client.get("/api/v1/district/overview", headers=urban_head)
    assert urban_overview.status_code == 200, urban_overview.text
    assert urban_overview.json()["pending_supervisor_reviews"] >= 1
    assert urban_overview.json()["pending_sensitive_reviews"] >= 1
    # Rural Authority Head cannot open urban complaint and vice versa
    assert (
        client.get(f"/api/v1/district/complaints/{rural_cid}", headers=urban_head).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/district/complaints/{sens_cid}", headers=rural_head).status_code == 404
    )

    collector_overview = client.get("/api/v1/district/overview", headers=collector)
    assert collector_overview.status_code == 200
    assert collector_overview.json()["totals"]["total"] >= 2
    assert collector_overview.json()["pending_sensitive_reviews"] >= 1

    collector_sens = client.get(f"/api/v1/district/complaints/{sens_cid}", headers=collector)
    assert collector_sens.status_code == 200
    assert "Confidential harassment report" not in collector_sens.json()["description"]
    assert "redacted in oversight view" in collector_sens.json()["description"]

    # Revoking rural_officer removes operational access immediately
    revoke = client.post(
        f"/api/v1/hierarchy/assignments/{created_assignments['rural-officer-1']}/revoke",
        headers=sys_admin,
        json={"reason": "Transfer cycle rotation."},
    )
    assert revoke.status_code == 200
    assert (
        client.get(
            f"/api/v1/staff/complaints/{rural_cid}/execution", headers=rural_officer
        ).status_code
        == 403
    )

    # Confirm public completion photo DB record was persisted for the routine resolved case
    async def check_completion_photo_row(cid: str) -> bool:
        async with container.database_manager.session_scope() as (session, _):
            row = (
                await session.execute(
                    select(complaint_completion_photos_table.c.complaint_id)
                    .select_from(
                        complaint_completion_photos_table.join(
                            complaints_table,
                            complaints_table.c.id
                            == complaint_completion_photos_table.c.complaint_id,
                        )
                    )
                    .where(complaints_table.c.complaint_id == cid)
                )
            ).one_or_none()
            return row is not None

    assert portal.call(check_completion_photo_row, rural_cid) is True
