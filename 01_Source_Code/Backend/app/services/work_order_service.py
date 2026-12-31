"""Creates department work orders and reports what really happened to their delivery."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from app.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationAppError,
)
from app.core.security import ActorContext
from app.database.engine import NoOpTransactionManager, TransactionManager
from app.infrastructure.work_order_repository import SIMULATED_ENDPOINT_PREFIX
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.master_data import MasterDataRepository
from app.interfaces.work_orders import (
    WebhookDispatcher,
    WebhookOutcome,
    WorkOrderPlan,
    WorkOrderRepository,
)
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, NotificationChannel, NotificationEventType, Role
from app.realtime.broker import RealtimeEventBroker
from app.schemas.work_orders import (
    ChangeWorkTask,
    TaskState,
    WebhookDeliveryResponse,
    WorkOrderCreateRequest,
    WorkOrderResponse,
)
from app.services.policy_service import PolicyService
from app.services.work_order_workflow import WorkOrderWorkflow

if TYPE_CHECKING:
    from app.notifications.service import UnifiedNotificationService

WORK_ORDER_EVENT = "work_order_dispatched"
_DEFAULT_DEADLINE = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class WorkOrderResult:
    """A work order together with the true state of its delivery."""

    order: WorkOrderResponse
    delivery: WebhookDeliveryResponse
    created: bool

    @property
    def delivered(self) -> bool:
        return self.delivery.delivery_status == "delivered"


class WorkOrderService:
    """One path for officers and for the action agent, idempotent by key."""

    def __init__(
        self,
        *,
        repository: WorkOrderRepository,
        dispatcher: WebhookDispatcher,
        master_repo: MasterDataRepository,
        audit_sink: AuditSink,
        clock: Clock,
        transaction_manager: TransactionManager | None = None,
        realtime_broker: RealtimeEventBroker | None = None,
        workflow: WorkOrderWorkflow | None = None,
        policy_service: PolicyService | None = None,
        notifications: UnifiedNotificationService | None = None,
        complaints: ComplaintRepository | None = None,
    ) -> None:
        self._notifications = notifications
        self._complaints = complaints
        self._repo = repository
        self._dispatcher = dispatcher
        self._master_repo = master_repo
        self._audit_sink = audit_sink
        self._clock = clock
        self._tx = transaction_manager or NoOpTransactionManager()
        self._broker = realtime_broker
        self._workflow = workflow
        self._policy = policy_service

    async def _existing(
        self, complaint_id: str, payload: WorkOrderCreateRequest
    ) -> WorkOrderResponse | None:
        """Find an order made before keys were scoped to their complaint."""
        if not payload.idempotency_key:
            return None
        order = await self._repo.find_unscoped_order(complaint_id, payload.idempotency_key)
        if order is not None and (
            (order.title, order.instructions, order.priority)
            != (payload.title.strip(), payload.instructions.strip(), payload.priority)
            or payload.assigned_officer_id not in {None, order.assigned_officer_id}
        ):
            raise ConflictError("Idempotency key already used for different work.")
        return order

    async def create_and_dispatch(
        self,
        complaint: ComplaintRecord,
        payload: WorkOrderCreateRequest,
        *,
        department_code: str,
        actor_id: str,
        actor_type: ActorType = ActorType.USER,
        component_id: str | None = None,
        request_id: str | None = None,
    ) -> WorkOrderResult:
        """Store the order, then deliver it; a repeat with the same key never adds a second."""
        now = self._clock.now_utc()
        cid = complaint.complaint_id
        department = await self._master_repo.get_department(department_code)
        if payload.target_department and (department is None or not department.is_active):
            raise ValidationAppError("Task department must be active.")
        if self._workflow is None and (
            payload.mandatory
            or payload.requires_evidence
            or payload.prerequisites
            or payload.incident_id
        ):
            raise ServiceUnavailableError("Task plans require PostgreSQL persistence.")
        policy = await self._policy.case_runtime(cid) if self._policy is not None else None
        endpoint = (
            department.mock_webhook_endpoint
            if department is not None and department.mock_webhook_endpoint
            else f"{SIMULATED_ENDPOINT_PREFIX}webhook/{department_code.upper()}"
        )
        simulated = endpoint.startswith(SIMULATED_ENDPOINT_PREFIX)
        owner = payload.assigned_officer_id
        if owner is None and complaint.assigned_department_code in {None, department_code}:
            owner = complaint.assigned_officer_id
        if owner is None and self._workflow is not None:
            owner = await self._workflow.find_owner(department_code)
        order_id = uuid4()
        reference = f"WO-{now.year}-{order_id.hex[:8].upper()}"
        # Scoped to the complaint, so the same key on another one never reveals or blocks it.
        scope = json.dumps(["work_order_create", cid, payload.idempotency_key or str(order_id)])
        key = f"wo:{hashlib.sha256(scope.encode()).hexdigest()}"
        content = payload.model_dump(mode="json", exclude={"idempotency_key"})
        content.update(title=payload.title.strip(), instructions=payload.instructions.strip())
        digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        async with self._tx.transaction():
            if self._workflow is not None:
                await self._workflow.open_plan(
                    cid, incident_id=payload.incident_id, mandatory=payload.mandatory
                )
            stored_digest: str | None = digest
            earlier = await self._existing(cid, payload)
            if earlier is not None:
                key, reference = str(payload.idempotency_key), earlier.work_order_ref
                order = earlier
            else:
                order, stored_digest = await self._repo.add_work_order(
                    WorkOrderResponse(
                        work_order_id=order_id,
                        work_order_ref=reference,
                        complaint_id=cid,
                        department_code=department_code,
                        assigned_officer_id=owner,
                        title=payload.title.strip(),
                        instructions=payload.instructions.strip(),
                        status="created",
                        priority=payload.priority,
                        created_by=actor_id,
                        is_mock_dispatch=simulated,
                        created_at=now,
                    ),
                    idempotency_key=key,
                    plan=WorkOrderPlan(
                        request_digest=digest,
                        incident_id=payload.incident_id,
                        due_at=payload.due_at
                        or (policy.due_at if policy else complaint.created_at + _DEFAULT_DEADLINE),
                        mandatory=payload.mandatory,
                        requires_evidence=payload.requires_evidence,
                    ),
                )
            created = order.work_order_id == order_id
            # A model may word a retried action differently; the first order still stands.
            if stored_digest != digest and actor_type is ActorType.USER:
                raise ConflictError("Idempotency key already used for different work.")
            if created and self._workflow is not None:
                await self._workflow.add_dependencies(order_id, payload.prerequisites)
            if created and department_code != complaint.assigned_department_code:
                await self._tell_owner(
                    cid, department_code, owner, order.title, key=f"task-new:{order_id}"
                )
            delivery = await self._repo.add_delivery(
                WebhookDeliveryResponse(
                    delivery_id=uuid4(),
                    complaint_id=order.complaint_id,
                    department_code=order.department_code,
                    event_type=WORK_ORDER_EVENT,
                    endpoint_url=endpoint,
                    delivery_status="pending",
                    is_simulated=simulated,
                    attempt_count=0,
                    payload={
                        "work_order_id": str(order.work_order_id),
                        "work_order_ref": order.work_order_ref,
                        "title": order.title,
                        "priority": order.priority,
                        "department_code": order.department_code,
                    },
                    created_at=now,
                ),
                idempotency_key=f"wh:{key}",
            )
        if (
            delivery.delivery_status != "delivered"
            and delivery.attempt_count < delivery.max_attempts
        ):
            delivery = await self._deliver(
                delivery,
                actor_id=actor_id,
                actor_type=actor_type,
                component_id=component_id,
                request_id=request_id,
            )
        if delivery.delivery_status == "delivered":
            order = await self._repo.mark_dispatched(
                order.work_order_id, at=delivery.delivered_at or now
            )
        return WorkOrderResult(order=order, delivery=delivery, created=created)

    async def _deliver(
        self,
        delivery: WebhookDeliveryResponse,
        *,
        actor_id: str,
        actor_type: ActorType,
        component_id: str | None,
        request_id: str | None,
    ) -> WebhookDeliveryResponse:
        try:
            outcome = await self._dispatcher.send(
                endpoint_url=delivery.endpoint_url,
                event_id=str(delivery.delivery_id),
                payload=delivery.payload,
            )
        except Exception as exc:
            outcome = WebhookOutcome(delivered=False, error_code=type(exc).__name__[:64])
        now = self._clock.now_utc()
        reference = str(delivery.payload.get("work_order_ref", "event"))
        where = "the simulated endpoint" if delivery.is_simulated else "the department endpoint"
        async with self._tx.transaction():
            updated = await self._repo.record_attempt(delivery.delivery_id, outcome, at=now)
            raw_order_id = delivery.payload.get("work_order_id")
            if outcome.delivered and raw_order_id:
                await self._repo.mark_dispatched(UUID(str(raw_order_id)), at=now)
            await self._audit_sink.record(
                AuditEntry(
                    complaint_id=delivery.complaint_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    component_id=component_id,
                    action=(
                        "work_order_dispatched"
                        if outcome.delivered
                        else "work_order_dispatch_failed"
                    ),
                    timestamp=now,
                    reason=(
                        f"Work order {reference} for {delivery.department_code} was "
                        f"{'accepted by' if outcome.delivered else 'not accepted by'} {where}."
                    ),
                    request_id=request_id,
                    metadata={
                        "work_order_ref": reference,
                        "department_code": delivery.department_code,
                        "delivery_id": str(delivery.delivery_id),
                        "attempt": updated.attempt_count,
                        "is_simulated": delivery.is_simulated,
                        "error_code": outcome.error_code,
                    },
                )
            )
            if outcome.delivered and self._broker is not None:
                broker = self._broker

                async def _publish() -> None:
                    await broker.publish(
                        event_type="work_order.dispatched",
                        complaint_id=delivery.complaint_id,
                        department_code=delivery.department_code,
                        target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN),
                        payload={
                            "complaint_id": delivery.complaint_id,
                            "work_order_ref": reference,
                        },
                    )

                self._tx.after_commit(_publish)
        return updated

    async def retry_delivery(
        self,
        delivery_id: UUID,
        *,
        actor_id: str,
        department_scope: str | None = None,
        request_id: str | None = None,
    ) -> WebhookDeliveryResponse:
        """Send an undelivered event again; one that already arrived is returned unchanged."""
        delivery = await self._repo.get_delivery(delivery_id)
        if delivery is None:
            raise NotFoundError("Webhook delivery not found.", code="delivery_not_found")
        if department_scope and delivery.department_code.lower() != department_scope.lower():
            raise AuthorizationError(
                "Officer cannot retry deliveries of another department.",
                code="department_scope_violation",
            )
        if delivery.delivery_status == "delivered":
            return delivery
        return await self._deliver(
            delivery,
            actor_id=actor_id,
            actor_type=ActorType.USER,
            component_id=None,
            request_id=request_id,
        )

    async def list_work_orders(
        self,
        complaint_id: str,
        *,
        actor: ActorContext | None = None,
        department_code: str | None = None,
    ) -> Sequence[WorkOrderResponse]:
        """Return a complaint's work orders, newest first, with the state the actor may see."""
        orders = [
            order
            for order in await self._repo.list_work_orders(complaint_id)
            if department_code is None or order.department_code == department_code
        ]
        # Whoever may see the case sees how far each department is. Only its own may change it.
        return orders if actor is None else await self._with_state(orders)

    async def list_open(
        self, department_code: str | None, *, limit: int = 100
    ) -> Sequence[WorkOrderResponse]:
        """Return unfinished tasks with their state, the most pressing first."""
        return await self._with_state(await self._repo.list_open(department_code, limit=limit))

    async def _with_state(self, orders: Sequence[WorkOrderResponse]) -> Sequence[WorkOrderResponse]:
        if self._workflow is None or not orders:
            return orders
        ids = [order.work_order_id for order in orders]
        states, history = await self._workflow.states(ids), await self._workflow.history(ids)
        return [
            order.model_copy(
                update={
                    "task_state": states.get(order.work_order_id),
                    "history": history.get(order.work_order_id, []),
                }
            )
            for order in orders
        ]

    async def complaint_of_task(self, task_id: UUID) -> str | None:
        """Return the complaint that a field task belongs to."""
        return await self._workflow.complaint_of(task_id) if self._workflow is not None else None

    async def complaint_of_delivery(self, delivery_id: UUID) -> str | None:
        """Return the complaint that a message to a department is about."""
        delivery = await self._repo.get_delivery(delivery_id)
        return delivery.complaint_id if delivery is not None else None

    async def change_task(
        self, task_id: UUID, actor: ActorContext, payload: ChangeWorkTask
    ) -> TaskState:
        """Move one field task forward under the task rules."""
        if self._workflow is None:
            raise ServiceUnavailableError("Task plans require PostgreSQL persistence.")
        async with self._tx.transaction():
            state = await self._workflow.change(task_id, actor, payload)
            if payload.action == "transfer" and state.transfer_frozen:
                await self._alert_senior(task_id, state)
            elif payload.action in {"transfer", "settle"}:
                await self._tell_owner(
                    await self._workflow.complaint_of(task_id),
                    state.department_code,
                    state.assigned_officer_id,
                    payload.reason,
                    key=f"task-moved:{task_id}:{int(self._clock.now_utc().timestamp() * 1e6)}",
                )
            return state

    async def _tell_owner(
        self,
        complaint_id: str,
        department_code: str,
        officer_id: str | None,
        text: str,
        *,
        key: str,
    ) -> None:
        """Put a new task into the alerts of the department that must do it."""
        if self._notifications is None or self._complaints is None:
            return
        complaint = await self._complaints.get_by_id(complaint_id)
        if complaint is None:
            return
        await self._notifications.notify_event(
            event_type=NotificationEventType.COMPLAINT_ASSIGNED,
            recipient_user_ref=officer_id or "officer-queue",
            originating_channel=complaint.originating_channel,
            complaint_id=complaint_id,
            category_code=complaint.category_code,
            department_code=department_code,
            detail_summary=text,
            idempotency_prefix=key,
            target_channels=(NotificationChannel.IN_APP,),
        )

    async def _alert_senior(self, task_id: UUID, state: TaskState) -> None:
        """Tell the person who must now decide that a task keeps coming back."""
        if self._notifications is None or self._complaints is None or self._workflow is None:
            return
        complaint = await self._complaints.get_by_id(await self._workflow.complaint_of(task_id))
        if complaint is None:
            return
        await self._notifications.notify_event(
            event_type=NotificationEventType.ESCALATION,
            recipient_user_ref=state.assigned_officer_id or "senior-officer-queue",
            originating_channel=complaint.originating_channel,
            complaint_id=complaint.complaint_id,
            category_code=complaint.category_code,
            department_code=state.department_code,
            idempotency_prefix=f"task-loop:{task_id}",
            target_channels=(NotificationChannel.IN_APP,),
            force_sensitive_redaction=True,
        )

    async def list_deliveries(
        self,
        *,
        complaint_id: str | None = None,
        department_code: str | None = None,
        limit: int = 50,
    ) -> Sequence[WebhookDeliveryResponse]:
        """Return deliveries, newest first."""
        return await self._repo.list_deliveries(
            complaint_id=complaint_id, department_code=department_code, limit=limit
        )
