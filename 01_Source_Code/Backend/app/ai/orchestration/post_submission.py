"""The LangGraph workflow that runs after a complaint has been saved.

    classification -> duplicates -> prediction -> evidence -> policy_gate -> plan_action -> act
                                                       \\-> human_review

It is driven by a durable job. Every finished step is stored in the job, so a restarted worker
continues where the last one stopped instead of repeating work.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal, TypedDict, cast

from langgraph.graph import END, START, StateGraph

from app.ai.action_planner import (
    CREATE_WORK_ORDER,
    REQUEST_HUMAN_REVIEW,
    SHARE_BETWEEN_DEPARTMENTS,
    ActionPlanner,
)
from app.ai.services.ai_triage_service import AITriageService
from app.ai.tools import ACTION_AGENT_ID, AgentToolRegistry, ToolResult, automation_block_code
from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.core.logging import APP_LOGGER_NAME
from app.core.security import redact_contact_details
from app.database.engine import TransactionManager
from app.historical.services.duplicate_detection_service import DuplicateDetectionService
from app.historical.services.incident_grouping import AutomaticIncidentGrouping
from app.historical.services.retrieval_service import HistoricalRetrievalService
from app.interfaces.agent_jobs import AgentJobLeaseLostError, AgentJobRepository
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.historical import HistoricalRepository
from app.interfaces.policy import PolicyRepository
from app.models.agent_jobs import AgentJobRecord
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, Role
from app.models.historical import DuplicateOutcome
from app.models.observability import SpanStatus, TelemetryEventRecord
from app.policy.models import (
    PolicyDecision,
    PolicyEvaluationInput,
    routed_department_code_for,
)
from app.prediction.services.prioritization_service import PrioritizationService
from app.prediction.services.recurrence_prediction_service import RecurrencePredictionService
from app.prediction.services.sla_prediction_service import SLAPredictionService
from app.realtime.broker import RealtimeEventBroker
from app.services.department_plan import DepartmentPlanService
from app.services.incident_proof_service import IncidentProofService
from app.services.observability_service import ObservabilityService
from app.services.policy_service import PolicyService
from app.services.work_order_service import WorkOrderService

_logger = logging.getLogger(f"{APP_LOGGER_NAME}.ai.post_submission")

WORKFLOW_COMPONENT_ID = "post_submission_workflow"
_LEASE = timedelta(minutes=10)
_FIRST_RETRY = timedelta(seconds=30)

StepResult = dict[str, Any]


class PostSubmissionState(TypedDict, total=False):
    """References and outcomes only: no complaint text, names or contact details."""

    run_id: str
    complaint_id: str
    channel: str
    attempt: int
    classification: StepResult
    duplicates: StepResult
    prediction: StepResult
    evidence: StepResult
    policy: StepResult
    plan: StepResult
    action: StepResult
    review: StepResult


class AgentStepError(AppError):
    """A step did not succeed and may be tried again later."""

    def __init__(self, code: str) -> None:
        super().__init__("An agent step did not complete.", code=code, status_code=503)


@dataclass(frozen=True, slots=True)
class PostSubmissionServices:
    """The existing services the workflow coordinates."""

    settings: Settings
    clock: Clock
    transaction_manager: TransactionManager
    jobs: AgentJobRepository
    complaint_repo: ComplaintRepository
    policy_repo: PolicyRepository
    historical_repo: HistoricalRepository
    policy_service: PolicyService
    triage_service: AITriageService
    duplicate_service: DuplicateDetectionService
    grouping: AutomaticIncidentGrouping
    sla_service: SLAPredictionService
    recurrence_service: RecurrencePredictionService
    prioritization_service: PrioritizationService
    retrieval_service: HistoricalRetrievalService
    work_order_service: WorkOrderService
    planner: ActionPlanner
    tools: AgentToolRegistry
    audit_sink: AuditSink
    observability: ObservabilityService
    proof_service: IncidentProofService | None = None
    realtime: RealtimeEventBroker | None = None
    department_plans: DepartmentPlanService | None = None


@dataclass(frozen=True, slots=True)
class _Step:
    """How one state key is produced and shown in the trace."""

    agent_id: str
    component_id: str
    component_type: str
    # Its effect and its checkpoint are saved together, or not at all.
    atomic: bool = False
    # Later steps can go on without it once all retries are used up.
    optional: bool = False
    # Never taken from an earlier attempt.
    always_run: bool = False


_STEPS: dict[str, _Step] = {
    "classification": _Step("conversational_intake_agent", "ai_provider", "llm_provider"),
    "duplicates": _Step(
        "duplicate_detection_agent", "duplicate_detection", "retrieval", atomic=True, optional=True
    ),
    "prediction": _Step(
        "predictive_intelligence_agent",
        "sla_prediction",
        "backend_service",
        atomic=True,
        optional=True,
    ),
    "evidence": _Step("case_memory_rag_agent", "historical_retrieval", "retrieval", optional=True),
    "policy": _Step(
        "safety_policy_agent", "deterministic_policy_engine", "policy_engine", always_run=True
    ),
    "plan": _Step(ACTION_AGENT_ID, "ai_provider", "llm_provider"),
    "action": _Step(ACTION_AGENT_ID, "agent_tool_registry", "backend_service"),
    "review": _Step(ACTION_AGENT_ID, "langgraph:human_review_check", "human_checkpoint"),
}


@dataclass(slots=True)
class _Run:
    """One attempt at one job."""

    services: PostSubmissionServices
    job: AgentJobRecord
    complaint: ComplaintRecord
    checkpoint: dict[str, Any] = field(default_factory=dict)

    @property
    def run_id(self) -> str:
        return f"post-{self.complaint.complaint_id}"

    @property
    def last_attempt(self) -> bool:
        return self.job.attempts >= self.job.max_attempts

    def _node(
        self, name: str, work: Callable[[PostSubmissionState], Awaitable[StepResult]]
    ) -> Callable[[PostSubmissionState], Awaitable[dict[str, Any]]]:
        step = _STEPS[name]
        svc = self.services

        async def execute(state: PostSubmissionState) -> dict[str, Any]:
            if name in self.checkpoint and not step.always_run:
                return {}
            started_at = svc.clock.now_utc()
            started = time.perf_counter()
            try:
                if step.atomic:
                    async with svc.transaction_manager.transaction():
                        result = await work(state)
                        await self._save(name, result)
                else:
                    result = await work(state)
                    await self._save(name, result)
            except AgentJobLeaseLostError:
                raise
            except Exception as exc:
                code = exc.code if isinstance(exc, AppError) else type(exc).__name__
                await self._trace(name, step, "failed", started_at, started, error_code=code)
                if not (step.optional and self.last_attempt and isinstance(exc, AppError)):
                    raise
                result = {"outcome": "unavailable", "error_code": code}
                await self._save(name, result)
                return {name: result}
            if result.get("outcome") == "not_needed":
                return {name: result}
            waiting = name == "review"
            await self._trace(
                name,
                step,
                "awaiting_human" if waiting else "completed",
                started_at,
                started,
                result=result,
            )
            return {name: result}

        return execute

    async def _save(self, name: str, result: StepResult) -> None:
        updated = {**self.checkpoint, name: result}
        await self.services.jobs.save_checkpoint(
            self.job, updated, now=self.services.clock.now_utc(), lease=_LEASE
        )
        self.checkpoint = updated

    async def _trace(
        self,
        name: str,
        step: _Step,
        status: SpanStatus,
        started_at: Any,
        started: float,
        *,
        result: StepResult | None = None,
        error_code: str | None = None,
    ) -> None:
        summary = dict(result or {})
        usage = summary.pop("usage", None) or {}
        now = self.services.clock.now_utc()
        span = TelemetryEventRecord(
            execution_id=self.run_id,
            correlation_id=self.job.correlation_id,
            complaint_id=self.complaint.complaint_id,
            span_id=f"{self.run_id}:{name}:{self.job.attempts}",
            component_id=step.component_id,
            component_type=step.component_type,
            event_type=f"agent_{name}",
            status=status,
            provider_name=summary.get("provider") or "internal",
            model_name=summary.get("model") or summary.get("model_version"),
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
            input_summary={"agent_id": step.agent_id, "attempt": self.job.attempts},
            output_summary=summary,
            error_code=error_code[:64] if error_code else None,
            started_at=started_at,
            completed_at=now,
            created_at=now,
        )
        try:
            await self.services.observability.record_spans([span])
        except Exception as exc:
            _logger.warning(
                "Agent trace could not be stored",
                extra={"context": {"error_type": type(exc).__name__}},
            )

    async def _latest_decisions(self) -> tuple[PolicyDecision, ...]:
        return await self.services.policy_repo.list_decisions_for_complaint(
            self.complaint.complaint_id, limit=200
        )

    # Agent 1 again, for a complaint that was saved without its reading (web form, manual entry)
    async def classification(self, state: PostSubmissionState) -> StepResult:
        """Read the confirmed text; only agreement with the citizen's own choice gives a score."""
        svc = self.services
        decisions = await self._latest_decisions()
        if (
            not decisions
            or decisions[-1].confidence_input is not None
            or decisions[-1].sensitive
            or self.complaint.ai_summary is not None
            or not svc.settings.is_ai_triage_active
        ):
            return {"outcome": "not_needed"}
        # The same words for the same place were read before; a person decides, not the model.
        reference = await svc.duplicate_service.exact_incident_match(self.complaint)
        if reference is not None:
            return {
                "outcome": "same_as_open_incident",
                "incident_reference": reference,
                "llm_triage_avoided": True,
            }
        triage = await svc.triage_service.run_triage(
            message=self.complaint.description,
            actor_id="ai_system:conversational_intake_agent",
            language_hint=self.complaint.language,
            known_location=self.complaint.location,
            clarification_count=svc.settings.ai_max_clarifications,  # nobody is there to ask
            draft_ref=self.complaint.complaint_id,
            protected_identity_ref=self.complaint.channel_user_ref,
            include_historical_evidence=False,
            request_id=self.job.correlation_id,
        )
        suggested = triage.classification.category_code if triage.classification else None
        confidence = (
            triage.policy_decision.confidence_input
            if triage.policy_decision is not None and suggested == self.complaint.category_code
            else None
        )
        if triage.extraction is not None:
            await svc.complaint_repo.set_ai_summary(
                complaint_id=self.complaint.complaint_id,
                summary=redact_contact_details(triage.extraction.summary),
            )
        if triage.extraction is None:
            outcome = "unavailable"
        elif suggested != self.complaint.category_code:
            outcome = "different_category"
        else:
            outcome = "agreed" if confidence is not None else "uncertain"
        return {
            "outcome": outcome,
            "suggested_category": suggested,
            "confidence": confidence,
            "error_code": triage.error_code,
            "provider": triage.provider,
            "model": triage.model,
            "prompt_version": triage.prompt_version,
            "usage": triage.token_usage.model_dump(),
        }

    # Agent 4: duplicate detection and grouping
    async def duplicates(self, state: PostSubmissionState) -> StepResult:
        svc = self.services
        if not svc.settings.duplicate_detection_enabled:
            return {"outcome": "disabled", "needs_review": False}
        decisions = await self._latest_decisions()
        sensitive = not decisions or decisions[0].sensitive
        check = await svc.duplicate_service.evaluate_complaint_duplicates(
            self.complaint.complaint_id,
            actor_id="ai_system:duplicate_detection_agent",
            request_id=self.job.correlation_id,
        )
        grouped = await svc.grouping.apply(
            self.complaint,
            check.candidates,
            automatic=not sensitive,
            request_id=self.job.correlation_id,
        )
        matches = [
            c
            for c in check.candidates
            if c.outcome in {DuplicateOutcome.LIKELY_DUPLICATE, DuplicateOutcome.RELATED_INCIDENT}
        ]
        return {
            "outcome": grouped.outcome,
            "needs_review": grouped.outcome == "needs_review",
            "review_reason": grouped.review_reason,
            "incident_id": str(grouped.incident_id) if grouped.incident_id else None,
            "matches": [
                {
                    "complaint_id": c.candidate_complaint_id,
                    "classification": c.outcome.value,
                    "score": c.candidate_score,
                    "signals": c.signals.model_dump(mode="json"),
                }
                for c in matches[:5]
            ],
            "candidates_checked": len(check.candidates),
        }

    # Agent 5: predictive intelligence
    async def prediction(self, state: PostSubmissionState) -> StepResult:
        svc = self.services
        forecast = await svc.sla_service.predict_for_complaint(
            self.complaint.complaint_id,
            actor_id="ai_system:predictive_intelligence_agent",
            persist=True,
            request_id=self.job.correlation_id,
        )
        recommendations = await svc.prioritization_service.refresh_for_complaint(
            self.complaint, request_id=self.job.correlation_id
        )
        deadline = (
            self.complaint.created_at + timedelta(days=forecast.sla_target_days)
            if forecast.sla_target_days is not None
            else None
        )
        result: StepResult = {
            "outcome": forecast.prediction_status.value,
            "prediction_id": str(forecast.id),
            "model_version": forecast.model_version,
            "is_forecast_not_fact": True,
            "is_experimental": forecast.is_experimental,
            "sla_deadline": deadline.isoformat() if deadline else None,
            "breach_probability": forecast.sla_breach_probability,
            "predicted_resolution_days": forecast.predicted_resolution_days,
            "risk_level": forecast.risk_level.value,
            "already_overdue": forecast.is_already_overdue,
            "limited_reason": forecast.insufficient_data_reason,
            "predicted_at": forecast.prediction_timestamp.isoformat(),
            "recommendation_ids": [str(r.recommendation_id) for r in recommendations],
        }
        incidents = await svc.historical_repo.list_incidents_for_complaint(
            self.complaint.complaint_id
        )
        if incidents:
            risk = await svc.recurrence_service.evaluate_incident_risk(incidents[0].incident_id)
            result["recurrence"] = {
                "incident_id": str(incidents[0].incident_id),
                "risk": risk.recurrence_risk.value,
                "spike_detected": risk.spike_detected,
            }
        return result

    # Agent 3: case memory (plus background verification of any attached citizen proofs)
    async def evidence(self, state: PostSubmissionState) -> StepResult:
        decisions = await self._latest_decisions()
        proof_stats = {"checked": 0, "updated": 0}
        if self.services.proof_service is not None:
            proof_stats = await self.services.proof_service.redecode_complaint_proofs_background(
                self.complaint.complaint_id,
                request_id=self.job.correlation_id,
            )
        package = await self.services.retrieval_service.retrieve_evidence(
            query_text=self.complaint.description,
            actor_id="ai_system:case_memory_rag_agent",
            category_code=self.complaint.category_code,
            locality=self.complaint.location,
            complaint_id=self.complaint.complaint_id,
            sensitive_mode=not decisions or decisions[0].sensitive,
            request_id=self.job.correlation_id,
        )
        return {
            "outcome": "found" if package.results else "no_similar_cases",
            "source_case_ids": [hit.historical_case_id for hit in package.results],
            "query_id": str(package.query_id),
            "model": package.embedding_model,
            "proofs_checked": proof_stats["checked"],
            "proofs_redecoded": proof_stats["updated"],
        }

    # Agent 2: the deterministic gate, evaluated again on every attempt
    async def policy(self, state: PostSubmissionState) -> StepResult:
        svc = self.services
        earlier = await self._latest_decisions()
        if not earlier:
            raise AgentStepError("policy_unavailable")
        intake = earlier[-1]
        decision = await svc.policy_service.evaluate(
            PolicyEvaluationInput(
                complaint_id=self.complaint.complaint_id,
                category_code=self.complaint.category_code,
                subcategory_code=intake.subcategory_code,
                jurisdiction=intake.jurisdiction,
                taluka=intake.taluka,
                # What our own intake recorded, or else our own reading of the saved text.
                classification_confidence=(
                    intake.confidence_input
                    if intake.confidence_input is not None
                    else state.get("classification", {}).get("confidence")
                ),
                requested_by_actor_id="ai_system:safety_policy_agent",
                requested_by_actor_type=ActorType.AI_SYSTEM,
                requested_by_component_id=WORKFLOW_COMPONENT_ID,
                protected_identity_ref=self.complaint.channel_user_ref,
            ),
            request_id=self.job.correlation_id,
        )
        fresh = await svc.complaint_repo.get_by_id(self.complaint.complaint_id)
        block = automation_block_code(fresh or self.complaint, (decision, *earlier))
        duplicates = state.get("duplicates", {})
        if block is None and not svc.settings.agent_actions_enabled:
            block = "agent_actions_disabled"
        if block is None and duplicates.get("outcome") == "unavailable":
            block = "duplicate_check_unavailable"
        if block is None and duplicates.get("needs_review"):
            block = str(duplicates.get("review_reason") or "possible_duplicate")
        return {
            "outcome": "automation_permitted" if block is None else "human_review",
            "block_code": block,
            "decision_id": str(decision.decision_id),
            "policy_version": decision.policy_version,
            "requires_human_review": block is not None,
            "sensitive": decision.sensitive,
            "confidence": decision.confidence_input,
            "reason_codes": [r.split(":", 1)[0] for r in decision.decision_reasons],
        }

    # Agent 6: propose, then act through the registry
    async def plan(self, state: PostSubmissionState) -> StepResult:
        covered = await self._order_for_same_incident(state)
        if covered is not None:
            return {"outcome": "covered_by_incident", "work_order_ref": covered}
        plan = await self.services.planner.propose(self.complaint)
        if plan.tool == CREATE_WORK_ORDER:
            shared = await self._shared_plan()
            if shared is not None:
                return {**shared, "provider": plan.provider, "model": plan.model}
        return {
            "outcome": plan.source,
            "tool": plan.tool,
            "arguments": plan.arguments,
            "provider": plan.provider,
            "model": plan.model,
            "prompt_version": plan.prompt_version,
            "fallback_code": plan.fallback_code,
            "usage": plan.usage.model_dump(),
        }

    async def _shared_plan(self) -> StepResult | None:
        """Return the linked tasks when the citizen named problems of several departments."""
        plans = self.services.department_plans
        if plans is None or not plans.available:
            return None
        parts = await plans.suggest(self.complaint)
        draft = await plans.build(self.complaint, parts)
        if not draft.shared and not draft.protected:
            return None
        return {
            "outcome": "shared_between_departments",
            "tool": SHARE_BETWEEN_DEPARTMENTS,
            "arguments": {
                "parts": [part.model_dump(mode="json", exclude={"quote"}) for part in parts]
            },
        }

    async def _order_for_same_incident(self, state: PostSubmissionState) -> str | None:
        """A field team is not sent twice, but an officer confirms it is the same problem."""
        svc = self.services
        for incident in await svc.historical_repo.list_incidents_for_complaint(
            self.complaint.complaint_id
        ):
            for link, _ in await svc.historical_repo.list_incident_complaints(incident.incident_id):
                if link.complaint_id == self.complaint.complaint_id:
                    continue
                for order in await svc.work_order_service.list_work_orders(link.complaint_id):
                    if order.status in {"dispatched", "in_progress"}:
                        return order.work_order_ref
        return None

    async def act(self, state: PostSubmissionState) -> StepResult:
        plan = state.get("plan", {})
        if plan.get("outcome") == "covered_by_incident":
            return {
                "outcome": "needs_confirmation",
                "code": "incident_work_order_exists",
                "work_order_ref": plan.get("work_order_ref"),
            }
        result = await self.services.tools.execute(
            agent_id=ACTION_AGENT_ID,
            complaint_id=self.complaint.complaint_id,
            tool_name=str(plan.get("tool", "")),
            arguments=dict(plan.get("arguments") or {}),
            request_id=self.job.correlation_id,
        )
        if result.status == "failed" and not self.last_attempt:
            raise AgentStepError(result.code or "tool_failed")
        return self._tool_summary(result)

    @staticmethod
    def _tool_summary(result: ToolResult) -> StepResult:
        return {
            "outcome": result.status,
            "tool": result.tool,
            "code": result.code,
            "idempotency_key": result.idempotency_key,
            **result.references,
        }

    async def review(self, state: PostSubmissionState) -> StepResult:
        action = state.get("action", {})
        reason = str(
            state.get("policy", {}).get("block_code")
            or action.get("code")
            or "human_review_required"
        )
        result = await self.services.tools.execute(
            agent_id=ACTION_AGENT_ID,
            complaint_id=self.complaint.complaint_id,
            tool_name=REQUEST_HUMAN_REVIEW,
            arguments={"reason": f"Automatic processing stopped: {reason.replace('_', ' ')}."},
            request_id=self.job.correlation_id,
        )
        if result.status in {"failed", "rejected"}:
            raise AgentStepError(result.code or "human_review_not_recorded")
        return {**self._tool_summary(result), "reason_code": reason, "requires_human_review": True}

    @staticmethod
    def _after_policy(state: PostSubmissionState) -> Literal["plan_action", "human_review"]:
        blocked = state.get("policy", {}).get("outcome") != "automation_permitted"
        return "human_review" if blocked else "plan_action"

    @staticmethod
    def _after_action(state: PostSubmissionState) -> Literal["human_review", "done"]:
        action = state.get("action", {})
        handled = action.get("outcome") in {"executed", "already_done"} and action.get("tool") in {
            CREATE_WORK_ORDER,
            SHARE_BETWEEN_DEPARTMENTS,
            REQUEST_HUMAN_REVIEW,
        }
        return "done" if handled else "human_review"

    def graph(self) -> Any:
        """Compile the workflow for this attempt."""
        builder: StateGraph[PostSubmissionState] = StateGraph(PostSubmissionState)
        nodes = {
            "read_complaint": self._node("classification", self.classification),
            "detect_duplicates": self._node("duplicates", self.duplicates),
            "predict_sla": self._node("prediction", self.prediction),
            "find_evidence": self._node("evidence", self.evidence),
            "policy_gate": self._node("policy", self.policy),
            "plan_action": self._node("plan", self.plan),
            "execute_action": self._node("action", self.act),
            "human_review": self._node("review", self.review),
        }
        for name, node in nodes.items():
            builder.add_node(name, cast(Any, node))
        builder.add_edge(START, "read_complaint")
        builder.add_edge("read_complaint", "detect_duplicates")
        builder.add_edge("detect_duplicates", "predict_sla")
        builder.add_edge("predict_sla", "find_evidence")
        builder.add_edge("find_evidence", "policy_gate")
        builder.add_conditional_edges(
            "policy_gate",
            self._after_policy,
            {"plan_action": "plan_action", "human_review": "human_review"},
        )
        builder.add_edge("plan_action", "execute_action")
        builder.add_conditional_edges(
            "execute_action", self._after_action, {"human_review": "human_review", "done": END}
        )
        builder.add_edge("human_review", END)
        return builder.compile()


class PostSubmissionWorkflow:
    """Claims due jobs and runs the workflow for each."""

    def __init__(self, services: PostSubmissionServices) -> None:
        self._services = services

    async def run_due(self, *, limit: int = 20) -> dict[str, int]:
        """Run jobs until none is due or the limit is reached."""
        counts = {"succeeded": 0, "retrying": 0, "failed": 0, "lost": 0}
        for _ in range(limit):
            outcome = await self.run_next()
            if outcome is None:
                break
            counts[outcome] += 1
        return counts

    async def run_next(self) -> Literal["succeeded", "retrying", "failed", "lost"] | None:
        """Run one due job; returns None when the queue has nothing to do."""
        svc = self._services
        job = await svc.jobs.claim_next(now=svc.clock.now_utc(), lease=_LEASE)
        if job is None:
            return None
        try:
            if job.attempts > job.max_attempts:
                # Its previous holders all died before they could report anything.
                await self._give_up(job, "worker_stopped_repeatedly")
                return "failed"
            state = await self._run(job)
            await svc.jobs.finish(job, now=svc.clock.now_utc())
            await self._audit(job, "agent_workflow_completed", self._summary(state))
            await self._announce(job)
            return "succeeded"
        except AgentJobLeaseLostError:
            _logger.warning(
                "Agent job continued on another worker",
                extra={"context": {"complaint_id": job.complaint_id}},
            )
            return "lost"
        except Exception as exc:
            code = exc.code if isinstance(exc, AppError) else type(exc).__name__
            _logger.warning(
                "Agent job attempt failed",
                extra={
                    "context": {
                        "complaint_id": job.complaint_id,
                        "attempt": job.attempts,
                        "code": code,
                    }
                },
            )
            if job.attempts >= job.max_attempts:
                await self._give_up(job, code)
                return "failed"
            now = svc.clock.now_utc()
            await svc.jobs.release(
                job,
                error_code=code,
                retry_at=now + _FIRST_RETRY * 2 ** (job.attempts - 1),
                now=now,
            )
            return "retrying"

    async def _run(self, job: AgentJobRecord) -> PostSubmissionState:
        complaint = await self._services.complaint_repo.get_by_id(job.complaint_id)
        if complaint is None:
            raise NotFoundError("The complaint of this job no longer exists.")
        run = _Run(self._services, job, complaint, checkpoint=dict(job.checkpoint))
        initial: dict[str, Any] = {
            **run.checkpoint,
            "run_id": run.run_id,
            "complaint_id": complaint.complaint_id,
            "channel": complaint.originating_channel.value,
            "attempt": job.attempts,
        }
        state: PostSubmissionState = await run.graph().ainvoke(initial)
        return state

    async def _give_up(self, job: AgentJobRecord, code: str) -> None:
        """Hand a complaint the agents could not finish to a person."""
        svc = self._services
        async with svc.transaction_manager.transaction():
            await svc.prioritization_service.request_human_follow_up(
                job.complaint_id,
                reason="Automatic processing could not be completed; please handle this case.",
                department_code=None,
                request_id=job.correlation_id,
            )
            await self._audit(job, "agent_workflow_failed", {"error_code": code})
            await svc.jobs.release(job, error_code=code, retry_at=None, now=svc.clock.now_utc())
        await self._announce(job)

    async def _announce(self, job: AgentJobRecord) -> None:
        """Open staff lists reload now, because the complaint has just joined them."""
        svc = self._services
        if svc.realtime is None:
            return
        try:
            complaint = await svc.complaint_repo.get_by_id(job.complaint_id)
            if complaint is None:
                return
            department = routed_department_code_for(
                complaint, await svc.policy_repo.list_decisions_for_complaint(job.complaint_id)
            )
            await svc.realtime.publish(
                event_type="complaint.checked",
                complaint_id=job.complaint_id,
                department_code=department,
                # Without a department an officer may not be allowed to know about the case.
                target_roles=(
                    (Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)
                    if department
                    else (Role.SUPERVISOR, Role.ADMIN)
                ),
                payload={"complaint_id": job.complaint_id},
            )
        except Exception as exc:
            _logger.warning(
                "Staff lists were not told that a complaint is checked",
                extra={"context": {"error_type": type(exc).__name__}},
            )

    @staticmethod
    def _summary(state: PostSubmissionState) -> dict[str, Any]:
        steps = {name: dict(state[name]) for name in _STEPS if name in state}  # type: ignore[literal-required]
        return {
            "outcomes": {name: step.get("outcome") for name, step in steps.items()},
            "incident_id": steps.get("duplicates", {}).get("incident_id"),
            "prediction_id": steps.get("prediction", {}).get("prediction_id"),
            "policy_decision_id": steps.get("policy", {}).get("decision_id"),
            "work_order_ref": steps.get("action", {}).get("work_order_ref"),
            "review_reason": steps.get("review", {}).get("reason_code"),
        }

    async def _audit(self, job: AgentJobRecord, action: str, details: dict[str, Any]) -> None:
        await self._services.audit_sink.record(
            AuditEntry(
                complaint_id=job.complaint_id,
                actor_type=ActorType.AI_SYSTEM,
                actor_id=f"ai_system:{WORKFLOW_COMPONENT_ID}",
                component_id=WORKFLOW_COMPONENT_ID,
                action=action,
                timestamp=self._services.clock.now_utc(),
                reason=(
                    "The post-submission agents finished this complaint."
                    if action == "agent_workflow_completed"
                    else "The post-submission agents could not finish; a person must take over."
                ),
                request_id=job.correlation_id,
                metadata={"run_id": f"post-{job.complaint_id}", "attempt": job.attempts, **details},
            )
        )
