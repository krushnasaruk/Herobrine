"""Typed contracts for TakrarSetu's six runtime agentic capabilities.

These contracts document and validate the existing application architecture
where LLM-enabled capabilities share a single AIModelProvider instance
(Gemini in the current setup) while deterministic policy, pgvector RAG, duplicate
scoring, and XGBoost predictions remain authoritative.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, field_serializer

from app.ai.action_planner import (
    CREATE_WORK_ORDER,
    REQUEST_HUMAN_REVIEW,
    SHARE_BETWEEN_DEPARTMENTS,
    ActionProposal,
)
from app.ai.models import AITriageResult
from app.ai.tools import ToolResult
from app.core.config import Settings
from app.models.historical import HistoricalEvidencePackage
from app.models.prediction import SLAPredictionRecord
from app.policy.models import PolicyDecision, PolicyEvaluationInput
from app.schemas.historical import DuplicateCheckResponse


class CitizenMessageInput(BaseModel):
    """One citizen turn from Telegram, the web chat or a real transcript."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    channel: str
    conversation_ref: str
    text: str
    language_hint: str | None = None
    known_location: str | None = None


class SavedComplaintInput(BaseModel):
    """Reference to a stored complaint; the agent reads the record from the backend."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    complaint_id: str
    correlation_id: str | None = None
    attempt: int = 1


class RuntimeAgentContract(BaseModel):
    """Formal contract describing one runtime grievance-processing capability."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    agent_id: Literal[
        "conversational_intake_agent",
        "safety_policy_agent",
        "case_memory_rag_agent",
        "duplicate_detection_agent",
        "predictive_intelligence_agent",
        "real_world_action_agent",
    ]
    name: str
    purpose: str
    trigger: str
    execution_kind: Literal[
        "shared_llm", "deterministic", "hybrid_vector_deterministic", "ml_model"
    ]
    uses_shared_llm: bool
    responsibilities: tuple[str, ...]
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    inputs: tuple[str, ...]
    expected_outputs: tuple[str, ...]
    services_called: tuple[str, ...]
    tools: tuple[str, ...]
    # Tools of the action registry this agent may call; most agents may call none.
    allowed_action_tools: tuple[str, ...] = ()
    safety_restrictions: tuple[str, ...]
    failure_policy: str
    audit_events: tuple[str, ...]
    tests: tuple[str, ...]

    @field_serializer("input_schema", "output_schema")
    def _schema_name(self, value: type[BaseModel]) -> str:
        return value.__name__


SIX_AGENT_CONTRACTS: tuple[RuntimeAgentContract, ...] = (
    RuntimeAgentContract(
        agent_id="conversational_intake_agent",
        name="Conversational Intake Agent",
        purpose=(
            "Conduct multilingual (EN/HI/MR) conversational intake, extract structured "
            "complaint fields, ask targeted clarifications, and prepare a citizen draft."
        ),
        trigger=(
            "Every citizen message before a complaint exists, and once in the background for a "
            "form that was saved without an AI reading."
        ),
        execution_kind="shared_llm",
        uses_shared_llm=True,
        responsibilities=(
            "Detect citizen language (English, Hindi, Marathi).",
            "Extract StructuredGrievanceExtraction (summary, description, location, urgency).",
            "Suggest CategoryClassificationSuggestion without committing submission.",
            "Generate clarification questions when location or narrative details are missing.",
        ),
        input_schema=CitizenMessageInput,
        output_schema=AITriageResult,
        inputs=(
            "raw citizen text or STT transcript",
            "language_hint",
            "known_location",
            "session_context",
        ),
        expected_outputs=(
            "StructuredGrievanceExtraction",
            "CategoryClassificationSuggestion",
            "ClarificationPrompt",
            "AITriageResult",
        ),
        services_called=(
            "AITriageService",
            "UnifiedChannelIntakeService",
            "SpeechToTextProvider",
        ),
        tools=("ai_model_provider.generate_structured", "stt_provider.transcribe"),
        safety_restrictions=(
            "Never registers a complaint without explicit citizen confirmation.",
            "Rejects HTML/script/URL/SQL patterns in extracted fields.",
            "Cannot bypass DeterministicPolicyEngine.",
        ),
        failure_policy=(
            "The citizen is told the assistant is unavailable or continues with guided steps; "
            "the draft is kept."
        ),
        audit_events=("ai_triage_executed", "complaint_submitted"),
        tests=(
            "tests/unit/test_agent1_intake.py",
            "tests/integration/test_phase5_ai_triage_api_and_telegram.py",
        ),
    ),
    RuntimeAgentContract(
        agent_id="safety_policy_agent",
        name="Safety & Policy Agent",
        purpose=(
            "Enforce grievance_category_master as the single source of truth for routing, "
            "sensitivity, identity hiding, and human-review gates."
        ),
        trigger="Before the draft is shown, when the complaint is saved, and before any action.",
        execution_kind="deterministic",
        uses_shared_llm=False,
        responsibilities=(
            "Validate category/subcategory against active grievance_categories master data.",
            "Enforce Sensitive and Identity-Hiding flags deterministically.",
            "Gate automation on policy_confidence_threshold and fail closed when inactive.",
        ),
        input_schema=PolicyEvaluationInput,
        output_schema=PolicyDecision,
        inputs=("PolicyEvaluationInput", "GrievanceCategoryRecord", "PolicyVersionRecord"),
        expected_outputs=("PolicyDecision",),
        services_called=("PolicyService", "DeterministicPolicyEngine", "MasterDataService"),
        tools=("policy_repository.get_active_policy_version", "master_data_repository"),
        safety_restrictions=(
            "Unconditionally blocks PolicyAction.AUTO_REJECT_COMPLAINT.",
            "Forces requires_human_review=True and blocks auto-closure on sensitive cases.",
            "Never uses LLM outputs to override deterministic rules.",
        ),
        failure_policy=(
            "Without a policy decision nothing is automated; the job is retried and then given "
            "to a person."
        ),
        audit_events=("policy_evaluated",),
        tests=(
            "tests/unit/test_policy_engine.py",
            "tests/unit/test_post_submission_agents.py",
        ),
    ),
    RuntimeAgentContract(
        agent_id="case_memory_rag_agent",
        name="Case Memory / RAG Agent",
        purpose=(
            "Retrieve top-k semantically similar historical grievances from pgvector as "
            "source-grounded supporting evidence for staff review."
        ),
        trigger="The post-submission job, and staff who open the evidence of a complaint.",
        execution_kind="hybrid_vector_deterministic",
        uses_shared_llm=False,
        responsibilities=(
            "Embed grievance text using configured EmbeddingService (384-d).",
            "Query historical_case_embeddings HNSW cosine index for top-k matches.",
            "Re-rank with geography/category signals and sanitize historical text.",
        ),
        input_schema=SavedComplaintInput,
        output_schema=HistoricalEvidencePackage,
        inputs=("complaint_id", "query_text", "category_code", "locality", "taluka"),
        expected_outputs=("HistoricalEvidencePackage", "HistoricalSearchHit[]"),
        services_called=("HistoricalRetrievalService", "EmbeddingService"),
        tools=("pgvector_hnsw_search", "sanitize_untrusted_historical_text"),
        safety_restrictions=(
            "Treats retrieved cases strictly as advisory evidence, never decisions.",
            "Strips prompt-injection patterns from historical text.",
            "Staff-only; never leaks internal historical records to citizen chat.",
        ),
        failure_policy="Retried; afterwards the case continues without evidence and says so.",
        audit_events=("historical_rag_searched",),
        tests=(
            "tests/unit/test_case_memory_index.py",
            "tests/integration/test_case_memory_index_postgres.py",
        ),
    ),
    RuntimeAgentContract(
        agent_id="duplicate_detection_agent",
        name="Duplicate Detection & Grouping Agent",
        purpose=(
            "Identify related complaints using semantic, geographic, temporal, and category "
            "signals and group them into incidents without deleting individual records."
        ),
        trigger="The post-submission job, right after the complaint was saved.",
        execution_kind="hybrid_vector_deterministic",
        uses_shared_llm=False,
        responsibilities=(
            "Compute weighted similarity (0.45 semantic + 0.30 geo + 0.15 temporal + 0.10 cat).",
            "Guard against false-positive merges when location specificity is insufficient.",
            "Create or link IncidentRecord while keeping each complaint ID independent.",
        ),
        input_schema=SavedComplaintInput,
        output_schema=DuplicateCheckResponse,
        inputs=("ComplaintRecord", "PolicyDecision.sensitive"),
        expected_outputs=("DuplicateCheckResponse", "DuplicateCandidateRecord[]", "IncidentRecord"),
        services_called=(
            "DuplicateDetectionService",
            "AutomaticIncidentGrouping",
            "IncidentService",
        ),
        tools=("complaint_embeddings_search", "incident_repository"),
        safety_restrictions=(
            "Never silently merges or deletes duplicate complaint records.",
            "Preserves each citizen's unique complaint_id, status history, and notifications.",
        ),
        failure_policy="Retried; afterwards automation stops and an officer checks for duplicates.",
        audit_events=(
            "duplicate_candidates_evaluated",
            "incident_created",
            "incident_complaint_linked",
        ),
        tests=(
            "tests/unit/test_rag_duplicate_and_incidents.py",
            "tests/unit/test_post_submission_agents.py",
        ),
    ),
    RuntimeAgentContract(
        agent_id="predictive_intelligence_agent",
        name="Predictive Intelligence Agent",
        purpose=(
            "Predict SLA resolution duration and breach probability using trained XGBoost "
            "artifacts and surface chronic recurrence and backlog alerts."
        ),
        trigger="The post-submission job, and the background sweep every 75 seconds.",
        execution_kind="ml_model",
        uses_shared_llm=False,
        responsibilities=(
            "Extract leak-free point-in-time operational features.",
            "Run SHA-256-verified XGBoost sla-model-1.0.0 inference (with median fallback).",
            "Generate proactive supervisor alerts for approaching SLA breaches and spikes.",
        ),
        input_schema=SavedComplaintInput,
        output_schema=SLAPredictionRecord,
        inputs=("ComplaintRecord", "HistoricalWorkloadSummary[]", "department SLA targets"),
        expected_outputs=(
            "SLAPredictionRecord",
            "ProactiveRecommendationRecord",
            "ModelDriftReport",
        ),
        services_called=(
            "SLAPredictionService",
            "RecurrencePredictionService",
            "PrioritizationService",
        ),
        tools=("xgboost_model_bundle", "worker.refresh_proactive_recommendations"),
        safety_restrictions=(
            "Predictions are advisory priority/escalation signals; cannot alter policy gates.",
            "Requires SHA-256 artifact integrity verification.",
        ),
        failure_policy=(
            "A missing model artifact gives a prediction marked unavailable, never an invented "
            "number."
        ),
        audit_events=("sla_prediction_generated", "proactive_recommendation_created"),
        tests=(
            "tests/unit/test_prediction_services_and_scenarios.py",
            "tests/unit/test_post_submission_agents.py",
        ),
    ),
    RuntimeAgentContract(
        agent_id="real_world_action_agent",
        name="Real-world Action / Tool-use Agent",
        purpose=(
            "Turn a policy-approved case into one real backend action: a work order with its "
            "delivery and notification, or a request for a person."
        ),
        trigger="The post-submission job, only after the policy gate permitted automation.",
        execution_kind="shared_llm",
        uses_shared_llm=True,
        responsibilities=(
            "Create one department work order per routine case and deliver it with retries.",
            "Hand sensitive, uncertain or failed cases to a person.",
            "Draft optional AI resolution steps for staff review (never auto-closing sensitive).",
            "Tell the citizen about an assignment only after the department received it.",
        ),
        input_schema=ActionProposal,
        output_schema=ToolResult,
        inputs=("redacted complaint facts", "PolicyDecision", "incident work orders"),
        expected_outputs=(
            "ToolResult",
            "WorkOrderResponse",
            "WebhookDeliveryResponse",
            "NotificationRecord",
        ),
        services_called=(
            "AgentToolRegistry",
            "WorkOrderService",
            "PrioritizationService",
            "UnifiedNotificationService",
            "ResolutionDraftService",
        ),
        tools=(
            "ai_model_provider.generate_structured",
            "agent_tool_registry.execute",
        ),
        allowed_action_tools=(
            CREATE_WORK_ORDER,
            SHARE_BETWEEN_DEPARTMENTS,
            REQUEST_HUMAN_REVIEW,
        ),
        safety_restrictions=(
            "All mutations pass RBAC, department scoping, and DeterministicPolicyEngine.",
            "Sensitive cases cannot be auto-closed; citizens must confirm or dispute fixes.",
            "Idempotency keys prevent duplicate grievance or notification side effects.",
        ),
        failure_policy=(
            "Without the model a labelled template is used; a rejected or failed tool ends with "
            "a person."
        ),
        audit_events=(
            "agent_tool_executed",
            "agent_tool_already_done",
            "agent_tool_rejected",
            "agent_tool_failed",
            "work_order_dispatched",
            "work_order_dispatch_failed",
            "agent_workflow_completed",
            "agent_workflow_failed",
            "ai_resolution_draft_generated",
        ),
        tests=(
            "tests/unit/test_post_submission_agents.py",
            "tests/integration/test_post_submission_agents_postgres.py",
        ),
    ),
)


def get_agent_contracts_summary(settings: Settings) -> dict[str, object]:
    """Return runtime capability contracts bound to the single shared AI configuration."""
    return {
        "shared_ai_provider": settings.ai_provider,
        "shared_ai_model": settings.ai_model,
        "shared_llm_instance_count": 1 if settings.is_ai_triage_active else 0,
        "contracts": [contract.model_dump(mode="json") for contract in SIX_AGENT_CONTRACTS],
    }
