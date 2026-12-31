"""Unit tests for Phase 7 SLA predictions, Scenarios A-D, escalation, and safety rules."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.core.config import Settings
from app.core.errors import AuthorizationError, ConflictError
from app.embeddings.models import compute_content_hash
from app.infrastructure.audit import InMemoryAuditSink
from app.infrastructure.complaint_repository import (
    InMemoryCategoryRepository,
    InMemoryComplaintRepository,
)
from app.infrastructure.hierarchy_repository import InMemoryHierarchyRepository
from app.infrastructure.historical_repository import InMemoryHistoricalRepository
from app.infrastructure.master_data_repository import InMemoryMasterDataRepository
from app.infrastructure.observability import StructuredLocalTracer
from app.infrastructure.policy_repository import InMemoryPolicyRepository
from app.infrastructure.prediction_repository import InMemoryPredictionRepository
from app.interfaces.prediction import ComplaintPolicyContext
from app.models.complaint import ComplaintRecord
from app.models.enums import (
    ActorType,
    Channel,
    ComplaintStatus,
    Language,
    Role,
    UrgencyLevel,
)
from app.models.hierarchy import AdministrativeUnitRecord, AdministrativeUnitType
from app.models.historical import (
    HistoricalCaseRecord,
    IncidentComplaintLink,
    IncidentRecord,
    IncidentRelationshipType,
    ResolutionStatus,
)
from app.models.ids import COMPLAINT_ID_ALPHABET
from app.models.prediction import (
    PredictionStatus,
    ProactiveRecommendationRecord,
    RecommendationStatus,
    RecommendationTargetType,
    RecommendationType,
    RiskLevel,
)
from app.policy.models import PolicyEvaluationInput
from app.prediction.services.prioritization_service import PrioritizationService
from app.prediction.services.recurrence_prediction_service import RecurrencePredictionService
from app.prediction.services.sla_prediction_service import SLAPredictionService
from app.prediction.training.pipeline import train_and_evaluate_sla_models
from app.schemas.master_data import MasterDataImportRequest
from app.services.master_data_service import MasterDataService
from app.services.policy_service import PolicyService
from tests.conftest import FixedClock

REPO_ROOT = Path(__file__).resolve().parents[3]
HIST_CSV = REPO_ROOT / "Database" / "datasets" / "mock_grievance_history.csv"
SUPP_CSV = REPO_ROOT / "Database" / "datasets" / "mock_sla_training_supplement.csv"
_WATER_AREA = uuid4()


def _load_all_synthetic_history() -> list[HistoricalCaseRecord]:
    now = datetime(2026, 10, 1, 0, 0, tzinfo=UTC)
    out: list[HistoricalCaseRecord] = []
    for path in (HIST_CSV, SUPP_CSV):
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rep = datetime.fromisoformat(row["reported_at"].replace("Z", "+00:00"))
                res_raw = (row.get("resolved_at") or "").strip()
                res = datetime.fromisoformat(res_raw.replace("Z", "+00:00")) if res_raw else None
                desc = row["description"].strip()
                cat = row["category_code"].strip().lower()
                out.append(
                    HistoricalCaseRecord(
                        id=uuid4(),
                        historical_case_id=row["historical_case_id"].strip(),
                        category_code=cat,
                        subcategory_code=(row.get("subcategory_code") or "").strip() or None,
                        description=desc,
                        summary=row["summary"].strip(),
                        locality=(row.get("locality") or "").strip() or None,
                        landmark=(row.get("landmark") or "").strip() or None,
                        jurisdiction=row["jurisdiction"].strip(),
                        taluka=(row.get("taluka") or "").strip() or None,
                        reported_at=rep,
                        resolved_at=res,
                        resolution_status=ResolutionStatus(
                            row["resolution_status"].strip().lower()
                        ),
                        resolution_summary=(row.get("resolution_summary") or "").strip() or None,
                        department_code=(row.get("department_code") or "").strip() or None,
                        is_sensitive=(cat == "synthetic_campus_safety"),
                        source_type=row["source_type"].strip(),
                        is_synthetic=True,
                        source_version="unit-bench",
                        raw_record={},
                        content_hash=compute_content_hash(desc),
                        created_at=now,
                        updated_at=now,
                    )
                )
    return out


async def _build_phase7_harness(
    *,
    now: datetime | None = None,
    with_history: bool = True,
) -> tuple[
    SLAPredictionService,
    RecurrencePredictionService,
    PrioritizationService,
    PolicyService,
    InMemoryComplaintRepository,
    InMemoryHistoricalRepository,
    InMemoryAuditSink,
    FixedClock,
]:
    clock = FixedClock(now or datetime(2026, 10, 20, 12, 0, tzinfo=UTC))
    settings = Settings.for_testing(
        prediction_min_historical_samples=5,
        prediction_min_department_samples=5,
        prediction_department_backlog_alert_count=5,
        prediction_incident_spike_threshold=3,
        observability_enabled=True,
    )
    audit = InMemoryAuditSink()
    comp_repo = InMemoryComplaintRepository()
    master_repo = InMemoryMasterDataRepository()
    policy_repo = InMemoryPolicyRepository()
    hist_repo = InMemoryHistoricalRepository(complaint_repository=comp_repo)
    pred_repo = InMemoryPredictionRepository(
        complaint_repository=comp_repo,
        historical_repository=hist_repo,
        policy_repository=policy_repo,
    )
    tracer = StructuredLocalTracer(enabled=True)

    # Seed master data with water, sensitive campus safety, and a sparse new department.
    dept_csv = (
        "department_code,department_name,jurisdiction,taluka,is_active\n"
        "SYNTH_DEPT_WATER,Synthetic Water Engineering,Synthetic Campus Zone,Taluka Alpha,true\n"
        "SYNTH_DEPT_SAFETY,Synthetic Campus Safety Cell,Synthetic Campus Zone,Taluka Alpha,true\n"
        "DEPT_SPARSE_NEW,Newly Formed Green Initiative,Synthetic Campus Zone,Taluka Alpha,true\n"
    )
    cat_csv = (
        "category_code,category_name,subcategory_code,subcategory_name,description,"
        "is_sensitive,requires_identity_hiding,requires_human_review,auto_resolution_allowed,"
        "default_sla_days,department_code,is_active\n"
        "synthetic_water_supply,Water Supply,,,Pipelines and coolers,false,false,false,false,5,"
        "SYNTH_DEPT_WATER,true\n"
        "synthetic_campus_safety,Campus Safety,,,Confidential safety reports,true,true,true,false,"
        "3,SYNTH_DEPT_SAFETY,true\n"
        "synthetic_new_green,Green Solar,,,New experimental initiative,false,false,false,false,7,"
        "DEPT_SPARSE_NEW,true\n"
    )
    master_svc = MasterDataService(
        master_repo=master_repo,
        legacy_category_repo=InMemoryCategoryRepository(),
        audit_sink=audit,
        clock=clock,
        settings=settings,
    )
    imp_res = await master_svc.validate_or_import(
        MasterDataImportRequest(
            departments_csv=dept_csv,
            categories_csv=cat_csv,
            source_version="p7-unit-md",
        ),
        actor_id="adm-unit",
    )
    assert imp_res.valid is True

    if with_history:
        cases = _load_all_synthetic_history()
        await hist_repo.apply_historical_cases(cases, strategy="overwrite", now=clock.now_utc())
        train_res = train_and_evaluate_sla_models(
            cases,
            model_version="sla-unit-1.0.0",
            training_dataset_version="unit_combined",
            now=clock.now_utc(),
        )
    else:
        cases = []
        train_res = None

    policy_svc = PolicyService(
        master_repo=master_repo,
        policy_repo=policy_repo,
        audit_sink=audit,
        clock=clock,
        settings=settings,
    )
    sla_svc = SLAPredictionService(
        prediction_repo=pred_repo,
        complaint_repo=comp_repo,
        audit_sink=audit,
        clock=clock,
        settings=settings,
        master_repo=master_repo,
        tracer=tracer,
    )
    if train_res is not None:
        sla_svc.registry.set_in_memory_bundle(train_res.bundle)
        await pred_repo.save_model_run(train_res.model_run, activate=True)

    hierarchy = InMemoryHierarchyRepository()
    await hierarchy.upsert_unit(
        AdministrativeUnitRecord(
            id=_WATER_AREA,
            unit_code="synthetic_water_area",
            name="Hostel Block B",
            unit_type=AdministrativeUnitType.DISTRICT,
            is_synthetic=True,
            source_version="test",
            created_at=clock.now_utc(),
            updated_at=clock.now_utc(),
        )
    )
    rec_svc = RecurrencePredictionService(
        prediction_repo=pred_repo,
        historical_repo=hist_repo,
        clock=clock,
        settings=settings,
        master_repo=master_repo,
        hierarchy_repo=hierarchy,
    )
    prio_svc = PrioritizationService(
        prediction_repo=pred_repo,
        historical_repo=hist_repo,
        sla_service=sla_svc,
        recurrence_service=rec_svc,
        audit_sink=audit,
        clock=clock,
        settings=settings,
    )
    return sla_svc, rec_svc, prio_svc, policy_svc, comp_repo, hist_repo, audit, clock


def _make_complaint(
    cid: str,
    cat: str,
    loc: str,
    created_at: datetime,
    *,
    urgency: UrgencyLevel = UrgencyLevel.NORMAL,
    status: ComplaintStatus = ComplaintStatus.AWAITING_REVIEW,
) -> ComplaintRecord:
    return ComplaintRecord(
        complaint_id=cid,
        originating_channel=Channel.TELEGRAM,
        channel_user_ref="tg:stu-unit-9",
        channel_identity_verified=False,
        language=Language.EN,
        category_code=cat,
        category_label=cat,
        description=f"Detailed citizen grievance about {cat} in {loc}.",
        location=loc,
        administrative_unit_id=_WATER_AREA if loc.startswith("Hostel Block B") else None,
        urgency=urgency,
        status=status,
        confirmed_by_submitter=True,
        created_at=created_at,
        updated_at=created_at,
    )


@pytest.mark.asyncio
async def test_phase7_scenarios_a_b_c_d_and_safety_rules() -> None:
    """Verify Scenarios A, B, C, D plus overdue distinction and human escalation governance."""
    (
        sla_svc,
        rec_svc,
        prio_svc,
        policy_svc,
        comp_repo,
        hist_repo,
        audit,
        clock,
    ) = await _build_phase7_harness()
    now = clock.now_utc()

    # Scenario A: Water complaint with heavy active queue + overdue case in same department.
    # Add 15 open water complaints in active queue so backlog pressure is unmistakably high.
    for idx in range(15):
        suffix = f"234567{COMPLAINT_ID_ALPHABET[idx]}B"
        extra_comp = _make_complaint(
            f"HF-2026-{suffix}",
            "synthetic_water_supply",
            "Hostel Block B",
            now - timedelta(hours=6 + idx),
            urgency=UrgencyLevel.HIGH,
        )
        await comp_repo.create(extra_comp)
    c_target_backlog = _make_complaint(
        "HF-2026-23456789",
        "synthetic_water_supply",
        "Hostel Block B, Drinking Water Bay",
        now - timedelta(hours=3),
        urgency=UrgencyLevel.HIGH,
    )
    await comp_repo.create(c_target_backlog)

    pred_a = await sla_svc.predict_for_complaint(c_target_backlog.complaint_id, actor_id="off-1")
    assert pred_a.prediction_status == PredictionStatus.COMPLETED
    assert pred_a.is_experimental is True
    assert pred_a.is_already_overdue is False
    assert pred_a.predicted_resolution_days is not None
    assert pred_a.sla_breach_probability is not None
    assert pred_a.sla_breach_probability >= 0.65
    assert pred_a.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
    assert any("backlog" in f.lower() for f in pred_a.contributing_factors)

    # Also create one genuinely OVERDUE complaint (elapsed 8d > 5d SLA) -> is_already_overdue=True
    c_overdue = _make_complaint(
        "HF-2026-3456789A",
        "synthetic_water_supply",
        "Hostel Block B",
        now - timedelta(days=8),
        status=ComplaintStatus.UNDER_REVIEW,
    )
    await comp_repo.create(c_overdue)
    pred_over = await sla_svc.predict_for_complaint(c_overdue.complaint_id, actor_id="off-1")
    assert pred_over.is_already_overdue is True
    assert pred_over.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}

    overview = await sla_svc.get_sla_analytics_overview(actor_id="off-1")
    assert overview.already_overdue_count >= 1
    assert overview.likely_to_breach_count >= 2

    # Scenario B: Rising locality cluster in Hostel Block B + linked incident >= threshold
    inc_id = uuid4()
    await hist_repo.create_incident(
        IncidentRecord(
            incident_id=inc_id,
            incident_reference="INC-2026-0001",
            title="Hostel Block B Water Outage Cluster",
            category_code="synthetic_water_supply",
            jurisdiction="Synthetic Campus Zone",
            locality="Hostel Block B",
            first_reported_at=now - timedelta(days=1),
            last_reported_at=now,
            complaint_count=0,
            created_at=now,
            updated_at=now,
        )
    )
    for k in range(3):
        cid = f"HF-2026-234567{COMPLAINT_ID_ALPHABET[k]}B"
        await hist_repo.link_complaint_to_incident(
            IncidentComplaintLink(
                id=uuid4(),
                incident_id=inc_id,
                complaint_id=cid,
                relationship_type=IncidentRelationshipType.RELATED,
                linking_reason="Same water outage cluster",
                linked_by_actor="off-1",
                linked_at=now,
            ),
            complaint_reported_at=now - timedelta(hours=6),
            now=now,
        )

    trends = await rec_svc.analyze_trends(window_days=30, min_samples=3)
    assert trends.sufficient_data is True
    water_hostel_trends = [
        t
        for t in trends.trends
        if t.category_code == "synthetic_water_supply" and t.locality == "Hostel Block B"
    ]
    assert water_hostel_trends
    assert water_hostel_trends[0].sufficient_evidence is True
    assert water_hostel_trends[0].recent_count >= 16
    assert water_hostel_trends[0].recent_episode_count == water_hostel_trends[0].recent_count - 2

    inc_risk = await rec_svc.evaluate_incident_risk(inc_id)
    assert inc_risk.spike_detected is True
    assert inc_risk.recurrence_risk in {RiskLevel.HIGH, RiskLevel.CRITICAL}

    # Scenario C: Sensitive harassment grievance stays under mandatory human review regardless
    c_sensitive = _make_complaint(
        "HF-2026-456789AB",
        "synthetic_campus_safety",
        "North Wing Stairwell",
        now - timedelta(hours=1),
        urgency=UrgencyLevel.URGENT,
    )
    await comp_repo.create(c_sensitive)
    await policy_svc.evaluate(
        PolicyEvaluationInput(
            complaint_id=c_sensitive.complaint_id,
            category_code="synthetic_campus_safety",
            classification_confidence=0.92,
            requested_by_actor_id="stu-sensitive",
            requested_by_actor_type=ActorType.USER,
            protected_identity_ref="tg:stu-secret-99",
        )
    )

    # Scenario D: New sparse department with 0 resolved history refuses prediction cleanly
    c_sparse = _make_complaint(
        "HF-2026-56789ABC",
        "synthetic_new_green",
        "North Wing Solar Roof",
        now - timedelta(hours=2),
    )
    await comp_repo.create(c_sparse)
    pred_d = await sla_svc.predict_for_complaint(
        c_sparse.complaint_id,
        actor_id="off-1",
        department_code="DEPT_SPARSE_NEW",
    )
    assert pred_d.prediction_status == PredictionStatus.INSUFFICIENT_DATA
    assert pred_d.risk_level == RiskLevel.INSUFFICIENT_EVIDENCE
    assert pred_d.predicted_resolution_days is None
    assert pred_d.sla_breach_probability is None
    assert pred_d.insufficient_data_reason is not None

    dept_report = await rec_svc.analyze_departments()
    sparse_dept = next(d for d in dept_report.departments if d.department_code == "dept_sparse_new")
    assert sparse_dept.ranking_eligible is False
    assert sparse_dept.historical_resolved_sample_size == 0

    # Proactive recommendation generation + authorization gates
    recs = await prio_svc.refresh_recommendations(actor_id="off-1")
    assert recs
    assert all(r.requires_human_authorization is True for r in recs)
    assert all(r.status == RecommendationStatus.PENDING_REVIEW for r in recs)

    # Sensitive case MUST emit HUMAN_FOLLOW_UP blocking auto-close
    sens_recs = [r for r in recs if r.complaint_id == c_sensitive.complaint_id]
    assert any(r.recommendation_type == RecommendationType.HUMAN_FOLLOW_UP for r in sens_recs)

    # Supervisor approval succeeds; student/officer cannot approve escalation
    sup_rec = next(
        r for r in recs if r.recommendation_type == RecommendationType.SUPERVISOR_NOTIFICATION
    )
    with pytest.raises(AuthorizationError):
        await prio_svc.review_recommendation(
            sup_rec.recommendation_id,
            decision="approved",
            actor_id="stu-1",
            actor_role=Role.STUDENT,
        )
    with pytest.raises(AuthorizationError):
        await prio_svc.review_recommendation(
            sup_rec.recommendation_id,
            decision="approved",
            actor_id="off-1",
            actor_role=Role.OFFICER,
        )
    approved = await prio_svc.review_recommendation(
        sup_rec.recommendation_id,
        decision="approved",
        actor_id="sup-1",
        actor_role=Role.SUPERVISOR,
        review_notes="Escalated manually to water maintenance lead.",
    )
    assert approved.status == RecommendationStatus.APPROVED
    with pytest.raises(ConflictError):
        await prio_svc.review_recommendation(
            sup_rec.recommendation_id,
            decision="rejected",
            actor_id="sup-1",
            actor_role=Role.SUPERVISOR,
        )

    # Audit entries contain AI_SYSTEM metadata and zero raw complaint descriptions
    entries = await audit.list_entries()
    ai_entries = [e for e in entries if e.actor_type == ActorType.AI_SYSTEM]
    assert ai_entries
    for entry in ai_entries:
        assert entry.component_id is not None
        assert entry.reason is not None
        assert "Detailed citizen grievance" not in str(entry.metadata)


@pytest.mark.asyncio
async def test_recommendation_model_invariant_forbids_bypassing_human_auth() -> None:
    """ProactiveRecommendationRecord rejects requires_human_authorization=False."""
    now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="require human authorization"):
        ProactiveRecommendationRecord(
            recommendation_id=uuid4(),
            recommendation_type=RecommendationType.PRIORITY_REVIEW,
            target_type=RecommendationTargetType.COMPLAINT,
            target_id="HF-2026-23456789",
            risk_level=RiskLevel.HIGH,
            title="Invalid autonomous recommendation",
            reason="Should be rejected by model validator.",
            requires_human_authorization=False,
            source_component="test",
            created_at=now,
            updated_at=now,
        )


def _make_scoped_complaint(
    cid: str,
    cat: str,
    unit_id: UUID | None,
    loc: str,
    created_at: datetime,
    *,
    status: ComplaintStatus = ComplaintStatus.AWAITING_REVIEW,
    resolution_proposed_at: datetime | None = None,
    citizen_resolution_confirmed_at: datetime | None = None,
    dispute_count: int = 0,
    last_disputed_at: datetime | None = None,
) -> ComplaintRecord:
    return ComplaintRecord(
        complaint_id=cid,
        originating_channel=Channel.WEB,
        channel_user_ref="web:citizen-rec01",
        channel_identity_verified=False,
        language=Language.EN,
        category_code=cat,
        category_label=cat,
        description=f"Synthetic recurrence test case for {cat} at {loc}.",
        location=loc,
        administrative_unit_id=unit_id,
        urgency=UrgencyLevel.NORMAL,
        status=status,
        confirmed_by_submitter=True,
        resolution_proposed_at=resolution_proposed_at,
        citizen_resolution_confirmed_at=citizen_resolution_confirmed_at,
        dispute_count=dispute_count,
        last_disputed_at=last_disputed_at,
        created_at=created_at,
        updated_at=created_at,
    )


@pytest.mark.asyncio
async def test_rec01_ten_linked_reports_count_as_one_episode() -> None:
    """Ten complaints linked to one incident stay report volume 10 and episode count 1."""
    _, rec_svc, _, _, comp_repo, hist_repo, _, clock = await _build_phase7_harness(
        with_history=False
    )
    now = clock.now_utc()
    inc_id = uuid4()
    await hist_repo.create_incident(
        IncidentRecord(
            incident_id=inc_id,
            incident_reference="INC-2026-0010",
            title="Ten-report water main leak",
            category_code="synthetic_water_supply",
            jurisdiction="Synthetic Campus Zone",
            locality="Hostel Block B",
            first_reported_at=now - timedelta(days=5),
            last_reported_at=now - timedelta(hours=1),
            complaint_count=0,
            created_at=now - timedelta(days=5),
            updated_at=now - timedelta(hours=1),
        )
    )
    for idx in range(10):
        cid = f"HF-2026-777777{COMPLAINT_ID_ALPHABET[idx]}B"
        reported_at = now - timedelta(hours=20 - idx)
        await comp_repo.create(
            _make_scoped_complaint(
                cid,
                "synthetic_water_supply",
                _WATER_AREA,
                "Hostel Block B",
                reported_at,
            )
        )
        await hist_repo.link_complaint_to_incident(
            IncidentComplaintLink(
                id=uuid4(),
                incident_id=inc_id,
                complaint_id=cid,
                relationship_type=(
                    IncidentRelationshipType.PRIMARY
                    if idx == 0
                    else IncidentRelationshipType.DUPLICATE
                ),
                linking_reason="Same physical leak",
                linked_by_actor="off-1",
                linked_at=reported_at,
            ),
            complaint_reported_at=reported_at,
            now=now,
        )

    trends = await rec_svc.analyze_trends(window_days=30, min_samples=3)
    item = next(
        t
        for t in trends.trends
        if t.category_code == "synthetic_water_supply" and t.subject_key.endswith(str(_WATER_AREA))
    )
    assert item.recent_report_count == 10
    assert item.recent_count == 10
    assert item.recent_episode_count == 1
    assert item.post_resolution_repeat_count == 0
    assert item.preventive_inspection is None
    assert item.episode_references == (f"incident:{inc_id}",)


@pytest.mark.asyncio
async def test_rec01_failed_repair_and_verified_repeat_inspection() -> None:
    """Failed repair reopen stays one episode; two verified independent leaks propose inspection."""
    now = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
    clock = FixedClock(now)
    settings = Settings.for_testing(prediction_trend_window_days=30)
    comp_repo = InMemoryComplaintRepository()
    policy_repo = InMemoryPolicyRepository()
    hist_repo = InMemoryHistoricalRepository(complaint_repository=comp_repo)
    pred_repo = InMemoryPredictionRepository(
        complaint_repository=comp_repo,
        historical_repository=hist_repo,
        policy_repository=policy_repo,
    )
    hierarchy = InMemoryHierarchyRepository()
    failed_area = uuid4()
    verified_area = uuid4()
    await hierarchy.upsert_unit(
        AdministrativeUnitRecord(
            id=failed_area,
            unit_code="ward_failed_repair",
            name="Ward 4 Failed Repair",
            unit_type=AdministrativeUnitType.DISTRICT,
            is_synthetic=True,
            source_version="test",
            created_at=now,
            updated_at=now,
        )
    )
    await hierarchy.upsert_unit(
        AdministrativeUnitRecord(
            id=verified_area,
            unit_code="ward_verified_repeat",
            name="Ward 5 Verified Repeat",
            unit_type=AdministrativeUnitType.DISTRICT,
            is_synthetic=True,
            source_version="test",
            created_at=now,
            updated_at=now,
        )
    )
    rec_svc = RecurrencePredictionService(
        prediction_repo=pred_repo,
        historical_repo=hist_repo,
        clock=clock,
        settings=settings,
        hierarchy_repo=hierarchy,
    )

    # Case 1: Failed repair reopened by citizen dispute (original case stays open).
    await comp_repo.create(
        _make_scoped_complaint(
            "HF-2026-888888AA",
            "synthetic_water_supply",
            failed_area,
            "Ward 4 Failed Repair",
            now - timedelta(days=12),
            status=ComplaintStatus.UNDER_REVIEW,
            resolution_proposed_at=now - timedelta(days=10),
            citizen_resolution_confirmed_at=now - timedelta(days=9),
            dispute_count=1,
            last_disputed_at=now - timedelta(days=8),
        )
    )
    # A second complaint after the disputed attempt must NOT count as post-verified-resolution.
    await comp_repo.create(
        _make_scoped_complaint(
            "HF-2026-888888AB",
            "synthetic_water_supply",
            failed_area,
            "Ward 4 Failed Repair",
            now - timedelta(days=2),
        )
    )

    # Case 2: Two independent verified leaks (1 confirmed resolved + 1 later independent leak).
    await comp_repo.create(
        _make_scoped_complaint(
            "HF-2026-999999AA",
            "synthetic_water_supply",
            verified_area,
            "Ward 5 Verified Repeat",
            now - timedelta(days=15),
            status=ComplaintStatus.RESOLVED,
            resolution_proposed_at=now - timedelta(days=12),
            citizen_resolution_confirmed_at=now - timedelta(days=11),
        )
    )
    await comp_repo.create(
        _make_scoped_complaint(
            "HF-2026-999999AB",
            "synthetic_water_supply",
            verified_area,
            "Ward 5 Verified Repeat",
            now - timedelta(days=2),
        )
    )

    trends = await rec_svc.analyze_trends(window_days=30, min_samples=3)
    failed_item = next(t for t in trends.trends if t.subject_key.endswith(str(failed_area)))
    assert failed_item.recent_report_count == 2
    assert failed_item.recent_episode_count == 2
    assert failed_item.post_resolution_repeat_count == 0
    assert failed_item.preventive_inspection is None
    assert "HF-2026-888888AA" in failed_item.episode_references

    verified_item = next(t for t in trends.trends if t.subject_key.endswith(str(verified_area)))
    assert verified_item.recent_report_count == 2
    assert verified_item.recent_episode_count == 2
    assert verified_item.post_resolution_repeat_count == 1
    assert verified_item.trend_type == "post_resolution_recurrence"
    assert verified_item.preventive_inspection is not None
    assert verified_item.sufficient_evidence is False
    assert "HF-2026-999999AA" in verified_item.episode_references
    assert "HF-2026-999999AB" in verified_item.episode_references


@pytest.mark.asyncio
async def test_rec01_area_identity_uses_stable_ids_and_avoids_name_collisions() -> None:
    """Same-name units stay distinct by UUID; matching history normalizes to unique unit ID."""
    now = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
    clock = FixedClock(now)
    settings = Settings.for_testing(prediction_trend_window_days=30)
    comp_repo = InMemoryComplaintRepository()
    policy_repo = InMemoryPolicyRepository()
    hist_repo = InMemoryHistoricalRepository(complaint_repository=comp_repo)
    pred_repo = InMemoryPredictionRepository(
        complaint_repository=comp_repo,
        historical_repository=hist_repo,
        policy_repository=policy_repo,
    )
    hierarchy = InMemoryHierarchyRepository()
    unit_a = uuid4()
    unit_b = uuid4()
    unit_unique = uuid4()
    for uid, code, name in (
        (unit_a, "zone_a_central", "Central Market"),
        (unit_b, "zone_b_central", "Central Market"),
        (unit_unique, "ward_09_nanded", "Station Road Ward 9"),
    ):
        await hierarchy.upsert_unit(
            AdministrativeUnitRecord(
                id=uid,
                unit_code=code,
                name=name,
                unit_type=AdministrativeUnitType.DISTRICT,
                is_synthetic=True,
                source_version="test",
                created_at=now,
                updated_at=now,
            )
        )

    await comp_repo.create(
        _make_scoped_complaint(
            "HF-2026-AAAAAA22",
            "synthetic_water_supply",
            unit_a,
            "Central Market",
            now - timedelta(days=3),
        )
    )
    await comp_repo.create(
        _make_scoped_complaint(
            "HF-2026-BBBBBB22",
            "synthetic_water_supply",
            unit_b,
            "Central Market",
            now - timedelta(days=2),
        )
    )
    await comp_repo.create(
        _make_scoped_complaint(
            "HF-2026-CCCCCC22",
            "synthetic_water_supply",
            unit_unique,
            "Station Road Ward 9",
            now - timedelta(days=1),
        )
    )
    # Historical case matches unit_unique name with different casing/spacing -> normalizes to ID.
    await hist_repo.apply_historical_cases(
        [
            HistoricalCaseRecord(
                id=uuid4(),
                historical_case_id="HIST-REC01-001",
                category_code="synthetic_water_supply",
                description="Historical water leak near station road.",
                summary="Historical leak",
                locality="  station   road ward 9  ",
                jurisdiction="Nanded",
                reported_at=now - timedelta(days=10),
                resolved_at=now - timedelta(days=8),
                resolution_status=ResolutionStatus.RESOLVED,
                source_type="synthetic",
                is_synthetic=True,
                source_version="rec01-unit",
                raw_record={},
                content_hash=compute_content_hash("Historical water leak near station road."),
                created_at=now,
                updated_at=now,
            )
        ],
        strategy="overwrite",
        now=now,
    )

    rec_svc = RecurrencePredictionService(
        prediction_repo=pred_repo,
        historical_repo=hist_repo,
        clock=clock,
        settings=settings,
        hierarchy_repo=hierarchy,
    )
    trends = await rec_svc.analyze_trends(window_days=30, min_samples=2)
    by_key = {t.subject_key: t for t in trends.trends}
    assert f"synthetic_water_supply::unit:{unit_a}" in by_key
    assert f"synthetic_water_supply::unit:{unit_b}" in by_key
    assert by_key[f"synthetic_water_supply::unit:{unit_a}"].recent_episode_count == 1
    assert by_key[f"synthetic_water_supply::unit:{unit_b}"].recent_episode_count == 1
    assert by_key[f"synthetic_water_supply::unit:{unit_a}"].locality == "Central Market"
    assert by_key[f"synthetic_water_supply::unit:{unit_b}"].locality == "Central Market"

    merged = by_key[f"synthetic_water_supply::unit:{unit_unique}"]
    assert merged.locality == "Station Road Ward 9"
    assert merged.recent_report_count == 2
    assert merged.recent_episode_count == 2
    assert merged.post_resolution_repeat_count == 1
    assert merged.preventive_inspection is not None


@pytest.mark.asyncio
async def test_rec02_evidence_is_bounded_and_uncertain_without_a_verified_repair() -> None:
    """Only the same category, area and window counts; a confirmed repair supports inspection."""
    now = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
    comp_repo = InMemoryComplaintRepository()
    policy_repo = InMemoryPolicyRepository()
    hist_repo = InMemoryHistoricalRepository(complaint_repository=comp_repo)
    pred_repo = InMemoryPredictionRepository(
        complaint_repository=comp_repo,
        historical_repository=hist_repo,
        policy_repository=policy_repo,
    )
    settings = Settings.for_testing(prediction_trend_window_days=30)
    service = RecurrencePredictionService(
        prediction_repo=pred_repo,
        historical_repo=hist_repo,
        clock=FixedClock(now),
        settings=settings,
    )
    area, elsewhere = uuid4(), uuid4()
    water, food = "synthetic_water_supply", "synthetic_food"
    incident_id = uuid4()

    async def case(ref: str, category: str, unit: UUID, days: int, **state: Any) -> None:
        await comp_repo.create(
            _make_scoped_complaint(
                f"HF-2026-{ref}", category, unit, "Ward 7", now - timedelta(days=days), **state
            )
        )

    await case("77777722", water, area, 2)
    await hist_repo.create_incident(
        IncidentRecord(
            incident_id=incident_id,
            incident_reference="INC-2026-0702",
            title="Leak in Ward 7",
            category_code=water,
            jurisdiction="Synthetic",
            first_reported_at=now - timedelta(days=2),
            last_reported_at=now - timedelta(days=2),
            complaint_count=0,
            created_at=now,
            updated_at=now,
        )
    )
    assert (await service.explain_recurrence(incident_id)).episodes == ()
    await hist_repo.link_complaint_to_incident(
        IncidentComplaintLink(
            id=uuid4(),
            incident_id=incident_id,
            complaint_id="HF-2026-77777722",
            relationship_type=IncidentRelationshipType.PRIMARY,
            linking_reason="First report",
            linked_by_actor="off-1",
            linked_at=now,
        ),
        complaint_reported_at=now - timedelta(days=2),
        now=now,
    )
    await case("77777733", water, area, 10)
    await case("77777744", food, area, 10)
    await case("77777755", water, elsewhere, 10)
    await case("77777766", water, area, 70)
    await case("77777788", water, area, 9)  # Never checked by policy, so it is not shown.
    policy_ids = [f"HF-2026-777777{n}" for n in ("22", "33", "44", "55", "66")]

    async def contexts(ids: Sequence[str]) -> dict[str, ComplaintPolicyContext]:
        return {
            cid: ComplaintPolicyContext(
                sla_days=5,
                department_code="d002",
                jurisdiction=None,
                taluka=None,
                sensitive=False,
                requires_human_review=False,
            )
            for cid in ids
            if cid in (*policy_ids, "HF-2026-77777799")
        }

    pred_repo.list_complaint_policy_contexts = contexts  # type: ignore[attr-defined]

    unsure = await service.explain_recurrence(incident_id)
    assert [item.reference for item in unsure.episodes] == ["HF-2026-77777733"]
    assert unsure.inspection_supported is False
    assert any("do not prove" in text for text in unsure.uncertainty)
    assert (await service.explain_recurrence(incident_id, department_code="d009")).episodes == ()

    await case(
        "77777799",
        water,
        area,
        20,
        status=ComplaintStatus.RESOLVED,
        resolution_proposed_at=now - timedelta(days=16),
        citizen_resolution_confirmed_at=now - timedelta(days=15),
    )
    supported = await service.explain_recurrence(incident_id, department_code="d002")
    assert supported.inspection_supported is True
    assert supported.episodes[-1].repair_verified_at == now - timedelta(days=15)
    assert len(supported.hypotheses) == 2
