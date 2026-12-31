"""Helpers and the end-to-end stories that both stores must satisfy for the agent workflow."""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from app.ai.orchestration.post_submission import PostSubmissionWorkflow
from app.api.container import ServiceContainer
from app.interfaces.work_orders import WebhookOutcome
from app.models.agent_jobs import AgentJobRecord
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, Channel, Language, UrgencyLevel
from app.policy.models import AI_TRIAGE_POLICY_COMPONENT_ID, PolicyEvaluationInput
from app.schemas.complaint import ComplaintCreateRequest

GARBAGE = "Garbage has not been collected near the market for one week."
WATER = "No drinking water supply in our lane for four days."


class ShiftedClock:
    """The container's clock, moved forward by hand."""

    def __init__(self, base: Any) -> None:
        self._base = base
        self.offset = timedelta()

    def now_utc(self) -> datetime:
        moment: datetime = self._base.now_utc()
        return moment + self.offset


class FlakyDispatcher:
    """Refuses a number of deliveries before accepting one."""

    def __init__(self, *, failures: int) -> None:
        self.failures = failures
        self.sent: list[str] = []

    async def send(
        self, *, endpoint_url: str, event_id: str, payload: Mapping[str, Any]
    ) -> WebhookOutcome:
        self.sent.append(event_id)
        if len(self.sent) <= self.failures:
            return WebhookOutcome(delivered=False, http_status=503, error_code="http_503")
        return WebhookOutcome(delivered=True, http_status=200)


async def submit(
    container: ServiceContainer,
    *,
    category: str = "c006",
    description: str = GARBAGE,
    location: str = "Vazirabad, Nanded",
    confidence: float | None = 0.95,
    user: str = "700100",
    key: str | None = None,
) -> ComplaintRecord:
    """Submit a confirmed complaint with the confidence our own intake recorded."""
    decision_id: str | None = None
    if confidence is not None:
        decision = await container.policy_service.evaluate(
            PolicyEvaluationInput(
                category_code=category,
                classification_confidence=confidence,
                requested_by_actor_type=ActorType.AI_SYSTEM,
                requested_by_component_id=AI_TRIAGE_POLICY_COMPONENT_ID,
                protected_identity_ref=user,
            )
        )
        decision_id = str(decision.decision_id)
    return await container.complaint_service.create_complaint(
        ComplaintCreateRequest(
            originating_channel=Channel.TELEGRAM,
            channel_user_ref=user,
            language=Language.EN,
            category_code=category,
            description=description,
            location=location,
            urgency=UrgencyLevel.NORMAL,
            confirmed_by_submitter=True,
            idempotency_key=key,
            ai_decision_id=decision_id,
        ),
        request_id="req-agent-test",
    )


async def job_of(container: ServiceContainer, complaint: ComplaintRecord) -> AgentJobRecord:
    """Return the complaint's only job."""
    jobs = await container.agent_job_repository.list_for_complaint(complaint.complaint_id)
    assert len(jobs) == 1
    return jobs[0]


async def actions_of(container: ServiceContainer, complaint: ComplaintRecord) -> list[str]:
    """Audited AI_SYSTEM actions of one complaint."""
    entries = await container.audit_sink.list_entries(complaint_id=complaint.complaint_id)
    return [e.action for e in entries if e.actor_type == ActorType.AI_SYSTEM]


def with_clock(container: ServiceContainer) -> tuple[PostSubmissionWorkflow, ShiftedClock]:
    """The container's workflow with a clock the test can move."""
    services = container.post_submission_workflow._services
    clock = ShiftedClock(container.clock)
    return PostSubmissionWorkflow(dataclasses.replace(services, clock=clock)), clock


async def run_agent_story(container: ServiceContainer) -> None:
    """Routine, repeated, distant and sensitive complaints, each processed exactly once."""
    first = await submit(container, category="c004", description=WATER, user="700201", key="w1")
    assert (
        await submit(container, category="c004", description=WATER, user="700201", key="w1")
        == first
    )
    assert (await job_of(container, first)).status == "pending"
    assert (await container.post_submission_workflow.run_due())["succeeded"] == 1

    job = await job_of(container, first)
    assert job.status == "succeeded"
    steps = job.checkpoint
    assert steps["duplicates"]["outcome"] == "unique"
    assert steps["prediction"]["is_forecast_not_fact"] is True
    assert steps["prediction"]["sla_deadline"].startswith(
        (first.created_at + timedelta(days=5)).date().isoformat()
    )
    assert steps["policy"]["outcome"] == "automation_permitted"
    assert steps["action"]["outcome"] == "executed"
    assert steps["action"]["delivery_mode"] == "simulated"
    orders = await container.work_order_service.list_work_orders(first.complaint_id)
    assert [(o.department_code, o.status) for o in orders] == [("d002", "dispatched")]
    deliveries = await container.work_order_service.list_deliveries(complaint_id=first.complaint_id)
    assert [(d.delivery_status, d.is_simulated, d.http_status) for d in deliveries] == [
        ("delivered", True, None)
    ]

    # Two repeats arrive together and one report comes from elsewhere.
    repeats = [
        await submit(container, category="c004", description=WATER, user=user)
        for user in ("700202", "700203")
    ]
    distant = await submit(
        container, category="c004", description=WATER, location="Kinwat, Gokunda", user="700204"
    )
    results = await asyncio.gather(
        *(container.post_submission_workflow.run_due() for _ in range(3))
    )
    assert sum(r["succeeded"] for r in results) == 3, results

    incidents = {
        c.complaint_id: await container.historical_repository.list_incidents_for_complaint(
            c.complaint_id
        )
        for c in (first, *repeats, distant)
    }
    assert incidents[distant.complaint_id] == ()
    shared = {i.incident_id for c in (first, *repeats) for i in incidents[c.complaint_id]}
    assert len(shared) == 1
    assert incidents[first.complaint_id][0].complaint_count == 3
    for repeat in repeats:
        # Each citizen keeps their own complaint. No second team is sent on its own, and an
        # officer confirms it is the same problem before the visit is dropped.
        kept = await container.complaint_repository.get_by_id(repeat.complaint_id)
        assert kept is not None
        assert kept.status == repeat.status
        steps = (await job_of(container, repeat)).checkpoint
        assert steps["action"]["code"] == "incident_work_order_exists"
        assert steps["review"]["requires_human_review"] is True
        assert not await container.work_order_service.list_work_orders(repeat.complaint_id)
    assert len(await container.work_order_service.list_work_orders(distant.complaint_id)) == 1
    linked = await container.audit_sink.list_entries(complaint_id=repeats[0].complaint_id)
    link_entry = next(e for e in linked if e.action == "incident_complaint_linked")
    assert link_entry.actor_type == ActorType.AI_SYSTEM
    # The reason is public, so it must not point at another citizen's complaint.
    assert "HF-" not in (link_entry.reason or "")

    # Two sensitive reports of the same thing: a person decides about everything.
    private = [
        await submit(
            container,
            category="c017",
            description="A man follows me home from work every evening.",
            user=user,
        )
        for user in ("700301", "700302")
    ]
    assert (await container.post_submission_workflow.run_due())["succeeded"] == 2
    for complaint in private:
        steps = (await job_of(container, complaint)).checkpoint
        assert steps["policy"]["block_code"] == "sensitive_requires_human"
        assert steps["review"]["requires_human_review"] is True
        assert "plan" not in steps
        assert "action" not in steps
        assert not await container.work_order_service.list_work_orders(complaint.complaint_id)
        assert not await container.historical_repository.list_incidents_for_complaint(
            complaint.complaint_id
        )

    # Every agent leaves a trace that is tied to the complaint and holds no narrative.
    events = await container.telemetry_repository.list_recent_events(
        complaint_id=first.complaint_id
    )
    agents = {e.input_summary.get("agent_id") for e in events} - {None}
    assert agents == {
        "duplicate_detection_agent",
        "predictive_intelligence_agent",
        "case_memory_rag_agent",
        "safety_policy_agent",
        "real_world_action_agent",
    }
    assert WATER not in str(events)
    assert {
        "duplicate_candidates_evaluated",
        "sla_prediction_generated",
        "agent_tool_executed",
        "agent_workflow_completed",
    } <= set(await actions_of(container, first))
