"""Places where a problem comes back after a repair, and the officer who is sent to find out why.

A person approves every visit. The reports only suggest a pattern; they never prove its cause.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from pydantic import BaseModel

from app.core.errors import AppError, NotFoundError
from app.core.security import ActorContext
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType
from app.models.prediction import RecurrenceTrendItem
from app.policy.models import routed_department_code_for
from app.prediction.services.recurrence_prediction_service import RecurrencePredictionService
from app.schemas.work_orders import INSPECTION_TITLE, WorkOrderCreateRequest, WorkOrderResponse
from app.services.authorization_service import ComplaintAccessAction
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.work_order_service import WorkOrderService

_VISIT_WITHIN = timedelta(days=3)


class Hotspot(BaseModel):
    trend: RecurrenceTrendItem
    # The newest report of the pattern. The visit is recorded there.
    complaint_id: str | None
    may_send: bool
    inspection: WorkOrderResponse | None


class HotspotService:
    def __init__(
        self,
        recurrence: RecurrencePredictionService,
        cases: ComplaintWorkflowService,
        work_orders: WorkOrderService,
        audit: AuditSink,
        clock: Clock,
    ) -> None:
        self._recurrence = recurrence
        self._cases = cases
        self._work_orders = work_orders
        self._audit = audit
        self._clock = clock

    async def list(self, actor: ActorContext) -> list[Hotspot]:
        report = await self._recurrence.analyze_trends(
            department_code=(
                actor.department_code.strip().lower() if actor.department_code else None
            )
        )
        return [
            await self._describe(actor, trend)
            for trend in report.trends
            if trend.trend_type == "post_resolution_recurrence"
        ]

    async def _describe(self, actor: ActorContext, trend: RecurrenceTrendItem) -> Hotspot:
        record = await self._newest_case(actor, trend)
        visit = None
        if record is not None:
            for order in await self._work_orders.list_work_orders(
                record.complaint_id, actor=actor
            ):
                if order.title.startswith(INSPECTION_TITLE) and order.status != "cancelled":
                    visit = order
                    break
        return Hotspot(
            trend=trend,
            complaint_id=record.complaint_id if record is not None else None,
            may_send=record is not None and visit is None,
            inspection=visit,
        )

    async def _newest_case(
        self, actor: ActorContext, trend: RecurrenceTrendItem
    ) -> ComplaintRecord | None:
        """Return the newest report that the caller may manage. Old imported cases have no file."""
        episodes = sorted(trend.episodes, key=lambda item: item.reported_at, reverse=True)
        for case_id in (case for episode in episodes for case in reversed(episode.case_ids)):
            try:
                return await self._cases.enforce_complaint_department_scope(
                    actor, case_id, action=ComplaintAccessAction.MANAGE
                )
            except AppError:
                continue
        return None

    async def send_officer(
        self, actor: ActorContext, subject_key: str, *, request_id: str | None
    ) -> Hotspot:
        """Send one inspection officer to the place. A repeat returns the same visit."""
        spots = await self.list(actor)
        found = next((spot for spot in spots if spot.trend.subject_key == subject_key), None)
        if found is None or found.complaint_id is None:
            raise NotFoundError("This hotspot does not exist any more or is outside your area.")
        if found.inspection is not None:
            return found
        record = await self._cases.enforce_complaint_department_scope(
            actor, found.complaint_id, action=ComplaintAccessAction.MANAGE
        )
        department = routed_department_code_for(
            record, await self._cases.policy_decisions(record.complaint_id)
        )
        if department is None:
            raise NotFoundError("Assign the case to a department first.")
        trend, now = found.trend, self._clock.now_utc()
        key = hashlib.sha256(f"{subject_key}:{record.complaint_id}".encode()).hexdigest()[:32]
        result = await self._work_orders.create_and_dispatch(
            record,
            WorkOrderCreateRequest(
                title=f"{INSPECTION_TITLE}: {record.category_label}, {trend.locality}"[:255],
                instructions=_instructions(trend),
                priority="high",
                due_at=now + _VISIT_WITHIN,
                requires_evidence=True,
                idempotency_key=f"inspection:{key}",
            ),
            department_code=department,
            actor_id=actor.actor_id,
            request_id=request_id,
        )
        if result.created:
            await self._audit.record(
                AuditEntry(
                    complaint_id=record.complaint_id,
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="hotspot_inspection_sent",
                    timestamp=now,
                    reason=f"Inspection officer sent to {trend.locality}.",
                    request_id=request_id,
                    metadata={
                        "work_order_ref": result.order.work_order_ref,
                        "episodes": len(trend.episodes),
                    },
                )
            )
        return await self._describe(actor, trend)


def _instructions(trend: RecurrenceTrendItem) -> str:
    def day(moment: datetime | None) -> str:
        return f"{moment:%d-%m-%Y}" if moment is not None else "no verified repair"

    seen = [
        f"- {episode.reference} ({', '.join(episode.case_ids[:4])}): reported "
        f"{day(episode.reported_at)}, repaired {day(episode.repaired_at)}"
        + (f", {episode.place}" if episode.place else "")
        for episode in trend.episodes
    ]
    return "\n".join(
        [
            "The same kind of problem was reported again here after a repair. Go to the place, "
            "find out why it comes back and write down what should be changed. The reports "
            "suggest a pattern but do not prove its cause.",
            *seen,
        ]
    )[:4000]
