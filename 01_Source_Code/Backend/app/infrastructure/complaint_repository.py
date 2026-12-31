"""Temporary in-memory complaint and category repositories for isolated unit tests.

NOTE: These implementations store records only in process memory and are intended
for isolated unit testing or explicit non-production development without a database.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.interfaces.policy import PolicyRepository
from app.models.complaint import (
    TEMPORARY_CATEGORY_CATALOGUE,
    CategoryOption,
    ComplaintRecord,
)
from app.models.enums import Channel, ComplaintStatus, UrgencyLevel
from app.policy.models import routed_department_code_for


class InMemoryCategoryRepository:
    """In-memory CategoryRepository backed by the temporary category catalogue."""

    def __init__(
        self,
        categories: Sequence[CategoryOption] = TEMPORARY_CATEGORY_CATALOGUE,
    ) -> None:
        self._categories = tuple(categories)
        self._by_code = {item.code: item for item in self._categories}

    async def list_categories(self) -> tuple[CategoryOption, ...]:
        """Return configured categories in order."""
        return self._categories

    async def get_by_code(self, code: str) -> CategoryOption | None:
        """Return category matching normalized code, or None."""
        return self._by_code.get(code.strip().lower())


class InMemoryComplaintRepository:
    """Concurrency-safe in-memory ComplaintRepository implementation."""

    def __init__(self, *, policy_repository: PolicyRepository | None = None) -> None:
        self._policy_repo = policy_repository
        self._by_id: dict[str, ComplaintRecord] = {}
        self._idempotency_index: dict[tuple[Channel, str, str], str] = {}
        self._lock = asyncio.Lock()

    async def create(self, record: ComplaintRecord) -> ComplaintRecord:
        """Atomically store a complaint or return the existing record for matching key."""
        async with self._lock:
            if record.idempotency_key is not None:
                idem_tuple = (
                    record.originating_channel,
                    record.channel_user_ref,
                    record.idempotency_key,
                )
                existing_id = self._idempotency_index.get(idem_tuple)
                if existing_id is not None:
                    return self._by_id[existing_id]

            if record.complaint_id in self._by_id:
                raise ConflictError(
                    f"Complaint ID '{record.complaint_id}' already exists.",
                    code="duplicate_complaint_id",
                )

            self._by_id[record.complaint_id] = record
            if record.idempotency_key is not None:
                self._idempotency_index[
                    (
                        record.originating_channel,
                        record.channel_user_ref,
                        record.idempotency_key,
                    )
                ] = record.complaint_id
            return record

    async def get_by_id(self, complaint_id: str) -> ComplaintRecord | None:
        """Return a complaint by ID, or None if absent."""
        async with self._lock:
            return self._by_id.get(complaint_id)

    async def get_by_idempotency_key(
        self,
        *,
        originating_channel: Channel,
        channel_user_ref: str,
        idempotency_key: str,
    ) -> ComplaintRecord | None:
        """Return existing complaint for an idempotency key, or None."""
        async with self._lock:
            existing_id = self._idempotency_index.get(
                (originating_channel, channel_user_ref, idempotency_key)
            )
            if existing_id is None:
                return None
            return self._by_id.get(existing_id)

    async def list_by_channel_user(
        self,
        *,
        originating_channel: Channel,
        channel_user_ref: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[ComplaintRecord, ...]:
        """List complaints owned by (originating_channel, channel_user_ref), newest first."""
        if limit < 1 or offset < 0:
            raise ValidationAppError("Pagination bounds must satisfy limit >= 1 and offset >= 0.")
        async with self._lock:
            matches = [
                record
                for record in self._by_id.values()
                if record.originating_channel == originating_channel
                and record.channel_user_ref == channel_user_ref
            ]
        matches.sort(key=lambda item: item.created_at, reverse=True)
        return tuple(matches[offset : offset + limit])

    async def update_status(
        self,
        *,
        complaint_id: str,
        new_status: ComplaintStatus,
        updated_at: datetime,
    ) -> ComplaintRecord:
        """Update status on an existing complaint record."""
        if updated_at.tzinfo is None:
            raise ValidationAppError("updated_at timestamp must be timezone-aware.")
        async with self._lock:
            existing = self._by_id.get(complaint_id)
            if existing is None:
                raise NotFoundError(f"Complaint '{complaint_id}' was not found.")
            updated = existing.model_copy(
                update={
                    "status": new_status,
                    "updated_at": updated_at.astimezone(UTC),
                }
            )
            self._by_id[complaint_id] = updated
            return updated

    async def list_filtered(
        self,
        *,
        search: str | None = None,
        category_code: str | None = None,
        routed_department_code: str | None = None,
        urgency: UrgencyLevel | None = None,
        status: ComplaintStatus | None = None,
        originating_channel: Channel | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[ComplaintRecord, ...]:
        """Filter stored complaints newest first for staff dashboard operations."""
        if limit < 1 or offset < 0:
            raise ValidationAppError("Pagination bounds must satisfy limit >= 1 and offset >= 0.")
        needle = search.strip().lower() if search and search.strip() else None
        cat = category_code.strip().lower() if category_code and category_code.strip() else None
        dept = (
            routed_department_code.strip().lower()
            if routed_department_code and routed_department_code.strip()
            else None
        )
        async with self._lock:
            records = list(self._by_id.values())
        decisions = (
            await self._policy_repo.list_decisions_for_complaints([r.complaint_id for r in records])
            if dept is not None and self._policy_repo is not None
            else {}
        )
        filtered: list[ComplaintRecord] = []
        for rec in records:
            if cat is not None and rec.category_code.lower() != cat:
                continue
            if dept is not None:
                routed = routed_department_code_for(rec, decisions.get(rec.complaint_id, ()))
                if routed != dept:
                    continue
            if urgency is not None and rec.urgency != urgency:
                continue
            if status is not None and rec.status != status:
                continue
            if originating_channel is not None and rec.originating_channel != originating_channel:
                continue
            if created_after is not None and rec.created_at < created_after.astimezone(UTC):
                continue
            if created_before is not None and rec.created_at > created_before.astimezone(UTC):
                continue
            if needle is not None:
                haystack = " ".join(
                    (
                        rec.complaint_id.lower(),
                        rec.description.lower(),
                        rec.location.lower(),
                        rec.category_label.lower(),
                    )
                )
                if needle not in haystack:
                    continue
            filtered.append(rec)
        filtered.sort(key=lambda item: item.created_at, reverse=True)
        return tuple(filtered[offset : offset + limit])

    async def assign_complaint(
        self,
        *,
        complaint_id: str,
        department_code: str | None,
        officer_id: str | None,
        new_status: ComplaintStatus,
        assigned_at: datetime,
    ) -> ComplaintRecord:
        """Assign department/officer and advance status atomically."""
        ts = assigned_at.astimezone(UTC)
        async with self._lock:
            existing = self._by_id.get(complaint_id)
            if existing is None:
                raise NotFoundError(f"Complaint '{complaint_id}' was not found.")
            updated = existing.model_copy(
                update={
                    "assigned_department_code": department_code,
                    "assigned_officer_id": officer_id,
                    "assigned_at": ts,
                    "status": new_status,
                    "updated_at": ts,
                }
            )
            self._by_id[complaint_id] = updated
            return updated

    async def set_ai_summary(self, *, complaint_id: str, summary: str) -> None:
        """Store the model's summary without touching anything the citizen or staff wrote."""
        async with self._lock:
            existing = self._by_id.get(complaint_id)
            if existing is not None:
                self._by_id[complaint_id] = existing.model_copy(update={"ai_summary": summary})

    async def set_initial_routing(
        self,
        *,
        complaint_id: str,
        department_code: str | None,
        assigned_office_id: UUID | None,
        updated_at: datetime,
        officer_id: str | None = None,
        assigned_at: datetime | None = None,
        routing_status: str | None = None,
        routing_failure_reason: str | None = None,
        policy_decision_id: UUID | None = None,
    ) -> ComplaintRecord:
        """Atomically persist initial department/office/officer routing while awaiting review."""
        del policy_decision_id
        ts = updated_at.astimezone(UTC)
        default_status = "awaiting_officer" if department_code else "pending_routing"
        resolved_status = routing_status or ("assigned" if officer_id else default_status)
        async with self._lock:
            existing = self._by_id.get(complaint_id)
            if existing is None:
                raise NotFoundError(f"Complaint '{complaint_id}' was not found.")
            if (
                existing.status is ComplaintStatus.AWAITING_REVIEW
                and existing.assigned_officer_id == officer_id
                and existing.assigned_department_code == department_code
                and existing.assigned_office_id == assigned_office_id
            ):
                return existing
            if (
                existing.status is not ComplaintStatus.AWAITING_REVIEW
                or existing.assigned_department_code is not None
                or existing.assigned_office_id is not None
                or existing.assigned_officer_id is not None
            ):
                raise ConflictError(
                    "Initial routing has already been set or complaint is no longer eligible "
                    "for initial routing.",
                    code="initial_routing_conflict",
                )
            updated = existing.model_copy(
                update={
                    "assigned_department_code": department_code,
                    "assigned_office_id": assigned_office_id,
                    "assigned_officer_id": officer_id,
                    "assigned_at": assigned_at.astimezone(UTC) if assigned_at else None,
                    "routing_status": resolved_status,
                    "routing_failure_reason": routing_failure_reason,
                    "updated_at": ts,
                }
            )
            self._by_id[complaint_id] = updated
            return updated

    async def propose_resolution(
        self,
        *,
        complaint_id: str,
        resolution_summary: str,
        proposed_by: str,
        proposed_at: datetime,
    ) -> ComplaintRecord:
        """Record officer resolution proposal awaiting citizen confirm or dispute."""
        ts = proposed_at.astimezone(UTC)
        async with self._lock:
            existing = self._by_id.get(complaint_id)
            if existing is None:
                raise NotFoundError(f"Complaint '{complaint_id}' was not found.")
            updated = existing.model_copy(
                update={
                    "resolution_summary": resolution_summary,
                    "resolution_proposed_by": proposed_by,
                    "resolution_proposed_at": ts,
                    "status": ComplaintStatus.RESOLUTION_PROPOSED,
                    "updated_at": ts,
                }
            )
            self._by_id[complaint_id] = updated
            return updated

    async def confirm_resolution(
        self,
        *,
        complaint_id: str,
        new_status: ComplaintStatus,
        confirmed_at: datetime,
    ) -> ComplaintRecord:
        """Record citizen/authorized confirmation of resolution."""
        ts = confirmed_at.astimezone(UTC)
        async with self._lock:
            existing = self._by_id.get(complaint_id)
            if existing is None:
                raise NotFoundError(f"Complaint '{complaint_id}' was not found.")
            updated = existing.model_copy(
                update={
                    "status": new_status,
                    "citizen_resolution_confirmed_at": ts,
                    "updated_at": ts,
                }
            )
            self._by_id[complaint_id] = updated
            return updated

    async def dispute_resolution(
        self,
        *,
        complaint_id: str,
        reason: str,
        disputed_at: datetime,
    ) -> ComplaintRecord:
        """Reopen complaint and increment dispute count."""
        ts = disputed_at.astimezone(UTC)
        async with self._lock:
            existing = self._by_id.get(complaint_id)
            if existing is None:
                raise NotFoundError(f"Complaint '{complaint_id}' was not found.")
            updated = existing.model_copy(
                update={
                    "status": ComplaintStatus.REOPENED,
                    "dispute_count": existing.dispute_count + 1,
                    "last_disputed_at": ts,
                    "last_dispute_reason": reason,
                    "updated_at": ts,
                }
            )
            self._by_id[complaint_id] = updated
            return updated
