"""Exercise evidence and verification through the real PostgreSQL-backed API."""

import asyncio
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pgserver.postgres_server import get_server
from pydantic import SecretStr

from alembic import command
from app.core.config import Settings
from app.core.security import create_signed_token
from app.main import create_app
from app.models.enums import CanonicalRole, Role
from app.models.execution import MAX_EVIDENCE_BYTES

pytestmark = pytest.mark.integration

_BACKEND = Path(__file__).resolve().parents[2]
_TEST_SIGNING_SECRET = "local-execution-test-signing-secret"
_PDF = b"%PDF-1.4\nSynthetic field evidence\n%%EOF"


@pytest.fixture
def execution_client(tmp_path: Path) -> Iterator[TestClient]:
    server = get_server(str(tmp_path / "execution-postgres"))
    try:
        database_url = server.get_uri()
        config = Config(str(_BACKEND / "alembic.ini"))
        config.set_main_option("script_location", str(_BACKEND / "alembic"))
        config.set_main_option("sqlalchemy.url", database_url)
        asyncio.run(asyncio.to_thread(command.upgrade, config, "head"))
        settings = Settings.for_testing(
            persistence_backend="postgres",
            database_url=database_url,
            auth_signing_secret=SecretStr(_TEST_SIGNING_SECRET),
            ai_provider="mock",
            embedding_provider="mock",
        )
        with TestClient(create_app(settings=settings)) as client:
            yield client
    finally:
        server.cleanup()


def _headers(
    actor_id: str,
    role: Role | CanonicalRole,
    department_code: str | None = None,
) -> dict[str, str]:
    token = create_signed_token(
        actor_id=actor_id,
        role=role,
        signing_secret=_TEST_SIGNING_SECRET,
        department_code=department_code,
    )
    return {"Authorization": f"Bearer {token}"}


def test_evidence_review_cannot_skip_approval_or_citizen_confirmation(
    execution_client: TestClient,
) -> None:
    client = execution_client
    officer = _headers("officer-a", Role.OFFICER)
    reviewer = _headers("supervisor-b", Role.SUPERVISOR)
    self_reviewer = _headers("officer-a", Role.SUPERVISOR)
    outside_department = _headers("supervisor-c", CanonicalRole.LOCAL_SUPERVISOR, "d999")
    citizen = _headers("citizen-a", Role.STUDENT)

    created = client.post(
        "/api/v1/complaints",
        headers=citizen,
        json={
            "originating_channel": "web",
            "channel_user_ref": "citizen-a",
            "language": "en",
            "category_code": "hostel_dining",
            "description": "Synthetic report of a broken public water tap.",
            "location": "Demo neighbourhood",
            "urgency": "normal",
            "confirmed_by_submitter": True,
        },
    )
    assert created.status_code == 201, created.text
    complaint_id = created.json()["complaint_id"]
    complaint = f"/api/v1/complaints/{complaint_id}"
    execution = f"/api/v1/staff/complaints/{complaint_id}/execution"
    assigned = client.post(
        f"{complaint}/assign",
        headers=officer,
        json={"department_code": "d001", "officer_id": "officer-a", "reason": "Synthetic fixture."},
    )
    assert assigned.status_code == 200, assigned.text

    review_path = f"{execution}/reviews/{uuid4()}"
    proposal = {"resolution_summary": "The field team replaced the damaged public tap."}
    assert client.put(review_path, headers=officer, json=proposal).status_code == 409

    upload = f"{execution}/evidence/{uuid4()}"
    upload_headers = {
        **officer,
        "X-Evidence-Filename": "work-report.pdf",
        "Content-Type": "application/pdf",
    }
    assert client.put(upload, headers=upload_headers, content=b"not-a-pdf").status_code == 422
    oversize = _PDF + b"x" * MAX_EVIDENCE_BYTES
    assert client.put(upload, headers=upload_headers, content=oversize).status_code == 413
    stored = client.put(upload, headers=upload_headers, content=_PDF)
    assert stored.status_code == 200, stored.text
    assert client.put(upload, headers=upload_headers, content=_PDF).json() == stored.json()
    assert client.get(upload, headers=citizen).status_code == 403
    assert client.get(upload, headers=outside_department).status_code == 403
    downloaded = client.get(upload, headers=reviewer)
    assert downloaded.status_code == 200
    assert downloaded.content == _PDF
    assert downloaded.headers["content-disposition"].startswith("attachment;")
    assert downloaded.headers["cache-control"] == "private, no-store"

    assert (
        client.post(
            f"{complaint}/propose-resolution",
            headers=officer,
            json=proposal,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{complaint}/status",
            headers=officer,
            json={"status": "resolution_proposed", "reason": "Attempt a direct transition."},
        ).status_code
        == 409
    )

    submitted = client.put(review_path, headers=officer, json=proposal)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["evidence_ids"] == [stored.json()["evidence_id"]]
    queue = "/api/v1/staff/resolution-reviews"
    assert client.get(queue, headers=officer).status_code == 403
    assert client.get(queue, headers=outside_department).json()["items"] == []
    assert client.get(queue, headers=reviewer).json()["items"][0]["complaint_id"] == complaint_id
    assert client.put(review_path, headers=officer, json=proposal).json() == submitted.json()
    assert (
        client.put(
            f"{execution}/reviews/{uuid4()}",
            headers=officer,
            json=proposal,
        ).status_code
        == 409
    )
    confirmation_path = f"/api/v1/citizen/complaints/{complaint_id}/resolution/confirm"
    assert client.post(confirmation_path, headers=citizen).status_code == 409

    approval = {"decision": "approved", "remarks": "Verified the repair evidence."}
    decision = f"{review_path}/decision"
    assert client.put(decision, headers=officer, json=approval).status_code == 403
    assert client.put(decision, headers=self_reviewer, json=approval).status_code == 403
    assert client.put(decision, headers=outside_department, json=approval).status_code == 403
    changed = client.post(
        f"{complaint}/status",
        headers=officer,
        json={"status": "under_review", "reason": "The case changed during verification."},
    )
    assert changed.status_code == 200
    assert client.put(decision, headers=reviewer, json=approval).status_code == 409
    returned = client.put(
        decision,
        headers=reviewer,
        json={"decision": "changes_requested", "remarks": "Please describe the inspection result."},
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["decision"] == "changes_requested"
    assert client.put(decision, headers=reviewer, json=approval).status_code == 409

    second = f"{execution}/reviews/{uuid4()}"
    proposal["resolution_summary"] += " A follow-up inspection confirmed that the tap works."
    assert client.put(second, headers=officer, json=proposal).status_code == 200
    updated = client.put(f"{second}/decision", headers=reviewer, json=approval)
    assert updated.status_code == 200, updated.text
    assert updated.json()["decision"] == "approved"
    assert client.get(queue, headers=reviewer).json()["items"] == []
    assert (
        client.put(f"{second}/decision", headers=reviewer, json=approval).json() == updated.json()
    )

    detail = client.get(f"/api/v1/staff/complaints/{complaint_id}", headers=reviewer).json()
    assert detail["status"] == "resolution_proposed"
    assert detail["resolution_summary"] == proposal["resolution_summary"]
    actions = [entry["action"] for entry in detail["audit_entries"]]
    assert actions.count("resolution_review_approved") == 1
    assert actions.count("resolution_proposed") == 1
    final = client.post(confirmation_path, headers=citizen)
    assert final.status_code == 200, final.text
