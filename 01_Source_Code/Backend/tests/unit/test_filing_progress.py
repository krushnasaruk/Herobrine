"""The page of complaints being filed, and when a complaint joins the officers' list."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.ai.prompts import EXTRACTION_PROMPT_TEMPLATE
from app.ai.providers.mock import MockAIModelProvider
from app.api.container import ServiceContainer
from app.core.config import Settings
from app.core.security import ActorContext, create_signed_token
from app.main import create_app
from app.models.enums import CanonicalRole, Role
from app.services.filing_progress import CHECK_WINDOW, FilingItem
from tests.agent_scenario import FlakyDispatcher, submit, with_clock
from tests.conftest import make_test_container
from tests.official_seed import seed_official

pytestmark = pytest.mark.unit

SECRET = "filing-test-signing-secret-min-32-chars"
ADMIN = ActorContext(actor_id="ADM-1", role=Role.ADMIN)
OFFICER = ActorContext(actor_id="OFF-1", role=Role.OFFICER, department_code="d003")


async def _container(**options: Any) -> ServiceContainer:
    container = make_test_container(
        Settings.for_testing(persistence_backend="memory", auth_signing_secret=SecretStr(SECRET)),
        **options,
    )
    await seed_official(container)
    return container


async def _filing(container: ServiceContainer) -> FilingItem:
    return (await container.complaint_workflow_service.list_filing(ADMIN)).items[0]


async def _officer_sees(container: ServiceContainer) -> int:
    return len(await container.complaint_workflow_service.list_staff_complaints(OFFICER))


async def test_complaint_joins_the_officer_list_when_its_six_checks_are_done(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()
    complaint = await submit(container)
    item = await _filing(container)
    assert (item.state, {s.state for s in item.steps}) == ("in_progress", {"waiting"})
    assert await _officer_sees(container) == 0

    seen: list[tuple[list[str], int]] = []
    retrieve = container.historical_retrieval_service.retrieve_evidence

    async def watched(*args: Any, **kwargs: Any) -> Any:
        current = await _filing(container)
        seen.append(([s.state for s in current.steps], await _officer_sees(container)))
        return await retrieve(*args, **kwargs)

    monkeypatch.setattr(container.historical_retrieval_service, "retrieve_evidence", watched)
    container.clock.advance(seconds=1)  # type: ignore[attr-defined]
    await container.post_submission_workflow.run_due()

    assert seen == [(["completed"] * 3 + ["in_progress", "waiting", "waiting"], 0)]
    item = await _filing(container)
    assert (item.state, [s.state for s in item.steps]) == ("completed", ["completed"] * 6)
    assert item.steps[-1].detail == "Created a work order for the department."
    assert await _officer_sees(container) == 1
    events = [e for e in container.realtime_broker._history if e.event_type == "complaint.checked"]
    assert [(e.complaint_id, e.department_code) for e in events] == [
        (complaint.complaint_id, "d003")
    ]


async def test_stopped_worker_cannot_hide_a_complaint() -> None:
    container = await _container()
    await submit(container)
    assert await _officer_sees(container) == 0
    container.clock.advance(seconds=CHECK_WINDOW.total_seconds() + 1)  # type: ignore[attr-defined]
    assert await _officer_sees(container) == 1


async def test_complaint_the_agents_give_up_on_reaches_the_officer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()
    await submit(container)

    async def crash(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("stopped")

    monkeypatch.setattr(container.historical_retrieval_service, "retrieve_evidence", crash)
    workflow, clock = with_clock(container)
    for _ in range(5):
        await workflow.run_due()
        clock.offset += timedelta(hours=1)
    item = await _filing(container)
    assert item.state == "needs_attention"
    assert [s.state for s in item.steps] == ["completed"] * 3 + ["failed", "not_run", "not_run"]
    assert await _officer_sees(container) == 1


async def test_agents_that_could_not_work_are_not_shown_as_successful() -> None:
    provider = MockAIModelProvider(fail_attempts=99, failure_mode="unavailable")
    container = await _container(ai_provider=provider)
    await submit(container, confidence=None)
    await container.post_submission_workflow.run_due()
    item = await _filing(container)
    assert item.state == "needs_attention"
    assert item.steps[0].state == "failed"

    container = await _container(webhook_dispatcher=FlakyDispatcher(failures=99))
    await submit(container)
    workflow, clock = with_clock(container)
    for _ in range(5):
        await workflow.run_due()
        clock.offset += timedelta(hours=1)
    item = await _filing(container)
    assert (item.state, item.steps[-1].state) == ("needs_attention", "failed")


async def test_sensitive_complaint_goes_to_an_officer_and_hides_its_place() -> None:
    container = await _container()
    await submit(container, category="c010", location="Vazirabad, Nanded")
    await container.post_submission_workflow.run_due()
    item = await _filing(container)
    assert (item.state, item.is_sensitive, item.location) == ("completed", True, None)
    assert item.steps[-1].detail == "Handed to an officer."


async def test_only_the_collector_and_the_administrator_open_the_page() -> None:
    container = await _container()
    with TestClient(create_app(settings=container.settings, container=container)) as client:
        assert client.get("/api/v1/staff/filing").status_code == 401
        codes = {}
        for role in ("officer", "supervisor", "admin"):
            token = create_signed_token(actor_id=role, role=Role(role), signing_secret=SECRET)
            headers = {"Authorization": f"Bearer {token}"}
            codes[role] = client.get("/api/v1/staff/filing", headers=headers)
        assert {r: c.status_code for r, c in codes.items()} == {
            "officer": 403,
            "supervisor": 403,
            "admin": 200,
        }
        agents = codes["admin"].json()["agents"]
    assert len(agents) == 6
    assert EXTRACTION_PROMPT_TEMPLATE in agents[0]["prompts"]
    # Rules, search and the trained model have no prompt, and the page must not invent one.
    assert [bool(a["prompts"]) for a in agents] == [True, False, False, False, False, True]


async def test_collector_without_a_posting_sees_no_complaint() -> None:
    container = await _container()
    await submit(container)
    collector = ActorContext(actor_id="COL-1", role=CanonicalRole.COLLECTOR)
    response = await container.complaint_workflow_service.list_filing(collector)
    assert response.items == ()
