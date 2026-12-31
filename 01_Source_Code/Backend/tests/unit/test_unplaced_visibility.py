"""Who may look at a complaint whose place is known only from the citizen's words."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.core.security import ActorContext
from app.models.enums import CanonicalRole
from app.services.complaint_workflow_service import ComplaintWorkflowService

pytestmark = pytest.mark.unit

ORDINARY = SimpleNamespace(sensitive=False, identity_hiding_required=False)


def _may_view(
    *,
    role: CanonicalRole = CanonicalRole.LOCAL_SUPERVISOR,
    department: str | None = None,
    office_department: Any = None,
    unit: Any = None,
    office: Any = None,
    decisions: tuple[Any, ...] = (ORDINARY,),
    posted: bool = True,
) -> bool:
    scope = SimpleNamespace(assignment_role=role, office_department_id=office_department)
    record: Any = SimpleNamespace(administrative_unit_id=unit, assigned_office_id=office)
    reach: Any = SimpleNamespace(scopes=(scope,) if posted else ())
    actor = ActorContext(actor_id="SUP-1", role=role, department_code=department)
    return ComplaintWorkflowService._may_view_unplaced(actor, record, decisions, reach)


def test_supervisor_for_all_departments_may_look() -> None:
    assert _may_view()


@pytest.mark.parametrize(
    "case",
    [
        {"role": CanonicalRole.LOCAL_OFFICER},
        {"role": CanonicalRole.AUTHORITY_HEAD},
        {"department": "d001"},
        {"office_department": uuid4()},
        {"posted": False},
        {"unit": uuid4()},
        {"office": uuid4()},
        {"decisions": ()},
        {"decisions": (ORDINARY, SimpleNamespace(sensitive=True, identity_hiding_required=False))},
        {"decisions": (SimpleNamespace(sensitive=False, identity_hiding_required=True), ORDINARY)},
    ],
    ids=str,
)
def test_everything_else_stays_closed(case: dict[str, Any]) -> None:
    assert not _may_view(**case)
