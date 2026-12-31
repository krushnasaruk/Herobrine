"""Explicit dependency-injection container for backend services and adapters."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.action_planner import ActionPlanner
from app.ai.orchestration.post_submission import (
    PostSubmissionServices,
    PostSubmissionWorkflow,
)
from app.ai.proof_decoder import IncidentProofDecoder
from app.ai.providers.base import AIModelProvider
from app.ai.providers.factory import build_ai_provider
from app.ai.resolution_draft import ResolutionDraftService
from app.ai.services.ai_triage_service import AITriageService
from app.ai.stt import build_stt_provider
from app.ai.tools import AgentToolRegistry
from app.channels.intake_service import UnifiedChannelIntakeService
from app.channels.telegram.adapter import (
    PTBBotReplySender,
    TelegramBotAdapter,
    to_telegram_markup,
)
from app.channels.telegram.conversation import ConversationStore, InMemoryConversationStore
from app.channels.telegram.handlers import TelegramUpdateHandler
from app.channels.telegram.keyboards import KeyboardMarkupSpec
from app.channels.voice.client import SmsTransport, TwilioSmsTransport
from app.channels.voice.handlers import VoiceCallHandler
from app.channels.whatsapp.adapter import WhatsAppCloudAdapter
from app.channels.whatsapp.client import (
    HttpxWhatsAppTransport,
    MockWhatsAppTransport,
    WhatsAppCloudTransport,
)
from app.channels.whatsapp.handlers import WhatsAppUpdateHandler
from app.channels.whatsapp.verified_drafts import VerifiedWhatsAppDrafts
from app.core.config import Settings
from app.database.engine import (
    DatabaseManager,
    InMemoryDatabaseProbe,
    NoOpTransactionManager,
    PostgreSQLDatabaseProbe,
    TransactionManager,
)
from app.database.tables import PGVECTOR_EMBEDDING_DIMENSIONS
from app.embeddings.providers.base import EmbeddingProvider
from app.embeddings.providers.factory import build_embedding_provider
from app.embeddings.services.embedding_service import EmbeddingService
from app.historical.services.duplicate_detection_service import DuplicateDetectionService
from app.historical.services.import_service import HistoricalImportService
from app.historical.services.incident_grouping import AutomaticIncidentGrouping
from app.historical.services.incident_service import IncidentService
from app.historical.services.retrieval_service import HistoricalRetrievalService
from app.infrastructure.agent_job_repository import (
    InMemoryAgentJobRepository,
    PostgreSQLAgentJobRepository,
)
from app.infrastructure.audit import InMemoryAuditSink
from app.infrastructure.auth import build_auth_verifier
from app.infrastructure.clock import SharedDemoClock, SystemClock
from app.infrastructure.complaint_repository import (
    InMemoryCategoryRepository,
    InMemoryComplaintRepository,
)
from app.infrastructure.hierarchy_repository import InMemoryHierarchyRepository
from app.infrastructure.historical_repository import InMemoryHistoricalRepository
from app.infrastructure.incident_proof_repository import (
    InMemoryIncidentProofRepository,
    PostgreSQLIncidentProofRepository,
)
from app.infrastructure.master_data_repository import InMemoryMasterDataRepository
from app.infrastructure.observability import LangfuseCompatibleTracer, NoOpObservabilityTracer
from app.infrastructure.phase8_repository import (
    InMemoryCitizenChallengeRepository,
    InMemoryCommunicationRepository,
    InMemoryNotificationRepository,
    InMemoryWebhookEventRepository,
    InMemoryWorkerHeartbeatRepository,
)
from app.infrastructure.policy_repository import InMemoryPolicyRepository
from app.infrastructure.postgres_execution_repository import PostgreSQLExecutionRepository
from app.infrastructure.postgres_hierarchy_repository import PostgresHierarchyRepository
from app.infrastructure.postgres_historical_repository import PostgreSQLHistoricalRepository
from app.infrastructure.postgres_master_data_repository import PostgreSQLMasterDataRepository
from app.infrastructure.postgres_phase8_repository import (
    PostgreSQLCitizenChallengeRepository,
    PostgreSQLCommunicationRepository,
    PostgreSQLNotificationRepository,
    PostgreSQLWebhookEventRepository,
    PostgreSQLWorkerHeartbeatRepository,
)
from app.infrastructure.postgres_policy_repository import PostgreSQLPolicyRepository
from app.infrastructure.postgres_prediction_repository import PostgreSQLPredictionRepository
from app.infrastructure.postgres_repositories import (
    PostgreSQLAuditSink,
    PostgreSQLCategoryRepository,
    PostgreSQLComplaintRepository,
    PostgreSQLConversationStore,
)
from app.infrastructure.postgres_runtime_policy_repository import PostgreSQLRuntimePolicyRepository
from app.infrastructure.prediction_repository import InMemoryPredictionRepository
from app.infrastructure.telemetry_repository import (
    InMemoryTelemetryRepository,
    PostgreSQLTelemetryRepository,
)
from app.infrastructure.work_order_repository import (
    InMemoryWorkOrderRepository,
    PostgreSQLWorkOrderRepository,
    SimulatedWebhookDispatcher,
)
from app.interfaces.agent_jobs import AgentJobRepository
from app.interfaces.audit import AuditSink
from app.interfaces.auth import AuthVerifier
from app.interfaces.clock import Clock
from app.interfaces.complaint import CategoryRepository, ComplaintRepository
from app.interfaces.database import DatabaseProbe
from app.interfaces.hierarchy import HierarchyRepository
from app.interfaces.historical import HistoricalRepository
from app.interfaces.incident_proofs import IncidentProofRepository
from app.interfaces.master_data import MasterDataRepository
from app.interfaces.observability import ObservabilityTracer
from app.interfaces.phase8 import (
    CitizenChallengeRepository,
    CommunicationRepository,
    NotificationRepository,
    WebhookEventRepository,
    WorkerHeartbeatRepository,
)
from app.interfaces.policy import PolicyRepository
from app.interfaces.prediction import PredictionRepository
from app.interfaces.telemetry import TelemetryRepository
from app.interfaces.work_orders import WebhookDispatcher, WorkOrderRepository
from app.models.enums import Channel, Environment, NotificationChannel
from app.notifications.channels import (
    EmailNotificationSender,
    ExternalNotificationSender,
    InAppNotificationSender,
    SMSNotificationSender,
    TelegramNotificationSender,
    WhatsAppNotificationSender,
)
from app.notifications.service import UnifiedNotificationService
from app.ops.tracker import OperationalMetricsTracker
from app.prediction.services.prioritization_service import PrioritizationService
from app.prediction.services.recurrence_prediction_service import RecurrencePredictionService
from app.prediction.services.sla_prediction_service import SLAPredictionService
from app.realtime.broker import RealtimeEventBroker
from app.services.authorization_service import HierarchicalAuthorizationService
from app.services.complaint_escalation import ComplaintEscalation
from app.services.complaint_service import ComplaintService, resolve_category_catalogue
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.department_plan import DepartmentPlanService
from app.services.incident_proof_service import IncidentProofService
from app.services.master_data_service import MasterDataService
from app.services.observability_service import ObservabilityService
from app.services.policy_service import PolicyService
from app.services.routing_service import JurisdictionRoutingService
from app.services.work_order_service import WorkOrderService
from app.services.work_order_workflow import WorkOrderWorkflow


@dataclass(frozen=True, slots=True)
class ServiceContainer:
    """Immutable dependency bundle attached to FastAPI application state."""

    settings: Settings
    clock: Clock
    database_manager: DatabaseManager | None
    transaction_manager: TransactionManager
    database_probe: DatabaseProbe
    audit_sink: AuditSink
    observability_tracer: ObservabilityTracer
    ops_tracker: OperationalMetricsTracker
    auth_verifier: AuthVerifier
    category_repository: CategoryRepository
    complaint_repository: ComplaintRepository
    communication_repository: CommunicationRepository
    webhook_event_repository: WebhookEventRepository
    notification_repository: NotificationRepository
    citizen_challenge_repository: CitizenChallengeRepository
    worker_heartbeat_repository: WorkerHeartbeatRepository
    master_data_repository: MasterDataRepository
    hierarchy_repository: HierarchyRepository
    policy_repository: PolicyRepository
    historical_repository: HistoricalRepository
    prediction_repository: PredictionRepository
    agent_job_repository: AgentJobRepository
    ai_provider: AIModelProvider
    embedding_provider: EmbeddingProvider
    embedding_service: EmbeddingService
    master_data_service: MasterDataService
    authorization_service: HierarchicalAuthorizationService
    routing_service: JurisdictionRoutingService
    policy_service: PolicyService
    historical_import_service: HistoricalImportService
    historical_retrieval_service: HistoricalRetrievalService
    duplicate_detection_service: DuplicateDetectionService
    incident_service: IncidentService
    sla_prediction_service: SLAPredictionService
    recurrence_prediction_service: RecurrencePredictionService
    prioritization_service: PrioritizationService
    ai_triage_service: AITriageService
    work_order_service: WorkOrderService
    agent_tools: AgentToolRegistry
    post_submission_workflow: PostSubmissionWorkflow
    resolution_draft_service: ResolutionDraftService
    realtime_broker: RealtimeEventBroker
    telemetry_repository: TelemetryRepository
    observability_service: ObservabilityService
    notification_service: UnifiedNotificationService
    complaint_service: ComplaintService
    complaint_workflow_service: ComplaintWorkflowService
    intake_service: UnifiedChannelIntakeService
    conversation_store: ConversationStore
    whatsapp_conversation_store: ConversationStore
    telegram_handler: TelegramUpdateHandler
    telegram_adapter: TelegramBotAdapter
    whatsapp_transport: WhatsAppCloudTransport | None
    whatsapp_handler: WhatsAppUpdateHandler
    whatsapp_adapter: WhatsAppCloudAdapter
    voice_handler: VoiceCallHandler
    web_conversation_store: ConversationStore | None = None
    verified_whatsapp_drafts: VerifiedWhatsAppDrafts | None = None
    work_order_workflow: WorkOrderWorkflow | None = None
    department_plans: DepartmentPlanService | None = None
    incident_proof_repository: IncidentProofRepository | None = None
    incident_proof_service: IncidentProofService | None = None

    async def aclose(self) -> None:
        """Release managed database connection pools on shutdown."""
        if self.database_manager is not None:
            await self.database_manager.dispose()


@dataclass(frozen=True, slots=True)
class AgentServices:
    """The post-submission agents, all sharing the one configured AI provider."""

    work_orders: WorkOrderService
    department_plans: DepartmentPlanService
    tools: AgentToolRegistry
    workflow: PostSubmissionWorkflow
    resolution_drafts: ResolutionDraftService


def build_agent_services(
    *,
    settings: Settings,
    clock: Clock,
    transaction_manager: TransactionManager,
    agent_job_repository: AgentJobRepository,
    work_order_repository: WorkOrderRepository,
    complaint_repository: ComplaintRepository,
    policy_repository: PolicyRepository,
    historical_repository: HistoricalRepository,
    master_data_repository: MasterDataRepository,
    policy_service: PolicyService,
    ai_triage_service: AITriageService,
    duplicate_detection_service: DuplicateDetectionService,
    incident_service: IncidentService,
    sla_prediction_service: SLAPredictionService,
    recurrence_prediction_service: RecurrencePredictionService,
    prioritization_service: PrioritizationService,
    historical_retrieval_service: HistoricalRetrievalService,
    notification_service: UnifiedNotificationService,
    observability_service: ObservabilityService,
    ai_provider: AIModelProvider,
    audit_sink: AuditSink,
    realtime_broker: RealtimeEventBroker,
    webhook_dispatcher: WebhookDispatcher | None = None,
    work_tasks: WorkOrderWorkflow | None = None,
    proof_service: IncidentProofService | None = None,
) -> AgentServices:
    """Connect the agents to services that already exist; tests use the same wiring."""
    work_orders = WorkOrderService(
        repository=work_order_repository,
        dispatcher=webhook_dispatcher or SimulatedWebhookDispatcher(),
        master_repo=master_data_repository,
        audit_sink=audit_sink,
        clock=clock,
        transaction_manager=transaction_manager,
        realtime_broker=realtime_broker,
        workflow=work_tasks,
        policy_service=policy_service,
        notifications=notification_service,
        complaints=complaint_repository,
    )
    department_plans = DepartmentPlanService(
        provider=ai_provider,
        settings=settings,
        master_repo=master_data_repository,
        policy_repo=policy_repository,
        policy_service=policy_service,
        work_orders=work_orders,
        workflow=work_tasks,
        transaction_manager=transaction_manager,
    )
    tools = AgentToolRegistry(
        department_plans=department_plans,
        complaint_repo=complaint_repository,
        policy_repo=policy_repository,
        work_order_service=work_orders,
        prioritization_service=prioritization_service,
        notification_service=notification_service,
        audit_sink=audit_sink,
        clock=clock,
    )
    workflow = PostSubmissionWorkflow(
        PostSubmissionServices(
            settings=settings,
            clock=clock,
            transaction_manager=transaction_manager,
            jobs=agent_job_repository,
            complaint_repo=complaint_repository,
            policy_repo=policy_repository,
            historical_repo=historical_repository,
            policy_service=policy_service,
            triage_service=ai_triage_service,
            duplicate_service=duplicate_detection_service,
            grouping=AutomaticIncidentGrouping(
                historical_repo=historical_repository,
                complaint_repo=complaint_repository,
                incident_service=incident_service,
                min_semantic=settings.duplicate_auto_group_min_semantic,
                transaction_manager=transaction_manager,
            ),
            sla_service=sla_prediction_service,
            recurrence_service=recurrence_prediction_service,
            prioritization_service=prioritization_service,
            retrieval_service=historical_retrieval_service,
            work_order_service=work_orders,
            planner=ActionPlanner(provider=ai_provider, settings=settings),
            tools=tools,
            audit_sink=audit_sink,
            observability=observability_service,
            proof_service=proof_service,
            realtime=realtime_broker,
            department_plans=department_plans,
        )
    )
    return AgentServices(
        work_orders=work_orders,
        department_plans=department_plans,
        tools=tools,
        workflow=workflow,
        resolution_drafts=ResolutionDraftService(provider=ai_provider, settings=settings),
    )


def _build_whatsapp_transport(settings: Settings) -> WhatsAppCloudTransport | None:
    if not settings.whatsapp_enabled or settings.whatsapp_provider == "disabled":
        return None
    if settings.whatsapp_provider == "cloud_api":
        return HttpxWhatsAppTransport(
            access_token=settings.whatsapp_access_token,
            phone_number_id=settings.whatsapp_phone_number_id,
            api_version=settings.whatsapp_api_version,
            base_url=settings.whatsapp_api_base_url,
            timeout_seconds=settings.whatsapp_request_timeout_seconds,
            max_retries=settings.whatsapp_max_retries,
        )
    return MockWhatsAppTransport()


def _build_sms_transport(settings: Settings) -> SmsTransport | None:
    if (
        not settings.is_sms_configured
        or settings.twilio_account_sid is None
        or settings.twilio_auth_token is None
        or settings.twilio_phone_number is None
    ):
        return None
    return TwilioSmsTransport(
        account_sid=settings.twilio_account_sid,
        auth_token=settings.twilio_auth_token,
        from_number=settings.twilio_phone_number,
    )


def _build_telegram_notification_sender(settings: Settings) -> TelegramNotificationSender:
    if (
        settings.environment == Environment.TEST
        or not settings.is_telegram_configured
        or settings.telegram_bot_token is None
    ):
        return TelegramNotificationSender()
    token = settings.telegram_bot_token.get_secret_value().strip()
    if not token:
        return TelegramNotificationSender()

    from telegram import Bot

    bot: Bot | None = None

    async def _dispatch(
        recipient_ref: str, body: str, keyboard: KeyboardMarkupSpec | None = None
    ) -> str | None:
        nonlocal bot
        cleaned_ref = recipient_ref.strip()
        if not cleaned_ref or not cleaned_ref.lstrip("-").isdigit():
            raise ValueError("Non-numeric synthetic Telegram recipient reference.")
        if bot is None:
            bot = Bot(token=token)
        sent = await bot.send_message(
            chat_id=int(cleaned_ref),
            text=body,
            reply_markup=to_telegram_markup(keyboard),
            read_timeout=5.0,
            write_timeout=5.0,
            connect_timeout=5.0,
        )
        return str(sent.message_id)

    return TelegramNotificationSender(_dispatch, buttons_dispatcher=_dispatch)


def build_default_container(settings: Settings) -> ServiceContainer:
    """Wire persistence adapters explicitly according to Settings.resolved_persistence_backend."""
    clock: Clock = (
        SharedDemoClock(settings.demo_clock_file) if settings.demo_clock_file else SystemClock()
    )
    backend = settings.resolved_persistence_backend
    ops_tracker = OperationalMetricsTracker()

    database_manager: DatabaseManager | None
    transaction_manager: TransactionManager
    database_probe: DatabaseProbe
    audit_sink: AuditSink
    category_repository: CategoryRepository
    complaint_repository: ComplaintRepository
    communication_repository: CommunicationRepository
    webhook_event_repository: WebhookEventRepository
    notification_repository: NotificationRepository
    citizen_challenge_repository: CitizenChallengeRepository
    worker_heartbeat_repository: WorkerHeartbeatRepository
    master_data_repository: MasterDataRepository
    hierarchy_repository: HierarchyRepository
    policy_repository: PolicyRepository
    historical_repository: HistoricalRepository
    prediction_repository: PredictionRepository
    conversation_store: ConversationStore
    whatsapp_conversation_store: ConversationStore
    web_conversation_store: ConversationStore
    voice_conversation_store: ConversationStore
    telemetry_repository: TelemetryRepository
    agent_job_repository: AgentJobRepository
    work_order_repository: WorkOrderRepository
    incident_proof_repository: IncidentProofRepository
    schema_dimensions: int

    if backend == "postgres":
        database_manager = DatabaseManager(settings)
        transaction_manager = database_manager
        database_probe = PostgreSQLDatabaseProbe(database_manager)
        audit_sink = PostgreSQLAuditSink(database_manager)
        category_repository = PostgreSQLCategoryRepository(database_manager)
        complaint_repository = PostgreSQLComplaintRepository(database_manager)
        communication_repository = PostgreSQLCommunicationRepository(database_manager)
        webhook_event_repository = PostgreSQLWebhookEventRepository(database_manager)
        notification_repository = PostgreSQLNotificationRepository(database_manager)
        citizen_challenge_repository = PostgreSQLCitizenChallengeRepository(database_manager)
        worker_heartbeat_repository = PostgreSQLWorkerHeartbeatRepository(database_manager)
        master_data_repository = PostgreSQLMasterDataRepository(database_manager)
        hierarchy_repository = PostgresHierarchyRepository(database_manager)
        policy_repository = PostgreSQLPolicyRepository(database_manager)
        historical_repository = PostgreSQLHistoricalRepository(
            database_manager,
            schema_dimensions=PGVECTOR_EMBEDDING_DIMENSIONS,
        )
        prediction_repository = PostgreSQLPredictionRepository(database_manager)
        telemetry_repository = PostgreSQLTelemetryRepository(database_manager)
        agent_job_repository = PostgreSQLAgentJobRepository(database_manager)
        work_order_repository = PostgreSQLWorkOrderRepository(database_manager)
        incident_proof_repository = PostgreSQLIncidentProofRepository(database_manager)
        conversation_store = PostgreSQLConversationStore(
            database_manager,
            channel=Channel.TELEGRAM,
            ttl_seconds=settings.telegram_conversation_ttl_seconds,
        )
        whatsapp_conversation_store = PostgreSQLConversationStore(
            database_manager,
            channel=Channel.WHATSAPP,
            ttl_seconds=settings.whatsapp_conversation_ttl_seconds,
        )
        web_conversation_store = PostgreSQLConversationStore(
            database_manager,
            channel=Channel.WEB,
            ttl_seconds=settings.telegram_conversation_ttl_seconds,
        )
        voice_conversation_store = PostgreSQLConversationStore(
            database_manager, channel=Channel.VOICE
        )
        schema_dimensions = PGVECTOR_EMBEDDING_DIMENSIONS
    else:
        database_manager = None
        transaction_manager = NoOpTransactionManager()
        database_probe = InMemoryDatabaseProbe()
        audit_sink = InMemoryAuditSink()
        category_repository = InMemoryCategoryRepository(resolve_category_catalogue(settings))
        policy_repository = InMemoryPolicyRepository(
            default_version=settings.policy_version,
            confidence_threshold=settings.policy_confidence_threshold,
            default_human_review=settings.policy_default_human_review,
        )
        complaint_repository = InMemoryComplaintRepository(policy_repository=policy_repository)
        communication_repository = InMemoryCommunicationRepository()
        webhook_event_repository = InMemoryWebhookEventRepository()
        notification_repository = InMemoryNotificationRepository()
        citizen_challenge_repository = InMemoryCitizenChallengeRepository()
        worker_heartbeat_repository = InMemoryWorkerHeartbeatRepository()
        master_data_repository = InMemoryMasterDataRepository()
        hierarchy_repository = InMemoryHierarchyRepository()
        historical_repository = InMemoryHistoricalRepository(
            complaint_repository=complaint_repository,
            schema_dimensions=settings.embedding_dimensions,
        )
        prediction_repository = InMemoryPredictionRepository(
            complaint_repository=complaint_repository,
            historical_repository=historical_repository,
            policy_repository=policy_repository,
        )
        conversation_store = InMemoryConversationStore()
        whatsapp_conversation_store = InMemoryConversationStore()
        web_conversation_store = InMemoryConversationStore()
        voice_conversation_store = InMemoryConversationStore()
        telemetry_repository = InMemoryTelemetryRepository()
        agent_job_repository = InMemoryAgentJobRepository()
        work_order_repository = InMemoryWorkOrderRepository()
        incident_proof_repository = InMemoryIncidentProofRepository()
        schema_dimensions = settings.embedding_dimensions

    observability_tracer: ObservabilityTracer = (
        LangfuseCompatibleTracer(
            enabled=settings.observability_enabled,
            langfuse_enabled=settings.langfuse_enabled,
            langfuse_host=settings.langfuse_host,
            public_key=(
                settings.langfuse_public_key.get_secret_value()
                if settings.langfuse_public_key is not None
                else None
            ),
            secret_key=(
                settings.langfuse_secret_key.get_secret_value()
                if settings.langfuse_secret_key is not None
                else None
            ),
        )
        if (settings.observability_enabled or settings.langfuse_enabled)
        else NoOpObservabilityTracer()
    )
    auth_verifier = build_auth_verifier(settings, clock=clock)
    realtime_broker = RealtimeEventBroker(
        clock=clock,
        db_manager=database_manager if backend == "postgres" else None,
    )
    observability_service = ObservabilityService(
        telemetry_repo=telemetry_repository,
        settings=settings,
        clock=clock,
    )
    whatsapp_transport = _build_whatsapp_transport(settings)

    senders: dict[NotificationChannel, ExternalNotificationSender] = {
        NotificationChannel.IN_APP: InAppNotificationSender(),
        NotificationChannel.TELEGRAM: _build_telegram_notification_sender(settings),
        NotificationChannel.WHATSAPP: WhatsAppNotificationSender(whatsapp_transport),
        NotificationChannel.EMAIL: EmailNotificationSender(),
        NotificationChannel.SMS: SMSNotificationSender(_build_sms_transport(settings)),
    }
    notification_service = UnifiedNotificationService(
        repository=notification_repository,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        senders=senders,
        policy_repository=policy_repository,
        master_data_repository=master_data_repository,
        realtime_broker=realtime_broker,
        on_failure_callback=ops_tracker.record_notification_failure,
    )

    ai_provider = build_ai_provider(settings)
    embedding_provider = build_embedding_provider(settings)
    embedding_service = EmbeddingService(
        provider=embedding_provider,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        tracer=observability_tracer,
        schema_dimensions=schema_dimensions,
    )
    master_data_service = MasterDataService(
        master_repo=master_data_repository,
        legacy_category_repo=category_repository,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        transaction_manager=transaction_manager,
    )
    authorization_service = HierarchicalAuthorizationService(
        hierarchy_repo=hierarchy_repository,
        master_data_repo=master_data_repository,
        clock=clock,
    )
    routing_service = JurisdictionRoutingService(
        hierarchy_repo=hierarchy_repository,
        master_data_repo=master_data_repository,
        authorization_service=authorization_service,
        db_manager=database_manager,
        clock=clock,
    )
    policy_service = PolicyService(
        master_repo=master_data_repository,
        policy_repo=policy_repository,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        transaction_manager=transaction_manager,
        runtime_repo=(
            PostgreSQLRuntimePolicyRepository(database_manager) if database_manager else None
        ),
    )
    historical_import_service = HistoricalImportService(
        historical_repo=historical_repository,
        embedding_service=embedding_service,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        master_repo=master_data_repository,
        legacy_category_repo=category_repository,
        transaction_manager=transaction_manager,
        schema_dimensions=schema_dimensions,
    )
    historical_retrieval_service = HistoricalRetrievalService(
        historical_repo=historical_repository,
        embedding_service=embedding_service,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        complaint_repo=complaint_repository,
        tracer=observability_tracer,
        master_repo=master_data_repository,
    )
    duplicate_detection_service = DuplicateDetectionService(
        complaint_repo=complaint_repository,
        historical_repo=historical_repository,
        embedding_service=embedding_service,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        tracer=observability_tracer,
        master_repo=master_data_repository,
    )
    incident_service = IncidentService(
        historical_repo=historical_repository,
        complaint_repo=complaint_repository,
        audit_sink=audit_sink,
        clock=clock,
        transaction_manager=transaction_manager,
    )
    sla_prediction_service = SLAPredictionService(
        prediction_repo=prediction_repository,
        complaint_repo=complaint_repository,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        master_repo=master_data_repository,
        transaction_manager=transaction_manager,
        tracer=observability_tracer,
    )
    recurrence_prediction_service = RecurrencePredictionService(
        prediction_repo=prediction_repository,
        historical_repo=historical_repository,
        clock=clock,
        settings=settings,
        master_repo=master_data_repository,
        transaction_manager=transaction_manager,
        hierarchy_repo=hierarchy_repository,
    )
    prioritization_service = PrioritizationService(
        prediction_repo=prediction_repository,
        historical_repo=historical_repository,
        sla_service=sla_prediction_service,
        recurrence_service=recurrence_prediction_service,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        transaction_manager=transaction_manager,
    )
    ai_triage_service = AITriageService(
        provider=ai_provider,
        master_repo=master_data_repository,
        legacy_category_repo=category_repository,
        policy_service=policy_service,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        tracer=observability_tracer,
        historical_retrieval_service=historical_retrieval_service,
        observability_service=observability_service,
    )
    complaint_service = ComplaintService(
        repository=complaint_repository,
        audit_sink=audit_sink,
        clock=clock,
        settings=settings,
        category_repository=category_repository,
        transaction_manager=transaction_manager,
        master_data_repository=master_data_repository,
        hierarchy_repository=hierarchy_repository,
        routing_service=routing_service,
        policy_service=policy_service,
        notification_service=notification_service,
        realtime_broker=realtime_broker,
        observability_service=observability_service,
        duplicate_service=duplicate_detection_service,
        agent_jobs=agent_job_repository,
    )
    work_tasks = WorkOrderWorkflow(database_manager, clock) if database_manager else None
    complaint_workflow_service = ComplaintWorkflowService(
        legacy_department_access=settings.allows_legacy_department_access,
        photo_proof_required=settings.photo_proof_required,
        routing_service=routing_service,
        agent_jobs=agent_job_repository,
        complaint_repository=complaint_repository,
        communication_repository=communication_repository,
        audit_sink=audit_sink,
        clock=clock,
        policy_repository=policy_repository,
        master_data_repository=master_data_repository,
        historical_repository=historical_repository,
        incident_service=incident_service,
        duplicate_service=duplicate_detection_service,
        retrieval_service=historical_retrieval_service,
        sla_service=sla_prediction_service,
        prioritization_service=prioritization_service,
        notification_service=notification_service,
        realtime_broker=realtime_broker,
        transaction_manager=transaction_manager,
        work_tasks=work_tasks,
        policy_service=policy_service,
        authorization_service=authorization_service,
        escalation=(
            ComplaintEscalation(
                database_manager,
                complaint_repository,
                policy_service,
                authorization_service,
                notification_service,
                audit_sink,
                clock,
                routing_service,
            )
            if database_manager
            else None
        ),
        execution_repository=(
            PostgreSQLExecutionRepository(database_manager) if database_manager else None
        ),
    )
    stt_provider = build_stt_provider(settings)
    proof_decoder = IncidentProofDecoder(
        ai_provider=ai_provider,
        stt_provider=stt_provider,
        settings=settings,
    )
    incident_proof_service = IncidentProofService(
        proof_repo=incident_proof_repository,
        complaint_repo=complaint_repository,
        workflow_service=complaint_workflow_service,
        work_order_repo=work_order_repository,
        decoder=proof_decoder,
        audit_sink=audit_sink,
        observability_service=observability_service,
        realtime_broker=realtime_broker,
        transaction_manager=transaction_manager,
        clock=clock,
        settings=settings,
    )
    agents = build_agent_services(
        settings=settings,
        clock=clock,
        transaction_manager=transaction_manager,
        agent_job_repository=agent_job_repository,
        work_order_repository=work_order_repository,
        complaint_repository=complaint_repository,
        policy_repository=policy_repository,
        historical_repository=historical_repository,
        master_data_repository=master_data_repository,
        policy_service=policy_service,
        ai_triage_service=ai_triage_service,
        duplicate_detection_service=duplicate_detection_service,
        incident_service=incident_service,
        sla_prediction_service=sla_prediction_service,
        recurrence_prediction_service=recurrence_prediction_service,
        prioritization_service=prioritization_service,
        historical_retrieval_service=historical_retrieval_service,
        notification_service=notification_service,
        observability_service=observability_service,
        ai_provider=ai_provider,
        audit_sink=audit_sink,
        realtime_broker=realtime_broker,
        work_tasks=work_tasks,
        proof_service=incident_proof_service,
    )
    intake_service = UnifiedChannelIntakeService(
        complaint_service=complaint_service,
        clock=clock,
        settings=settings,
        ai_triage_service=ai_triage_service,
        duplicate_service=duplicate_detection_service,
    )
    telegram_handler = TelegramUpdateHandler(
        complaint_service=complaint_service,
        conversation_store=conversation_store,
        clock=clock,
        settings=settings,
        ai_triage_service=ai_triage_service,
        intake_service=intake_service,
        proof_service=incident_proof_service,
        workflow_service=complaint_workflow_service,
    )
    telegram_reply_sender = (
        PTBBotReplySender(bot_token=settings.telegram_bot_token)
        if (
            settings.environment != Environment.TEST
            and settings.is_telegram_configured
            and settings.telegram_bot_token is not None
        )
        else None
    )
    telegram_adapter = TelegramBotAdapter(
        handler=telegram_handler,
        bot_token=settings.telegram_bot_token,
        reply_sender=telegram_reply_sender,
        settings=settings,
        stt_provider=stt_provider,
        event_repository=webhook_event_repository,
        clock=clock,
    )
    verified_whatsapp_drafts = (
        VerifiedWhatsAppDrafts(
            database_manager, clock, complaint_service, intake_service, incident_service
        )
        if database_manager and settings.whatsapp_evidence_origin
        else None
    )
    whatsapp_handler = WhatsAppUpdateHandler(
        conversation=TelegramUpdateHandler(
            complaint_service=complaint_service,
            conversation_store=whatsapp_conversation_store,
            clock=clock,
            settings=settings,
            ai_triage_service=ai_triage_service,
            intake_service=intake_service,
            proof_service=incident_proof_service,
            channel=Channel.WHATSAPP,
        ),
        intake_service=intake_service,
        conversation_store=whatsapp_conversation_store,
        webhook_repo=webhook_event_repository,
        notification_repo=notification_repository,
        clock=clock,
        settings=settings,
        verified_drafts=verified_whatsapp_drafts,
        transport=whatsapp_transport,
        stt_provider=stt_provider,
    )
    whatsapp_adapter = WhatsAppCloudAdapter(
        handler=whatsapp_handler,
        transport=whatsapp_transport,
    )
    voice_handler = VoiceCallHandler(
        intake_service=intake_service,
        conversation_store=voice_conversation_store,
        notification_service=notification_service,
        clock=clock,
        settings=settings,
    )
    return ServiceContainer(
        settings=settings,
        clock=clock,
        database_manager=database_manager,
        transaction_manager=transaction_manager,
        database_probe=database_probe,
        audit_sink=audit_sink,
        observability_tracer=observability_tracer,
        ops_tracker=ops_tracker,
        auth_verifier=auth_verifier,
        category_repository=category_repository,
        complaint_repository=complaint_repository,
        communication_repository=communication_repository,
        webhook_event_repository=webhook_event_repository,
        notification_repository=notification_repository,
        citizen_challenge_repository=citizen_challenge_repository,
        worker_heartbeat_repository=worker_heartbeat_repository,
        master_data_repository=master_data_repository,
        hierarchy_repository=hierarchy_repository,
        policy_repository=policy_repository,
        historical_repository=historical_repository,
        prediction_repository=prediction_repository,
        agent_job_repository=agent_job_repository,
        ai_provider=ai_provider,
        embedding_provider=embedding_provider,
        embedding_service=embedding_service,
        master_data_service=master_data_service,
        authorization_service=authorization_service,
        routing_service=routing_service,
        policy_service=policy_service,
        historical_import_service=historical_import_service,
        historical_retrieval_service=historical_retrieval_service,
        duplicate_detection_service=duplicate_detection_service,
        incident_service=incident_service,
        sla_prediction_service=sla_prediction_service,
        recurrence_prediction_service=recurrence_prediction_service,
        prioritization_service=prioritization_service,
        ai_triage_service=ai_triage_service,
        work_order_service=agents.work_orders,
        agent_tools=agents.tools,
        post_submission_workflow=agents.workflow,
        resolution_draft_service=agents.resolution_drafts,
        realtime_broker=realtime_broker,
        telemetry_repository=telemetry_repository,
        observability_service=observability_service,
        notification_service=notification_service,
        complaint_service=complaint_service,
        complaint_workflow_service=complaint_workflow_service,
        intake_service=intake_service,
        conversation_store=conversation_store,
        whatsapp_conversation_store=whatsapp_conversation_store,
        web_conversation_store=web_conversation_store,
        telegram_handler=telegram_handler,
        telegram_adapter=telegram_adapter,
        whatsapp_transport=whatsapp_transport,
        whatsapp_handler=whatsapp_handler,
        whatsapp_adapter=whatsapp_adapter,
        voice_handler=voice_handler,
        verified_whatsapp_drafts=verified_whatsapp_drafts,
        work_order_workflow=work_tasks,
        department_plans=agents.department_plans,
        incident_proof_repository=incident_proof_repository,
        incident_proof_service=incident_proof_service,
    )
