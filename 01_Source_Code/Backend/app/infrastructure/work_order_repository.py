"""Work order stores and the webhook dispatcher."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.errors import NotFoundError
from app.database.engine import DatabaseManager
from app.database.tables import department_webhook_deliveries_table, work_orders_table
from app.interfaces.work_orders import WebhookOutcome, WorkOrderPlan
from app.schemas.work_orders import WebhookDeliveryResponse, WorkOrderResponse

SIMULATED_ENDPOINT_PREFIX = "mock://"


class SimulatedWebhookDispatcher:
    """Accepts only the simulated endpoints of the official dataset and never uses a network.

    A real address is reported as failed, because no live department integration exists.
    """

    async def send(
        self, *, endpoint_url: str, event_id: str, payload: Mapping[str, Any]
    ) -> WebhookOutcome:
        _ = (event_id, payload)
        if endpoint_url.startswith(SIMULATED_ENDPOINT_PREFIX):
            return WebhookOutcome(delivered=True)
        return WebhookOutcome(delivered=False, error_code="live_dispatch_not_configured")


def _attempt_values(outcome: WebhookOutcome, at: datetime) -> dict[str, Any]:
    return {
        "delivery_status": "delivered" if outcome.delivered else "failed",
        "http_status": outcome.http_status,
        "error_code": outcome.error_code,
        "delivered_at": at if outcome.delivered else None,
    }


class InMemoryWorkOrderRepository:
    """Work order store for memory mode and tests."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._orders: dict[str, WorkOrderResponse] = {}
        self._digests: dict[str, str] = {}
        self._deliveries: dict[str, WebhookDeliveryResponse] = {}

    async def add_work_order(
        self, order: WorkOrderResponse, *, idempotency_key: str, plan: WorkOrderPlan
    ) -> tuple[WorkOrderResponse, str | None]:
        async with self._lock:
            existing = self._orders.get(idempotency_key)
            if existing is not None:
                return existing, self._digests[idempotency_key]
            self._orders[idempotency_key] = order
            self._digests[idempotency_key] = plan.request_digest
            return order, plan.request_digest

    async def find_unscoped_order(
        self, complaint_id: str, idempotency_key: str
    ) -> WorkOrderResponse | None:
        _ = (complaint_id, idempotency_key)
        return None  # Memory never holds orders from an earlier version.

    async def mark_dispatched(self, work_order_id: UUID, *, at: datetime) -> WorkOrderResponse:
        async with self._lock:
            for key, order in self._orders.items():
                if order.work_order_id == work_order_id:
                    if order.status == "created":
                        order = order.model_copy(
                            update={"status": "dispatched", "dispatched_at": at}
                        )
                        self._orders[key] = order
                    return order
        raise NotFoundError("Work order not found.", code="work_order_not_found")

    async def list_work_orders(self, complaint_id: str) -> Sequence[WorkOrderResponse]:
        async with self._lock:
            found = [o for o in self._orders.values() if o.complaint_id == complaint_id]
        return tuple(reversed(found))

    async def list_open(
        self, department_code: str | None, *, limit: int
    ) -> Sequence[WorkOrderResponse]:
        async with self._lock:
            found = [
                o
                for o in self._orders.values()
                if o.status not in {"completed", "cancelled"}
                and department_code in {None, o.department_code}
            ]
        return tuple(reversed(found))[:limit]

    async def add_delivery(
        self, delivery: WebhookDeliveryResponse, *, idempotency_key: str
    ) -> WebhookDeliveryResponse:
        async with self._lock:
            return self._deliveries.setdefault(idempotency_key, delivery)

    async def record_attempt(
        self, delivery_id: UUID, outcome: WebhookOutcome, *, at: datetime
    ) -> WebhookDeliveryResponse:
        async with self._lock:
            for key, item in self._deliveries.items():
                if item.delivery_id == delivery_id:
                    updated = item.model_copy(
                        update={
                            **_attempt_values(outcome, at),
                            "attempt_count": item.attempt_count + 1,
                        }
                    )
                    self._deliveries[key] = updated
                    return updated
        raise NotFoundError("Webhook delivery not found.", code="delivery_not_found")

    async def get_delivery(self, delivery_id: UUID) -> WebhookDeliveryResponse | None:
        async with self._lock:
            return next(
                (d for d in self._deliveries.values() if d.delivery_id == delivery_id), None
            )

    async def list_deliveries(
        self,
        *,
        complaint_id: str | None = None,
        department_code: str | None = None,
        limit: int = 50,
    ) -> Sequence[WebhookDeliveryResponse]:
        async with self._lock:
            found = [
                d
                for d in self._deliveries.values()
                if (complaint_id is None or d.complaint_id == complaint_id)
                and (department_code is None or d.department_code == department_code)
            ]
        return tuple(reversed(found))[:limit]


def _row_to_order(row: Any) -> WorkOrderResponse:
    names = WorkOrderResponse.model_fields.keys() - {"task_state", "history"}
    return WorkOrderResponse(**{name: row[name] for name in names})


def _row_to_delivery(row: Any) -> WebhookDeliveryResponse:
    values = {
        name: row[name] for name in WebhookDeliveryResponse.model_fields if name != "is_simulated"
    }
    return WebhookDeliveryResponse(
        **values, is_simulated=row["endpoint_url"].startswith(SIMULATED_ENDPOINT_PREFIX)
    )


class PostgreSQLWorkOrderRepository:
    """Work order store on the existing work_orders and webhook delivery tables."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self._db = db_manager

    async def add_work_order(
        self, order: WorkOrderResponse, *, idempotency_key: str, plan: WorkOrderPlan
    ) -> tuple[WorkOrderResponse, str | None]:
        table = work_orders_table
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        pg_insert(table)
                        .values(
                            **order.model_dump(exclude={"task_state", "history"}),
                            **asdict(plan),
                            idempotency_key=idempotency_key,
                            updated_at=order.created_at,
                        )
                        .on_conflict_do_nothing(
                            index_elements=["idempotency_key"],
                            index_where=table.c.idempotency_key.is_not(None),
                        )
                        .returning(*table.c)
                    )
                )
                .mappings()
                .first()
            )
            if row is not None:
                return _row_to_order(row), plan.request_digest
            existing = (
                (
                    await session.execute(
                        select(table).where(table.c.idempotency_key == idempotency_key)
                    )
                )
                .mappings()
                .one()
            )
            return _row_to_order(existing), existing["request_digest"]

    async def find_unscoped_order(
        self, complaint_id: str, idempotency_key: str
    ) -> WorkOrderResponse | None:
        table = work_orders_table
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        select(table).where(
                            table.c.complaint_id == complaint_id,
                            table.c.idempotency_key == idempotency_key,
                            table.c.request_digest.is_(None),
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
        return _row_to_order(row) if row is not None else None

    async def mark_dispatched(self, work_order_id: UUID, *, at: datetime) -> WorkOrderResponse:
        table = work_orders_table
        async with self._db.session_scope() as (session, _):
            await session.execute(
                update(table)
                .where(table.c.work_order_id == work_order_id, table.c.status == "created")
                .values(status="dispatched", dispatched_at=at, updated_at=at)
            )
            row = (
                (await session.execute(select(table).where(table.c.work_order_id == work_order_id)))
                .mappings()
                .first()
            )
        if row is None:
            raise NotFoundError("Work order not found.", code="work_order_not_found")
        return _row_to_order(row)

    async def list_work_orders(self, complaint_id: str) -> Sequence[WorkOrderResponse]:
        table = work_orders_table
        async with self._db.session_scope() as (session, _):
            rows = (
                (
                    await session.execute(
                        select(table)
                        .where(table.c.complaint_id == complaint_id)
                        .order_by(desc(table.c.created_at))
                    )
                )
                .mappings()
                .all()
            )
        return tuple(_row_to_order(row) for row in rows)

    async def list_open(
        self, department_code: str | None, *, limit: int
    ) -> Sequence[WorkOrderResponse]:
        table = work_orders_table
        query = select(table).where(table.c.status.notin_(["completed", "cancelled"]))
        if department_code is not None:
            query = query.where(table.c.department_code == department_code)
        # A stopped task holds everyone up, then the closest deadline counts.
        query = query.order_by(
            table.c.transfer_frozen.desc(), table.c.due_at.asc().nulls_last(), table.c.created_at
        ).limit(limit)
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(query)).mappings().all()
        return tuple(_row_to_order(row) for row in rows)

    async def add_delivery(
        self, delivery: WebhookDeliveryResponse, *, idempotency_key: str
    ) -> WebhookDeliveryResponse:
        table = department_webhook_deliveries_table
        async with self._db.session_scope() as (session, _):
            await session.execute(
                pg_insert(table)
                .values(
                    **delivery.model_dump(exclude={"is_simulated"}),
                    idempotency_key=idempotency_key,
                    updated_at=delivery.created_at,
                )
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
            )
            row = (
                (
                    await session.execute(
                        select(table).where(table.c.idempotency_key == idempotency_key)
                    )
                )
                .mappings()
                .one()
            )
        return _row_to_delivery(row)

    async def record_attempt(
        self, delivery_id: UUID, outcome: WebhookOutcome, *, at: datetime
    ) -> WebhookDeliveryResponse:
        table = department_webhook_deliveries_table
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        update(table)
                        .where(table.c.delivery_id == delivery_id)
                        .values(
                            **_attempt_values(outcome, at),
                            attempt_count=table.c.attempt_count + 1,
                            updated_at=at,
                        )
                        .returning(*table.c)
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise NotFoundError("Webhook delivery not found.", code="delivery_not_found")
        return _row_to_delivery(row)

    async def get_delivery(self, delivery_id: UUID) -> WebhookDeliveryResponse | None:
        table = department_webhook_deliveries_table
        async with self._db.session_scope() as (session, _):
            row = (
                (await session.execute(select(table).where(table.c.delivery_id == delivery_id)))
                .mappings()
                .first()
            )
        return _row_to_delivery(row) if row is not None else None

    async def list_deliveries(
        self,
        *,
        complaint_id: str | None = None,
        department_code: str | None = None,
        limit: int = 50,
    ) -> Sequence[WebhookDeliveryResponse]:
        table = department_webhook_deliveries_table
        stmt = select(table).order_by(desc(table.c.created_at)).limit(limit)
        if complaint_id is not None:
            stmt = stmt.where(table.c.complaint_id == complaint_id)
        if department_code is not None:
            stmt = stmt.where(table.c.department_code == department_code)
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(stmt)).mappings().all()
        return tuple(_row_to_delivery(row) for row in rows)
