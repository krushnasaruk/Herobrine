"""Who may close a case that needs human review when its place is not confirmed."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from app.core.errors import AuthorizationError, ConflictError
from app.core.security import ActorContext
from app.infrastructure.audit import InMemoryAuditSink
from app.infrastructure.complaint_repository import InMemoryComplaintRepository
from app.infrastructure.phase8_repository import InMemoryCommunicationRepository
from app.models.complaint import ComplaintRecord
from app.models.enums import CanonicalRole, Channel, ComplaintStatus, Language, UrgencyLevel
from app.services.complaint_workflow_service import ComplaintWorkflowService
from tests.conftest import FixedClock
from tests.unit.test_hierarchical_authorization import _World

pytestmark = pytest.mark.unit

CID = "HF-2026-3HJKSPW2"
PAST = datetime(2020, 1, 1, tzinfo=UTC)
FILED = datetime(2026, 12, 1, tzinfo=UTC)
CONFIRMED = datetime(2026, 12, 2, tzinfo=UTC)


async def _close(
    actor_id: str,
    role: CanonicalRole,
    *,
    assigned_to: str | None,
    unit: str | None = None,
    confirmed: bool = True,
) -> ComplaintRecord:
    """Close a case as resolved. No stored decision means that it needs human review."""
    world = await _World().setup()
    for person, posting, office, area in (
        ("SUP-A", CanonicalRole.LOCAL_SUPERVISOR, "off-bdo-a", "tal-a"),
        ("SUP-B", CanonicalRole.LOCAL_SUPERVISOR, "off-bdo-b", "tal-b"),
        ("OFF-A", CanonicalRole.LOCAL_OFFICER, "off-gp-a", "gp-a"),
    ):
        await world.assign(person, posting, office, area, effective_from=PAST)

    complaints = InMemoryComplaintRepository()
    await complaints.create(
        ComplaintRecord(
            complaint_id=CID,
            originating_channel=Channel.TELEGRAM,
            channel_user_ref="citizen-1",
            language=Language.EN,
            category_code="water",
            category_label="Water",
            description="No water for three days.",
            location="Near the old well",
            urgency=UrgencyLevel.NORMAL,
            status=ComplaintStatus.UNDER_REVIEW,
            assigned_officer_id=assigned_to,
            administrative_unit_id=world.units[unit].id if unit else None,
            resolution_proposed_at=FILED,
            citizen_resolution_confirmed_at=CONFIRMED if confirmed else None,
            created_at=FILED,
            updated_at=FILED,
        )
    )
    service = ComplaintWorkflowService(
        complaint_repository=complaints,
        communication_repository=InMemoryCommunicationRepository(),
        audit_sink=InMemoryAuditSink(),
        clock=FixedClock(),
        authorization_service=world.auth,
    )
    return await service.change_status(
        ActorContext(actor_id=actor_id, role=role),
        complaint_id=CID,
        new_status=ComplaintStatus.RESOLVED,
        reason="Closed after the citizen confirmed the fix.",
    )


@pytest.mark.parametrize(
    "case",
    [
        {"assigned_to": "OFF-A"},
        {"assigned_to": "SUP-A"},
        {"assigned_to": "SUP-A", "unit": "gp-b"},
        {"assigned_to": None, "unit": "gp-a"},
    ],
    ids=str,
)
async def test_responsible_supervisor_closes_the_case(case: dict[str, Any]) -> None:
    closed = await _close("SUP-A", CanonicalRole.LOCAL_SUPERVISOR, **case)
    assert closed.status is ComplaintStatus.RESOLVED


@pytest.mark.parametrize(
    ("actor_id", "role", "assigned_to"),
    [
        ("SUP-B", CanonicalRole.LOCAL_SUPERVISOR, "OFF-A"),
        ("SUP-A", CanonicalRole.LOCAL_SUPERVISOR, None),
        ("OFF-A", CanonicalRole.LOCAL_OFFICER, "OFF-A"),
    ],
)
async def test_others_cannot_close_it(
    actor_id: str, role: CanonicalRole, assigned_to: str | None
) -> None:
    with pytest.raises(AuthorizationError):
        await _close(actor_id, role, assigned_to=assigned_to)


async def test_citizen_must_still_confirm() -> None:
    with pytest.raises(ConflictError):
        await _close("SUP-A", CanonicalRole.LOCAL_SUPERVISOR, assigned_to="OFF-A", confirmed=False)
