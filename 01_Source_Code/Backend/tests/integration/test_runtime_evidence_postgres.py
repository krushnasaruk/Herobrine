"""Live policy changes cannot carry an earlier evidence approval into closure."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.models.enums import Role
from tests.geotag import geotag
from tests.integration.test_execution_review_postgres import _PDF, _headers
from tests.integration.test_execution_review_postgres import execution_client as execution_client
from tests.integration.test_runtime_policy_postgres import synthetic_bundle
from tests.unit.test_photo_checks import _jpeg, _scene


@pytest.mark.parametrize("mode", ["before_after", "officer_note"])
def test_policy_change_requires_fresh_evidence_review(
    execution_client: TestClient, mode: str
) -> None:
    client = execution_client
    admin = _headers("evidence-policy-admin", Role.ADMIN)
    officer = _headers("evidence-policy-officer", Role.OFFICER)
    supervisor = _headers("evidence-policy-supervisor", Role.SUPERVISOR)
    citizen = _headers("evidence-policy-citizen", Role.STUDENT)
    bundle_path = "/api/v1/policy/bundles"
    v2 = client.post(bundle_path, headers=admin, json=synthetic_bundle("V2"))
    assert v2.is_success, v2.text
    payload = {
        "originating_channel": "web",
        "channel_user_ref": "evidence-policy-citizen",
        "category_code": "c001",
        "language": "en",
        "description": "Synthetic report of a pothole beside a public path.",
        "location": "Demo ward",
        "urgency": "normal",
        "confirmed_by_submitter": True,
    }
    proposal = {"resolution_summary": "The road crew repaired the damaged path."}
    approve = {"decision": "approved", "remarks": "Reviewed the field evidence."}
    reopen = {"status": "under_review", "reason": "Obtain an active-policy evidence review."}

    def old_review() -> tuple[str, str, str]:
        created = client.post("/api/v1/complaints", headers=citizen, json=payload)
        assert created.status_code == 201, created.text
        cid = created.json()["complaint_id"]
        status = f"/api/v1/complaints/{cid}/status"
        began = client.post(status, headers=officer, json=reopen)
        assert began.is_success, began.text
        workspace = f"/api/v1/staff/complaints/{cid}/execution"
        uploaded = client.put(
            f"{workspace}/evidence/{uuid4()}",
            headers={
                **officer,
                "X-Evidence-Filename": "old-report.pdf",
                "Content-Type": "application/pdf",
            },
            content=_PDF,
        )
        assert uploaded.is_success, uploaded.text
        review = f"{workspace}/reviews/{uuid4()}"
        submitted = client.put(review, headers=officer, json=proposal)
        assert submitted.is_success, submitted.text
        assert submitted.json()["policy_version"] == "V2"
        return cid, workspace, review

    cid, workspace, stale_approved = old_review()
    decision = client.put(f"{stale_approved}/decision", headers=supervisor, json=approve)
    assert decision.is_success, decision.text
    _, _, stale_pending = old_review()

    v3 = client.post(bundle_path, headers=admin, json=synthetic_bundle("V3", evidence_mode=mode))
    assert v3.is_success, v3.text
    assert v3.json()["reconciled_cases"] == 2
    stale_decision = client.put(f"{stale_pending}/decision", headers=supervisor, json=approve)
    assert stale_decision.status_code == 409
    rejected = client.put(
        f"{stale_pending}/decision",
        headers=supervisor,
        json={"decision": "changes_requested", "remarks": "Review under the active policy."},
    )
    assert rejected.is_success, rejected.text

    confirmation = f"/api/v1/citizen/complaints/{cid}/resolution/confirm"
    refused = client.post(confirmation, headers=citizen)
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "resolution_review_required"

    status_path = f"/api/v1/complaints/{cid}/status"
    reopened = client.post(status_path, headers=officer, json=reopen)
    assert reopened.is_success, reopened.text
    review = f"{workspace}/reviews/{uuid4()}"
    missing = client.put(review, headers=officer, json=proposal)
    assert missing.status_code == 422, missing.text
    roles = ["repair_before", "repair_after"] if mode == "before_after" else ["officer_note"]
    assert missing.json()["details"]["missing"] == roles

    for index, role in enumerate(roles):
        if role == "officer_note":
            filename, content_type, data = "officer-note.pdf", "application/pdf", _PDF
        else:
            scene = _scene(31, repaired=index == 1)
            filename, content_type, data = f"{role}.jpg", "image/jpeg", _jpeg(scene)
        uploaded = client.put(
            f"{workspace}/evidence/{uuid4()}",
            params={"role": role},
            headers={
                **officer,
                # Only the photo of the repair says where it was taken, so a person must compare.
                **(geotag() if role == "repair_after" else {}),
                "X-Evidence-Filename": filename,
                "Content-Type": content_type,
            },
            content=data,
        )
        assert uploaded.is_success, uploaded.text

    fresh = client.put(review, headers=officer, json=proposal)
    assert fresh.is_success, fresh.text
    assert fresh.json()["policy_version"] == "V3"
    assert fresh.json()["assessment"]["missing"] == []
    assert client.put(f"{review}/decision", headers=officer, json=approve).status_code == 403
    approved = client.put(f"{review}/decision", headers=supervisor, json=approve)
    assert approved.is_success, approved.text
    confirmed = client.post(confirmation, headers=citizen)
    assert confirmed.is_success, confirmed.text
    closed = client.post(
        status_path,
        headers=supervisor,
        json={"status": "closed", "reason": "Citizen and supervisor verified this repair."},
    )
    assert closed.is_success, closed.text
    assert closed.json()["status"] == "closed"
