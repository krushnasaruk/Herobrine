"""Splits one complaint between the departments it needs, as linked tasks under the same case.

The model only suggests problems and their order. Categories, departments, deadlines and the need
for a photo come from the active rules, and a protected problem always goes to a person.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

from app.ai.orchestration.nodes import call_provider_bounded
from app.ai.prompts.department_plan import (
    DEPARTMENT_PLAN_PROMPT_TEMPLATE,
    DEPARTMENT_PLAN_PROMPT_VERSION,
)
from app.ai.providers.base import AIModelProvider, AIProviderError
from app.core.config import Settings
from app.core.errors import ConflictError, ServiceUnavailableError
from app.core.security import redact_contact_details
from app.database.engine import TransactionManager
from app.interfaces.master_data import MasterDataRepository
from app.interfaces.policy import PolicyRepository
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType
from app.models.historical import sanitize_untrusted_historical_text
from app.models.master_data import GrievanceCategoryRecord
from app.policy.models import PolicyDecision, routed_department_code_for
from app.policy.runtime import EvidenceMode
from app.schemas.work_orders import INSPECTION_TITLE, WorkOrderCreateRequest, WorkOrderResponse
from app.services.policy_service import PolicyService
from app.services.work_order_service import WorkOrderService
from app.services.work_order_workflow import WorkOrderWorkflow

MAX_PARTS = 4
_NO_PHOTO: frozenset[EvidenceMode] = frozenset({"officer_note", "none"})


class SuggestedPart(BaseModel):
    """One problem the model read in the message."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category_code: str = Field(max_length=64)
    quote: str = Field(default="", max_length=600)
    after: tuple[str, ...] = Field(default=(), max_length=MAX_PARTS)


class SuggestedParts(BaseModel):
    """Untrusted model output. Every code and quote is checked before it is used."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    parts: tuple[SuggestedPart, ...] = Field(max_length=12)


class DepartmentTask(BaseModel):
    """What one department will do, and which departments must finish before it."""

    department_code: str
    department_name: str
    category_codes: list[str]
    title: str
    quotes: list[str] = Field(default_factory=list)
    after: list[str] = Field(default_factory=list)
    due_at: datetime
    requires_photo: bool


class DepartmentPlan(BaseModel):
    tasks: list[DepartmentTask]
    # Problems that only a person may assign, by name.
    protected: list[str] = Field(default_factory=list)

    @property
    def shared(self) -> bool:
        return len(self.tasks) > 1


def _plain(text: str) -> str:
    return " ".join(text.casefold().split())


class DepartmentPlanService:
    def __init__(
        self,
        *,
        provider: AIModelProvider,
        settings: Settings,
        master_repo: MasterDataRepository,
        policy_repo: PolicyRepository,
        policy_service: PolicyService,
        work_orders: WorkOrderService,
        workflow: WorkOrderWorkflow | None,
        transaction_manager: TransactionManager,
    ) -> None:
        self._provider = provider
        self._settings = settings
        self._master = master_repo
        self._policy_repo = policy_repo
        self._policy = policy_service
        self._work_orders = work_orders
        self._workflow = workflow
        self._tx = transaction_manager

    @property
    def available(self) -> bool:
        """Linked tasks need the task tables of PostgreSQL."""
        return self._workflow is not None

    async def _categories(self) -> dict[str, GrievanceCategoryRecord]:
        rows = await self._master.list_grievance_categories(active_only=True, limit=500)
        found: dict[str, GrievanceCategoryRecord] = {}
        for row in rows:
            found.setdefault(row.category_code.lower(), row)
        return found

    async def suggest(self, complaint: ComplaintRecord) -> list[SuggestedPart]:
        """Ask the model which problems the citizen named. Without the model there are none."""
        categories = await self._categories()
        message, _ = sanitize_untrusted_historical_text(
            redact_contact_details(complaint.description), max_length=1200
        )
        try:
            result, _ = await call_provider_bounded(
                provider=self._provider,
                settings=self._settings,
                task="plan_departments",
                prompt_version=DEPARTMENT_PLAN_PROMPT_VERSION,
                system_prompt=DEPARTMENT_PLAN_PROMPT_TEMPLATE,
                input_payload={
                    "message": message,
                    "categories": [
                        {
                            "category_code": code,
                            "category_name": row.category_name,
                            "subcategory_name": row.subcategory_name,
                        }
                        for code, row in categories.items()
                    ],
                },
                output_schema=SuggestedParts,
            )
        except AIProviderError:
            return []
        said = _plain(message)
        # A problem without the citizen's own words was made up.
        return [
            part
            for part in result.parsed.parts
            if part.category_code.strip().lower() in categories
            and len(_plain(part.quote)) >= 3
            and _plain(part.quote) in said
        ]

    async def build(
        self, complaint: ComplaintRecord, parts: Sequence[SuggestedPart]
    ) -> DepartmentPlan:
        """Turn suggestions into one task for each department, using the active rules."""
        categories = await self._categories()
        decisions = await self._policy_repo.list_decisions_for_complaint(
            complaint.complaint_id, limit=200
        )
        main_code = complaint.category_code.lower()
        by_code = {part.category_code.strip().lower(): part for part in parts}
        codes = [main_code, *(code for code in by_code if code != main_code)]
        tasks: dict[str, DepartmentTask] = {}
        department_of: dict[str, str] = {}
        protected: list[str] = []
        for code in codes:
            row = categories.get(code)
            name = (row.subcategory_name or row.category_name) if row else complaint.category_label
            rule = await self._rule(complaint, code, row, decisions)
            if rule is None:
                continue
            department, due_at, needs_photo, is_protected = rule
            if is_protected and code != main_code:
                protected.append(name)
                continue
            if department not in tasks and len(tasks) == MAX_PARTS:
                continue
            department_of[code] = department
            quote = by_code[code].quote if code in by_code else ""
            known = tasks.get(department)
            if known is None:
                record = await self._master.get_department(department)
                if record is None or not record.is_active:
                    del department_of[code]
                    continue
                tasks[department] = DepartmentTask(
                    department_code=department,
                    department_name=record.department_name,
                    category_codes=[code],
                    title=name,
                    quotes=[quote] if quote else [],
                    due_at=due_at,
                    requires_photo=needs_photo,
                )
            else:
                known.category_codes.append(code)
                known.title = f"{known.title}, {name}"[:160]
                known.quotes += [quote] if quote else []
                known.due_at = min(known.due_at, due_at)
                known.requires_photo = known.requires_photo or needs_photo
        for code, department in department_of.items():
            for earlier in by_code[code].after if code in by_code else ():
                needed = department_of.get(earlier.strip().lower())
                if (
                    needed is not None
                    and needed != department
                    and needed not in tasks[department].after
                    and not self._waits_for(tasks, needed, department)
                ):
                    tasks[department].after.append(needed)
        return DepartmentPlan(tasks=list(tasks.values()), protected=protected)

    @staticmethod
    def _waits_for(tasks: dict[str, DepartmentTask], first: str, second: str) -> bool:
        """Tell whether `first` already waits for `second`, so a new link would be a circle."""
        stack, seen = [first], set[str]()
        while stack:
            current = stack.pop()
            if current == second:
                return True
            if current not in seen:
                seen.add(current)
                stack.extend(tasks[current].after)
        return False

    async def _rule(
        self,
        complaint: ComplaintRecord,
        code: str,
        row: GrievanceCategoryRecord | None,
        decisions: Sequence[PolicyDecision],
    ) -> tuple[str, datetime, bool, bool] | None:
        """Return department, deadline, need for a photo and protection of one category."""
        bundle = await self._policy.runtime_bundle()
        live = (
            bundle.evaluate(
                category_code=code,
                taluka=decisions[-1].taluka if decisions else None,
                submitted_at=complaint.created_at,
            )
            if bundle is not None
            else None
        )
        owner = (
            routed_department_code_for(complaint, decisions)
            if code == complaint.category_code.lower()
            else None
        )
        if live is not None:
            return (
                owner or live.department,
                live.due_at,
                live.evidence_mode not in _NO_PHOTO or not (live.sensitive or live.identity_hiding),
                live.sensitive or live.identity_hiding,
            )
        if row is None:
            return None
        if owner is None:
            mappings = await self._master.list_mappings_for_category(row.id)
            if not mappings:
                return None
            owner = next((m for m in mappings if m[0].is_primary), mappings[0])[0].department_code
        return (
            owner.lower(),
            complaint.created_at + timedelta(days=row.default_sla_days),
            True,
            row.is_sensitive or row.requires_identity_hiding,
        )

    async def apply(
        self,
        complaint: ComplaintRecord,
        plan: DepartmentPlan,
        *,
        actor_id: str,
        actor_type: ActorType = ActorType.USER,
        component_id: str | None = None,
        request_id: str | None = None,
    ) -> list[WorkOrderResponse]:
        """Create the tasks that do not exist yet and link them. A repeat adds nothing."""
        if self._workflow is None:
            raise ServiceUnavailableError("Task plans require PostgreSQL persistence.")
        if not plan.shared:
            raise ConflictError("This complaint needs only one department.", code="one_department")
        waiting = {task.department_code: task for task in plan.tasks}
        orders: dict[str, WorkOrderResponse] = {}
        async with self._tx.transaction():
            await self._workflow.open_plan(
                complaint.complaint_id, incident_id=None, mandatory=True
            )
            existing = {
                order.department_code: order
                for order in await self._work_orders.list_work_orders(complaint.complaint_id)
                if order.status != "cancelled" and not order.title.startswith(INSPECTION_TITLE)
            }
            while waiting:
                # build() never links in a circle, so some task is always free.
                code = next(c for c, t in waiting.items() if not set(t.after) & waiting.keys())
                task = waiting.pop(code)
                before = [orders[c].work_order_id for c in task.after]
                order = existing.get(code)
                if order is not None:
                    if order.status != "completed":
                        await self._workflow.join_plan(
                            order.work_order_id, before, requires_evidence=task.requires_photo
                        )
                    orders[code] = order
                    continue
                place = redact_contact_details(complaint.location)
                result = await self._work_orders.create_and_dispatch(
                    complaint,
                    WorkOrderCreateRequest(
                        title=f"{task.title}: {place}"[:255],
                        instructions=(
                            f"Read complaint {complaint.complaint_id}, go to {place} and repair "
                            f"your part: {task.title}. Other departments repair the rest."
                        ),
                        priority=complaint.urgency.value,
                        target_department=code,
                        due_at=task.due_at,
                        mandatory=True,
                        requires_evidence=task.requires_photo,
                        prerequisites=before,
                        idempotency_key=f"plan:{code}",
                    ),
                    department_code=code,
                    actor_id=actor_id,
                    actor_type=actor_type,
                    component_id=component_id,
                    request_id=request_id,
                )
                orders[code] = result.order
        return list(orders.values())
