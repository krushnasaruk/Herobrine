"""Contracts for storing work orders and handing them to a department's system."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.schemas.work_orders import WebhookDeliveryResponse, WorkOrderResponse


@dataclass(frozen=True, slots=True)
class WebhookOutcome:
    """What really happened to one delivery attempt."""

    delivered: bool
    http_status: int | None = None
    error_code: str | None = None


@dataclass(frozen=True, slots=True)
class WorkOrderPlan:
    """Planning facts kept with an order, and the fingerprint of the request that made it."""

    request_digest: str
    incident_id: UUID | None = None
    due_at: datetime | None = None
    mandatory: bool = False
    requires_evidence: bool = False


class WebhookDispatcher(Protocol):
    """Sends one event to a department's configured endpoint."""

    async def send(
        self, *, endpoint_url: str, event_id: str, payload: Mapping[str, Any]
    ) -> WebhookOutcome:
        """Attempt one delivery and report its true outcome."""
        ...


class WorkOrderRepository(Protocol):
    """Work orders and their webhook deliveries, each unique by idempotency key."""

    async def add_work_order(
        self, order: WorkOrderResponse, *, idempotency_key: str, plan: WorkOrderPlan
    ) -> tuple[WorkOrderResponse, str | None]:
        """Store the order; when the key is taken, return that order and its request digest."""
        ...

    async def find_unscoped_order(
        self, complaint_id: str, idempotency_key: str
    ) -> WorkOrderResponse | None:
        """Return an order stored under a raw key, from before keys carried the complaint."""
        ...

    async def mark_dispatched(self, work_order_id: UUID, *, at: datetime) -> WorkOrderResponse:
        """Record that the department's system accepted the order."""
        ...

    async def list_work_orders(self, complaint_id: str) -> Sequence[WorkOrderResponse]:
        """Return a complaint's work orders, newest first."""
        ...

    async def list_open(
        self, department_code: str | None, *, limit: int
    ) -> Sequence[WorkOrderResponse]:
        """Return unfinished work orders of one department, or of all, most pressing first."""
        ...

    async def add_delivery(
        self, delivery: WebhookDeliveryResponse, *, idempotency_key: str
    ) -> WebhookDeliveryResponse:
        """Store a pending delivery, or return the one already stored under the key."""
        ...

    async def record_attempt(
        self, delivery_id: UUID, outcome: WebhookOutcome, *, at: datetime
    ) -> WebhookDeliveryResponse:
        """Count one attempt and store its outcome."""
        ...

    async def get_delivery(self, delivery_id: UUID) -> WebhookDeliveryResponse | None:
        """Return one delivery."""
        ...

    async def list_deliveries(
        self,
        *,
        complaint_id: str | None = None,
        department_code: str | None = None,
        limit: int = 50,
    ) -> Sequence[WebhookDeliveryResponse]:
        """Return deliveries, newest first."""
        ...
