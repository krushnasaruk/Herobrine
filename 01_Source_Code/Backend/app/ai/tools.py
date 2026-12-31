"""The complete list of actions an agent may take, and the checks every one must pass.

There is no tool for SQL, files, shell commands, network requests, policy changes, closing or
rejecting a complaint. The complaint and department always come from the backend, never the model.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.ai.action_planner import (
    CREATE_WORK_ORDER,
    REQUEST_HUMAN_REVIEW,
    SHARE_BETWEEN_DEPARTMENTS,
)
from app.ai.models import validate_safe_model_text
from app.core.errors import AppError, ServiceUnavailableError
from app.core.security import redact_contact_details
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.policy import PolicyRepository
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, ComplaintStatus, NotificationEventType
from app.notifications.service import UnifiedNotificationService
from app.policy.models import PolicyAction, PolicyDecision, routed_department_code_for
from app.prediction.services.prioritization_service import PrioritizationService
from app.schemas.work_orders import WorkOrderCreateRequest
from app.services.department_plan import DepartmentPlanService, SuggestedPart
from app.services.work_order_service import WorkOrderService

ACTION_AGENT_ID = "real_world_action_agent"
TOOL_REGISTRY_COMPONENT_ID = "agent_tool_registry"

ToolStatus = Literal["executed", "already_done", "rejected", "failed"]


class _ToolArguments(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def _safe_text(cls, value: Any) -> Any:
        if isinstance(value, str):
            return redact_contact_details(validate_safe_model_text(value, field_name="argument"))
        return value


class CreateWorkOrderArguments(_ToolArguments):
    """The wording of a work order; everything else is decided by the backend."""

    title: str = Field(min_length=3, max_length=160)
    instructions: str = Field(min_length=10, max_length=1200)


class DepartmentPlanArguments(_ToolArguments):
    """The problems in the message and their order; departments come from the active rules."""

    parts: tuple[SuggestedPart, ...] = Field(min_length=1, max_length=12)


class RequestHumanReviewArguments(_ToolArguments):
    """Why a person should look at this complaint."""

    reason: str = Field(min_length=3, max_length=400)


class ToolResult(BaseModel):
    """The verified outcome of one tool call."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool: str
    status: ToolStatus
    code: str | None = None
    idempotency_key: str | None = None
    references: dict[str, str] = Field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Call:
    complaint: ComplaintRecord
    decision: PolicyDecision
    department_code: str | None
    agent_id: str
    request_id: str | None


@dataclass(frozen=True, slots=True)
class AgentTool:
    """One allowlisted operation."""

    name: str
    arguments: type[_ToolArguments]
    run: Callable[[_Call, Any], Awaitable[ToolResult]]
    needs_automation_permission: bool
    allowed_agents: frozenset[str] = field(default_factory=lambda: frozenset({ACTION_AGENT_ID}))


class AgentToolRegistry:
    """Checks name, agent, arguments, state, policy and department before running a tool."""

    def __init__(
        self,
        *,
        complaint_repo: ComplaintRepository,
        policy_repo: PolicyRepository,
        work_order_service: WorkOrderService,
        prioritization_service: PrioritizationService,
        notification_service: UnifiedNotificationService,
        audit_sink: AuditSink,
        clock: Clock,
        department_plans: DepartmentPlanService | None = None,
    ) -> None:
        self._department_plans = department_plans
        self._complaint_repo = complaint_repo
        self._policy_repo = policy_repo
        self._work_orders = work_order_service
        self._prioritization = prioritization_service
        self._notifications = notification_service
        self._audit_sink = audit_sink
        self._clock = clock
        self._tools = {
            tool.name: tool
            for tool in (
                AgentTool(
                    name=CREATE_WORK_ORDER,
                    arguments=CreateWorkOrderArguments,
                    run=self._create_work_order,
                    needs_automation_permission=True,
                ),
                AgentTool(
                    name=SHARE_BETWEEN_DEPARTMENTS,
                    arguments=DepartmentPlanArguments,
                    run=self._share_between_departments,
                    needs_automation_permission=True,
                ),
                AgentTool(
                    name=REQUEST_HUMAN_REVIEW,
                    arguments=RequestHumanReviewArguments,
                    run=self._request_human_review,
                    needs_automation_permission=False,
                ),
            )
        }

    @property
    def tool_names(self) -> tuple[str, ...]:
        """Every tool that exists."""
        return tuple(self._tools)

    async def execute(
        self,
        *,
        agent_id: str,
        complaint_id: str,
        tool_name: str,
        arguments: Mapping[str, Any],
        request_id: str | None = None,
    ) -> ToolResult:
        """Run one proposed call if every check passes; the outcome is always audited."""
        # Reads the stored decision instead of trusting the caller; no policy means no action.
        complaint = await self._complaint_repo.get_by_id(complaint_id)
        decisions = await self._policy_repo.list_decisions_for_complaint(complaint_id, limit=200)
        tool = self._tools.get(tool_name)
        code: str | None = None
        parsed: _ToolArguments | None = None
        if tool is None:
            code = "unknown_tool"
        elif agent_id not in tool.allowed_agents:
            code = "tool_not_allowed_for_agent"
        else:
            try:
                parsed = tool.arguments.model_validate(dict(arguments))
            except ValidationError:
                code = "invalid_arguments"
        if code is None and complaint is None:
            code = "complaint_not_found"
        if code is None and not decisions:
            code = "policy_unavailable"
        if (
            code is None
            and complaint is not None
            and tool is not None
            and tool.needs_automation_permission
        ):
            code = automation_block_code(complaint, decisions)

        if code is not None or tool is None or parsed is None or complaint is None:
            result = ToolResult(tool=tool_name[:64], status="rejected", code=code)
        else:
            call = _Call(
                complaint=complaint,
                decision=decisions[0],
                department_code=routed_department_code_for(complaint, decisions),
                agent_id=agent_id,
                request_id=request_id,
            )
            try:
                result = await tool.run(call, parsed)
            except ServiceUnavailableError:
                raise
            except AppError as exc:
                result = ToolResult(tool=tool.name, status="failed", code=exc.code)
        await self._record(
            complaint_id if complaint is not None else None,
            result,
            agent_id=agent_id,
            argument_names=sorted(arguments) if parsed is not None else [],
            decision=decisions[0] if decisions else None,
            request_id=request_id,
        )
        return result

    async def _record(
        self,
        complaint_id: str | None,
        result: ToolResult,
        *,
        agent_id: str,
        argument_names: list[str],
        decision: PolicyDecision | None,
        request_id: str | None,
    ) -> None:
        await self._audit_sink.record(
            AuditEntry(
                complaint_id=complaint_id,
                actor_type=ActorType.AI_SYSTEM,
                actor_id=f"ai_system:{agent_id}"[:128],
                component_id=TOOL_REGISTRY_COMPONENT_ID,
                action=f"agent_tool_{result.status}",
                timestamp=self._clock.now_utc(),
                reason=(
                    f"Tool '{result.tool}' was {result.status.replace('_', ' ')}"
                    f"{f' ({result.code})' if result.code else ''}."
                ),
                request_id=request_id,
                metadata={
                    "tool": result.tool,
                    "status": result.status,
                    "code": result.code,
                    "argument_names": argument_names,
                    "idempotency_key": result.idempotency_key,
                    "references": dict(result.references),
                    "policy_decision_id": str(decision.decision_id) if decision else None,
                    "policy_version": decision.policy_version if decision else None,
                },
            )
        )

    async def _create_work_order(
        self, call: _Call, arguments: CreateWorkOrderArguments
    ) -> ToolResult:
        complaint = call.complaint
        key = f"agent-wo:{complaint.complaint_id}"
        existing = await self._work_orders.list_work_orders(complaint.complaint_id)
        if any(order.created_by != f"ai_system:{call.agent_id}" for order in existing):
            return ToolResult(
                tool=CREATE_WORK_ORDER,
                status="already_done",
                code="officer_work_order_exists",
                references={"work_order_ref": existing[0].work_order_ref},
            )
        if call.department_code is None:
            return ToolResult(
                tool=CREATE_WORK_ORDER, status="rejected", code="department_out_of_scope"
            )
        result = await self._work_orders.create_and_dispatch(
            complaint,
            WorkOrderCreateRequest(
                title=arguments.title,
                instructions=arguments.instructions,
                priority=complaint.urgency.value,
                idempotency_key=key,
            ),
            department_code=call.department_code,
            actor_id=f"ai_system:{call.agent_id}",
            actor_type=ActorType.AI_SYSTEM,
            component_id=TOOL_REGISTRY_COMPONENT_ID,
            request_id=call.request_id,
        )
        references = {
            "work_order_ref": result.order.work_order_ref,
            "department_code": result.order.department_code,
            "delivery_id": str(result.delivery.delivery_id),
            "delivery_status": result.delivery.delivery_status,
            "delivery_mode": "simulated" if result.delivery.is_simulated else "live",
        }
        if not result.delivered:
            return ToolResult(
                tool=CREATE_WORK_ORDER,
                status="failed",
                code=result.delivery.error_code or "webhook_not_delivered",
                idempotency_key=key,
                references=references,
            )
        notifications = await self._notifications.notify_event(
            event_type=NotificationEventType.COMPLAINT_ASSIGNED,
            recipient_user_ref=complaint.channel_user_ref,
            originating_channel=complaint.originating_channel,
            complaint_id=complaint.complaint_id,
            category_code=complaint.category_code,
            language=complaint.language,
            department_code=result.order.department_code,
            known_sensitive=call.decision.sensitive,
            idempotency_prefix=key,
            request_id=call.request_id,
        )
        references["citizen_notification"] = (
            ",".join(
                f"{n.recipient_channel.value}={n.delivery_status.value}" for n in notifications
            )
            or "not_sent"
        )
        return ToolResult(
            tool=CREATE_WORK_ORDER,
            status="executed" if result.created else "already_done",
            idempotency_key=key,
            references=references,
        )

    async def _share_between_departments(
        self, call: _Call, arguments: DepartmentPlanArguments
    ) -> ToolResult:
        """Give every department of a shared case its own linked task."""

        def rejected(code: str) -> ToolResult:
            return ToolResult(tool=SHARE_BETWEEN_DEPARTMENTS, status="rejected", code=code)

        if self._department_plans is None or not self._department_plans.available:
            return rejected("task_plans_unavailable")
        plan = await self._department_plans.build(call.complaint, arguments.parts)
        if plan.protected:
            return rejected("protected_part_requires_human")
        if not plan.shared:
            return rejected("one_department")
        existing = await self._work_orders.list_work_orders(call.complaint.complaint_id)
        if any(order.created_by != f"ai_system:{call.agent_id}" for order in existing):
            return ToolResult(
                tool=SHARE_BETWEEN_DEPARTMENTS,
                status="already_done",
                code="officer_work_order_exists",
                references={"work_order_ref": existing[0].work_order_ref},
            )
        orders = await self._department_plans.apply(
            call.complaint,
            plan,
            actor_id=f"ai_system:{call.agent_id}",
            actor_type=ActorType.AI_SYSTEM,
            component_id=TOOL_REGISTRY_COMPONENT_ID,
            request_id=call.request_id,
        )
        key = f"agent-plan:{call.complaint.complaint_id}"
        await self._notifications.notify_event(
            event_type=NotificationEventType.COMPLAINT_ASSIGNED,
            recipient_user_ref=call.complaint.channel_user_ref,
            originating_channel=call.complaint.originating_channel,
            complaint_id=call.complaint.complaint_id,
            category_code=call.complaint.category_code,
            language=call.complaint.language,
            detail_summary=", ".join(task.department_name for task in plan.tasks),
            known_sensitive=call.decision.sensitive,
            idempotency_prefix=key,
            request_id=call.request_id,
        )
        return ToolResult(
            tool=SHARE_BETWEEN_DEPARTMENTS,
            status="executed",
            idempotency_key=key,
            references={
                "work_order_ref": ", ".join(order.work_order_ref for order in orders),
                "department_code": ", ".join(order.department_code for order in orders),
            },
        )

    async def _request_human_review(
        self, call: _Call, arguments: RequestHumanReviewArguments
    ) -> ToolResult:
        recommendation, created = await self._prioritization.request_human_follow_up(
            call.complaint.complaint_id,
            reason=arguments.reason,
            department_code=call.department_code,
            request_id=call.request_id,
        )
        return ToolResult(
            tool=REQUEST_HUMAN_REVIEW,
            status="executed" if created else "already_done",
            idempotency_key=f"human_follow_up:{call.complaint.complaint_id}",
            references={"recommendation_id": str(recommendation.recommendation_id)},
        )


def automation_block_code(
    complaint: ComplaintRecord, decisions: tuple[PolicyDecision, ...]
) -> str | None:
    """Return why the backend must not act on its own, or None when policy permits it."""
    if not decisions:
        return "policy_unavailable"
    decision = decisions[0]
    if decision.sensitive:
        return "sensitive_requires_human"
    if decision.requires_human_review:
        return "human_review_required"
    if (
        PolicyAction.ROUTE_TO_DEPARTMENT not in decision.permitted_actions
        or PolicyAction.AUTO_ROUTE_DEPARTMENT in decision.blocked_actions
        or decision.selected_department is None
    ):
        return "routing_not_permitted"
    owner = routed_department_code_for(complaint, decisions)
    if owner != decision.selected_department.department_code.strip().lower():
        return "department_out_of_scope"
    if complaint.status != ComplaintStatus.AWAITING_REVIEW:
        return "complaint_already_in_progress"
    return None
