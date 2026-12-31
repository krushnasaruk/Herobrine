"""Unit tests for what staff may read about an identity-protected complaint."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.complaint import ComplaintRecord
from app.models.enums import ActorType, Channel, Language, UrgencyLevel
from app.policy.models import PolicyAction, PolicyDecision
from app.schemas.phase8 import StaffComplaintDetailResponse
from app.services.complaint_workflow_service import StaffComplaintDetail, _awaits_person

pytestmark = pytest.mark.unit

_NOW = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)


def _detail(*, sensitive: bool, identity_hiding: bool) -> StaffComplaintDetailResponse:
    record = ComplaintRecord(
        complaint_id="HF-2026-23456789",
        originating_channel=Channel.WEB,
        channel_user_ref="web-meera",
        language=Language.EN,
        category_code="c017",
        category_label="Women safety",
        description="Private story of the citizen.",
        location="Naigaon office",
        urgency=UrgencyLevel.HIGH,
        ai_summary="Summary of the private story.",
        created_at=_NOW,
        updated_at=_NOW,
    )
    decision = PolicyDecision(
        decision_id=uuid4(),
        complaint_id=record.complaint_id,
        policy_version="test",
        confidence_threshold=0.75,
        requires_human_review=sensitive,
        identity_hiding_required=identity_hiding,
        sensitive=sensitive,
        auto_resolution_allowed=False,
        permitted_actions=(),
        blocked_actions=(PolicyAction.AUTO_REJECT_COMPLAINT,),
        decision_reasons=(),
        requested_by_actor_id="test",
        requested_by_actor_type=ActorType.SYSTEM,
        created_at=_NOW,
    )
    return StaffComplaintDetailResponse.from_detail(
        StaffComplaintDetail(
            record=record,
            masked_reporter_ref="*****eera",
            policy_decisions=(decision,),
            communications=(),
            audit_entries=(),
            sla_prediction=None,
            historical_evidence=None,
            related_candidates=None,
            incidents=(),
            recommendations=(),
            area_name="Naigaon, Nanded",
        )
    )


@pytest.mark.parametrize(("sensitive", "identity_hiding"), [(True, False), (False, True)])
def test_protected_complaint_hides_story_place_and_ai_summary(
    sensitive: bool, identity_hiding: bool
) -> None:
    detail = _detail(sensitive=sensitive, identity_hiding=identity_hiding)
    assert detail.ai_summary is None
    assert "private story" not in detail.model_dump_json().lower()
    assert "Naigaon" not in detail.model_dump_json()


def test_ordinary_complaint_shows_the_ai_summary() -> None:
    detail = _detail(sensitive=False, identity_hiding=False)
    assert detail.ai_summary == "Summary of the private story."
    assert detail.location == "Naigaon office"


def test_only_the_latest_decision_or_a_sensitive_one_asks_for_a_person() -> None:
    routine = _detail(sensitive=False, identity_hiding=False).policy_decisions[0]
    unread = routine.model_copy(update={"requires_human_review": True})
    sensitive = unread.model_copy(update={"sensitive": True})
    assert _awaits_person(())
    assert _awaits_person((unread, routine))  # newest first
    assert not _awaits_person((routine, unread))
    assert _awaits_person((routine, sensitive))
