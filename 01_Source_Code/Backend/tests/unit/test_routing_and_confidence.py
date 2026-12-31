"""Regression tests: AI schema prompt, trusted confidence, and one routed department per case."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.ai.models import CategoryClassificationSuggestion, StructuredGrievanceExtraction
from app.ai.providers.openai_compatible import OpenAICompatibleAIProvider
from app.api.container import ServiceContainer
from app.core.config import Settings
from app.core.errors import AuthorizationError
from app.core.security import ActorContext, create_signed_token
from app.main import create_app
from app.master_data.official_dataset import convert_categories, convert_departments
from app.models.enums import (
    Channel,
    ComplaintStatus,
    Environment,
    Language,
    Role,
    UrgencyLevel,
)
from app.policy.models import PolicyEvaluationInput
from app.schemas.complaint import ComplaintCreateRequest
from app.schemas.master_data import MasterDataImportRequest
from app.services import complaint_workflow_service
from tests.conftest import FixedClock, make_test_container

pytestmark = pytest.mark.unit

DATA_DIR = Path(__file__).resolve().parents[3] / "Database" / "datasets" / "official"
SECRET = "routing-test-signing-secret-min-32-chars"
CITIZEN = "citizen-77001"
ADMIN = ActorContext(actor_id="ADM-1", role=Role.ADMIN)
ROADS_OFFICER = ActorContext(actor_id="OFF-R", role=Role.OFFICER, department_code="d001")
WATER_OFFICER = ActorContext(actor_id="OFF-W", role=Role.OFFICER, department_code="d002")


@pytest.fixture
async def container(fixed_clock: FixedClock) -> ServiceContainer:
    settings = Settings.for_testing(auth_signing_secret=SecretStr(SECRET))
    built = make_test_container(settings, clock=fixed_clock)

    def read(name: str) -> str:
        return (DATA_DIR / name).read_text(encoding="utf-8-sig")

    result = await built.master_data_service.validate_or_import(
        MasterDataImportRequest(
            departments_csv=convert_departments(read("department_directory.csv")),
            categories_csv=convert_categories(read("grievance_category_master.csv")),
            source_version="test",
            update_strategy="overwrite",
            dry_run=False,
        ),
        actor_id="test",
    )
    assert result.valid
    return built


def _headers(role: Role, actor_id: str, **claims: Any) -> dict[str, str]:
    token = create_signed_token(actor_id=actor_id, role=role, signing_secret=SECRET, **claims)
    return {"Authorization": f"Bearer {token}"}


def _citizen_headers(ref: str = CITIZEN) -> dict[str, str]:
    return _headers(Role.STUDENT, ref, channel="web", channel_user_ref=ref)


def _payload(category: str, *, ref: str = CITIZEN, **extra: Any) -> dict[str, Any]:
    return {
        "originating_channel": "web",
        "channel_user_ref": ref,
        "language": "en",
        "category_code": category,
        "description": "Big potholes on the main road near Loha market",
        "location": "Shivaji Nagar, Nanded",
        "urgency": "normal",
        "confirmed_by_submitter": True,
        **extra,
    }


async def _file(container: ServiceContainer, category: str, ref: str = CITIZEN) -> str:
    record = await container.complaint_service.create_complaint(
        ComplaintCreateRequest(
            originating_channel=Channel.WEB,
            channel_user_ref=ref,
            language=Language.EN,
            category_code=category,
            description="A problem that needs the department to act",
            location="Nanded",
            urgency=UrgencyLevel.NORMAL,
            confirmed_by_submitter=True,
        )
    )
    return record.complaint_id


@pytest.mark.parametrize(
    "schema", [StructuredGrievanceExtraction, CategoryClassificationSuggestion]
)
async def test_remote_ai_is_told_every_field_it_must_return(schema: type[Any]) -> None:
    sent: list[dict[str, Any]] = []
    reply = {"language": "en", "summary": "s", "description": "d"}

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        content = json.dumps(reply if schema is StructuredGrievanceExtraction else {})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    provider = OpenAICompatibleAIProvider(
        base_url="http://ai.test/v1",
        api_key="k",
        model_name="m",
        transport=httpx.MockTransport(respond),
    )
    await provider.generate_structured(
        task="extract",
        prompt_version="v",
        system_prompt="Base prompt.",
        input_payload={"message": "pothole"},
        output_schema=schema,
    )
    system = sent[0]["messages"][0]["content"]
    assert system.startswith("Base prompt.")
    assert "JSON" in system
    assert all(f'"{name}"' in system for name in schema.model_fields)


async def test_routine_case_resolves_on_citizen_confirmation_with_recorded_confidence(
    container: ServiceContainer,
) -> None:
    app = create_app(settings=container.settings, container=container)
    with TestClient(app) as client:

        def triage(ref: str = CITIZEN) -> dict[str, Any]:
            body = {
                "message": _payload("c001")["description"],
                "known_location": "Shivaji Nagar, Nanded",
                "clarification_count": 5,
            }
            res = client.post("/api/v1/ai/triage", headers=_citizen_headers(ref), json=body)
            assert res.status_code == 200, res.text
            assert res.json()["suggested_category_code"] == "c001"
            return dict(res.json()["policy_decision"])

        def needs_review(category: str, decision_id: str | None) -> tuple[str, bool]:
            res = client.post(
                "/api/v1/complaints",
                headers=_citizen_headers(),
                json=_payload(category, ai_decision_id=decision_id),
            )
            assert res.status_code == 201, res.text
            cid = str(res.json()["complaint_id"])
            stored = [
                d
                for d in container.policy_repository._decisions.values()  # type: ignore[attr-defined]
                if d.complaint_id == cid
            ]
            return cid, stored[0].requires_human_review

        own = triage()["decision_id"]
        cid, review = needs_review("c001", own)
        assert review is False

        # Anything the server cannot tie to this citizen and category goes to a person.
        assert needs_review("c001", None)[1] is True
        assert needs_review("c001", "not-a-uuid")[1] is True
        assert needs_review("c002", own)[1] is True
        assert needs_review("c001", triage("someone-else-88")["decision_id"])[1] is True
        assert needs_review("c017", own)[1] is True

        # A client cannot send a score of its own.
        forged = _payload("c001", classification_confidence=0.99)
        res = client.post("/api/v1/complaints", headers=_citizen_headers(), json=forged)
        assert res.status_code == 422

    workflow = container.complaint_workflow_service
    await workflow.propose_resolution(
        ROADS_OFFICER, complaint_id=cid, resolution_summary="Road repaired."
    )
    done = await workflow.citizen_confirm_resolution(
        ActorContext(actor_id=CITIZEN, role=Role.STUDENT, channel="web", channel_user_ref=CITIZEN),
        complaint_id=cid,
    )
    assert done.status == ComplaintStatus.RESOLVED


async def test_staff_evaluation_cannot_pose_as_ai_confidence(container: ServiceContainer) -> None:
    decision = await container.policy_service.evaluate(
        PolicyEvaluationInput(
            category_code="c001",
            classification_confidence=0.99,
            requested_by_actor_id="SUP-1",
            requested_by_component_id="ai_triage_orchestrator",
            protected_identity_ref=CITIZEN,
        )
    )
    score = await container.complaint_service._recorded_ai_confidence(
        ai_decision_id=str(decision.decision_id), channel_ref=CITIZEN, category_code="c001"
    )
    assert score is None


async def test_queue_finds_cases_behind_many_newer_ones_and_loads_history_once(
    container: ServiceContainer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(complaint_workflow_service, "_SCAN_BATCH_SIZE", 3)
    workflow = container.complaint_workflow_service
    water = [await _file(container, "c004", ref=f"w-{n}") for n in range(4)]
    for n in range(10):
        await _file(container, "c001", ref=f"r-{n}")
    await container.post_submission_workflow.run_due(limit=100)

    loads = 0
    original = container.prediction_repository.list_all_historical_cases

    async def counted(**kwargs: Any) -> Any:
        nonlocal loads
        loads += 1
        return await original(**kwargs)

    monkeypatch.setattr(container.prediction_repository, "list_all_historical_cases", counted)

    rows = await workflow.list_staff_complaints(WATER_OFFICER, limit=50)
    assert {row.record.complaint_id for row in rows} == set(water)
    assert loads == 1

    pages = [await workflow.list_staff_complaints(ADMIN, limit=5, offset=o) for o in (0, 5, 10)]
    ids = [row.record.complaint_id for page in pages for row in page]
    assert [len(page) for page in pages] == [5, 5, 4]
    assert len(set(ids)) == 14

    assert await workflow.list_staff_complaints(WATER_OFFICER, urgency="urgent") == ()
    assert (await workflow.get_dashboard_summary(WATER_OFFICER)).total_complaints == 4
    assert (await workflow.get_dashboard_summary(ADMIN)).total_complaints == 14


async def test_department_scope_covers_policy_endpoints(
    container: ServiceContainer, fixed_clock: FixedClock
) -> None:
    road_case = await _file(container, "c001")
    fixed_clock.advance(seconds=60)
    app = create_app(settings=container.settings, container=container)
    water = _headers(Role.SUPERVISOR, "SUP-W", department_code="d002")
    roads = _headers(Role.SUPERVISOR, "SUP-R", department_code="d001")
    body = {"complaint_id": road_case, "category_code": "c024"}
    with TestClient(app) as client:
        assert client.post("/api/v1/policy/evaluate", headers=water, json=body).status_code == 403
        assert client.post("/api/v1/policy/evaluate", headers=roads, json=body).status_code == 422
        own = client.post(
            "/api/v1/policy/evaluate",
            headers=roads,
            json={"complaint_id": road_case, "category_code": "c001"},
        )
        assert own.status_code == 200
        assert own.json()["category_code"] == "c001"
        url = f"/api/v1/policy/decisions/{own.json()['decision_id']}"
        assert client.get(url, headers=water).status_code == 403
        assert client.get(url, headers=roads).status_code == 200


async def test_second_policy_decision_does_not_move_the_case(
    container: ServiceContainer, fixed_clock: FixedClock
) -> None:
    cid = await _file(container, "c001")
    fixed_clock.advance(seconds=60)
    await container.policy_service.evaluate(
        PolicyEvaluationInput(complaint_id=cid, category_code="c004", requested_by_actor_id="ADM-1")
    )
    workflow = container.complaint_workflow_service
    await workflow.request_clarification(
        ROADS_OFFICER, complaint_id=cid, question="Which road is it?"
    )
    await container.post_submission_workflow.run_due(limit=100)
    event = next(
        e
        for e in container.realtime_broker._history
        if e.event_type == "complaint.clarification_requested"
    )
    context = await container.prediction_repository.get_complaint_policy_context(cid)
    assert event.department_code == "d001"
    assert context is not None and context.department_code == "d001"
    assert await workflow.list_staff_complaints(WATER_OFFICER) == ()

    # An administrator may look at a case, but never moves it.
    assert (await workflow.enforce_complaint_department_scope(ADMIN, cid)).complaint_id == cid
    with pytest.raises(AuthorizationError):
        await workflow.assign_complaint(ADMIN, complaint_id=cid, department_code="d002")
    assert await workflow.list_staff_complaints(WATER_OFFICER) == ()
    roads_supervisor = ActorContext(
        actor_id="SUP-ROADS", role=Role.SUPERVISOR, department_code="d001"
    )
    await workflow.assign_complaint(roads_supervisor, complaint_id=cid, department_code="d002")
    assert [r.record.complaint_id for r in await workflow.list_staff_complaints(WATER_OFFICER)] == [
        cid
    ]


async def test_department_access_without_a_posting_can_be_turned_off(
    container: ServiceContainer,
) -> None:
    cid = await _file(container, "c001")
    workflow = container.complaint_workflow_service
    assert (await workflow.enforce_complaint_department_scope(ROADS_OFFICER, cid)).complaint_id
    workflow._legacy_department_access = False
    with pytest.raises(AuthorizationError):
        await workflow.enforce_complaint_department_scope(ROADS_OFFICER, cid)
    assert await workflow.list_staff_complaints(ROADS_OFFICER) == ()


def test_department_access_without_a_posting_is_off_in_production() -> None:
    def allowed(environment: Environment, setting: bool | None = None) -> bool:
        # model_construct skips the other production checks, which this test is not about.
        return Settings.model_construct(
            environment=environment, legacy_department_access=setting
        ).allows_legacy_department_access

    assert not allowed(Environment.PRODUCTION)
    assert allowed(Environment.DEVELOPMENT)
    assert allowed(Environment.PRODUCTION, True)
    assert not allowed(Environment.DEVELOPMENT, False)


def test_the_browser_may_send_the_place_of_a_repair_photo(container: ServiceContainer) -> None:
    origin = "http://localhost:3000"
    sent = (
        "content-type,x-evidence-filename,x-device-latitude,x-device-longitude,"
        "x-device-accuracy-m,x-device-captured-at,x-location-source,x-location-consent,"
        "x-work-performed,x-completion-at"
    )
    settings = container.settings.model_copy(update={"cors_allowed_origins": [origin]})
    with TestClient(create_app(settings=settings, container=container)) as client:
        answer = client.options(
            "/api/v1/staff/complaints/HF-2026-AAAAAAAA/execution/evidence/1",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": sent,
            },
        )
    assert answer.status_code == 200, answer.text
    assert answer.headers["access-control-allow-origin"] == origin
