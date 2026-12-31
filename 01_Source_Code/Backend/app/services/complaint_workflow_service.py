"""Officer complaint management, citizen tracking, clarification, and dispute workflows."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any, cast
from uuid import UUID, uuid4

from app.core.errors import AuthorizationError, ConflictError, NotFoundError, ValidationAppError
from app.core.security import ActorContext, mask_identifier, redact_contact_details
from app.database.engine import NoOpTransactionManager, TransactionManager
from app.historical.services.duplicate_detection_service import DuplicateDetectionService
from app.historical.services.incident_service import IncidentService
from app.historical.services.retrieval_service import HistoricalRetrievalService
from app.interfaces.agent_jobs import AgentJobRepository
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository, ResolutionReviewGate
from app.interfaces.historical import HistoricalRepository
from app.interfaces.master_data import MasterDataRepository
from app.interfaces.phase8 import CommunicationRepository
from app.interfaces.policy import PolicyRepository
from app.interfaces.prediction import ComplaintPolicyContext
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import (
    ActorType,
    CanonicalRole,
    Channel,
    CommunicationEntryType,
    CommunicationVisibility,
    ComplaintStatus,
    NotificationChannel,
    NotificationEventType,
    Role,
    UrgencyLevel,
)
from app.models.ids import parse_complaint_id
from app.models.phase8 import ComplaintCommunicationRecord
from app.models.prediction import RiskLevel
from app.notifications.service import UnifiedNotificationService
from app.policy.models import PolicyDecision, routed_department_code_for
from app.prediction.services.prioritization_service import PrioritizationService
from app.prediction.services.sla_prediction_service import SLAPredictionService, SLAWorkload
from app.realtime.broker import RealtimeEventBroker
from app.schemas.work_orders import StaffTask, WorkOrderResponse
from app.services.authorization_service import (
    ActorReach,
    ComplaintAccessAction,
    HierarchicalAuthorizationService,
)
from app.services.complaint_escalation import ComplaintEscalation
from app.services.filing_progress import (
    CHECK_WINDOW,
    FilingItem,
    FilingResponse,
    filing_agents,
    filing_state,
    filing_steps,
)
from app.services.policy_service import PolicyService
from app.services.routing_service import JurisdictionRoutingService
from app.services.work_order_workflow import WorkOrderWorkflow

_SCAN_BATCH_SIZE = 500
_LOOP_STOPPED = "complaint_transfer_loop_stopped"


@dataclass(frozen=True, slots=True)
class OfficerDashboardSummary:
    """Live backend KPI metrics powering the unified officer & supervisor dashboard."""

    total_complaints: int
    open_complaints: int
    pending_complaints: int
    resolved_complaints: int
    overdue_complaints: int
    high_risk_complaints: int
    active_incidents: int
    awaiting_human_review: int
    pending_recommendations: int
    reopened_complaints: int
    computed_at: datetime


@dataclass(frozen=True, slots=True)
class StaffComplaintSummaryItem:
    """Officer queue row enriched with policy, incident, and SLA indicators."""

    record: ComplaintRecord
    masked_reporter_ref: str
    is_sensitive: bool
    requires_human_review: bool
    requires_identity_hiding: bool
    assigned_department_code: str | None
    assigned_officer_id: str | None
    incident_id: str | None
    sla_risk_level: str | None
    sla_breach_probability: float | None
    is_already_overdue: bool


@dataclass(frozen=True, slots=True)
class TransferRight:
    """Whether the caller may move a complaint to another department now, and if not, why."""

    allowed: bool
    reason: str | None = None
    # An officer moves a case back to a department that had it only through a supervisor.
    came_from: str | None = None
    # Every department that already passed the case on, so A, B, C and A again is a loop too.
    visited: tuple[str, ...] = ()
    may_name_officer: bool = False


@dataclass(frozen=True, slots=True)
class StaffComplaintDetail:
    """Comprehensive complaint workspace bundle for authorized officers/supervisors/admins."""

    record: ComplaintRecord
    masked_reporter_ref: str
    policy_decisions: tuple[PolicyDecision, ...]
    communications: tuple[ComplaintCommunicationRecord, ...]
    audit_entries: tuple[AuditEntry, ...]
    sla_prediction: Any
    historical_evidence: Any
    related_candidates: Any
    incidents: tuple[Any, ...]
    recommendations: tuple[Any, ...]
    can_manage: bool = False
    # The stored area the place names. Read from the citizen's words, so never proof.
    area_name: str | None = None


# The department has to act. A proposed fix waits for the citizen instead.
_OFFICER_STATUSES = {
    ComplaintStatus.AWAITING_REVIEW,
    ComplaintStatus.UNDER_REVIEW,
    ComplaintStatus.CLARIFICATION_REQUESTED,
    ComplaintStatus.REOPENED,
}


def _is_sensitive_or_review_protected(
    decisions: tuple[PolicyDecision, ...],
) -> tuple[bool, bool, bool]:
    if not decisions:
        return False, True, False
    # Monotonic across all recorded decisions: a later evaluation cannot downgrade sensitivity.
    return (
        any(bool(d.sensitive) for d in decisions),
        any(bool(d.requires_human_review) for d in decisions),
        any(bool(d.identity_hiding_required) for d in decisions),
    )


def _awaits_person(decisions: tuple[PolicyDecision, ...]) -> bool:
    """Tell whether a person must decide now; sign-off rules keep using every past decision."""
    if not decisions:
        return True
    return decisions[0].requires_human_review or any(bool(d.sensitive) for d in decisions)


def _has_valid_citizen_confirmation(record: ComplaintRecord) -> bool:
    """Return True only when the latest proposed resolution was confirmed and not disputed."""
    if record.status == ComplaintStatus.REOPENED:
        return False
    if record.resolution_proposed_at is None or record.citizen_resolution_confirmed_at is None:
        return False
    if record.citizen_resolution_confirmed_at < record.resolution_proposed_at:
        return False
    return not (
        record.last_disputed_at is not None
        and record.citizen_resolution_confirmed_at < record.last_disputed_at
    )


def _policy_contexts_from_decisions(
    decisions_by_cid: dict[str, tuple[PolicyDecision, ...]],
) -> dict[str, ComplaintPolicyContext]:
    out: dict[str, ComplaintPolicyContext] = {}
    for cid, decs in decisions_by_cid.items():
        if not decs:
            continue
        latest = decs[0]
        intake = decs[-1]
        out[cid] = ComplaintPolicyContext(
            sla_days=latest.sla_days,
            department_code=(
                intake.selected_department.department_code
                if intake.selected_department is not None
                else None
            ),
            jurisdiction=latest.jurisdiction,
            taluka=latest.taluka,
            sensitive=latest.sensitive,
            requires_human_review=latest.requires_human_review,
        )
    return out


class ComplaintWorkflowService:
    """Authoritative backend coordinator for officer actions and citizen tracking/disputes."""

    def __init__(
        self,
        *,
        complaint_repository: ComplaintRepository,
        communication_repository: CommunicationRepository,
        audit_sink: AuditSink,
        clock: Clock,
        policy_repository: PolicyRepository | None = None,
        master_data_repository: MasterDataRepository | None = None,
        historical_repository: HistoricalRepository | None = None,
        incident_service: IncidentService | None = None,
        duplicate_service: DuplicateDetectionService | None = None,
        retrieval_service: HistoricalRetrievalService | None = None,
        sla_service: SLAPredictionService | None = None,
        prioritization_service: PrioritizationService | None = None,
        notification_service: UnifiedNotificationService | None = None,
        realtime_broker: RealtimeEventBroker | None = None,
        transaction_manager: TransactionManager | None = None,
        execution_repository: ResolutionReviewGate | None = None,
        work_tasks: WorkOrderWorkflow | None = None,
        policy_service: PolicyService | None = None,
        escalation: ComplaintEscalation | None = None,
        authorization_service: HierarchicalAuthorizationService | None = None,
        legacy_department_access: bool = True,
        routing_service: JurisdictionRoutingService | None = None,
        agent_jobs: AgentJobRepository | None = None,
        photo_proof_required: bool = False,
    ) -> None:
        self._photo_proof_required = photo_proof_required
        self._routing = routing_service
        self._complaints = complaint_repository
        self._comms = communication_repository
        self._audit = audit_sink
        self._clock = clock
        self._policy_repo = policy_repository
        self._master_repo = master_data_repository
        self._historical_repo = historical_repository
        self._incident_service = incident_service
        self._duplicate_service = duplicate_service
        self._retrieval_service = retrieval_service
        self._sla_service = sla_service
        self._prioritization_service = prioritization_service
        self._notifications = notification_service
        self._realtime = realtime_broker
        self._tx = transaction_manager or NoOpTransactionManager()
        self._execution = execution_repository
        self._work_tasks = work_tasks
        self._policy_service = policy_service
        self._escalation = escalation
        self._auth = authorization_service
        self._legacy_department_access = legacy_department_access
        self._agent_jobs = agent_jobs

    def _schedule_realtime_post_commit(
        self,
        *,
        event_type: str,
        complaint_id: str | None = None,
        department_code: str | None = None,
        originating_channel: Channel | None = None,
        target_roles: tuple[Role, ...] = (),
        target_actor_ids: tuple[str, ...] = (),
        payload: dict[str, Any] | None = None,
    ) -> None:
        if self._realtime is None:
            return
        broker = self._realtime

        async def _publish() -> None:
            await broker.publish(
                event_type=event_type,
                complaint_id=complaint_id,
                department_code=department_code,
                originating_channel=originating_channel,
                target_roles=target_roles,
                target_actor_ids=target_actor_ids,
                payload=payload or {},
            )

        self._tx.after_commit(_publish)

    async def _use_hierarchy_scope(self, actor: ActorContext) -> bool:
        """True when canonical postings govern access instead of legacy department claims."""
        canonical = actor.canonical_role
        if canonical in {CanonicalRole.AUTHORITY_HEAD, CanonicalRole.COLLECTOR}:
            return True
        if actor.role in {CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR}:
            return True
        if not self._legacy_department_access and canonical in {
            CanonicalRole.LOCAL_OFFICER,
            CanonicalRole.LOCAL_SUPERVISOR,
        }:
            return True
        return bool(
            self._auth is not None
            and canonical in {CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR}
            and await self._auth.has_posting(actor)
        )

    @staticmethod
    def _may_view_unplaced(
        actor: ActorContext,
        record: ComplaintRecord,
        decisions: tuple[PolicyDecision, ...],
        reach: ActorReach,
    ) -> bool:
        """A supervisor for all departments may look at ordinary cases without a confirmed area."""
        return (
            actor.canonical_role is CanonicalRole.LOCAL_SUPERVISOR
            and not actor.department_code
            and record.administrative_unit_id is None
            and record.assigned_office_id is None
            and any(
                scope.assignment_role is CanonicalRole.LOCAL_SUPERVISOR
                and scope.office_department_id is None
                for scope in reach.scopes
            )
            # Without a stored decision nobody knows yet whether the case is sensitive.
            and bool(decisions)
            and not any(d.sensitive or d.identity_hiding_required for d in decisions)
        )

    async def _can_access_staff_record(
        self,
        actor: ActorContext,
        record: ComplaintRecord,
        *,
        decisions: tuple[PolicyDecision, ...] = (),
        action: ComplaintAccessAction = ComplaintAccessAction.READ,
        reach: ActorReach | None = None,
    ) -> bool:
        canonical = actor.canonical_role
        if canonical is None or canonical is CanonicalRole.CITIZEN:
            return False
        viewing = action is ComplaintAccessAction.VIEW
        if viewing:
            # Whoever may read a case may also look at it.
            action = ComplaintAccessAction.READ
        dept = routed_department_code_for(record, decisions)
        if canonical is CanonicalRole.SYSTEM_ADMIN:
            # Administrators may look a case up for support. They never change or decide one.
            return action is ComplaintAccessAction.READ

        if reach is not None or await self._use_hierarchy_scope(actor):
            if self._auth is None:
                return False
            reach = reach or await self._auth.load_reach(actor)
            if viewing and self._may_view_unplaced(actor, record, decisions, reach):
                return True
            if (
                record.assigned_officer_id == actor.actor_id
                and canonical is not CanonicalRole.COLLECTOR
                and any(
                    scope.assignment_role is canonical
                    for scope in reach.scopes
                )
                and not (
                    canonical is CanonicalRole.LOCAL_OFFICER
                    and action is ComplaintAccessAction.SIGN_OFF_SENSITIVE
                )
            ):
                # The case was given to this person, also when its place is not known.
                return True
            if (
                canonical is CanonicalRole.LOCAL_OFFICER
                and actor.department_code
                and dept != actor.department_code.strip().lower()
            ):
                return False
            if (
                record.administrative_unit_id is None
                and record.assigned_office_id is None
                and record.assigned_officer_id in reach.officers
            ):
                # The place is known only from the citizen's words, but the officer is theirs.
                return True
            return await self._auth.can_access_complaint(
                actor,
                action=action,
                complaint_unit_id=record.administrative_unit_id,
                complaint_office_id=record.assigned_office_id,
                complaint_department_code=dept,
                reach=reach,
            )

        # Explicit legacy compatibility adapter for unposted legacy Role.OFFICER/SUPERVISOR tokens.
        if (
            canonical in {CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR}
            and actor.department_code
        ):
            return dept == actor.department_code.strip().lower()
        return canonical in {CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR}

    async def _enforce_staff_department_scope(
        self,
        actor: ActorContext,
        record: ComplaintRecord,
        *,
        decisions: tuple[PolicyDecision, ...] = (),
        action: ComplaintAccessAction = ComplaintAccessAction.READ,
    ) -> None:
        """Enforce centralized hierarchical scope, falling back only for unposted legacy staff."""
        if not await self._can_access_staff_record(
            actor,
            record,
            decisions=decisions,
            action=action,
        ):
            raise AuthorizationError(
                "Complaint belongs to a jurisdiction or department outside your assigned scope."
            )

    async def _lock_and_get(self, complaint_id: str) -> ComplaintRecord:
        """Read a complaint under its row lock, so a status decision cannot use an old copy."""
        if self._execution is not None:
            await self._execution.lock_complaint(complaint_id)
        record = await self._complaints.get_by_id(complaint_id)
        if record is None:
            raise NotFoundError(f"Complaint '{complaint_id}' was not found.")
        return record

    async def enforce_complaint_department_scope(
        self,
        actor: ActorContext,
        complaint_id: str,
        *,
        lock: bool = False,
        action: ComplaintAccessAction = ComplaintAccessAction.READ,
    ) -> ComplaintRecord:
        """Return the complaint if the caller may see it; `lock` holds it for a transaction."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        record = (
            await self._lock_and_get(cleaned) if lock else await self._complaints.get_by_id(cleaned)
        )
        if record is None:
            raise NotFoundError(f"Complaint '{cleaned}' was not found.")
        decs = (
            await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
            if self._policy_repo is not None
            else ()
        )
        await self._enforce_staff_department_scope(
            actor,
            record,
            decisions=decs,
            action=action,
        )
        return record

    async def enforce_change_without_department(
        self, actor: ActorContext, complaint_id: str | None
    ) -> None:
        """Check the area for staff whom the department check of a task or suggestion skips."""
        if (
            complaint_id
            and not actor.department_code
            and actor.canonical_role
            in {CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR}
        ):
            await self.enforce_complaint_department_scope(
                actor, complaint_id, action=ComplaintAccessAction.MANAGE
            )

    async def policy_decisions(self, complaint_id: str) -> tuple[PolicyDecision, ...]:
        """Return the recorded decisions of a case that was already checked, newest first."""
        if self._policy_repo is None:
            return ()
        return tuple(
            await self._policy_repo.list_decisions_for_complaint(complaint_id, limit=10_000)
        )

    async def _open_cases(
        self, actor: ActorContext, ids: Sequence[str], action: ComplaintAccessAction
    ) -> dict[str, tuple[ComplaintRecord, bool]]:
        """Read cases and tell for each whether the caller may open it."""
        decisions = (
            await self._policy_repo.list_decisions_for_complaints(ids)
            if self._policy_repo is not None and ids
            else {}
        )
        reach = (
            await self._auth.load_reach(actor)
            if self._auth is not None and await self._use_hierarchy_scope(actor)
            else None
        )
        records = await self._tx.gather_reads(
            *(partial(self._complaints.get_by_id, complaint_id) for complaint_id in ids)
        )
        return {
            complaint_id: (
                record,
                await self._can_access_staff_record(
                    actor,
                    record,
                    decisions=tuple(decisions.get(complaint_id, ())),
                    action=action,
                    reach=reach,
                ),
            )
            for complaint_id, record in zip(ids, records, strict=True)
            if record is not None
        }

    async def visible_cases(self, actor: ActorContext, ids: Sequence[str]) -> set[str]:
        """Return which of these cases the caller may look at."""
        cases = await self._open_cases(actor, ids, ComplaintAccessAction.VIEW)
        return {complaint_id for complaint_id, (_, allowed) in cases.items() if allowed}

    async def describe_tasks(
        self,
        actor: ActorContext,
        orders: Sequence[WorkOrderResponse],
        department_names: Mapping[str, str],
    ) -> list[StaffTask]:
        """Add what a field team needs to know about the case behind each task.

        A department always sees its own tasks. Without a department the caller sees the tasks of
        the cases they may open.
        """
        cases = await self._open_cases(
            actor, list({order.complaint_id for order in orders}), ComplaintAccessAction.READ
        )
        teams = {order.work_order_id: order.department_code for order in orders}
        missing = {
            blocker
            for order in orders
            if order.task_state
            for blocker in order.task_state.blocked_by
            if blocker not in teams
        }
        if missing and self._work_tasks is not None:
            for task_id, state in (await self._work_tasks.states(list(missing))).items():
                teams[task_id] = state.department_code
        tasks = []
        for order in orders:
            if order.complaint_id not in cases:
                continue
            record, open_case = cases[order.complaint_id]
            if not open_case and not actor.department_code:
                continue
            tasks.append(
                StaffTask(
                    order=order,
                    category_label=record.category_label,
                    location=redact_contact_details(record.location),
                    case_department_code=record.assigned_department_code,
                    may_open_case=open_case,
                    waits_for=[
                        department_names.get(teams[blocker], teams[blocker].upper())
                        for blocker in (order.task_state.blocked_by if order.task_state else ())
                        if blocker in teams
                    ],
                )
            )
        return tasks

    async def photo_required(self, complaint_id: str) -> bool:
        """Every solved case needs a photo, except where a photo could expose somebody."""
        return self._photo_proof_required and not await self.is_protected_case(complaint_id)

    async def is_protected_case(self, complaint_id: str) -> bool:
        """True when any recorded decision marks the case sensitive or hides the identity."""
        if self._policy_repo is None:
            return True
        decisions = await self._policy_repo.list_decisions_for_complaint(complaint_id, limit=10_000)
        sensitive, _, hidden = _is_sensitive_or_review_protected(tuple(decisions))
        return sensitive or hidden

    def _enforce_citizen_ownership(self, actor: ActorContext, record: ComplaintRecord) -> None:
        """Enforce strict citizen ownership check preserving channel and complaint binding."""
        if actor.is_caller(record.originating_channel.value, record.channel_user_ref):
            return
        expected_ref = (actor.channel_user_ref or actor.actor_id).strip()
        if record.channel_user_ref != expected_ref:
            raise AuthorizationError("You do not have permission to access this complaint.")
        if actor.channel and record.originating_channel.value != actor.channel.strip().lower():
            raise AuthorizationError("Complaint channel ownership mismatch.")
        if actor.scoped_complaint_id and record.complaint_id != actor.scoped_complaint_id:
            raise AuthorizationError("Session token is not authorized for this complaint.")

    async def _scan_with_decisions(
        self,
        **filters: Any,
    ) -> AsyncIterator[tuple[ComplaintRecord, tuple[PolicyDecision, ...]]]:
        """Yield every matching complaint, newest first, with its policy decisions."""
        offset = 0
        while True:
            batch = await self._complaints.list_filtered(
                **filters, limit=_SCAN_BATCH_SIZE, offset=offset
            )
            decisions = (
                await self._policy_repo.list_decisions_for_complaints(
                    [rec.complaint_id for rec in batch]
                )
                if self._policy_repo is not None
                else {}
            )
            for rec in batch:
                yield rec, decisions.get(rec.complaint_id, ())
            if len(batch) < _SCAN_BATCH_SIZE:
                return
            offset += _SCAN_BATCH_SIZE

    async def list_open_cases(
        self, actor: ActorContext
    ) -> list[tuple[ComplaintRecord, PolicyDecision | None, bool]]:
        """Cases the caller's department still works on, with the latest decision and protection."""
        scoped = actor.role in {Role.OFFICER, Role.SUPERVISOR} and actor.department_code
        department = actor.department_code.strip().lower() if scoped else None  # type: ignore[union-attr]
        async with self._tx.read_session():
            return [
                (rec, decs[0] if decs else None, sensitive or hidden)
                async for rec, decs in self._scan_with_decisions(routed_department_code=department)
                if rec.status in _OFFICER_STATUSES
                for sensitive, _, hidden in (_is_sensitive_or_review_protected(decs),)
            ]

    async def get_dashboard_summary(self, actor: ActorContext) -> OfficerDashboardSummary:
        """Compute live operational dashboard counts scoped to the caller."""
        now = self._clock.now_utc()
        use_hierarchy = await self._use_hierarchy_scope(actor)
        reach = await self._auth.load_reach(actor) if use_hierarchy and self._auth else None
        scoped_dept = (
            actor.department_code.strip().lower()
            if (
                not use_hierarchy
                and actor.role in {Role.OFFICER, Role.SUPERVISOR}
                and actor.department_code
            )
            else None
        )
        async with self._tx.read_session():
            records: list[ComplaintRecord] = []
            decisions_by_cid: dict[str, tuple[PolicyDecision, ...]] = {}
            async for rec, decs in self._scan_with_decisions(routed_department_code=scoped_dept):
                if use_hierarchy and not await self._can_access_staff_record(
                    actor, rec, decisions=decs, action=ComplaintAccessAction.VIEW, reach=reach
                ):
                    continue
                records.append(rec)
                decisions_by_cid[rec.complaint_id] = decs
            open_statuses = {
                ComplaintStatus.AWAITING_REVIEW,
                ComplaintStatus.UNDER_REVIEW,
                ComplaintStatus.CLARIFICATION_REQUESTED,
                ComplaintStatus.RESOLUTION_PROPOSED,
                ComplaintStatus.REOPENED,
            }
            resolved_statuses = {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}

            total = len(records)
            open_count = sum(1 for r in records if r.status in open_statuses)
            pending_count = sum(
                1
                for r in records
                if r.status
                in {ComplaintStatus.AWAITING_REVIEW, ComplaintStatus.CLARIFICATION_REQUESTED}
            )
            resolved_count = sum(1 for r in records if r.status in resolved_statuses)
            reopened_count = sum(1 for r in records if r.status == ComplaintStatus.REOPENED)

            awaiting_human_review = 0
            for rec in records:
                if rec.status in open_statuses and _awaits_person(
                    decisions_by_cid[rec.complaint_id]
                ):
                    awaiting_human_review += 1

            overdue_count = 0
            high_risk_count = 0
            if self._sla_service is not None:
                try:
                    sla_target_statuses = (
                        {ComplaintStatus.AWAITING_REVIEW, ComplaintStatus.UNDER_REVIEW}
                        if scoped_dept is None
                        else open_statuses
                    )
                    open_for_sla = [r for r in records if r.status in sla_target_statuses]
                    if open_for_sla:
                        workload = await self._sla_service.load_workload(
                            complaints=records,
                            policy_contexts=_policy_contexts_from_decisions(decisions_by_cid),
                        )
                        cap = 200 if scoped_dept is None else len(open_for_sla)
                        for rec in open_for_sla[:cap]:
                            pred = await self._sla_service.predict_for_complaint(
                                rec.complaint_id,
                                actor_id=actor.actor_id,
                                persist=False,
                                workload=workload,
                                complaint=rec,
                            )
                            if pred.is_already_overdue:
                                overdue_count += 1
                            if pred.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
                                high_risk_count += 1
                except Exception:
                    overdue_count = 0
                    high_risk_count = 0

            active_incidents = 0
            if self._incident_service is not None:
                inc_list = await self._incident_service.list_incidents(limit=200, offset=0)
                if scoped_dept is None:
                    active_incidents = sum(
                        1 for item in inc_list.items if item.status.value in {"open", "monitoring"}
                    )
                else:
                    scoped_ids = [r.complaint_id for r in records]
                    open_inc_ids = {
                        item.incident_id
                        for item in inc_list.items
                        if item.status.value in {"open", "monitoring"}
                    }
                    if open_inc_ids and scoped_ids:
                        inc_by_comp = await self._list_incidents_for_complaints(scoped_ids)
                        matched_incs = {
                            inc.incident_id
                            for inc_tuple in inc_by_comp.values()
                            for inc in inc_tuple
                            if inc.incident_id in open_inc_ids
                        }
                        active_incidents = len(matched_incs)

            pending_recs = 0
            if self._prioritization_service is not None:
                pred_repo = getattr(self._prioritization_service, "_pred_repo", None)
                count_fn = (
                    getattr(pred_repo, "count_pending_recommendations", None)
                    if pred_repo is not None
                    else None
                )
                if count_fn is not None:
                    pending_recs = await count_fn(department_code=scoped_dept)
                else:
                    recs = await self._prioritization_service.list_recommendations(
                        limit=200, offset=0
                    )
                    pending_recs = sum(
                        1
                        for r in recs
                        if r.status.value == "pending_review"
                        and (
                            scoped_dept is None
                            or (r.department_code and r.department_code.lower() == scoped_dept)
                        )
                    )

        return OfficerDashboardSummary(
            total_complaints=total,
            open_complaints=open_count,
            pending_complaints=pending_count,
            resolved_complaints=resolved_count,
            overdue_complaints=overdue_count,
            high_risk_complaints=high_risk_count,
            active_incidents=active_incidents,
            awaiting_human_review=awaiting_human_review,
            pending_recommendations=pending_recs,
            reopened_complaints=reopened_count,
            computed_at=now,
        )

    async def _list_incidents_for_complaint(self, complaint_id: str) -> tuple[Any, ...]:
        if self._historical_repo is None:
            return ()
        return tuple(await self._historical_repo.list_incidents_for_complaint(complaint_id))

    async def _list_incidents_for_complaints(
        self, complaint_ids: list[str]
    ) -> dict[str, tuple[Any, ...]]:
        if self._historical_repo is None or not complaint_ids:
            return {}
        batch_fn = getattr(self._historical_repo, "list_incidents_for_complaints", None)
        if batch_fn is not None:
            return cast(dict[str, tuple[Any, ...]], await batch_fn(complaint_ids))
        return {cid: await self._list_incidents_for_complaint(cid) for cid in complaint_ids}

    async def _complaints_in_checks(self) -> frozenset[str]:
        if self._agent_jobs is None:
            return frozenset()
        return await self._agent_jobs.unfinished_complaint_ids(
            since=self._clock.now_utc() - CHECK_WINDOW
        )

    async def list_filing(self, actor: ActorContext, *, limit: int = 30) -> FilingResponse:
        """The newest complaints in the caller's reach, with what each agent did."""
        use_hierarchy = await self._use_hierarchy_scope(actor)
        reach = await self._auth.load_reach(actor) if use_hierarchy and self._auth else None
        found: list[tuple[ComplaintRecord, bool]] = []
        async with self._tx.read_session():
            async for rec, decs in self._scan_with_decisions():
                if not await self._can_access_staff_record(actor, rec, decisions=decs, reach=reach):
                    continue
                sensitive, _, hidden = _is_sensitive_or_review_protected(decs)
                found.append((rec, sensitive or hidden or not decs))
                if len(found) >= limit:
                    break
            jobs = (
                {
                    job.complaint_id: job
                    for job in await self._agent_jobs.list_for_complaints(
                        [rec.complaint_id for rec, _ in found]
                    )
                }
                if self._agent_jobs is not None
                else {}
            )
        items: list[FilingItem] = []
        for rec, protected in found:
            job = jobs.get(rec.complaint_id)
            if job is None:
                continue  # Saved before the agents existed.
            steps = filing_steps(job)
            items.append(
                FilingItem(
                    complaint_id=rec.complaint_id,
                    category_code=rec.category_code,
                    category_label=rec.category_label,
                    location=None if protected else rec.location,
                    is_sensitive=protected,
                    received_at=rec.created_at,
                    state=filing_state(job, steps),
                    steps=steps,
                )
            )
        return FilingResponse(agents=filing_agents(), items=tuple(items))

    async def list_staff_complaints(
        self,
        actor: ActorContext,
        *,
        search: str | None = None,
        category_code: str | None = None,
        department_code: str | None = None,
        status: ComplaintStatus | None = None,
        urgency: str | None = None,
        originating_channel: Any = None,
        sla_state: str | None = None,
        requires_human_review: bool | None = None,
        incident_linked: bool | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
        action: ComplaintAccessAction = ComplaintAccessAction.READ,
    ) -> tuple[StaffComplaintSummaryItem, ...]:
        """List operational complaints with policy, incident, and SLA enrichment.

        A new complaint joins the list when the agents have finished with it.
        """
        use_hierarchy = await self._use_hierarchy_scope(actor)
        reach = await self._auth.load_reach(actor) if use_hierarchy and self._auth else None
        effective_dept = department_code
        if (
            not use_hierarchy
            and actor.role in {Role.OFFICER, Role.SUPERVISOR}
            and actor.department_code
        ):
            if department_code and department_code.strip().lower() != actor.department_code.lower():
                raise AuthorizationError(
                    "Staff cannot query complaints outside their assigned department."
                )
            effective_dept = actor.department_code

        required_dept = effective_dept.strip().lower() if effective_dept else None
        try:
            urg_filter = (
                UrgencyLevel(urgency.strip().lower()) if urgency and urgency.strip() else None
            )
        except ValueError:
            return ()
        norm_sla = sla_state.strip().lower() if sla_state else None

        items: list[StaffComplaintSummaryItem] = []
        async with self._tx.read_session():
            in_checks = await self._complaints_in_checks()
            candidates: list[tuple[ComplaintRecord, tuple[PolicyDecision, ...]]] = []
            async for rec, decs in self._scan_with_decisions(
                search=search,
                category_code=category_code,
                routed_department_code=required_dept,
                urgency=urg_filter,
                status=status,
                originating_channel=originating_channel,
                created_after=created_after,
                created_before=created_before,
            ):
                # Work that someone already started is never taken off their list.
                if rec.complaint_id in in_checks and rec.status == ComplaintStatus.AWAITING_REVIEW:
                    continue
                if use_hierarchy and not await self._can_access_staff_record(
                    actor, rec, decisions=decs, action=action, reach=reach
                ):
                    continue
                if (
                    requires_human_review is not None
                    and _awaits_person(decs) != requires_human_review
                ):
                    continue
                candidates.append((rec, decs))
                # Stop early when no post-fetch filter requires scanning past offset+limit.
                if (
                    incident_linked is None
                    and norm_sla is None
                    and len(candidates) >= offset + limit
                ):
                    break

            if not candidates or (
                offset >= len(candidates) and incident_linked is None and norm_sla is None
            ):
                return ()

            need_incidents_ids = [
                rec.complaint_id
                for idx, (rec, _) in enumerate(candidates)
                if incident_linked is not None or idx >= offset
            ]
            incidents_map = await self._list_incidents_for_complaints(need_incidents_ids)

            workload: SLAWorkload | None = None
            if self._sla_service is not None:
                need_sla_recs = [
                    rec
                    for idx, (rec, _) in enumerate(candidates)
                    if norm_sla is not None or idx >= offset
                ]
                if need_sla_recs:
                    decs_map = {
                        rec.complaint_id: decs
                        for idx, (rec, decs) in enumerate(candidates)
                        if norm_sla is not None or idx >= offset
                    }
                    workload = await self._sla_service.load_workload(
                        complaints=need_sla_recs,
                        policy_contexts=_policy_contexts_from_decisions(decs_map),
                    )

            matched = 0
            for rec, decs in candidates:
                is_sensitive, _, hide_id = _is_sensitive_or_review_protected(decs)
                before_page = matched < offset
                linked = incidents_map.get(rec.complaint_id, ())
                if incident_linked is not None and bool(linked) != incident_linked:
                    continue

                sla_risk: str | None = None
                sla_prob: float | None = None
                overdue = False
                if self._sla_service is not None and (norm_sla is not None or not before_page):
                    try:
                        if workload is None:
                            workload = await self._sla_service.load_workload()
                        pred = await self._sla_service.predict_for_complaint(
                            rec.complaint_id,
                            actor_id=actor.actor_id,
                            persist=False,
                            workload=workload,
                            complaint=rec,
                        )
                        sla_risk = pred.risk_level.value
                        sla_prob = pred.sla_breach_probability
                        overdue = pred.is_already_overdue
                    except Exception:
                        sla_risk = None

                if norm_sla == "overdue" and not overdue:
                    continue
                if norm_sla == "high_risk" and sla_risk not in {
                    RiskLevel.HIGH.value,
                    RiskLevel.CRITICAL.value,
                }:
                    continue

                matched += 1
                if before_page:
                    continue
                items.append(
                    StaffComplaintSummaryItem(
                        record=rec,
                        masked_reporter_ref=mask_identifier(rec.channel_user_ref),
                        is_sensitive=is_sensitive,
                        requires_human_review=_awaits_person(decs),
                        requires_identity_hiding=hide_id,
                        assigned_department_code=routed_department_code_for(rec, decs),
                        assigned_officer_id=rec.assigned_officer_id,
                        incident_id=str(linked[0].incident_id) if linked else None,
                        sla_risk_level=sla_risk,
                        sla_breach_probability=sla_prob,
                        is_already_overdue=overdue,
                    )
                )
                if len(items) >= limit:
                    break

        return tuple(items)

    async def get_staff_complaint_detail(
        self,
        actor: ActorContext,
        complaint_id: str,
        *,
        include_rag: bool = True,
    ) -> StaffComplaintDetail:
        """Assemble full complaint operational context for authorized staff."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        async with self._tx.read_session():
            record = await self._complaints.get_by_id(cleaned)
            if record is None:
                raise NotFoundError(f"Complaint '{cleaned}' was not found.")

            decs = (
                await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
                if self._policy_repo is not None
                else ()
            )
            await self._enforce_staff_department_scope(
                actor, record, decisions=decs, action=ComplaintAccessAction.VIEW
            )
            can_manage = await self._can_access_staff_record(
                actor, record, decisions=decs, action=ComplaintAccessAction.MANAGE
            )
            area_name = (
                await self._routing.area_label(record.administrative_unit_id, record.location)
                if self._routing is not None
                else None
            )

        is_sensitive, _, _ = _is_sensitive_or_review_protected(decs)

        async def load_case_file() -> tuple[Any, ...]:
            comms = tuple(await self._comms.list_for_complaint(cleaned, citizen_visible_only=False))
            audits = tuple(await self._audit.list_entries(complaint_id=cleaned))
            incidents = await self._list_incidents_for_complaint(cleaned)
            recs: tuple[Any, ...] = ()
            if self._prioritization_service is not None:
                all_recs = await self._prioritization_service.list_recommendations(
                    limit=200, offset=0
                )
                recs = tuple(r for r in all_recs if r.complaint_id == cleaned)
            return comms, audits, incidents, recs

        async def load_sla() -> Any:
            if self._sla_service is None:
                return None
            try:
                return await self._sla_service.predict_for_complaint(
                    cleaned,
                    actor_id=actor.actor_id,
                    persist=False,
                    workload=await self._sla_service.load_workload(),
                    complaint=record,
                )
            except Exception:
                return None

        async def load_evidence() -> Any:
            if not include_rag or self._retrieval_service is None:
                return None
            try:
                return await self._retrieval_service.retrieve_evidence(
                    query_text=record.description,
                    actor_id=actor.actor_id,
                    caller_department_code=(
                        actor.department_code
                        if actor.role in {Role.OFFICER, Role.SUPERVISOR}
                        else None
                    ),
                    category_code=record.category_code,
                    locality=record.location,
                    sensitive_mode=is_sensitive,
                    complaint_id=cleaned,
                )
            except Exception:
                return None

        async def load_related() -> Any:
            if self._duplicate_service is None:
                return None
            try:
                return await self._duplicate_service.get_related_candidates(cleaned)
            except Exception:
                return None

        # Access is checked above. These four do not depend on each other.
        case_file, sla_pred, hist_evidence, related = await self._tx.gather_reads(
            load_case_file, load_sla, load_evidence, load_related
        )
        comms, audits, incidents, recs = case_file
        return StaffComplaintDetail(
            record=record,
            masked_reporter_ref=mask_identifier(record.channel_user_ref),
            policy_decisions=decs,
            communications=comms,
            audit_entries=audits,
            sla_prediction=sla_pred,
            historical_evidence=hist_evidence,
            related_candidates=related,
            incidents=incidents,
            recommendations=recs,
            can_manage=can_manage,
            area_name=area_name,
        )

    async def _transfer_right(
        self,
        actor: ActorContext,
        record: ComplaintRecord,
        decisions: tuple[PolicyDecision, ...],
    ) -> TransferRight:
        """Apply the authority levels: officers move ordinary cases, supervisors move the rest."""
        if record.status in {
            ComplaintStatus.RESOLUTION_PROPOSED,
            ComplaintStatus.RESOLVED,
            ComplaintStatus.CLOSED,
        }:
            return TransferRight(False, "The fix is with the citizen. Reopen the case to move it.")
        if self._execution is not None:
            review = await self._execution.get_review(record.complaint_id)
            if review is not None and review.decision is None:
                return TransferRight(False, "Finish the pending check of the fix first.")
        if actor.canonical_role is not CanonicalRole.LOCAL_OFFICER:
            return TransferRight(True, may_name_officer=True)
        if any(d.sensitive or d.identity_hiding_required for d in decisions):
            return TransferRight(False, "Only a supervisor can move a protected case.")
        history = [
            entry
            for entry in await self._audit.list_entries(complaint_id=record.complaint_id)
            if entry.action in {"complaint_assigned", "complaint_escalated", _LOOP_STOPPED}
        ]
        # A request to a supervisor stands until someone assigns the case again.
        asked = bool(history) and history[-1].action != "complaint_assigned"
        if asked or (
            self._escalation is not None and await self._escalation.level(record.complaint_id)
        ):
            return TransferRight(
                False, "This case was raised to a higher level. Only a supervisor can move it now."
            )
        moves = [
            str(entry.metadata["previous_department_code"])
            for entry in history
            if entry.metadata.get("previous_department_code")
        ]
        return TransferRight(
            True,
            came_from=moves[-1] if moves else None,
            visited=tuple(dict.fromkeys(moves)),
        )

    async def transfer_right(self, actor: ActorContext, complaint_id: str) -> TransferRight:
        """Tell the workspace what the caller may do, using the same rule as the transfer."""
        record = await self.enforce_complaint_department_scope(actor, complaint_id)
        decisions = (
            await self._policy_repo.list_decisions_for_complaint(record.complaint_id, limit=10_000)
            if self._policy_repo is not None
            else ()
        )
        return await self._transfer_right(actor, record, tuple(decisions))

    async def assign_complaint(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        department_code: str,
        officer_id: str | None = None,
        reason: str = "Officer assignment.",
        request_id: str | None = None,
    ) -> ComplaintRecord:
        """Assign grievance to an authorized department/officer cleanly."""
        try:
            return await self._assign_complaint(
                actor,
                complaint_id=complaint_id,
                department_code=department_code,
                officer_id=officer_id,
                reason=reason,
                request_id=request_id,
            )
        except ConflictError as exc:
            if exc.code == "transfer_back_needs_supervisor":
                await self._raise_loop(actor, complaint_id, department_code, reason, request_id)
            raise

    async def _raise_loop(
        self,
        actor: ActorContext,
        complaint_id: str,
        department_code: str,
        reason: str,
        request_id: str | None,
    ) -> None:
        """Hand a case that goes round in circles to a supervisor and keep the attempt."""
        record = await self._complaints.get_by_id(complaint_id.strip().upper())
        if record is None:
            return
        now = self._clock.now_utc()
        async with self._tx.transaction():
            await self._audit.record(
                AuditEntry(
                    complaint_id=record.complaint_id,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action=_LOOP_STOPPED,
                    timestamp=now,
                    reason=reason.strip() or "The case was sent back to an earlier department.",
                    request_id=request_id,
                    metadata={
                        "department_code": record.assigned_department_code,
                        "requested_department_code": department_code.strip().lower(),
                    },
                )
            )
        if self._notifications is not None:
            await self._notifications.notify_event(
                event_type=NotificationEventType.ESCALATION,
                recipient_user_ref="supervisor-queue",
                originating_channel=record.originating_channel,
                complaint_id=record.complaint_id,
                category_code=record.category_code,
                department_code=record.assigned_department_code,
                idempotency_prefix=(
                    f"case-loop:{record.complaint_id}:{int(now.timestamp() * 1_000_000)}"
                ),
                target_channels=(NotificationChannel.IN_APP,),
                force_sensitive_redaction=True,
                request_id=request_id,
            )

    async def _assign_complaint(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        department_code: str,
        officer_id: str | None,
        reason: str,
        request_id: str | None,
    ) -> ComplaintRecord:
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        async with self._tx.transaction():
            record = await self._lock_and_get(cleaned)
            decs = (
                await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
                if self._policy_repo is not None
                else ()
            )
            await self._enforce_staff_department_scope(
                actor,
                record,
                decisions=decs,
                action=ComplaintAccessAction.MANAGE,
                )
            if record.status == ComplaintStatus.CLOSED:
                raise ConflictError("Closed complaints cannot be reassigned without reopening.")
            dept_norm = department_code.strip().lower()
            if not dept_norm:
                raise ValidationAppError(
                    "Department code is required.", code="invalid_department_code"
                )
            if self._master_repo is not None:
                depts = await self._master_repo.list_departments(
                    active_only=True, limit=500, offset=0
                )
                if depts and not any(d.department_code.lower() == dept_norm for d in depts):
                    raise ValidationAppError(
                        f"Department '{dept_norm}' does not exist in active directory.",
                        code="unknown_department",
                    )

            previous = routed_department_code_for(record, decs)
            moved_from = previous if previous and previous != dept_norm else None
            if moved_from is not None:
                right = await self._transfer_right(actor, record, tuple(decs))
                if not right.allowed:
                    raise ConflictError(right.reason or "", code="transfer_not_allowed")
                if dept_norm in right.visited:
                    raise ConflictError(
                        "That department already passed this case on. A supervisor was told and "
                        "will decide who solves it.",
                        code="transfer_back_needs_supervisor",
                    )
                if officer_id and officer_id.strip() and not right.may_name_officer:
                    raise AuthorizationError(
                        "The other department chooses its own officer.",
                        code="officer_choice_not_allowed",
                    )

            clean_officer = officer_id.strip() if officer_id and officer_id.strip() else None
            if clean_officer is not None and self._auth is not None:
                target_actor = ActorContext(
                    actor_id=clean_officer,
                    role=CanonicalRole.LOCAL_OFFICER,
                )
                unit_id = record.administrative_unit_id
                if self._routing is not None:
                    unit_id = await self._routing.place_for_officer(unit_id, record.location)
                if await self._auth.has_posting(target_actor) and (
                    not await self._auth.can_access_complaint(
                        target_actor,
                        action=ComplaintAccessAction.MANAGE,
                        complaint_unit_id=unit_id,
                        complaint_office_id=record.assigned_office_id,
                        complaint_department_code=dept_norm,
                    )
                ):
                        raise ValidationAppError(
                            f"Target officer '{clean_officer}' does not hold an active "
                            f"assignment covering this jurisdiction and department '{dept_norm}'.",
                            code="target_officer_out_of_scope",
                        )

            target_status = (
                ComplaintStatus.UNDER_REVIEW
                if record.status == ComplaintStatus.AWAITING_REVIEW
                else record.status
            )
            now = self._clock.now_utc()
            updated = await self._complaints.assign_complaint(
                complaint_id=cleaned,
                department_code=dept_norm,
                officer_id=clean_officer,
                new_status=target_status,
                assigned_at=now,
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=updated.complaint_id,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="complaint_assigned",
                    timestamp=now,
                    reason=reason.strip() or "Complaint assigned.",
                    request_id=request_id,
                    metadata={
                        "department_code": dept_norm,
                        "officer_id": updated.assigned_officer_id,
                        "status": updated.status.value,
                        **({"previous_department_code": moved_from} if moved_from else {}),
                    },
                )
            )
            is_sensitive_any = any(d.sensitive for d in decs)

            async def announce() -> None:
                if self._realtime is not None:
                    await self._realtime.publish(
                        event_type="complaint.assigned",
                        complaint_id=updated.complaint_id,
                        department_code=dept_norm,
                        originating_channel=updated.originating_channel,
                        target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                        target_actor_ids=(updated.channel_user_ref,),
                        payload={
                            "complaint_id": updated.complaint_id,
                            "department_code": dept_norm,
                            "officer_id": updated.assigned_officer_id,
                            "status": updated.status.value,
                        },
                    )
                if self._notifications is not None:
                    await self._notifications.notify_event(
                        event_type=NotificationEventType.COMPLAINT_ASSIGNED,
                        recipient_user_ref=updated.channel_user_ref,
                        originating_channel=updated.originating_channel,
                        complaint_id=updated.complaint_id,
                        category_code=updated.category_code,
                        language=updated.language,
                        status_label=updated.status.value,
                        department_code=dept_norm,
                        known_sensitive=is_sensitive_any,
                        idempotency_prefix=(
                            f"assign:{updated.complaint_id}:{dept_norm}:"
                            f"{int(now.timestamp() * 1_000_000)}"
                        ),
                        request_id=request_id,
                    )
                    if moved_from is not None:
                        # The new department learns about it in its own alerts.
                        await self._notifications.notify_event(
                            event_type=NotificationEventType.COMPLAINT_ASSIGNED,
                            recipient_user_ref=updated.assigned_officer_id or "officer-queue",
                            originating_channel=updated.originating_channel,
                            complaint_id=updated.complaint_id,
                            category_code=updated.category_code,
                            status_label=updated.status.value,
                            detail_summary=reason,
                            department_code=dept_norm,
                            known_sensitive=is_sensitive_any,
                            idempotency_prefix=(
                                f"moved:{updated.complaint_id}:{dept_norm}:"
                                f"{int(now.timestamp() * 1_000_000)}"
                            ),
                            target_channels=(NotificationChannel.IN_APP,),
                            request_id=request_id,
                        )

            self._tx.after_commit(announce)
        return updated

    async def change_status(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        new_status: ComplaintStatus,
        reason: str,
        request_id: str | None = None,
    ) -> ComplaintRecord:
        """Transition grievance status while upholding sensitive-case human closure guards."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        async with self._tx.transaction():
            record = await self._lock_and_get(cleaned)
            decs = (
                await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
                if self._policy_repo is not None
                else ()
            )
            await self._enforce_staff_department_scope(
                actor,
                record,
                decisions=decs,
                action=ComplaintAccessAction.MANAGE,
                )
            allowed_transitions: dict[ComplaintStatus, set[ComplaintStatus]] = {
                ComplaintStatus.AWAITING_REVIEW: {
                    ComplaintStatus.UNDER_REVIEW,
                    ComplaintStatus.CLARIFICATION_REQUESTED,
                    ComplaintStatus.RESOLUTION_PROPOSED,
                },
                ComplaintStatus.UNDER_REVIEW: {
                    ComplaintStatus.UNDER_REVIEW,
                    ComplaintStatus.CLARIFICATION_REQUESTED,
                    ComplaintStatus.RESOLUTION_PROPOSED,
                    ComplaintStatus.RESOLVED,
                    ComplaintStatus.CLOSED,
                },
                ComplaintStatus.CLARIFICATION_REQUESTED: {
                    ComplaintStatus.UNDER_REVIEW,
                    ComplaintStatus.CLARIFICATION_REQUESTED,
                    ComplaintStatus.RESOLUTION_PROPOSED,
                },
                ComplaintStatus.RESOLUTION_PROPOSED: {
                    ComplaintStatus.UNDER_REVIEW,
                    ComplaintStatus.CLARIFICATION_REQUESTED,
                    ComplaintStatus.RESOLUTION_PROPOSED,
                },
                ComplaintStatus.RESOLVED: {
                    ComplaintStatus.RESOLVED,
                    ComplaintStatus.CLOSED,
                    ComplaintStatus.REOPENED,
                },
                ComplaintStatus.REOPENED: {
                    ComplaintStatus.UNDER_REVIEW,
                    ComplaintStatus.CLARIFICATION_REQUESTED,
                    ComplaintStatus.RESOLUTION_PROPOSED,
                    ComplaintStatus.REOPENED,
                },
                ComplaintStatus.CLOSED: {ComplaintStatus.REOPENED},
            }
            if record.status == ComplaintStatus.CLOSED and new_status != ComplaintStatus.REOPENED:
                raise ConflictError(
                    "Closed complaints cannot be modified; reopen the grievance explicitly.",
                    code="invalid_status_transition",
                )
            is_sensitive, req_human, _ = _is_sensitive_or_review_protected(decs)
            if new_status in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED} and (
                is_sensitive or req_human
            ):
                # Same scope rules as managing the case, so a case given to this supervisor or
                # to one of their officers can be closed also when its place is not known.
                sign_off_ok = actor.canonical_role in {
                    CanonicalRole.LOCAL_SUPERVISOR,
                    CanonicalRole.AUTHORITY_HEAD,
                } and await self._can_access_staff_record(
                    actor,
                    record,
                    decisions=decs,
                    action=ComplaintAccessAction.SIGN_OFF_SENSITIVE,
                )
                if not sign_off_ok:
                    raise AuthorizationError(
                        "Only a supervisor or authority head responsible for this complaint can "
                        "close it, because it is sensitive or needs human review."
                    )
            if new_status in {
                ComplaintStatus.RESOLVED,
                ComplaintStatus.CLOSED,
            } and not _has_valid_citizen_confirmation(record):
                raise ConflictError(
                    "Complaints cannot be resolved or closed without prior citizen resolution "
                    "confirmation.",
                    code="citizen_confirmation_required",
                )
            if new_status not in allowed_transitions.get(record.status, set()):
                raise ConflictError(
                    f"Cannot transition complaint from '{record.status.value}' "
                    f"to '{new_status.value}'.",
                    code="invalid_status_transition",
                )
            effective_dept = routed_department_code_for(record, decs)

            now = self._clock.now_utc()
            if new_status in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}:
                await self._require_current_policy_evidence(record)
                if self._work_tasks is not None:
                    await self._work_tasks.require_complete(cleaned)
            if new_status is ComplaintStatus.RESOLUTION_PROPOSED:
                await self._require_resolution_review(cleaned)
            updated = await self._complaints.update_status(
                complaint_id=cleaned,
                new_status=new_status,
                updated_at=now,
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=updated.complaint_id,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="complaint_status_updated",
                    timestamp=now,
                    reason=reason.strip() or "Status updated by officer.",
                    request_id=request_id,
                    metadata={"status": updated.status.value},
                )
            )

        if self._realtime is not None:
            await self._realtime.publish(
                event_type="complaint.status_changed",
                complaint_id=updated.complaint_id,
                department_code=effective_dept,
                originating_channel=updated.originating_channel,
                target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                target_actor_ids=(updated.channel_user_ref,),
                payload={
                    "complaint_id": updated.complaint_id,
                    "status": updated.status.value,
                    "department_code": effective_dept,
                },
            )
        if self._notifications is not None:
            await self._notifications.notify_event(
                event_type=NotificationEventType.STATUS_CHANGED,
                recipient_user_ref=updated.channel_user_ref,
                originating_channel=updated.originating_channel,
                complaint_id=updated.complaint_id,
                category_code=updated.category_code,
                language=updated.language,
                status_label=updated.status.value,
                known_sensitive=is_sensitive,
                idempotency_prefix=(
                    f"stat:{updated.complaint_id}:{updated.status.value}:"
                    f"{int(now.timestamp() * 1_000_000)}"
                ),
                request_id=request_id,
            )
        return updated

    async def add_internal_note(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        body: str,
        request_id: str | None = None,
    ) -> ComplaintCommunicationRecord:
        """Append a staff-only internal note (never exposed to citizens)."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        record = await self._complaints.get_by_id(cleaned)
        if record is None:
            raise NotFoundError(f"Complaint '{cleaned}' was not found.")
        decs = (
            await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
            if self._policy_repo is not None
            else ()
        )
        await self._enforce_staff_department_scope(
            actor,
            record,
            decisions=decs,
            action=ComplaintAccessAction.MANAGE,
        )
        if record.status == ComplaintStatus.CLOSED:
            raise ConflictError(
                "Closed complaints cannot accept new internal notes.",
                code="complaint_closed",
            )

        now = self._clock.now_utc()
        entry = ComplaintCommunicationRecord(
            id=uuid4(),
            complaint_id=cleaned,
            entry_type=CommunicationEntryType.INTERNAL_NOTE,
            visibility=CommunicationVisibility.STAFF_ONLY,
            author_actor_type=ActorType.USER,
            author_actor_id=actor.actor_id,
            body=body.strip(),
            created_at=now,
        )
        async with self._tx.transaction():
            saved = await self._comms.add_entry(entry)
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="internal_note_added",
                    timestamp=now,
                    reason="Staff internal review note recorded.",
                    request_id=request_id,
                    metadata={"communication_id": str(saved.id), "visibility": "staff_only"},
                )
            )
        if self._realtime is not None:
            # Staff only, and without the text: the citizen must not learn that a note exists.
            await self._realtime.publish(
                event_type="complaint.note_added",
                complaint_id=cleaned,
                department_code=routed_department_code_for(record, decs),
                target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN),
                payload={"complaint_id": cleaned},
            )
        return saved

    async def request_clarification(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        question: str,
        request_id: str | None = None,
    ) -> ComplaintCommunicationRecord:
        """Request additional information from citizen and trigger notification."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        async with self._tx.transaction():
            record = await self._lock_and_get(cleaned)
            decs = (
                await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
                if self._policy_repo is not None
                else ()
            )
            await self._enforce_staff_department_scope(
                actor,
                record,
                decisions=decs,
                action=ComplaintAccessAction.MANAGE,
                )
            if record.status == ComplaintStatus.CLOSED:
                raise ConflictError("Closed complaints cannot accept clarification requests.")

            now = self._clock.now_utc()
            entry = ComplaintCommunicationRecord(
                id=uuid4(),
                complaint_id=cleaned,
                entry_type=CommunicationEntryType.CLARIFICATION_REQUEST,
                visibility=CommunicationVisibility.CITIZEN_VISIBLE,
                author_actor_type=ActorType.USER,
                author_actor_id=actor.actor_id,
                body=question.strip(),
                created_at=now,
            )
            saved = await self._comms.add_entry(entry)
            updated = await self._complaints.update_status(
                complaint_id=cleaned,
                new_status=ComplaintStatus.CLARIFICATION_REQUESTED,
                updated_at=now,
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="clarification_requested",
                    timestamp=now,
                    reason="Officer requested additional clarification from citizen.",
                    request_id=request_id,
                    metadata={"communication_id": str(saved.id)},
                )
            )
            effective_dept_req = routed_department_code_for(updated, decs)
            self._schedule_realtime_post_commit(
                event_type="complaint.clarification_requested",
                complaint_id=updated.complaint_id,
                department_code=effective_dept_req,
                originating_channel=updated.originating_channel,
                target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                target_actor_ids=(updated.channel_user_ref,),
                payload={"complaint_id": updated.complaint_id, "status": updated.status.value},
            )

        if self._notifications is not None:
            await self._notifications.notify_event(
                event_type=NotificationEventType.CLARIFICATION_REQUESTED,
                recipient_user_ref=updated.channel_user_ref,
                originating_channel=updated.originating_channel,
                complaint_id=updated.complaint_id,
                category_code=updated.category_code,
                language=updated.language,
                status_label=updated.status.value,
                detail_summary=question.strip(),
                idempotency_prefix=f"clar_req:{updated.complaint_id}:{saved.id}",
                request_id=request_id,
            )
        return saved

    async def submit_citizen_clarification(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        response_text: str,
        request_id: str | None = None,
    ) -> ComplaintRecord:
        """Allow owning citizen to respond to a clarification request securely."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        async with self._tx.transaction():
            record = await self._lock_and_get(cleaned)
            self._enforce_citizen_ownership(actor, record)
            if record.status in {ComplaintStatus.CLOSED}:
                raise ConflictError("Closed complaints cannot accept new clarifications.")

            now = self._clock.now_utc()
            entry = ComplaintCommunicationRecord(
                id=uuid4(),
                complaint_id=cleaned,
                entry_type=CommunicationEntryType.CLARIFICATION_RESPONSE,
                visibility=CommunicationVisibility.CITIZEN_VISIBLE,
                author_actor_type=ActorType.USER,
                author_actor_id=f"{record.originating_channel.value}:{mask_identifier(record.channel_user_ref)}",
                body=response_text.strip(),
                created_at=now,
            )
            next_status = (
                ComplaintStatus.UNDER_REVIEW
                if record.status
                in {ComplaintStatus.CLARIFICATION_REQUESTED, ComplaintStatus.AWAITING_REVIEW}
                else record.status
            )
            saved = await self._comms.add_entry(entry)
            updated = await self._complaints.update_status(
                complaint_id=cleaned,
                new_status=next_status,
                updated_at=now,
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.USER,
                    actor_id=f"{record.originating_channel.value}:{mask_identifier(record.channel_user_ref)}",
                    action="clarification_received",
                    timestamp=now,
                    reason="Citizen submitted clarification response.",
                    request_id=request_id,
                    metadata={"communication_id": str(saved.id), "status": updated.status.value},
                )
            )

        clar_decs = (
            await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
            if self._policy_repo is not None
            else ()
        )
        effective_dept = routed_department_code_for(updated, clar_decs)

        if self._notifications is not None:
            staff_recipient = updated.assigned_officer_id or "officer-queue"
            await self._notifications.notify_event(
                event_type=NotificationEventType.CLARIFICATION_RECEIVED,
                recipient_user_ref=staff_recipient,
                originating_channel=updated.originating_channel,
                complaint_id=updated.complaint_id,
                category_code=updated.category_code,
                language=updated.language,
                status_label=updated.status.value,
                department_code=effective_dept,
                idempotency_prefix=f"clar_rx:{updated.complaint_id}:{saved.id}",
                target_channels=(NotificationChannel.IN_APP,),
                request_id=request_id,
            )
        if self._realtime is not None:
            await self._realtime.publish(
                event_type="complaint.clarification_received",
                complaint_id=updated.complaint_id,
                department_code=effective_dept,
                originating_channel=updated.originating_channel,
                target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                target_actor_ids=(updated.channel_user_ref,),
                payload={"complaint_id": updated.complaint_id, "status": updated.status.value},
            )
        return updated

    async def _mandatory_evidence_policy_version(self, complaint_id: str) -> str | None:
        effective = (
            await self._policy_service.case_runtime(complaint_id)
            if self._policy_service is not None
            else None
        )
        if effective is not None and effective.evidence_mode in {"before_after", "officer_note"}:
            return effective.version
        return None

    async def _require_current_policy_evidence(self, record: ComplaintRecord) -> None:
        if self._execution is None:
            return
        version = await self._mandatory_evidence_policy_version(record.complaint_id)
        if version is None:
            return
        review = await self._execution.get_review(record.complaint_id)
        if (
            review is None
            or review.decision != "approved"
            or review.policy_version != version
            or review.resolution_summary != record.resolution_summary
        ):
            raise ConflictError(
                "Return the complaint to review and approve evidence under the active policy.",
                code="resolution_review_required",
            )

    async def _require_resolution_review(
        self,
        complaint_id: str,
        *,
        approved_review_id: UUID | None = None,
        actor_id: str | None = None,
        resolution_summary: str | None = None,
    ) -> None:
        """Guard every proposal for complaints that have entered the evidence workflow."""
        if self._execution is None:
            return
        await self._execution.lock_complaint(complaint_id)
        if self._work_tasks is not None:
            await self._work_tasks.require_complete(complaint_id)
        mandatory_version = await self._mandatory_evidence_policy_version(complaint_id)
        if mandatory_version is None and not await self._execution.has_evidence(complaint_id):
            if await self.photo_required(complaint_id):
                raise ConflictError(
                    "Send a photo of the finished work with its place first. Open the case in "
                    "the workspace to add it.",
                    code="photo_required",
                )
            return
        review = (
            await self._execution.get_review(complaint_id)
            if approved_review_id is not None
            else None
        )
        if (
            review is None
            or review.review_id != approved_review_id
            or review.decision != "approved"
            or review.reviewed_by != (actor_id)
            or review.resolution_summary != resolution_summary
            or (mandatory_version is not None and review.policy_version != mandatory_version)
        ):
            raise ConflictError(
                "A supervisor must approve the evidence before the fix can be sent to the citizen.",
                code="resolution_review_required",
            )

    async def propose_resolution(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        resolution_summary: str,
        request_id: str | None = None,
        approved_review_id: UUID | None = None,
        approved_by_id: str | None = None,
    ) -> ComplaintRecord:
        """Officer proposes resolution for citizen review/confirmation (no automatic close)."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        summary_clean = resolution_summary.strip()
        now = self._clock.now_utc()
        async with self._tx.transaction():
            await self._require_resolution_review(
                cleaned,
                approved_review_id=approved_review_id,
                actor_id=approved_by_id or actor.actor_id,
                resolution_summary=summary_clean,
            )
            record = await self._complaints.get_by_id(cleaned)
            if record is None:
                raise NotFoundError(f"Complaint '{cleaned}' was not found.")
            decs = (
                await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
                if self._policy_repo is not None
                else ()
            )
            await self._enforce_staff_department_scope(
                actor,
                record,
                decisions=decs,
                action=ComplaintAccessAction.MANAGE,
                )
            if record.status == ComplaintStatus.CLOSED:
                raise ConflictError("Closed complaints cannot accept new resolution proposals.")

            updated = await self._complaints.propose_resolution(
                complaint_id=cleaned,
                resolution_summary=summary_clean,
                proposed_by=actor.actor_id,
                proposed_at=now,
            )
            await self._comms.add_entry(
                ComplaintCommunicationRecord(
                    id=uuid4(),
                    complaint_id=cleaned,
                    entry_type=CommunicationEntryType.RESOLUTION_PROPOSAL,
                    visibility=CommunicationVisibility.CITIZEN_VISIBLE,
                    author_actor_type=ActorType.USER,
                    author_actor_id=actor.actor_id,
                    body=summary_clean,
                    created_at=now,
                )
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="resolution_proposed",
                    timestamp=now,
                    reason="Officer proposed grievance resolution pending confirmation.",
                    request_id=request_id,
                    metadata={"status": updated.status.value},
                )
            )

            async def notify_citizen() -> None:
                if self._notifications is not None:
                    await self._notifications.notify_event(
                        event_type=NotificationEventType.RESOLUTION_PROPOSED,
                        recipient_user_ref=updated.channel_user_ref,
                        originating_channel=updated.originating_channel,
                        complaint_id=updated.complaint_id,
                        category_code=updated.category_code,
                        language=updated.language,
                        status_label=updated.status.value,
                        detail_summary=summary_clean,
                        idempotency_prefix=(
                            f"res_prop:{updated.complaint_id}:{int(now.timestamp() * 1_000_000)}"
                        ),
                        request_id=request_id,
                    )
                if self._realtime is not None:
                    effective_dept_pr = routed_department_code_for(updated, decs)
                    await self._realtime.publish(
                        event_type="complaint.resolution_proposed",
                        complaint_id=updated.complaint_id,
                        department_code=effective_dept_pr,
                        originating_channel=updated.originating_channel,
                        target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                        target_actor_ids=(updated.channel_user_ref,),
                        payload={
                            "complaint_id": updated.complaint_id,
                            "status": updated.status.value,
                        },
                    )

            self._tx.after_commit(notify_citizen)
        return updated

    async def citizen_confirm_resolution(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        request_id: str | None = None,
    ) -> ComplaintRecord:
        """Confirm proposed resolution respecting ownership and sensitive-case final sign-off."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        async with self._tx.transaction():
            record = await self._lock_and_get(cleaned)
            self._enforce_citizen_ownership(actor, record)
            if (
                record.status in {ComplaintStatus.RESOLVED, ComplaintStatus.UNDER_REVIEW}
                and record.citizen_resolution_confirmed_at is not None
                and record.resolution_proposed_at is not None
                and record.citizen_resolution_confirmed_at >= record.resolution_proposed_at
                and (
                    record.last_disputed_at is None
                    or record.citizen_resolution_confirmed_at >= record.last_disputed_at
                )
            ):
                return record
            if record.status != ComplaintStatus.RESOLUTION_PROPOSED:
                raise ConflictError(
                    "Resolution confirmation is only valid when resolution is proposed."
                )

            decs = (
                await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
                if self._policy_repo is not None
                else ()
            )
            is_sensitive, req_human, _ = _is_sensitive_or_review_protected(decs)
            # Protected cases stay under review until a supervisor signs off.
            requires_supervisor_signoff = is_sensitive or req_human
            next_status = (
                ComplaintStatus.UNDER_REVIEW
                if requires_supervisor_signoff
                else ComplaintStatus.RESOLVED
            )

            now = self._clock.now_utc()
            masked_ref = mask_identifier(record.channel_user_ref)
            masked = f"{record.originating_channel.value}:{masked_ref}"
            await self._require_current_policy_evidence(record)
            if self._work_tasks is not None:
                await self._work_tasks.require_complete(cleaned)
            updated = await self._complaints.confirm_resolution(
                complaint_id=cleaned,
                new_status=next_status,
                confirmed_at=now,
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.USER,
                    actor_id=masked,
                    action="resolution_confirmed",
                    timestamp=now,
                    reason=(
                        "Citizen confirmed resolution; awaiting supervisor final sign-off "
                        "per policy human-review guard."
                        if requires_supervisor_signoff
                        else "Citizen confirmed proposed resolution."
                    ),
                    request_id=request_id,
                    metadata={
                        "status": updated.status.value,
                        "is_sensitive": is_sensitive,
                        "requires_human_review": req_human,
                    },
                )
            )

        if self._notifications is not None:
            await self._notifications.notify_event(
                event_type=NotificationEventType.RESOLUTION_CONFIRMED,
                recipient_user_ref=updated.channel_user_ref,
                originating_channel=updated.originating_channel,
                complaint_id=updated.complaint_id,
                category_code=updated.category_code,
                language=updated.language,
                status_label=updated.status.value,
                idempotency_prefix=(
                    f"res_conf:{updated.complaint_id}:{int(now.timestamp() * 1_000_000)}"
                ),
                request_id=request_id,
            )
        if self._realtime is not None:
            effective_dept_rc = routed_department_code_for(updated, decs)
            await self._realtime.publish(
                event_type="complaint.resolution_confirmed",
                complaint_id=updated.complaint_id,
                department_code=effective_dept_rc,
                originating_channel=updated.originating_channel,
                target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                target_actor_ids=(updated.channel_user_ref,),
                payload={"complaint_id": updated.complaint_id, "status": updated.status.value},
            )
        return updated

    async def sweep_escalations(self) -> int:
        return await self._escalation.sweep() if self._escalation is not None else 0

    async def citizen_dispute_resolution(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        reason: str,
        request_id: str | None = None,
    ) -> ComplaintRecord:
        """Dispute proposed or resolved outcome and reopen the grievance atomically."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        async with self._tx.transaction():
            if self._escalation is not None:
                await self._escalation.lock(cleaned)
            record = await self._complaints.get_by_id(cleaned)
            if record is None:
                raise NotFoundError(f"Complaint '{cleaned}' was not found.")
            self._enforce_citizen_ownership(actor, record)
            if record.status not in {ComplaintStatus.RESOLUTION_PROPOSED, ComplaintStatus.RESOLVED}:
                raise ConflictError(
                    "Only grievances with a proposed or resolved outcome can be disputed."
                )

            reason_clean = reason.strip()
            if len(reason_clean) < 5:
                raise ValidationAppError(
                    "Dispute reason must be at least 5 characters.",
                    code="invalid_dispute_reason",
                )

            now = self._clock.now_utc()
            masked = (
                f"{record.originating_channel.value}:{mask_identifier(record.channel_user_ref)}"
            )
            updated = await self._complaints.dispute_resolution(
                complaint_id=cleaned,
                reason=reason_clean,
                disputed_at=now,
            )
            await self._comms.add_entry(
                ComplaintCommunicationRecord(
                    id=uuid4(),
                    complaint_id=cleaned,
                    entry_type=CommunicationEntryType.RESOLUTION_DISPUTE,
                    visibility=CommunicationVisibility.CITIZEN_VISIBLE,
                    author_actor_type=ActorType.USER,
                    author_actor_id=masked,
                    body=reason_clean,
                    created_at=now,
                )
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.USER,
                    actor_id=masked,
                    action="resolution_disputed",
                    timestamp=now,
                    reason=reason_clean,
                    request_id=request_id,
                    metadata={
                        "dispute_count": updated.dispute_count,
                        "reopened_status": updated.status.value,
                    },
                )
            )
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.SYSTEM,
                    actor_id="complaint_workflow_service",
                    action="complaint_reopened",
                    timestamp=now,
                    reason="Complaint reopened automatically upon citizen resolution dispute.",
                    request_id=request_id,
                    metadata={"dispute_count": updated.dispute_count},
                )
            )

            if self._escalation is not None and await self._escalation.advance(
                cleaned,
                "citizen_dispute",
                f"dispute:{updated.dispute_count}",
            ):
                refreshed = await self._complaints.get_by_id(cleaned)
                if refreshed is not None:
                    updated = refreshed

        if self._notifications is not None:
            await self._notifications.notify_event(
                event_type=NotificationEventType.COMPLAINT_REOPENED,
                recipient_user_ref=updated.channel_user_ref,
                originating_channel=updated.originating_channel,
                complaint_id=updated.complaint_id,
                category_code=updated.category_code,
                language=updated.language,
                status_label=updated.status.value,
                idempotency_prefix=f"reopen:{updated.complaint_id}:{updated.dispute_count}",
                request_id=request_id,
            )
        if self._realtime is not None:
            decs = (
                await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
                if self._policy_repo is not None
                else ()
            )
            await self._realtime.publish(
                event_type="complaint.reopened",
                complaint_id=updated.complaint_id,
                department_code=routed_department_code_for(updated, decs),
                target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
                target_actor_ids=(updated.channel_user_ref,),
                payload={
                    "complaint_id": updated.complaint_id,
                    "status": updated.status.value,
                    "dispute_count": updated.dispute_count,
                },
            )
        return updated

    async def escalate_complaint(
        self,
        actor: ActorContext,
        *,
        complaint_id: str,
        reason: str,
        request_id: str | None = None,
    ) -> ComplaintCommunicationRecord:
        """Record an authorized officer/supervisor escalation with audit and alert."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        record = await self._complaints.get_by_id(cleaned)
        if record is None:
            raise NotFoundError(f"Complaint '{cleaned}' was not found.")
        decs = (
            await self._policy_repo.list_decisions_for_complaint(cleaned, limit=10_000)
            if self._policy_repo is not None
            else ()
        )
        await self._enforce_staff_department_scope(
            actor,
            record,
            decisions=decs,
            action=ComplaintAccessAction.MANAGE,
        )
        if record.status == ComplaintStatus.CLOSED:
            raise ConflictError(
                "Closed complaints cannot be escalated.",
                code="complaint_closed",
            )
        effective_dept = routed_department_code_for(record, decs)

        now = self._clock.now_utc()
        entry = ComplaintCommunicationRecord(
            id=uuid4(),
            complaint_id=cleaned,
            entry_type=CommunicationEntryType.ESCALATION_NOTE,
            visibility=CommunicationVisibility.STAFF_ONLY,
            author_actor_type=ActorType.USER,
            author_actor_id=actor.actor_id,
            body=reason.strip(),
            created_at=now,
        )
        async with self._tx.transaction():
            saved = await self._comms.add_entry(entry)
            await self._audit.record(
                AuditEntry(
                    complaint_id=cleaned,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="complaint_escalated",
                    timestamp=now,
                    reason=reason.strip(),
                    request_id=request_id,
                    metadata={"communication_id": str(saved.id)},
                )
            )
            if self._escalation is not None:
                await self._escalation.advance(cleaned, "staff_escalation", f"manual:{saved.id}")
        if self._notifications is not None:
            await self._notifications.notify_event(
                event_type=NotificationEventType.ESCALATION,
                recipient_user_ref="supervisor-queue",
                originating_channel=record.originating_channel,
                complaint_id=cleaned,
                category_code=record.category_code,
                language=record.language,
                status_label=record.status.value,
                department_code=effective_dept,
                idempotency_prefix=f"esc:{cleaned}:{saved.id}",
                target_channels=(NotificationChannel.IN_APP,),
                force_sensitive_redaction=True,
                request_id=request_id,
            )
        if self._realtime is not None:
            await self._realtime.publish(
                event_type="complaint.escalated",
                complaint_id=cleaned,
                department_code=effective_dept,
                originating_channel=record.originating_channel,
                target_roles=(Role.SUPERVISOR, Role.ADMIN),
                payload={"complaint_id": cleaned, "status": record.status.value},
            )
        return saved

    async def list_citizen_complaints(
        self,
        actor: ActorContext,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[ComplaintRecord, ...]:
        """List complaints owned exclusively by the authenticated citizen."""
        target_ref = (actor.channel_user_ref or actor.actor_id).strip()
        if actor.channel:
            from app.models.enums import Channel

            ch = Channel(actor.channel.strip().lower())
            if actor.caller_ref:
                own = [
                    record
                    for channel, ref in ((ch, target_ref), (Channel.VOICE, actor.caller_ref))
                    for record in await self._complaints.list_by_channel_user(
                        originating_channel=channel, channel_user_ref=ref, limit=offset + limit
                    )
                ]
                own.sort(key=lambda item: item.created_at, reverse=True)
                return tuple(own[offset : offset + limit])
            rows = tuple(
                await self._complaints.list_by_channel_user(
                    originating_channel=ch,
                    channel_user_ref=target_ref,
                    limit=limit,
                    offset=offset,
                )
            )
            if actor.scoped_complaint_id:
                return tuple(r for r in rows if r.complaint_id == actor.scoped_complaint_id)
            return rows
        all_matches: list[ComplaintRecord] = []
        from app.models.enums import Channel

        for ch in Channel:
            channel_rows = await self._complaints.list_by_channel_user(
                originating_channel=ch,
                channel_user_ref=target_ref,
                limit=limit,
                offset=0,
            )
            all_matches.extend(channel_rows)
        if actor.scoped_complaint_id:
            all_matches = [r for r in all_matches if r.complaint_id == actor.scoped_complaint_id]
        all_matches.sort(key=lambda item: item.created_at, reverse=True)
        return tuple(all_matches[offset : offset + limit])

    async def is_protected(self, complaint_id: str) -> bool:
        """Return True when staff views must hide the story and place of a complaint."""
        if self._policy_repo is None:
            return True
        decisions = await self._policy_repo.list_decisions_for_complaints([complaint_id])
        return any(
            d.sensitive or d.identity_hiding_required for d in decisions.get(complaint_id, ())
        )

    async def get_citizen_complaint_detail(
        self,
        actor: ActorContext,
        complaint_id: str,
    ) -> tuple[ComplaintRecord, tuple[ComplaintCommunicationRecord, ...]]:
        """Retrieve strictly owned complaint record plus citizen_visible updates ONLY."""
        cleaned = complaint_id.strip().upper()
        parse_complaint_id(cleaned)
        record = await self._complaints.get_by_id(cleaned)
        if record is None:
            raise NotFoundError(f"Complaint '{cleaned}' was not found.")
        self._enforce_citizen_ownership(actor, record)
        visible_comms = tuple(
            await self._comms.list_for_complaint(cleaned, citizen_visible_only=True)
        )
        return record, visible_comms
