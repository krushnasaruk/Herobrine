"""Unit tests for PR3 Stage 2 complaint jurisdiction validation and office routing."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import ValidationAppError
from app.infrastructure.audit import InMemoryAuditSink
from app.infrastructure.complaint_repository import InMemoryComplaintRepository
from app.infrastructure.hierarchy_repository import InMemoryHierarchyRepository
from app.infrastructure.master_data_repository import InMemoryMasterDataRepository
from app.infrastructure.policy_repository import InMemoryPolicyRepository
from app.infrastructure.postgres_repositories import _row_to_complaint
from app.models.complaint import ComplaintRecord
from app.models.enums import Channel, ComplaintStatus, Environment, Language, UrgencyLevel
from app.models.hierarchy import (
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    OfficeType,
)
from app.models.master_data import (
    CategoryDepartmentMappingRecord,
    DepartmentRecord,
    GrievanceCategoryRecord,
)
from app.schemas.complaint import ComplaintCreateRequest, ComplaintResponse
from app.services.complaint_service import ComplaintService
from app.services.policy_service import PolicyService
from app.services.routing_service import JurisdictionRoutingService

_NOW = datetime(2026, 12, 28, 6, 0, 0, tzinfo=UTC)


class _FixedClock:
    def now_utc(self) -> datetime:
        return _NOW


class _RoutingWorld:
    def __init__(self) -> None:
        self.hierarchy = InMemoryHierarchyRepository()
        self.master = InMemoryMasterDataRepository()
        self.policy_repo = InMemoryPolicyRepository(
            default_version="2026.1.0",
            confidence_threshold=0.75,
            default_human_review=True,
        )
        self.audit = InMemoryAuditSink()
        self.complaints = InMemoryComplaintRepository()
        self.clock = _FixedClock()
        self.routing = JurisdictionRoutingService(
            hierarchy_repo=self.hierarchy,
            master_data_repo=self.master,
        )
        settings = Settings(environment=Environment.TEST, persistence_backend="memory")
        self.policy_service = PolicyService(
            master_repo=self.master,
            policy_repo=self.policy_repo,
            audit_sink=self.audit,
            clock=self.clock,
            settings=settings,
        )
        self.service = ComplaintService(
            repository=self.complaints,
            audit_sink=self.audit,
            clock=self.clock,
            settings=settings,
            master_data_repository=self.master,
            hierarchy_repository=self.hierarchy,
            routing_service=self.routing,
            policy_service=self.policy_service,
        )
        self.units: dict[str, AdministrativeUnitRecord] = {}
        self.offices: dict[str, OfficeRecord] = {}
        self.depts: dict[str, DepartmentRecord] = {}

    async def setup(self) -> _RoutingWorld:
        d_water = DepartmentRecord(
            id=uuid4(),
            department_code="d002",
            department_name="Water Supply Department",
            description="Water",
            jurisdiction="Nanded District",
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        d_pwd = DepartmentRecord(
            id=uuid4(),
            department_code="d001",
            department_name="Public Works Department",
            description="Roads",
            jurisdiction="Nanded District",
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        c_water = GrievanceCategoryRecord(
            id=uuid4(),
            category_code="c003",
            category_name="Water Supply: Pipeline leakage",
            description="Leak",
            is_sensitive=False,
            requires_identity_hiding=False,
            requires_human_review=False,
            auto_resolution_allowed=True,
            default_sla_days=3,
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        c_sensitive = GrievanceCategoryRecord(
            id=uuid4(),
            category_code="c017",
            category_name="Women Safety",
            description="Sensitive",
            is_sensitive=True,
            requires_identity_hiding=True,
            requires_human_review=True,
            auto_resolution_allowed=False,
            default_sla_days=1,
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        m_water = CategoryDepartmentMappingRecord(
            id=uuid4(),
            category_id=c_water.id,
            category_code=c_water.category_code,
            department_id=d_water.id,
            department_code=d_water.department_code,
            priority=1,
            is_primary=True,
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        m_sens = CategoryDepartmentMappingRecord(
            id=uuid4(),
            category_id=c_sensitive.id,
            category_code=c_sensitive.category_code,
            department_id=d_pwd.id,
            department_code=d_pwd.department_code,
            priority=1,
            is_primary=True,
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        await self.master.apply_import_batch(
            departments=(d_water, d_pwd),
            categories=(c_water, c_sensitive),
            mappings=(m_water, m_sens),
            update_strategy="overwrite",
            now=_NOW,
        )
        self.depts["d002"] = d_water
        self.depts["d001"] = d_pwd

        dist = await self._unit("dist-nanded", "Nanded District", AdministrativeUnitType.DISTRICT)
        tal = await self._unit(
            "tal-bhokar", "Bhokar Taluka", AdministrativeUnitType.TALUKA, dist.id
        )
        gp = await self._unit("gp-1", "Sample GP 1", AdministrativeUnitType.GRAM_PANCHAYAT, tal.id)
        await self._unit("vil-1", "Sample Village 1", AdministrativeUnitType.VILLAGE, gp.id)
        ulb = await self._unit(
            "ulb-1", "Sample ULB", AdministrativeUnitType.URBAN_LOCAL_BODY, dist.id
        )
        zone_a = await self._unit("zone-a", "Zone A", AdministrativeUnitType.MUNICIPAL_ZONE, ulb.id)
        zone_b = await self._unit("zone-b", "Zone B", AdministrativeUnitType.MUNICIPAL_ZONE, ulb.id)
        await self._unit("ward-a1", "Ward A1", AdministrativeUnitType.WARD, zone_a.id)
        await self._unit("ward-direct", "Ward Direct", AdministrativeUnitType.WARD, ulb.id)
        await self._unit("tal-empty", "Empty Taluka", AdministrativeUnitType.TALUKA, dist.id)
        inactive_tal = await self._unit(
            "tal-inactive", "Inactive Taluka", AdministrativeUnitType.TALUKA, dist.id, active=False
        )
        _ = zone_b, inactive_tal

        await self._office("off-zp", OfficeType.ZILLA_PARISHAD, dist.id)
        await self._office("off-bdo-bhokar", OfficeType.BDO_OFFICE, tal.id)
        await self._office("off-gp-1-gen", OfficeType.GRAM_PANCHAYAT_OFFICE, gp.id)
        await self._office(
            "off-gp-1-water",
            OfficeType.GRAM_PANCHAYAT_OFFICE,
            gp.id,
            dept_id=d_water.id,
        )
        await self._office("off-ulb-hq", OfficeType.ULB_HQ, ulb.id)
        await self._office("off-zone-a", OfficeType.MUNICIPAL_ZONE_OFFICE, zone_a.id)
        await self._office(
            "off-gp-1-pwd-only",
            OfficeType.GRAM_PANCHAYAT_OFFICE,
            gp.id,
            dept_id=d_pwd.id,
        )
        return self

    async def _unit(
        self,
        code: str,
        name: str,
        unit_type: AdministrativeUnitType,
        parent_id: UUID | None = None,
        *,
        active: bool = True,
    ) -> AdministrativeUnitRecord:
        rec, _ = await self.hierarchy.upsert_unit(
            AdministrativeUnitRecord(
                id=uuid4(),
                unit_code=code,
                name=name,
                unit_type=unit_type,
                parent_id=parent_id,
                is_active=active,
                is_synthetic=True,
                source_version="test-v1",
                created_at=_NOW,
                updated_at=_NOW,
            )
        )
        self.units[code] = rec
        return rec

    async def _office(
        self,
        code: str,
        office_type: OfficeType,
        unit_id: UUID,
        *,
        dept_id: UUID | None = None,
        active: bool = True,
    ) -> OfficeRecord:
        rec, _ = await self.hierarchy.upsert_office(
            OfficeRecord(
                id=uuid4(),
                office_code=code,
                office_name=code,
                office_type=office_type,
                administrative_unit_id=unit_id,
                department_id=dept_id,
                is_active=active,
                is_synthetic=True,
                source_version="test-v1",
                created_at=_NOW,
                updated_at=_NOW,
            )
        )
        self.offices[code] = rec
        return rec


def test_rural_and_urban_deterministic_office_resolution() -> None:
    async def _run() -> None:
        w = await _RoutingWorld().setup()

        # Village falls back to GP; exact department match beats general office.
        res_vil = await w.routing.resolve_office(
            administrative_unit_id=w.units["vil-1"].id,
            department_code="d002",
        )
        assert res_vil.resolution_status == "parent_fallback"
        assert res_vil.office_id == w.offices["off-gp-1-water"].id

        # Exact GP match.
        res_gp = await w.routing.resolve_office(
            administrative_unit_id=w.units["gp-1"].id,
            department_code="d002",
        )
        assert res_gp.resolution_status == "exact"
        assert res_gp.office_id == w.offices["off-gp-1-water"].id

        # Taluka exact match to BDO.
        res_tal = await w.routing.resolve_office(
            administrative_unit_id=w.units["tal-bhokar"].id,
            department_code="d002",
        )
        assert res_tal.resolution_status == "exact"
        assert res_tal.office_id == w.offices["off-bdo-bhokar"].id

        # Ward under Zone A falls back to Zone A office.
        res_ward = await w.routing.resolve_office(
            administrative_unit_id=w.units["ward-a1"].id,
            department_code="d002",
        )
        assert res_ward.resolution_status == "parent_fallback"
        assert res_ward.office_id == w.offices["off-zone-a"].id

        # Ward directly under ULB falls back to ULB HQ.
        res_direct = await w.routing.resolve_office(
            administrative_unit_id=w.units["ward-direct"].id,
            department_code="d002",
        )
        assert res_direct.resolution_status == "parent_fallback"
        assert res_direct.office_id == w.offices["off-ulb-hq"].id

        # Zone B has no zone office -> falls back to ULB HQ, never rural offices.
        res_zone_b = await w.routing.resolve_office(
            administrative_unit_id=w.units["zone-b"].id,
            department_code="d002",
        )
        assert res_zone_b.resolution_status == "parent_fallback"
        assert res_zone_b.office_id == w.offices["off-ulb-hq"].id

    asyncio.run(_run())


def test_wrong_dept_missing_dept_inactive_office_and_urban_boundary() -> None:
    async def _run() -> None:
        w = await _RoutingWorld().setup()

        # Unknown department code must fail closed (unresolved).
        res_unknown = await w.routing.resolve_office(
            administrative_unit_id=w.units["gp-1"].id,
            department_code="d999",
        )
        assert res_unknown.resolution_status == "unresolved"
        assert res_unknown.office_id is None

        # Deactivate water GP office and general GP office -> must NOT select pwd-only office.
        await w.hierarchy.upsert_office(
            w.offices["off-gp-1-water"].model_copy(update={"is_active": False})
        )
        await w.hierarchy.upsert_office(
            w.offices["off-gp-1-gen"].model_copy(update={"is_active": False})
        )
        res_skip_wrong = await w.routing.resolve_office(
            administrative_unit_id=w.units["gp-1"].id,
            department_code="d002",
        )
        assert res_skip_wrong.office_id != w.offices["off-gp-1-pwd-only"].id
        assert res_skip_wrong.office_id == w.offices["off-bdo-bhokar"].id
        assert res_skip_wrong.resolution_status == "parent_fallback"

        # Deactivate ULB HQ and Zone A -> urban request MUST NOT cross into rural district ZP.
        await w.hierarchy.upsert_office(
            w.offices["off-ulb-hq"].model_copy(update={"is_active": False})
        )
        await w.hierarchy.upsert_office(
            w.offices["off-zone-a"].model_copy(update={"is_active": False})
        )
        res_urban_stop = await w.routing.resolve_office(
            administrative_unit_id=w.units["ward-a1"].id,
            department_code="d002",
        )
        assert res_urban_stop.resolution_status == "unresolved"
        assert res_urban_stop.office_id is None

    asyncio.run(_run())


def test_citizen_cannot_supply_assigned_office_id_and_invalid_unit_rejected() -> None:
    with pytest.raises(ValidationError):
        ComplaintCreateRequest(
            originating_channel=Channel.WEB,
            channel_user_ref="cit-1",
            language=Language.EN,
            category_code="c003",
            description="Pipeline leak near market square.",
            location="Main Road",
            urgency=UrgencyLevel.HIGH,
            confirmed_by_submitter=True,
            assigned_office_id=uuid4(),  # type: ignore[call-arg]
        )

    async def _run() -> None:
        w = await _RoutingWorld().setup()
        for bad_unit in (uuid4(), w.units["tal-inactive"].id):
            with pytest.raises(ValidationAppError):
                await w.service.create_complaint(
                    ComplaintCreateRequest(
                        originating_channel=Channel.WEB,
                        channel_user_ref="cit-1",
                        language=Language.EN,
                        category_code="c003",
                        description="Pipeline leak near market square.",
                        location="Main Road",
                        administrative_unit_id=bad_unit,
                        urgency=UrgencyLevel.HIGH,
                        confirmed_by_submitter=True,
                    )
                )

    asyncio.run(_run())


def test_area_label_names_the_chosen_area_or_the_one_in_the_text() -> None:
    async def _run() -> None:
        w = await _RoutingWorld().setup()
        village = w.units["vil-1"].id
        assert await w.routing.area_label(village, "x") == "Sample Village 1, Bhokar, Nanded"
        assert await w.routing.area_label(None, "शिवाजी चौक भोकर") == "Bhokar, Nanded"
        assert await w.routing.area_label(None, "शिवाजी चौक") is None

    asyncio.run(_run())


def test_complaint_creation_persists_geography_department_office_and_preserves_invariants() -> None:
    async def _run() -> None:
        w = await _RoutingWorld().setup()
        req = ComplaintCreateRequest(
            originating_channel=Channel.WEB,
            channel_user_ref="cit-1",
            language=Language.EN,
            category_code="c003",
            description="Pipeline leak near the village water tank.",
            location="Near water tank",
            administrative_unit_id=w.units["vil-1"].id,
            urgency=UrgencyLevel.HIGH,
            confirmed_by_submitter=True,
            idempotency_key="idem-stage2-1",
        )
        created = await w.service.create_complaint(req)
        assert created.administrative_unit_id == w.units["vil-1"].id
        assert created.assigned_department_code == "d002"
        assert created.assigned_office_id == w.offices["off-gp-1-water"].id
        assert created.assigned_officer_id is None  # Never auto-assigns an individual officer.

        # Idempotent replay returns same record without duplicating.
        replay = await w.service.create_complaint(req)
        assert replay.complaint_id == created.complaint_id

        # Policy decision received verified jurisdiction & taluka.
        decs = await w.policy_repo.list_decisions_for_complaint(created.complaint_id)
        assert len(decs) == 1
        assert decs[0].jurisdiction == "Nanded District"
        assert decs[0].taluka == "Bhokar"

        # Sensitive complaint preserves mandatory human review.
        sens = await w.service.create_complaint(
            ComplaintCreateRequest(
                originating_channel=Channel.WEB,
                channel_user_ref="cit-2",
                language=Language.EN,
                category_code="c017",
                description="Urgent safety concern reported by citizen.",
                location="Near bus stand",
                administrative_unit_id=w.units["vil-1"].id,
                urgency=UrgencyLevel.URGENT,
                confirmed_by_submitter=True,
            )
        )
        sens_decs = await w.policy_repo.list_decisions_for_complaint(sens.complaint_id)
        assert sens_decs[0].sensitive is True
        assert sens_decs[0].requires_human_review is True
        assert sens_decs[0].auto_resolution_allowed is False

        # Legacy creation without administrative_unit_id stays backward compatible.
        legacy = await w.service.create_complaint(
            ComplaintCreateRequest(
                originating_channel=Channel.WEB,
                channel_user_ref="cit-3",
                language=Language.EN,
                category_code="c003",
                description="Legacy complaint without structured unit id.",
                location="Old Road",
                urgency=UrgencyLevel.NORMAL,
                confirmed_by_submitter=True,
            )
        )
        assert legacy.administrative_unit_id is None
        assert legacy.assigned_office_id is None
        assert legacy.assigned_department_code == "d002"

        resp = ComplaintResponse.from_record(created)
        assert resp.administrative_unit_id == created.administrative_unit_id
        assert resp.assigned_office_id == created.assigned_office_id

    asyncio.run(_run())


def test_postgres_row_mapper_handles_nullable_and_populated_hierarchy_columns() -> None:
    uid = uuid4()
    oid = uuid4()
    base_row = {
        "complaint_id": "HF-2026-23456789",
        "channel": "web",
        "channel_user_key": "cit-1",
        "channel_identity_verified": False,
        "language": "en",
        "category_code": "c003",
        "category_label": "Water Supply",
        "description": "Pipe leak",
        "location": "Main Road",
        "urgency": "normal",
        "status": "awaiting_review",
        "confirmed_by_submitter": True,
        "submission_idempotency_key": None,
        "assigned_department_code": "d002",
        "assigned_officer_id": None,
        "assigned_at": None,
        "administrative_unit_id": uid,
        "assigned_office_id": oid,
        "resolution_summary": None,
        "resolution_proposed_by": None,
        "resolution_proposed_at": None,
        "citizen_resolution_confirmed_at": None,
        "dispute_count": 0,
        "last_disputed_at": None,
        "last_dispute_reason": None,
        "created_at": _NOW,
        "updated_at": _NOW,
    }
    mapped = _row_to_complaint(base_row)  # type: ignore[arg-type]
    assert isinstance(mapped, ComplaintRecord)
    assert mapped.administrative_unit_id == uid
    assert mapped.assigned_office_id == oid
    assert mapped.status is ComplaintStatus.AWAITING_REVIEW

    legacy_row = {**base_row, "administrative_unit_id": None, "assigned_office_id": None}
    mapped_legacy = _row_to_complaint(legacy_row)  # type: ignore[arg-type]
    assert mapped_legacy.administrative_unit_id is None
    assert mapped_legacy.assigned_office_id is None


def test_parent_chain_cycle_guard_terminates_safely() -> None:
    class _CycleRepo:
        def __init__(self) -> None:
            self.u1_id = uuid4()
            self.u2_id = uuid4()
            self.u1 = AdministrativeUnitRecord(
                id=self.u1_id,
                unit_code="u1",
                name="Unit 1",
                unit_type=AdministrativeUnitType.TALUKA,
                parent_id=self.u2_id,
                is_synthetic=True,
                source_version="t",
                created_at=_NOW,
                updated_at=_NOW,
            )
            self.u2 = AdministrativeUnitRecord(
                id=self.u2_id,
                unit_code="u2",
                name="Unit 2",
                unit_type=AdministrativeUnitType.GRAM_PANCHAYAT,
                parent_id=self.u1_id,
                is_synthetic=True,
                source_version="t",
                created_at=_NOW,
                updated_at=_NOW,
            )

        async def get_unit_by_id(self, unit_id: UUID) -> AdministrativeUnitRecord | None:
            return (
                self.u1 if unit_id == self.u1_id else (self.u2 if unit_id == self.u2_id else None)
            )

        async def list_offices(self, **_kwargs: object) -> tuple[OfficeRecord, ...]:
            return ()

    async def _run() -> None:
        svc = JurisdictionRoutingService(hierarchy_repo=_CycleRepo())  # type: ignore[arg-type]
        res = await svc.resolve_office(administrative_unit_id=svc._hierarchy.u1_id)  # type: ignore[attr-defined]
        assert res.resolution_status == "unresolved"
        assert res.office_id is None

    asyncio.run(_run())


def test_staff_dto_mapping_populates_hierarchy_fields_and_legacy_none() -> None:
    pytest.importorskip(
        "langgraph",
        reason="app.schemas.phase8 imports complaint_workflow_service requiring langgraph.",
    )
    from app.schemas.phase8 import StaffComplaintDetailResponse, StaffComplaintListItemResponse
    from app.services.complaint_workflow_service import (
        StaffComplaintDetail,
        StaffComplaintSummaryItem,
    )

    uid = uuid4()
    oid = uuid4()
    rec = ComplaintRecord(
        complaint_id="HF-2026-23456789",
        originating_channel=Channel.WEB,
        channel_user_ref="cit-dto",
        language=Language.EN,
        category_code="c003",
        category_label="Water Supply",
        description="Pipe leak description.",
        location="Main Road",
        urgency=UrgencyLevel.NORMAL,
        status=ComplaintStatus.AWAITING_REVIEW,
        administrative_unit_id=uid,
        assigned_office_id=oid,
        created_at=_NOW,
        updated_at=_NOW,
    )
    summary_item = StaffComplaintSummaryItem(
        record=rec,
        masked_reporter_ref="***dto",
        is_sensitive=False,
        requires_human_review=True,
        requires_identity_hiding=False,
        assigned_department_code="d002",
        assigned_officer_id=None,
        incident_id=None,
        sla_risk_level=None,
        sla_breach_probability=None,
        is_already_overdue=False,
    )
    list_dto = StaffComplaintListItemResponse.from_item(summary_item)
    assert list_dto.administrative_unit_id == uid
    assert list_dto.assigned_office_id == oid

    detail = StaffComplaintDetail(
        record=rec,
        masked_reporter_ref="***dto",
        policy_decisions=(),
        communications=(),
        audit_entries=(),
        sla_prediction=None,
        historical_evidence=None,
        related_candidates=None,
        incidents=(),
        recommendations=(),
    )
    detail_dto = StaffComplaintDetailResponse.from_detail(detail)
    assert detail_dto.administrative_unit_id == uid
    assert detail_dto.assigned_office_id == oid

    legacy_rec = rec.model_copy(update={"administrative_unit_id": None, "assigned_office_id": None})
    assert (
        StaffComplaintListItemResponse.from_item(
            StaffComplaintSummaryItem(
                record=legacy_rec,
                masked_reporter_ref="***dto",
                is_sensitive=False,
                requires_human_review=True,
                requires_identity_hiding=False,
                assigned_department_code=None,
                assigned_officer_id=None,
                incident_id=None,
                sla_risk_level=None,
                sla_breach_probability=None,
                is_already_overdue=False,
            )
        ).administrative_unit_id
        is None
    )
    assert (
        StaffComplaintDetailResponse.from_detail(
            StaffComplaintDetail(
                record=legacy_rec,
                masked_reporter_ref="***dto",
                policy_decisions=(),
                communications=(),
                audit_entries=(),
                sla_prediction=None,
                historical_evidence=None,
                related_candidates=None,
                incidents=(),
                recommendations=(),
            )
        ).assigned_office_id
        is None
    )


def test_unresolved_office_and_sensitive_unmapped_complaint_create_safely() -> None:
    async def _run() -> None:
        w = await _RoutingWorld().setup()
        # Sensitive unmapped category: no department mapping at all.
        c_unmapped = GrievanceCategoryRecord(
            id=uuid4(),
            category_code="c099",
            category_name="Sensitive Unmapped",
            description="Sensitive unmapped",
            is_sensitive=True,
            requires_identity_hiding=True,
            requires_human_review=True,
            auto_resolution_allowed=False,
            default_sla_days=1,
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        await w.master.apply_import_batch(
            departments=(),
            categories=(c_unmapped,),
            mappings=(),
            update_strategy="overwrite",
            now=_NOW,
        )

        # Sensitive + no mapped department MUST NOT assign a general GP office.
        sens = await w.service.create_complaint(
            ComplaintCreateRequest(
                originating_channel=Channel.WEB,
                channel_user_ref="cit-sens-unmapped",
                language=Language.EN,
                category_code="c099",
                description="Sensitive unmapped grievance reported cleanly.",
                location="Village Square",
                administrative_unit_id=w.units["vil-1"].id,
                urgency=UrgencyLevel.URGENT,
                confirmed_by_submitter=True,
            )
        )
        assert sens.administrative_unit_id == w.units["vil-1"].id
        assert sens.assigned_department_code is None
        assert sens.assigned_office_id is None
        assert sens.status is ComplaintStatus.AWAITING_REVIEW
        sens_decs = await w.policy_repo.list_decisions_for_complaint(sens.complaint_id)
        assert sens_decs[0].sensitive is True
        assert sens_decs[0].requires_human_review is True

        # Non-sensitive complaint with no eligible office in urban isolated branch -> unresolved.
        await w.hierarchy.upsert_office(
            w.offices["off-ulb-hq"].model_copy(update={"is_active": False})
        )
        await w.hierarchy.upsert_office(
            w.offices["off-zone-a"].model_copy(update={"is_active": False})
        )
        unresolved = await w.service.create_complaint(
            ComplaintCreateRequest(
                originating_channel=Channel.WEB,
                channel_user_ref="cit-unres",
                language=Language.EN,
                category_code="c003",
                description="Pipeline leak with no active urban office.",
                location="Ward A1",
                administrative_unit_id=w.units["ward-a1"].id,
                urgency=UrgencyLevel.HIGH,
                confirmed_by_submitter=True,
            )
        )
        assert unresolved.administrative_unit_id == w.units["ward-a1"].id
        assert unresolved.assigned_office_id is None
        assert unresolved.status is ComplaintStatus.AWAITING_REVIEW

    asyncio.run(_run())


def test_write_once_initial_routing_in_memory_and_postgres_conditional_update() -> None:
    from contextlib import asynccontextmanager

    from app.core.errors import ConflictError
    from app.infrastructure.postgres_repositories import PostgreSQLComplaintRepository

    async def _run() -> None:
        repo = InMemoryComplaintRepository()
        oid_1 = uuid4()
        oid_2 = uuid4()
        base = ComplaintRecord(
            complaint_id="HF-2026-23456789",
            originating_channel=Channel.WEB,
            channel_user_ref="cit-wo",
            language=Language.EN,
            category_code="c003",
            category_label="Water Supply",
            description="Pipe leak description.",
            location="Main Road",
            urgency=UrgencyLevel.NORMAL,
            status=ComplaintStatus.AWAITING_REVIEW,
            created_at=_NOW,
            updated_at=_NOW,
        )
        await repo.create(base)

        # Initial routing succeeds.
        routed = await repo.set_initial_routing(
            complaint_id=base.complaint_id,
            department_code="d002",
            assigned_office_id=oid_1,
            updated_at=_NOW,
        )
        assert routed.assigned_department_code == "d002"
        assert routed.assigned_office_id == oid_1

        # Identical replay is idempotent.
        replay = await repo.set_initial_routing(
            complaint_id=base.complaint_id,
            department_code="d002",
            assigned_office_id=oid_1,
            updated_at=_NOW,
        )
        assert replay.assigned_office_id == oid_1

        # Conflicting routing update is rejected.
        with pytest.raises(ConflictError):
            await repo.set_initial_routing(
                complaint_id=base.complaint_id,
                department_code="d001",
                assigned_office_id=oid_2,
                updated_at=_NOW,
            )

        # Existing assigned_officer_id blocks initial routing.
        assigned = ComplaintRecord(
            **{
                **base.model_dump(),
                "complaint_id": "HF-2026-3456789A",
                "assigned_officer_id": "OFF-1",
            }
        )
        await repo.create(assigned)
        with pytest.raises(ConflictError):
            await repo.set_initial_routing(
                complaint_id=assigned.complaint_id,
                department_code="d002",
                assigned_office_id=oid_1,
                updated_at=_NOW,
            )

        # Non-awaiting_review status blocks initial routing.
        in_review = ComplaintRecord(
            **{
                **base.model_dump(),
                "complaint_id": "HF-2026-456789AB",
                "status": ComplaintStatus.UNDER_REVIEW,
            }
        )
        await repo.create(in_review)
        with pytest.raises(ConflictError):
            await repo.set_initial_routing(
                complaint_id=in_review.complaint_id,
                department_code="d002",
                assigned_office_id=oid_1,
                updated_at=_NOW,
            )

        # Verify PostgreSQL repository emits conditional UPDATE with all write-once guards
        # and raises ConflictError when zero rows update and existing row differs.
        captured_sql: list[str] = []

        class _FakeResult:
            def __init__(self, row: dict[str, object] | None) -> None:
                self._row = row

            def mappings(self) -> _FakeResult:
                return self

            def one_or_none(self) -> dict[str, object] | None:
                return self._row

        existing_pg_row: dict[str, object] = {
            "complaint_id": base.complaint_id,
            "channel": "web",
            "channel_user_key": "cit-wo",
            "channel_identity_verified": False,
            "language": "en",
            "category_code": "c003",
            "category_label": "Water Supply",
            "description": "Pipe leak description.",
            "location": "Main Road",
            "urgency": "normal",
            "status": "awaiting_review",
            "confirmed_by_submitter": True,
            "submission_idempotency_key": None,
            "assigned_department_code": "d002",
            "assigned_officer_id": None,
            "assigned_at": None,
            "administrative_unit_id": None,
            "assigned_office_id": oid_1,
            "resolution_summary": None,
            "resolution_proposed_by": None,
            "resolution_proposed_at": None,
            "citizen_resolution_confirmed_at": None,
            "dispute_count": 0,
            "last_disputed_at": None,
            "last_dispute_reason": None,
            "created_at": _NOW,
            "updated_at": _NOW,
        }

        class _FakeSession:
            async def execute(self, stmt: object) -> _FakeResult:
                sql_str = str(stmt)
                captured_sql.append(sql_str)
                if sql_str.upper().startswith("UPDATE"):
                    return _FakeResult(None)
                return _FakeResult(existing_pg_row)

        class _FakeDb:
            @asynccontextmanager
            async def session_scope(self):
                yield _FakeSession(), True

        pg_repo = PostgreSQLComplaintRepository(_FakeDb())  # type: ignore[arg-type]
        # Conflicting PG replay raises ConflictError.
        with pytest.raises(ConflictError):
            await pg_repo.set_initial_routing(
                complaint_id=base.complaint_id,
                department_code="d001",
                assigned_office_id=oid_2,
                updated_at=_NOW,
            )
        update_sql = captured_sql[0].lower()
        assert "assigned_department_code is null" in update_sql
        assert "assigned_office_id is null" in update_sql
        assert "assigned_officer_id is null" in update_sql
        assert "status =" in update_sql

        # Identical PG replay returns existing row cleanly.
        pg_replay = await pg_repo.set_initial_routing(
            complaint_id=base.complaint_id,
            department_code="d002",
            assigned_office_id=oid_1,
            updated_at=_NOW,
        )
        assert pg_replay.assigned_office_id == oid_1

    asyncio.run(_run())


def test_option_a_unresolved_initial_routing_equivalence() -> None:
    from contextlib import asynccontextmanager
    from datetime import timedelta

    from app.core.errors import ConflictError, NotFoundError
    from app.infrastructure.postgres_repositories import PostgreSQLComplaintRepository

    async def _run() -> None:
        oid = uuid4()
        later = _NOW + timedelta(hours=1)
        repo = InMemoryComplaintRepository()
        base = ComplaintRecord(
            complaint_id="HF-2026-56789ABC",
            originating_channel=Channel.WEB,
            channel_user_ref="cit-opt-a",
            language=Language.EN,
            category_code="c003",
            category_label="Water Supply",
            description="Unresolved routing check.",
            location="Ward 1",
            urgency=UrgencyLevel.NORMAL,
            status=ComplaintStatus.AWAITING_REVIEW,
            created_at=_NOW,
            updated_at=_NOW,
        )
        # Nonexistent complaint raises NotFoundError.
        with pytest.raises(NotFoundError):
            await repo.set_initial_routing(
                complaint_id="HF-2026-99999999",
                department_code=None,
                assigned_office_id=None,
                updated_at=later,
            )

        await repo.create(base)
        # Unresolved (None, None) returns unchanged without bumping updated_at.
        r1 = await repo.set_initial_routing(
            complaint_id=base.complaint_id,
            department_code=None,
            assigned_office_id=None,
            updated_at=later,
        )
        assert r1.updated_at == _NOW
        assert r1.assigned_department_code is None
        assert r1.assigned_office_id is None

        # Repeated unresolved call stays a pure no-op.
        r2 = await repo.set_initial_routing(
            complaint_id=base.complaint_id,
            department_code=None,
            assigned_office_id=None,
            updated_at=later + timedelta(hours=1),
        )
        assert r2.updated_at == _NOW

        # Later resolved routing succeeds once.
        r3 = await repo.set_initial_routing(
            complaint_id=base.complaint_id,
            department_code="d002",
            assigned_office_id=oid,
            updated_at=later,
        )
        assert r3.assigned_department_code == "d002"
        assert r3.assigned_office_id == oid

        # Subsequent unresolved call on an already-resolved complaint conflicts.
        with pytest.raises(ConflictError):
            await repo.set_initial_routing(
                complaint_id=base.complaint_id,
                department_code=None,
                assigned_office_id=None,
                updated_at=later + timedelta(hours=2),
            )

        # Department-only routing is protected against later overwrite.
        dept_only = ComplaintRecord(**{**base.model_dump(), "complaint_id": "HF-2026-6789ABCD"})
        await repo.create(dept_only)
        await repo.set_initial_routing(
            complaint_id=dept_only.complaint_id,
            department_code="d002",
            assigned_office_id=None,
            updated_at=later,
        )
        with pytest.raises(ConflictError):
            await repo.set_initial_routing(
                complaint_id=dept_only.complaint_id,
                department_code="d002",
                assigned_office_id=oid,
                updated_at=later,
            )

        # Office-only routing is protected against later overwrite.
        off_only = ComplaintRecord(**{**base.model_dump(), "complaint_id": "HF-2026-789ABCDE"})
        await repo.create(off_only)
        await repo.set_initial_routing(
            complaint_id=off_only.complaint_id,
            department_code=None,
            assigned_office_id=oid,
            updated_at=later,
        )
        with pytest.raises(ConflictError):
            await repo.set_initial_routing(
                complaint_id=off_only.complaint_id,
                department_code="d002",
                assigned_office_id=oid,
                updated_at=later,
            )

        # Verify PostgreSQL Option A executes SELECT only (no UPDATE) for (None, None).
        executed: list[str] = []
        pg_row: dict[str, object] = {
            "complaint_id": base.complaint_id,
            "channel": "web",
            "channel_user_key": "cit-opt-a",
            "channel_identity_verified": False,
            "language": "en",
            "category_code": "c003",
            "category_label": "Water Supply",
            "description": "Unresolved routing check.",
            "location": "Ward 1",
            "urgency": "normal",
            "status": "awaiting_review",
            "confirmed_by_submitter": True,
            "submission_idempotency_key": None,
            "assigned_department_code": None,
            "assigned_officer_id": None,
            "assigned_at": None,
            "administrative_unit_id": None,
            "assigned_office_id": None,
            "resolution_summary": None,
            "resolution_proposed_by": None,
            "resolution_proposed_at": None,
            "citizen_resolution_confirmed_at": None,
            "dispute_count": 0,
            "last_disputed_at": None,
            "last_dispute_reason": None,
            "created_at": _NOW,
            "updated_at": _NOW,
        }

        class _FakeResult:
            def __init__(self, row: dict[str, object] | None) -> None:
                self._row = row

            def mappings(self) -> _FakeResult:
                return self

            def one_or_none(self) -> dict[str, object] | None:
                return self._row

        class _FakeSession:
            async def execute(self, stmt: object) -> _FakeResult:
                executed.append(str(stmt).split()[0].upper())
                return _FakeResult(pg_row)

        class _FakeDb:
            @asynccontextmanager
            async def session_scope(self):
                yield _FakeSession(), True

        pg_repo = PostgreSQLComplaintRepository(_FakeDb())  # type: ignore[arg-type]
        pg_res = await pg_repo.set_initial_routing(
            complaint_id=base.complaint_id,
            department_code=None,
            assigned_office_id=None,
            updated_at=later,
        )
        assert executed == ["SELECT"]
        assert pg_res.updated_at == _NOW

        # When PG row is already routed, (None, None) raises ConflictError with no UPDATE.
        pg_row["assigned_department_code"] = "d002"
        executed.clear()
        with pytest.raises(ConflictError):
            await pg_repo.set_initial_routing(
                complaint_id=base.complaint_id,
                department_code=None,
                assigned_office_id=None,
                updated_at=later,
            )
        assert executed == ["SELECT"]

    asyncio.run(_run())
