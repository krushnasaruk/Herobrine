"""Runtime policy activation against a disposable PostgreSQL database."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from httpx import Response

from app.models.enums import Role
from tests.integration.test_execution_review_postgres import _headers
from tests.integration.test_execution_review_postgres import execution_client as execution_client

_BUNDLES = "/api/v1/policy/bundles"


def synthetic_bundle(version: str, *, evidence_mode: str = "none") -> dict[str, str | bool]:
    """Model the organizer CSV headers with an isolated synthetic road category."""
    header = (
        "category_id,category,subcategory,responsible_department_id,responsible_department,"
        "default_assignee,sla_days,sensitive,identity_hiding,default_priority,"
        "auto_resolution_allowed,policy_note,required_fields"
    )
    row = "C001,Synthetic Roads,Potholes,D001,Synthetic Works,Duty Officer,4,False,False,HIGH,True,"
    row += "Synthetic policy,landmark"
    if version == "V3":
        header += ",evidence_mode"
        row += f"|access_blocked,{evidence_mode}"
    return {
        "version": version,
        "activate": True,
        "departments_csv": (
            "department_id,department_name,service_scope,jurisdiction_type,jurisdiction_mapping,"
            "contact_email_demo,contact_channel,mock_webhook_id,is_real_contact,notes\n"
            "D001,Synthetic Works,Road repair,District-wide,Demo,"
            "roads@example.invalid,Mock,MOCK-WEBHOOK-D001,False,Synthetic fixture\n"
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
    task = client.post(task_path, headers=admin, json=request)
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
    retried_task = client.post(task_path, headers=admin, json=request)
    assert retried_task.is_success, retried_task.text
    assert retried_task.json()["work_order_id"] == work_order_id
    assert [row["work_order_id"] for row in client.get(task_path, headers=admin).json()] == [
        work_order_id
    ]
