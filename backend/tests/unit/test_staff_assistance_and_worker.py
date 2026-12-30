"""Officer drafts, webhook retries by staff, and the worker loop that runs agent jobs."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai.providers.mock import MockAIModelProvider
from app.ai.resolution_draft import ResolutionDraftService
from app.api.container import ServiceContainer
from app.core.config import Settings
from app.core.security import create_signed_token
from app.main import create_app
from app.models.enums import Role
from app.models.historical import HistoricalEvidencePackage
from app.worker import run_agent_jobs_until
from tests.agent_scenario import FlakyDispatcher, actions_of, job_of, submit
from tests.conftest import make_test_container
from tests.official_seed import seed_official

pytestmark = pytest.mark.unit

SECRET = "agent-workflow-test-secret-32-characters!"


class ScriptedModel(MockAIModelProvider):
    """Returns one fixed draft and remembers what it was given."""

    provider_name = "scripted"

    def __init__(self, notes: list[dict[str, Any]], **options: Any) -> None:
        super().__init__(**options)
        self.notes = notes
        self.payloads: list[str] = []

    def _build_resolution_payload(self, input_payload: Any) -> dict[str, Any]:
        self.payloads.append(str(input_payload))
        return {
            "proposed_summary": "Check the collection route and collect the waiting garbage.",
            "recommended_steps": ["Check the route."],
            "evidence_notes": self.notes,
        }


async def _with_history(**options: Any) -> ServiceContainer:
    container = make_test_container(
        Settings.for_testing(persistence_backend="memory", historical_rag_min_similarity=0.0),
        **options,
    )
    await seed_official(container, history=True)
    return container


async def _evidence(container: ServiceContainer, text: str) -> HistoricalEvidencePackage:
    return await container.historical_retrieval_service.retrieve_evidence(
        query_text=text, actor_id="test", category_code="c006"
    )


async def test_draft_keeps_only_statements_that_cite_a_retrieved_case() -> None:
    model = ScriptedModel([])
    container = await _with_history(ai_provider=model)
    complaint = await submit(container)
    evidence = await _evidence(container, complaint.description)
    known = evidence.results[0].historical_case_id
    model.notes = [
        {"text": "Collected after a route change.", "source_case_ids": [known]},
        {"text": "Always solved in one hour.", "source_case_ids": ["HIST-INVENTED"]},
        {"text": "Everyone is happy.", "source_case_ids": []},
    ]
    draft = await container.resolution_draft_service.draft(complaint, evidence, sensitive=False)
    assert draft.is_ai_generated
    assert [n.source_case_ids for n in draft.output.evidence_notes] == [(known,)]
    assert draft.unsupported_notes_removed == 2
    assert complaint.channel_user_ref not in model.payloads[0]


async def test_sensitive_or_offline_drafts_are_openly_a_template() -> None:
    model = ScriptedModel([])
    container = await _with_history(ai_provider=model)
    complaint = await submit(container)
    evidence = await _evidence(container, complaint.description)
    private = await container.resolution_draft_service.draft(complaint, evidence, sensitive=True)
    assert (private.is_ai_generated, private.model) == (False, "template")
    assert not model.payloads

    offline = ResolutionDraftService(
        provider=ScriptedModel([], fail_attempts=99, failure_mode="unavailable"),
        settings=container.settings,
    )
    draft = await offline.draft(complaint, evidence, sensitive=False)
    assert (draft.is_ai_generated, draft.fallback_code) == (False, "ai_provider_unavailable")


async def test_staff_see_failed_deliveries_and_retry_only_their_own() -> None:
    container = make_test_container(
        Settings.for_testing(persistence_backend="memory", auth_signing_secret=SECRET),
        webhook_dispatcher=FlakyDispatcher(failures=1),
        ai_provider=ScriptedModel([]),
    )
    await seed_official(container)
    complaint = await submit(container)
    with TestClient(create_app(settings=container.settings, container=container)) as client:

        def token(role: str, department: str | None = None) -> dict[str, str]:
            signed = create_signed_token(
                actor_id=f"staff-{role}",
                role=Role(role),
                signing_secret=SECRET,
                now=container.clock.now_utc(),
                department_code=department,
            )
            return {"Authorization": f"Bearer {signed}"}

        supervisor = token("supervisor")
        base = f"/api/v1/staff/complaints/{complaint.complaint_id}"
        order = client.post(
            f"{base}/work-orders",
            json={"title": "Collect garbage", "instructions": "Visit the market."},
            headers=supervisor,
        )
        assert order.status_code == 201
        assert order.json()["status"] == "created"
        [delivery] = client.get("/api/v1/staff/webhooks/deliveries", headers=supervisor).json()
        assert delivery["delivery_status"] == "failed"
        retry = f"/api/v1/staff/webhooks/deliveries/{delivery['delivery_id']}/retry"
        other = "d017" if delivery["department_code"] != "d017" else "d002"
        assert client.post(retry, headers=token("officer", other)).status_code == 403
        assert client.post(retry, headers=supervisor).json()["delivery_status"] == "delivered"
        [order_now] = client.get(f"{base}/work-orders", headers=supervisor).json()
        assert order_now["status"] == "dispatched"
        draft = client.post(f"{base}/ai-resolution-draft", headers=supervisor).json()
        assert draft["confidence"] is None
        assert draft["is_ai_generated"] is True


async def test_worker_runs_queued_jobs_and_survives_a_broken_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = make_test_container(Settings.for_testing(persistence_backend="memory"))
    await seed_official(container)
    complaint = await submit(container)
    claim = container.agent_job_repository.claim_next
    calls = 0

    async def broken_once(**kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("database restarted")
        return await claim(**kwargs)

    monkeypatch.setattr(container.agent_job_repository, "claim_next", broken_once)
    stop = asyncio.Event()
    worker = asyncio.create_task(run_agent_jobs_until(container, stop, poll_seconds=0.01))
    for _ in range(200):
        if (await job_of(container, complaint)).status == "succeeded":
            break
        await asyncio.sleep(0.01)
    stop.set()
    await asyncio.wait_for(worker, timeout=2)
    assert (await job_of(container, complaint)).status == "succeeded"
    assert "agent_workflow_completed" in await actions_of(container, complaint)
