"""Channel-agnostic grievance submission, validation, and status service."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from app.ai.sentiment import SentimentAnalyzer
from app.core.config import Settings
from app.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationAppError,
)
from app.core.logging import APP_LOGGER_NAME
from app.core.security import mask_identifier, redact_contact_details
from app.core.untrusted_report import advisory_report_text
from app.database.engine import NoOpTransactionManager, TransactionManager
from app.embeddings.providers.base import EmbeddingProviderError
from app.historical.services.duplicate_detection_service import DuplicateDetectionService
from app.infrastructure.complaint_repository import InMemoryCategoryRepository
from app.interfaces.agent_jobs import AgentJobRepository
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import CategoryRepository, ComplaintRepository
from app.interfaces.hierarchy import HierarchyRepository
from app.interfaces.master_data import MasterDataRepository
from app.models.agent_jobs import (
    POST_SUBMISSION_JOB,
    AgentJobRecord,
    post_submission_key,
)
from app.models.audit import AuditEntry
from app.models.category_labels import category_labels
from app.models.complaint import (
    TEMPORARY_CATEGORY_CATALOGUE,
    CategoryOption,
    ComplaintRecord,
)
from app.models.enums import (
    ActorType,
    Channel,
    ComplaintStatus,
    NotificationEventType,
    Role,
)
from app.models.ids import generate_complaint_id, parse_complaint_id
from app.models.observability import TelemetryEventRecord
from app.policy.models import (
    AI_TRIAGE_POLICY_COMPONENT_ID,
    PolicyDecision,
    PolicyEvaluationInput,
)
from app.schemas.complaint import ComplaintCreateRequest
from app.services.policy_service import PolicyService
from app.services.routing_service import JurisdictionRoutingService, OfficeResolutionResult

if TYPE_CHECKING:
    from app.notifications.service import UnifiedNotificationService
    from app.realtime.broker import RealtimeEventBroker
    from app.services.observability_service import ObservabilityService

_service_logger = logging.getLogger(f"{APP_LOGGER_NAME}.complaints")


def resolve_category_catalogue(settings: Settings) -> tuple[CategoryOption, ...]:
    """Load configured categories or fall back to the temporary Phase 2 catalogue."""
    if settings.complaint_categories is None:
        return TEMPORARY_CATEGORY_CATALOGUE
    if not settings.complaint_categories:
        raise ValidationAppError(
            "Configured complaint category catalogue cannot be empty.",
            code="invalid_category_catalogue",
        )
    return tuple(CategoryOption.model_validate(item) for item in settings.complaint_categories)


class ComplaintService:
    """Reusable grievance creation and scoped status lookup service across channels."""

    def __init__(
        self,
        *,
        repository: ComplaintRepository,
        audit_sink: AuditSink,
        clock: Clock,
        settings: Settings,
        category_repository: CategoryRepository | None = None,
        transaction_manager: TransactionManager | None = None,
        master_data_repository: MasterDataRepository | None = None,
        hierarchy_repository: HierarchyRepository | None = None,
        routing_service: JurisdictionRoutingService | None = None,
        policy_service: PolicyService | None = None,
        notification_service: UnifiedNotificationService | None = None,
        realtime_broker: RealtimeEventBroker | None = None,
        observability_service: ObservabilityService | None = None,
        duplicate_service: DuplicateDetectionService | None = None,
        agent_jobs: AgentJobRepository | None = None,
    ) -> None:
        self._repository = repository
        self._audit_sink = audit_sink
        self._clock = clock
        self._settings = settings
        self._has_custom_categories = settings.complaint_categories is not None
        self._static_categories = resolve_category_catalogue(settings)
        self._static_categories_by_code = {item.code: item for item in self._static_categories}
        self._category_repository: CategoryRepository = (
            category_repository
            if category_repository is not None
            else InMemoryCategoryRepository(self._static_categories)
        )
        self._tx: TransactionManager = (
            transaction_manager if transaction_manager is not None else NoOpTransactionManager()
        )
        self._master_repo = master_data_repository
        self._hierarchy_repo = hierarchy_repository
        self._routing_service = routing_service
        self._policy_service = policy_service
        self._notification_service = notification_service
        self._realtime_broker = realtime_broker
        self._observability = observability_service
        self._duplicates = duplicate_service
        self._agent_jobs = agent_jobs

    def get_categories(self) -> tuple[CategoryOption, ...]:
        """Return configured fallback categories synchronously."""
        return self._static_categories

    def get_category(self, category_code: str) -> CategoryOption | None:
        """Return matching static category option by normalized code, or None."""
        return self._static_categories_by_code.get(category_code.strip().lower())

    async def list_categories(self) -> Sequence[CategoryOption]:
        """Retrieve active categories from override, authoritative master data, or fallback."""
        if self._has_custom_categories:
            return self._static_categories
        if self._master_repo is not None and await self._master_repo.has_authoritative_categories():
            records = await self._master_repo.list_grievance_categories(
                active_only=True,
                limit=200,
                offset=0,
            )
            by_code: dict[str, CategoryOption] = {}
            for rec in records:
                if rec.category_code not in by_code:
                    by_code[rec.category_code] = CategoryOption(
                        code=rec.category_code,
                        labels=category_labels(rec.category_name),
                    )
            if by_code:
                return tuple(by_code.values())
        return await self._category_repository.list_categories()

    @staticmethod
    def _build_category_option(
        *,
        code: str,
        category_name: str,
        subcategory_code: str | None = None,
    ) -> CategoryOption:
        return CategoryOption(
            code=code,
            subcategory_code=subcategory_code,
            labels=category_labels(category_name),
        )

    async def resolve_category(
        self,
        category_code: str,
        *,
        subcategory_code: str | None = None,
    ) -> CategoryOption | None:
        """Resolve an active category by code (and optional or unique subcategory)."""
        cleaned_sub = (
            subcategory_code.strip().lower()
            if subcategory_code is not None and subcategory_code.strip()
            else None
        )
        if self._has_custom_categories:
            if cleaned_sub is not None:
                return None
            return self.get_category(category_code)

        if self._master_repo is not None:
            try:
                rows = await self._master_repo.list_by_category_code(
                    category_code,
                    active_only=True,
                )
            except ValueError:
                return None

            if cleaned_sub is not None:
                try:
                    matched = await self._master_repo.get_grievance_category(
                        category_code,
                        subcategory_code=cleaned_sub,
                        active_only=True,
                    )
                except ValueError:
                    return None
                if matched is None:
                    return None
                return self._build_category_option(
                    code=matched.category_code,
                    category_name=matched.category_name,
                    subcategory_code=matched.subcategory_code,
                )

            if rows:
                first = rows[0]
                return self._build_category_option(
                    code=first.category_code,
                    category_name=first.category_name,
                    subcategory_code=first.subcategory_code if len(rows) == 1 else None,
                )

            # Deactivated master categories fail closed and never fall back to temporary codes.
            if await self._master_repo.list_by_category_code(category_code, active_only=False):
                return None

            norm_input = category_code.strip().lower()
            active_sub_matches = []
            inactive_sub_seen = False
            offset = 0
            while True:
                page = await self._master_repo.list_grievance_categories(
                    active_only=False,
                    limit=200,
                    offset=offset,
                )
                for item in page:
                    if item.subcategory_code == norm_input:
                        if item.is_active:
                            active_sub_matches.append(item)
                        else:
                            inactive_sub_seen = True
                if len(page) < 200:
                    break
                offset += 200

            if len(active_sub_matches) == 1:
                only = active_sub_matches[0]
                return self._build_category_option(
                    code=only.category_code,
                    category_name=only.category_name,
                    subcategory_code=only.subcategory_code,
                )
            if len(active_sub_matches) > 1 or inactive_sub_seen:
                return None

        return await self._category_repository.get_by_code(category_code)

    def validate_description(self, raw_text: str) -> str:
        """Validate complaint description length and strip surrounding whitespace."""
        cleaned = raw_text.strip()
        if not cleaned:
            raise ValidationAppError(
                "Complaint description cannot be empty.",
                code="empty_description",
            )
        min_len = self._settings.complaint_description_min_length
        max_len = self._settings.complaint_description_max_length
        if len(cleaned) < min_len:
            raise ValidationAppError(
                f"Complaint description must be at least {min_len} characters.",
                code="description_too_short",
            )
        if len(cleaned) > max_len:
            raise ValidationAppError(
                f"Complaint description cannot exceed {max_len} characters.",
                code="description_too_long",
            )
        return cleaned

    async def names_no_area(self, location: str) -> bool:
        """Say whether the place names no taluka, town or village we know."""
        return self._routing_service is not None and await self._routing_service.names_no_area(
            location
        )

    def validate_location(self, raw_text: str) -> str:
        """Validate location string and strip surrounding whitespace."""
        cleaned = raw_text.strip()
        if not cleaned:
            raise ValidationAppError(
                "Complaint location cannot be empty.",
                code="empty_location",
            )
        min_len = self._settings.complaint_location_min_length
        max_len = self._settings.complaint_location_max_length
        if len(cleaned) < min_len:
            raise ValidationAppError(
                f"Complaint location must be at least {min_len} characters.",
                code="location_too_short",
            )
        if len(cleaned) > max_len:
            raise ValidationAppError(
                f"Complaint location cannot exceed {max_len} characters.",
                code="location_too_long",
            )
        return cleaned

    async def _recorded_ai_confidence(
        self,
        *,
        ai_decision_id: str | None,
        channel_ref: str,
        category_code: str,
    ) -> float | None:
        """Return the confidence our own triage stored for this citizen and category.

        A client may name a decision but never supply the score. Any mismatch returns None,
        which sends the complaint to human review.
        """
        if self._policy_service is None or not ai_decision_id:
            return None
        try:
            decision = await self._policy_service.get_decision(UUID(ai_decision_id))
        except (ValueError, NotFoundError):
            return None
        owner = mask_identifier(
            channel_ref, visible_tail=2 if decision.identity_hiding_required else 4
        )
        if (
            decision.requested_by_actor_type != ActorType.AI_SYSTEM
            or decision.requested_by_component_id != AI_TRIAGE_POLICY_COMPONENT_ID
            or decision.complaint_id is not None
            or decision.category_code != category_code
            or decision.protected_identity_preview != owner
        ):
            return None
        return decision.confidence_input

    async def validate_administrative_unit(self, unit_id: UUID) -> None:
        if self._routing_service is None:
            raise ValidationAppError("Administrative hierarchy is unavailable.")
        await self._routing_service.validate_active_unit(unit_id)

    async def create_complaint(
        self,
        payload: ComplaintCreateRequest,
        *,
        ai_summary: str | None = None,
        request_id: str | None = None,
        before_commit: Callable[[ComplaintRecord, PolicyDecision | None], Awaitable[None]]
        | None = None,
        verified_whatsapp: bool = False,
    ) -> ComplaintRecord:
        """Validate, confirm, atomically persist, and audit a grievance submission.

        before_commit runs in the same transaction, for a new complaint only. An error in it
        cancels the submission.
        The summary comes from our own intake, never from the client's request.
        """
        if not payload.confirmed_by_submitter:
            raise ValidationAppError(
                "Explicit submitter confirmation is required before complaint creation.",
                code="confirmation_required",
            )

        channel_ref = payload.channel_user_ref.strip()
        if not channel_ref:
            raise ValidationAppError(
                "Channel user reference is required.",
                code="invalid_channel_user_ref",
            )

        idem_key = payload.idempotency_key.strip() if payload.idempotency_key else None
        if idem_key:
            existing = await self._repository.get_by_idempotency_key(
                originating_channel=payload.originating_channel,
                channel_user_ref=channel_ref,
                idempotency_key=idem_key,
            )
            if existing is not None:
                return existing

        category = await self.resolve_category(
            payload.category_code,
            subcategory_code=payload.subcategory_code,
        )
        if category is None:
            raise ValidationAppError(
                f"Unsupported grievance category '{payload.category_code}'.",
                code="invalid_category",
            )

        description = self.validate_description(payload.description)
        location = self.validate_location(payload.location)

        ai_confidence = await self._recorded_ai_confidence(
            ai_decision_id=payload.ai_decision_id,
            channel_ref=channel_ref,
            category_code=category.code,
        )

        policy_jurisdiction: str | None = None
        policy_taluka: str | None = None
        admin_unit_id = payload.administrative_unit_id
        place_unit_id = admin_unit_id
        if self._routing_service is not None:
            place_unit_id = await self._routing_service.place_for_officer(admin_unit_id, location)
        if admin_unit_id is not None:
            if self._routing_service is not None:
                await self._routing_service.validate_active_unit(admin_unit_id)
                (
                    policy_jurisdiction,
                    policy_taluka,
                ) = await self._routing_service.extract_policy_geography(admin_unit_id)
            elif self._hierarchy_repo is not None:
                unit = await self._hierarchy_repo.get_unit_by_id(admin_unit_id)
                if unit is None or not unit.is_active:
                    raise ValidationAppError(
                        f"Administrative unit '{admin_unit_id}' does not exist or is inactive.",
                        code="invalid_administrative_unit",
                    )
            else:
                raise ValidationAppError(
                    "Administrative hierarchy validation is not configured.",
                    code="hierarchy_not_configured",
                )
        elif self._routing_service is not None:
            _, policy_taluka = await self._routing_service.extract_policy_geography(place_unit_id)

        now = self._clock.now_utc()
        complaint_id = generate_complaint_id(issued_at=now)
        masked_ref = mask_identifier(channel_ref)

        sentiment_res = SentimentAnalyzer(settings=self._settings, clock=self._clock).analyze(
            description
        )
        record = ComplaintRecord(
            complaint_id=complaint_id,
            originating_channel=payload.originating_channel,
            channel_user_ref=channel_ref,
            channel_identity_verified=(
                verified_whatsapp and payload.originating_channel is Channel.WHATSAPP
            ),
            language=payload.language,
            category_code=category.code,
            category_label=category.label_for(payload.language),
            description=description,
            location=location,
            urgency=payload.urgency,
            status=ComplaintStatus.AWAITING_REVIEW,
            confirmed_by_submitter=True,
            idempotency_key=idem_key,
            administrative_unit_id=admin_unit_id,
            sentiment_label=sentiment_res.label if sentiment_res is not None else None,
            sentiment_confidence=(sentiment_res.confidence if sentiment_res is not None else None),
            sentiment_provider=sentiment_res.provider if sentiment_res is not None else None,
            sentiment_analyzed_at=(
                sentiment_res.analyzed_at if sentiment_res is not None else None
            ),
            ai_summary=redact_contact_details(ai_summary) if ai_summary else None,
            created_at=now,
            updated_at=now,
        )

        policy_dept: str | None = None
        policy_sensitive = False
        policy_human_review = True
        async with self._tx.transaction():
            if self._policy_service is not None:
                await self._policy_service.lock_runtime_version()
            persisted = await self._repository.create(record)
            if persisted.complaint_id == complaint_id:
                await self._audit_sink.record(
                    AuditEntry(
                        complaint_id=persisted.complaint_id,
                        actor_type=ActorType.USER,
                        actor_id=f"{persisted.originating_channel.value}:{masked_ref}",
                        action="complaint_submitted",
                        timestamp=now,
                        request_id=request_id,
                        metadata={
                            "channel": persisted.originating_channel.value,
                            "language": persisted.language.value,
                            "category_code": persisted.category_code,
                            "urgency": persisted.urgency.value,
                            "channel_identity_verified": persisted.channel_identity_verified,
                            **(
                                {"ai_decision_id": payload.ai_decision_id}
                                if payload.ai_decision_id
                                else {}
                            ),
                            **(
                                {"original_message_preserved": True}
                                if payload.original_message
                                else {}
                            ),
                        },
                    )
                )
                _, ignored_instruction = advisory_report_text(
                    payload.original_message or description
                )
                if ignored_instruction:
                    await self._audit_sink.record(
                        AuditEntry(
                            complaint_id=persisted.complaint_id,
                            actor_type=ActorType.SYSTEM,
                            actor_id="system:complaint_intake",
                            action="untrusted_instruction_ignored",
                            timestamp=now,
                            reason="Intake cannot authorize privileged actions.",
                            request_id=request_id,
                            metadata={"reason_code": "unauthorized_action"},
                        )
                    )
                office_result: OfficeResolutionResult | None = None
                decision: PolicyDecision | None = None
                if self._policy_service is not None:
                    decision = await self._policy_service.evaluate(
                        PolicyEvaluationInput(
                            complaint_id=persisted.complaint_id,
                            category_code=persisted.category_code,
                            subcategory_code=category.subcategory_code,
                            jurisdiction=policy_jurisdiction,
                            taluka=policy_taluka,
                            classification_confidence=ai_confidence,
                            requested_by_actor_id=(
                                f"{persisted.originating_channel.value}:{masked_ref}"
                            ),
                            requested_by_actor_type=ActorType.SYSTEM,
                            protected_identity_ref=channel_ref,
                        ),
                        request_id=request_id,
                    )
                    if decision.selected_department is not None:
                        policy_dept = decision.selected_department.department_code
                    policy_sensitive = decision.sensitive
                    policy_human_review = decision.requires_human_review
                    await self._policy_service.save_initial_runtime(
                        persisted,
                        policy_taluka,
                        payload.policy_answers,
                    )
                if (
                    admin_unit_id is not None
                    and self._routing_service is not None
                    and not (policy_sensitive and policy_dept is None)
                ):
                    office_result = await self._routing_service.resolve_office(
                        administrative_unit_id=admin_unit_id,
                        department_code=policy_dept,
                    )
                resolved_office_id = office_result.office_id if office_result is not None else None
                officer_result = None
                if self._routing_service is not None:
                    officer_result = await self._routing_service.resolve_officer(
                        administrative_unit_id=place_unit_id,
                        assigned_office_id=resolved_office_id,
                        department_code=policy_dept,
                        sensitive=policy_sensitive,
                    )
                if self._routing_service is not None and (
                    policy_dept is not None
                    or resolved_office_id is not None
                    or (officer_result is not None and officer_result.officer_id is not None)
                ):
                    chosen_officer = officer_result.officer_id if officer_result else None
                    persisted = await self._repository.set_initial_routing(
                        complaint_id=persisted.complaint_id,
                        department_code=policy_dept,
                        assigned_office_id=resolved_office_id,
                        updated_at=now,
                        officer_id=chosen_officer,
                        assigned_at=now if chosen_officer else None,
                        routing_status=officer_result.routing_status
                        if officer_result
                        else ("awaiting_officer" if policy_dept else "pending_routing"),
                        routing_failure_reason=(
                            None
                            if chosen_officer or officer_result is None
                            else officer_result.reason
                        ),
                        policy_decision_id=decision.decision_id if decision else None,
                    )
                    if officer_result is not None and chosen_officer:
                        await self._audit_sink.record(
                            AuditEntry(
                                complaint_id=persisted.complaint_id,
                                actor_type=ActorType.SYSTEM,
                                actor_id="officer-routing",
                                action="officer_chosen_by_area_and_department",
                                timestamp=now,
                                reason=officer_result.reason,
                                request_id=request_id,
                                metadata={
                                    "officer_id": chosen_officer,
                                    "department_code": policy_dept,
                                    "place_confirmed": admin_unit_id is not None,
                                },
                            )
                        )
                if before_commit is not None:
                    await before_commit(persisted, decision)
            if (
                persisted.complaint_id == complaint_id
                and self._duplicates is not None
                and self._agent_jobs is None
            ):
                # The queued agents index the complaint themselves.
                duplicate_service = self._duplicates

                async def refresh_case_index() -> None:
                    try:
                        await duplicate_service.index_complaint(persisted)
                    except (EmbeddingProviderError, ServiceUnavailableError):
                        return  # The background indexer retries deferred vectors.

                self._tx.after_commit(refresh_case_index)

            if persisted.complaint_id == complaint_id and self._agent_jobs is not None:
                # Saved with the complaint, so the agents can never miss or precede it.
                await self._agent_jobs.enqueue(
                    AgentJobRecord(
                        job_type=POST_SUBMISSION_JOB,
                        complaint_id=complaint_id,
                        idempotency_key=post_submission_key(complaint_id),
                        run_after=now,
                        correlation_id=request_id,
                        created_at=now,
                        updated_at=now,
                    )
                )
            if persisted.complaint_id == complaint_id and self._realtime_broker is not None:
                broker = self._realtime_broker
                comp_ref = persisted
                dept_ref = policy_dept
                event_roles = (
                    (Role.SUPERVISOR, Role.ADMIN, Role.STUDENT)
                    if policy_sensitive and policy_dept is None
                    else (Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT)
                )

                async def _publish_created() -> None:
                    await broker.publish(
                        event_type="complaint.created",
                        complaint_id=comp_ref.complaint_id,
                        department_code=dept_ref,
                        originating_channel=comp_ref.originating_channel,
                        target_roles=event_roles,
                        target_actor_ids=(comp_ref.channel_user_ref,),
                        payload={
                            "complaint_id": comp_ref.complaint_id,
                            "channel": comp_ref.originating_channel.value,
                            "category_code": comp_ref.category_code,
                            "status": comp_ref.status.value,
                            "urgency": comp_ref.urgency.value,
                        },
                    )

                self._tx.after_commit(_publish_created)

        if persisted.complaint_id == complaint_id:
            _service_logger.info(
                "Complaint submitted",
                extra={
                    "context": {
                        "complaint_id": persisted.complaint_id,
                        "channel": persisted.originating_channel.value,
                        "user_ref_masked": masked_ref,
                        "category_code": persisted.category_code,
                        "urgency": persisted.urgency.value,
                    }
                },
            )
            if self._notification_service is not None:
                await self._notification_service.notify_event(
                    event_type=NotificationEventType.COMPLAINT_REGISTERED,
                    recipient_user_ref=persisted.channel_user_ref,
                    originating_channel=persisted.originating_channel,
                    complaint_id=persisted.complaint_id,
                    category_code=persisted.category_code,
                    language=persisted.language,
                    status_label=persisted.status.value,
                    department_code=policy_dept,
                    known_sensitive=policy_sensitive,
                    idempotency_prefix=f"reg:{persisted.complaint_id}",
                    request_id=request_id,
                )
            if self._observability is not None:
                try:
                    exec_id = f"cmp-{persisted.complaint_id}"
                    spans = [
                        TelemetryEventRecord(
                            execution_id=exec_id,
                            correlation_id=request_id,
                            complaint_id=persisted.complaint_id,
                            span_id=f"{exec_id}:intake",
                            component_id="unified_intake",
                            component_type="intake",
                            event_type="complaint_intake",
                            status="completed",
                            provider_name="internal",
                            input_summary={"channel": persisted.originating_channel.value},
                            output_summary={"category_code": persisted.category_code},
                            started_at=now,
                            completed_at=now,
                            created_at=now,
                        ),
                        TelemetryEventRecord(
                            execution_id=exec_id,
                            correlation_id=request_id,
                            complaint_id=persisted.complaint_id,
                            span_id=f"{exec_id}:policy",
                            component_id="deterministic_policy_engine",
                            component_type="policy_engine",
                            event_type="policy_evaluated",
                            status="completed",
                            provider_name="internal",
                            model_name=self._settings.policy_version,
                            output_summary={
                                "requires_human_review": policy_human_review,
                                "selected_department": policy_dept,
                            },
                            started_at=now,
                            completed_at=now,
                            created_at=now,
                        ),
                        TelemetryEventRecord(
                            execution_id=exec_id,
                            correlation_id=request_id,
                            complaint_id=persisted.complaint_id,
                            span_id=f"{exec_id}:complaint",
                            component_id="complaint_service",
                            component_type="backend_service",
                            event_type="complaint_persisted",
                            status="completed",
                            provider_name="internal",
                            output_summary={"status": persisted.status.value},
                            started_at=now,
                            completed_at=now,
                            created_at=now,
                        ),
                    ]
                    if self._notification_service is not None:
                        spans.append(
                            TelemetryEventRecord(
                                execution_id=exec_id,
                                correlation_id=request_id,
                                complaint_id=persisted.complaint_id,
                                span_id=f"{exec_id}:notify",
                                component_id="notification_service",
                                component_type="notification",
                                event_type="notification_dispatched",
                                status="completed",
                                provider_name="internal",
                                output_summary={"channel": persisted.originating_channel.value},
                                started_at=now,
                                completed_at=now,
                                created_at=now,
                            )
                        )
                    await self._observability.record_spans(spans)
                except Exception as exc:
                    _service_logger.warning(
                        "Complaint observability span persistence skipped safely",
                        extra={"context": {"error_type": type(exc).__name__}},
                    )
        return persisted

    async def list_for_channel_user(
        self,
        *,
        originating_channel: Channel,
        channel_user_ref: str,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[ComplaintRecord]:
        """Retrieve complaints belonging strictly to the requesting channel identity."""
        cleaned_ref = channel_user_ref.strip()
        if not cleaned_ref:
            raise ValidationAppError(
                "Channel user reference is required.",
                code="invalid_channel_user_ref",
            )
        return await self._repository.list_by_channel_user(
            originating_channel=originating_channel,
            channel_user_ref=cleaned_ref,
            limit=limit,
            offset=offset,
        )

    async def get_status_for_channel_user(
        self,
        *,
        complaint_id: str,
        originating_channel: Channel,
        channel_user_ref: str,
    ) -> ComplaintRecord:
        """Retrieve a single complaint status only if owned by the requesting identity."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        cleaned_ref = channel_user_ref.strip()
        if not cleaned_ref:
            raise ValidationAppError(
                "Channel user reference is required.",
                code="invalid_channel_user_ref",
            )

        record = await self._repository.get_by_id(cleaned_id)
        if record is None:
            raise NotFoundError(f"Complaint '{cleaned_id}' was not found.")
        if (
            record.originating_channel != originating_channel
            or record.channel_user_ref != cleaned_ref
        ):
            raise AuthorizationError("You do not have permission to access this complaint.")
        return record

    async def update_status(
        self,
        *,
        complaint_id: str,
        new_status: ComplaintStatus,
        actor_id: str,
        actor_type: ActorType = ActorType.SYSTEM,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> ComplaintRecord:
        """Atomically update complaint status and append an immutable audit record."""
        cleaned_id = complaint_id.strip().upper()
        parse_complaint_id(cleaned_id)
        if new_status in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}:
            if actor_type != ActorType.SYSTEM:
                raise AuthorizationError(
                    "Staff resolution and closure transitions must use ComplaintWorkflowService."
                )
            existing = await self._repository.get_by_id(cleaned_id)
            if existing is None:
                raise NotFoundError(f"Complaint '{cleaned_id}' was not found.")
            confirmed_ok = (
                existing.status != ComplaintStatus.REOPENED
                and existing.resolution_proposed_at is not None
                and existing.citizen_resolution_confirmed_at is not None
                and existing.citizen_resolution_confirmed_at >= existing.resolution_proposed_at
                and (
                    existing.last_disputed_at is None
                    or existing.citizen_resolution_confirmed_at >= existing.last_disputed_at
                )
            )
            if not confirmed_ok:
                raise ConflictError(
                    "Complaints cannot be resolved or closed without prior citizen resolution "
                    "confirmation.",
                    code="citizen_confirmation_required",
                )
        now = self._clock.now_utc()

        async with self._tx.transaction():
            updated = await self._repository.update_status(
                complaint_id=cleaned_id,
                new_status=new_status,
                updated_at=now,
            )
            await self._audit_sink.record(
                AuditEntry(
                    complaint_id=updated.complaint_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    action="complaint_status_updated",
                    timestamp=now,
                    reason=reason,
                    request_id=request_id,
                    metadata={"status": updated.status.value},
                )
            )
            if self._realtime_broker is not None:
                broker_sc = self._realtime_broker
                upd_ref = updated

                async def _publish_status_changed() -> None:
                    await broker_sc.publish(
                        event_type="complaint.status_changed",
                        complaint_id=upd_ref.complaint_id,
                        department_code=upd_ref.assigned_department_code,
                        originating_channel=upd_ref.originating_channel,
                        target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                        target_actor_ids=(upd_ref.channel_user_ref,),
                        payload={
                            "complaint_id": upd_ref.complaint_id,
                            "status": upd_ref.status.value,
                            "department_code": upd_ref.assigned_department_code,
                        },
                    )

                self._tx.after_commit(_publish_status_changed)
        if self._notification_service is not None:
            await self._notification_service.notify_event(
                event_type=NotificationEventType.STATUS_CHANGED,
                recipient_user_ref=updated.channel_user_ref,
                originating_channel=updated.originating_channel,
                complaint_id=updated.complaint_id,
                category_code=updated.category_code,
                language=updated.language,
                status_label=updated.status.value,
                idempotency_prefix=f"status:{updated.complaint_id}:{updated.status.value}:{int(now.timestamp())}",
                request_id=request_id,
            )
        return updated
