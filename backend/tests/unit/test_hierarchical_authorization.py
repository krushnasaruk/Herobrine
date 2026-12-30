"""Unit tests for PR3 Stage 1 centralized hierarchical authorization foundation."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.core.errors import AuthorizationError
from app.core.security import ActorContext
from app.infrastructure.hierarchy_repository import InMemoryHierarchyRepository
from app.infrastructure.master_data_repository import InMemoryMasterDataRepository
from app.models.enums import CanonicalRole, Role
from app.models.hierarchy import (
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    OfficeType,
    UserAssignmentRecord,
)
from app.models.master_data import DepartmentRecord
from app.policy.models import apply_identity_hiding_policy
from app.services.authorization_service import (
    ComplaintAccessAction,
    HierarchicalAuthorizationService,
)

_NOW = datetime(2026, 12, 28, 6, 0, 0, tzinfo=UTC)


class _World:
    """Isolated synthetic Nanded hierarchy + department fixture."""

    def __init__(self) -> None:
        self.hierarchy = InMemoryHierarchyRepository()
        self.master = InMemoryMasterDataRepository()
        self.auth = HierarchicalAuthorizationService(
            hierarchy_repo=self.hierarchy,
            master_data_repo=self.master,
        )
        self.units: dict[str, AdministrativeUnitRecord] = {}
        self.offices: dict[str, OfficeRecord] = {}
        self.departments: dict[str, DepartmentRecord] = {}

    async def setup(self) -> _World:
        await self._add_dept("d002", "Water Supply Department")
        await self._add_dept("d001", "Public Works Department")

        dist = await self._add_unit("dist-nanded", AdministrativeUnitType.DISTRICT, None)
        tal_a = await self._add_unit("tal-a", AdministrativeUnitType.TALUKA, dist.id)
        tal_b = await self._add_unit("tal-b", AdministrativeUnitType.TALUKA, dist.id)
        gp_a = await self._add_unit("gp-a", AdministrativeUnitType.GRAM_PANCHAYAT, tal_a.id)
        vil_a1 = await self._add_unit("vil-a1", AdministrativeUnitType.VILLAGE, gp_a.id)
        gp_b = await self._add_unit("gp-b", AdministrativeUnitType.GRAM_PANCHAYAT, tal_b.id)
        ulb_1 = await self._add_unit("ulb-1", AdministrativeUnitType.URBAN_LOCAL_BODY, dist.id)
        ulb_2 = await self._add_unit("ulb-2", AdministrativeUnitType.URBAN_LOCAL_BODY, dist.id)
        zone_1 = await self._add_unit("zone-1", AdministrativeUnitType.MUNICIPAL_ZONE, ulb_1.id)
        zone_2 = await self._add_unit("zone-2", AdministrativeUnitType.MUNICIPAL_ZONE, ulb_1.id)
        ward_1 = await self._add_unit("ward-1", AdministrativeUnitType.WARD, zone_1.id)
        ward_2 = await self._add_unit("ward-2", AdministrativeUnitType.WARD, zone_2.id)
        _ = vil_a1, ward_1, ward_2

        await self._add_office("off-collector", OfficeType.COLLECTORATE, dist.id)
        await self._add_office("off-zp", OfficeType.ZILLA_PARISHAD, dist.id)
        await self._add_office("off-bdo-a", OfficeType.BDO_OFFICE, tal_a.id)
        await self._add_office("off-bdo-b", OfficeType.BDO_OFFICE, tal_b.id)
        await self._add_office("off-gp-a", OfficeType.GRAM_PANCHAYAT_OFFICE, gp_a.id)
        await self._add_office("off-gp-b", OfficeType.GRAM_PANCHAYAT_OFFICE, gp_b.id)
        await self._add_office(
            "off-gp-a-water",
            OfficeType.GRAM_PANCHAYAT_OFFICE,
            gp_a.id,
            dept_id=self.departments["d002"].id,
        )
        await self._add_office(
            "off-gp-a-missing-dept",
            OfficeType.GRAM_PANCHAYAT_OFFICE,
            gp_a.id,
            dept_id=uuid4(),
        )
        await self._add_office("off-ulb-1", OfficeType.ULB_HQ, ulb_1.id)
        await self._add_office("off-ulb-2", OfficeType.ULB_HQ, ulb_2.id)
        await self._add_office("off-zone-1", OfficeType.MUNICIPAL_ZONE_OFFICE, zone_1.id)
        await self._add_office("off-zone-2", OfficeType.MUNICIPAL_ZONE_OFFICE, zone_2.id)
        await self._add_office(
            "off-muni-ward-1-water",
            OfficeType.MUNICIPAL_DEPT_OFFICE,
            ward_1.id,
            dept_id=self.departments["d002"].id,
        )
        return self

    async def _add_dept(self, code: str, name: str) -> DepartmentRecord:
        rec = DepartmentRecord(
            id=uuid4(),
            department_code=code,
            department_name=name,
            description=name,
            jurisdiction="Nanded District",
            is_active=True,
            source_version="test-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        await self.master.apply_import_batch(
            departments=(rec,),
            categories=(),
            mappings=(),
            update_strategy="overwrite",
            now=_NOW,
        )
        self.departments[code] = rec
        return rec

    async def _add_unit(
        self, code: str, unit_type: AdministrativeUnitType, parent_id: UUID | None
    ) -> AdministrativeUnitRecord:
        rec, _ = await self.hierarchy.upsert_unit(
            AdministrativeUnitRecord(
                id=uuid4(),
                unit_code=code,
                name=code,
                unit_type=unit_type,
                parent_id=parent_id,
                is_synthetic=True,
                source_version="test-v1",
                created_at=_NOW,
                updated_at=_NOW,
            )
        )
        self.units[code] = rec
        return rec

    async def _add_office(
        self,
        code: str,
        office_type: OfficeType,
        unit_id: UUID,
        *,
        dept_id: UUID | None = None,
    ) -> OfficeRecord:
        rec, _ = await self.hierarchy.upsert_office(
            OfficeRecord(
                id=uuid4(),
                office_code=code,
                office_name=code,
                office_type=office_type,
                administrative_unit_id=unit_id,
                department_id=dept_id,
                is_synthetic=True,
                source_version="test-v1",
                created_at=_NOW,
                updated_at=_NOW,
            )
        )
        self.offices[code] = rec
        return rec

    async def assign(
        self,
        actor_id: str,
        role: CanonicalRole,
        office_code: str,
        unit_code: str,
        *,
        is_primary: bool = True,
        is_active: bool = True,
        effective_from: datetime = _NOW - timedelta(days=1),
        effective_to: datetime | None = None,
    ) -> UserAssignmentRecord:
        return await self.hierarchy.create_user_assignment(
            UserAssignmentRecord(
                id=uuid4(),
                user_actor_id=actor_id,
                canonical_role=role,
                office_id=self.offices[office_code].id,
                jurisdiction_unit_id=self.units[unit_code].id,
                is_primary=is_primary,
                is_active=is_active,
                effective_from=effective_from,
                effective_to=effective_to,
                created_at=_NOW,
                updated_at=_NOW,
            )
        )


def test_local_officer_cross_gp_cross_ward_and_department_isolation() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign("OFF-GP-A", CanonicalRole.LOCAL_OFFICER, "off-gp-a-water", "gp-a")
        actor = ActorContext(actor_id="OFF-GP-A", role=CanonicalRole.LOCAL_OFFICER)

        # Allowed: GP-A and descendant village with matching department d002.
        assert await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.MANAGE,
            complaint_unit_id=w.units["vil-a1"].id,
            complaint_department_code="d002",
            now=_NOW,
        )
        # Denied: wrong department d001 in same GP-A.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["gp-a"].id,
            complaint_department_code="d001",
            now=_NOW,
        )
        # Denied: sibling GP-B and ancestor Taluka-A.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["gp-b"].id,
            complaint_department_code="d002",
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["tal-a"].id,
            complaint_department_code="d002",
            now=_NOW,
        )
        # Denied: municipal ward.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ward-1"].id,
            complaint_department_code="d002",
            now=_NOW,
        )
        # Denied: sensitive sign-off for local officer.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.SIGN_OFF_SENSITIVE,
            complaint_unit_id=w.units["gp-a"].id,
            complaint_department_code="d002",
            now=_NOW,
        )

    asyncio.run(_run())


def test_local_supervisor_cross_taluka_and_cross_zone_denial() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign("SUP-A", CanonicalRole.LOCAL_SUPERVISOR, "off-bdo-a", "tal-a")
        sup_a = ActorContext(actor_id="SUP-A", role=CanonicalRole.LOCAL_SUPERVISOR)
        assert await w.auth.can_access_complaint(
            sup_a,
            action=ComplaintAccessAction.MANAGE,
            complaint_unit_id=w.units["vil-a1"].id,
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            sup_a,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["gp-b"].id,
            now=_NOW,
        )

        await w.assign("ZONE-1", CanonicalRole.LOCAL_SUPERVISOR, "off-zone-1", "zone-1")
        z1 = ActorContext(actor_id="ZONE-1", role=CanonicalRole.LOCAL_SUPERVISOR)
        assert await w.auth.can_access_complaint(
            z1,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ward-1"].id,
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            z1,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ward-2"].id,
            now=_NOW,
        )

    asyncio.run(_run())


def test_authority_head_rural_vs_urban_and_ulb_isolation() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign("ZP-CEO", CanonicalRole.AUTHORITY_HEAD, "off-zp", "dist-nanded")
        zp = ActorContext(actor_id="ZP-CEO", role=CanonicalRole.AUTHORITY_HEAD)
        assert await w.auth.can_access_complaint(
            zp,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["vil-a1"].id,
            now=_NOW,
        )
        # Rural authority head must NOT access urban ULB/zone/ward complaints.
        assert not await w.auth.can_access_complaint(
            zp,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ward-1"].id,
            now=_NOW,
        )

        await w.assign("ULB-HEAD", CanonicalRole.AUTHORITY_HEAD, "off-ulb-1", "ulb-1")
        ulb = ActorContext(actor_id="ULB-HEAD", role=CanonicalRole.AUTHORITY_HEAD)
        assert await w.auth.can_access_complaint(
            ulb,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ward-1"].id,
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            ulb,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ulb-2"].id,
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            ulb,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["tal-a"].id,
            now=_NOW,
        )

    asyncio.run(_run())


def test_collector_oversight_no_mutation_and_system_admin_permissions() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign("COLL-1", CanonicalRole.COLLECTOR, "off-collector", "dist-nanded")
        collector = ActorContext(actor_id="COLL-1", role=CanonicalRole.COLLECTOR)
        # Read oversight across rural and urban.
        assert await w.auth.can_access_complaint(
            collector,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["vil-a1"].id,
            now=_NOW,
        )
        assert await w.auth.can_access_complaint(
            collector,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ward-1"].id,
            now=_NOW,
        )
        # Collector CANNOT mutate complaints or perform system-admin actions.
        assert not await w.auth.can_access_complaint(
            collector,
            action=ComplaintAccessAction.MANAGE,
            complaint_unit_id=w.units["vil-a1"].id,
            now=_NOW,
        )
        assert not w.auth.can_perform_system_admin_action(collector)

        # System Admin retains technical administration only, never grievance decisions.
        admin = ActorContext(actor_id="ADM-001", role=CanonicalRole.SYSTEM_ADMIN)
        legacy_admin = ActorContext(actor_id="ADM-001", role=Role.ADMIN)
        assert w.auth.can_perform_system_admin_action(admin)
        assert w.auth.can_perform_system_admin_action(legacy_admin)
        assert not await w.auth.can_access_complaint(
            admin,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["ward-1"].id,
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            admin,
            action=ComplaintAccessAction.MANAGE,
            complaint_unit_id=w.units["ward-1"].id,
            now=_NOW,
        )

        # Citizen and AI_SYSTEM get zero staff permissions.
        for non_staff in (
            ActorContext(actor_id="cit-1", role=CanonicalRole.CITIZEN),
            ActorContext(actor_id="stu-1", role=Role.STUDENT),
            ActorContext(actor_id="ai-1", role=Role.AI_SYSTEM),
        ):
            assert not await w.auth.can_access_complaint(
                non_staff,
                action=ComplaintAccessAction.READ,
                complaint_unit_id=w.units["vil-a1"].id,
                now=_NOW,
            )
            assert not w.auth.can_perform_system_admin_action(non_staff)

    asyncio.run(_run())


def test_assignment_time_boundaries_and_inactive_assignments() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign(
            "TMP-OFF",
            CanonicalRole.LOCAL_OFFICER,
            "off-gp-a",
            "gp-a",
            effective_from=_NOW,
            effective_to=_NOW + timedelta(hours=2),
        )
        await w.assign(
            "INACTIVE-OFF",
            CanonicalRole.LOCAL_OFFICER,
            "off-gp-a",
            "gp-a",
            is_active=False,
        )
        tmp = ActorContext(actor_id="TMP-OFF", role=CanonicalRole.LOCAL_OFFICER)
        assert not await w.auth.can_access_complaint(
            tmp, complaint_unit_id=w.units["gp-a"].id, now=_NOW - timedelta(seconds=1)
        )
        assert await w.auth.can_access_complaint(
            tmp, complaint_unit_id=w.units["gp-a"].id, now=_NOW
        )
        assert await w.auth.can_access_complaint(
            tmp, complaint_unit_id=w.units["gp-a"].id, now=_NOW + timedelta(hours=2)
        )
        assert not await w.auth.can_access_complaint(
            tmp,
            complaint_unit_id=w.units["gp-a"].id,
            now=_NOW + timedelta(hours=2, seconds=1),
        )
        inactive = ActorContext(actor_id="INACTIVE-OFF", role=CanonicalRole.LOCAL_OFFICER)
        assert not await w.auth.can_access_complaint(
            inactive, complaint_unit_id=w.units["gp-a"].id, now=_NOW
        )

    asyncio.run(_run())


def test_unassigned_staff_fail_closed_and_missing_department_mapping_fails_closed() -> None:
    async def _run() -> None:
        w = await _World().setup()
        for actor in (
            ActorContext(actor_id="OFF-001", role=Role.OFFICER, department_code=None),
            ActorContext(actor_id="OFF-WATER-01", role=Role.OFFICER, department_code="d002"),
            ActorContext(actor_id="SUP-001", role=Role.SUPERVISOR, department_code=None),
        ):
            with pytest.raises(AuthorizationError):
                await w.auth.enforce_complaint_access(
                    actor, complaint_unit_id=w.units["gp-a"].id, now=_NOW
                )

        # Office with unmapped department UUID must fail closed.
        await w.assign(
            "BAD-DEPT-OFF",
            CanonicalRole.LOCAL_OFFICER,
            "off-gp-a-missing-dept",
            "gp-a",
        )
        bad = ActorContext(actor_id="BAD-DEPT-OFF", role=CanonicalRole.LOCAL_OFFICER)
        assert not await w.auth.can_access_complaint(
            bad,
            complaint_unit_id=w.units["gp-a"].id,
            complaint_department_code="d002",
            now=_NOW,
        )

    asyncio.run(_run())


def test_multiple_assignments_do_not_mix_roles_and_jurisdictions() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign(
            "MULTI-1",
            CanonicalRole.LOCAL_OFFICER,
            "off-gp-a",
            "gp-a",
            is_primary=True,
        )
        await w.assign(
            "MULTI-1",
            CanonicalRole.LOCAL_SUPERVISOR,
            "off-bdo-b",
            "tal-b",
            is_primary=False,
        )
        actor = ActorContext(actor_id="MULTI-1", role=CanonicalRole.LOCAL_OFFICER)

        # Officer access in GP-A, supervisor sign-off denied in GP-A.
        assert await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.MANAGE,
            complaint_unit_id=w.units["gp-a"].id,
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.SIGN_OFF_SENSITIVE,
            complaint_unit_id=w.units["gp-a"].id,
            now=_NOW,
        )
        # Supervisor sign-off allowed in Taluka-B descendant GP-B.
        assert await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.SIGN_OFF_SENSITIVE,
            complaint_unit_id=w.units["gp-b"].id,
            now=_NOW,
        )
        # Must NOT receive supervisor access in Taluka-A.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=w.units["tal-a"].id,
            now=_NOW,
        )

    asyncio.run(_run())


def test_legacy_complaint_policy_and_inconsistent_assignment_rejected() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign("OFF-LEG", CanonicalRole.LOCAL_OFFICER, "off-gp-a", "gp-a")
        await w.assign("SUP-LEG", CanonicalRole.LOCAL_SUPERVISOR, "off-bdo-a", "tal-a")
        await w.assign("ZP-LEG", CanonicalRole.AUTHORITY_HEAD, "off-zp", "dist-nanded")
        await w.assign("COL-LEG", CanonicalRole.COLLECTOR, "off-collector", "dist-nanded")

        for actor_id, role in (
            ("OFF-LEG", CanonicalRole.LOCAL_OFFICER),
            ("SUP-LEG", CanonicalRole.LOCAL_SUPERVISOR),
            ("ZP-LEG", CanonicalRole.AUTHORITY_HEAD),
        ):
            assert not await w.auth.can_access_complaint(
                ActorContext(actor_id=actor_id, role=role),
                action=ComplaintAccessAction.READ,
                complaint_unit_id=None,
                complaint_office_id=None,
                now=_NOW,
            )

        collector = ActorContext(actor_id="COL-LEG", role=CanonicalRole.COLLECTOR)
        assert await w.auth.can_access_complaint(
            collector,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=None,
            complaint_office_id=None,
            now=_NOW,
        )
        assert not await w.auth.can_access_complaint(
            collector,
            action=ComplaintAccessAction.MANAGE,
            complaint_unit_id=None,
            complaint_office_id=None,
            now=_NOW,
        )

        # Inconsistent pairing (collector assigned to GP office) yields zero active scopes.
        await w.assign("BAD-COL", CanonicalRole.COLLECTOR, "off-gp-a", "gp-a")
        bad_col = ActorContext(actor_id="BAD-COL", role=CanonicalRole.COLLECTOR)
        assert await w.auth.resolve_active_scopes(bad_col, now=_NOW) == ()

    asyncio.run(_run())


def test_sensitive_sign_off_capability_and_identity_hiding_policy() -> None:
    auth = HierarchicalAuthorizationService(hierarchy_repo=InMemoryHierarchyRepository())
    for allowed_role in (
        CanonicalRole.LOCAL_SUPERVISOR,
        CanonicalRole.AUTHORITY_HEAD,
        CanonicalRole.COLLECTOR,
        Role.SUPERVISOR,
    ):
        assert auth.can_sign_off_sensitive_complaint(
            ActorContext(actor_id="u", role=allowed_role)
        )
    for denied_role in (
        CanonicalRole.LOCAL_OFFICER,
        CanonicalRole.SYSTEM_ADMIN,
        CanonicalRole.CITIZEN,
        Role.OFFICER,
        Role.ADMIN,
        Role.STUDENT,
        Role.AI_SYSTEM,
    ):
        assert not auth.can_sign_off_sensitive_complaint(
            ActorContext(actor_id="u", role=denied_role)
        )

    # Identity hiding preserves existing disclosure boundaries (no auto-expansion).
    assert apply_identity_hiding_policy(
        "9876543210", identity_hiding_required=True, caller_role=CanonicalRole.SYSTEM_ADMIN
    ) == "********10"
    assert apply_identity_hiding_policy(
        "9876543210", identity_hiding_required=True, caller_role=CanonicalRole.LOCAL_SUPERVISOR
    ) == "********10"
    assert apply_identity_hiding_policy(
        "9876543210", identity_hiding_required=True, caller_role=CanonicalRole.AUTHORITY_HEAD
    ) == "********10"
    assert apply_identity_hiding_policy(
        "9876543210", identity_hiding_required=True, caller_role=CanonicalRole.COLLECTOR
    ) == "********10"


def test_require_canonical_roles_accepts_canonical_and_legacy_and_fails_closed() -> None:
    pytest.importorskip(
        "langgraph",
        reason="app.api.dependencies transitively imports AI triage modules requiring langgraph.",
    )
    from app.api.dependencies import require_canonical_roles
    from app.core.errors import AuthenticationError

    dep = require_canonical_roles(CanonicalRole.LOCAL_SUPERVISOR, CanonicalRole.COLLECTOR)

    canonical_ok = ActorContext(actor_id="SUP-1", role=CanonicalRole.LOCAL_SUPERVISOR)
    assert dep(actor=canonical_ok) is canonical_ok

    legacy_ok = ActorContext(actor_id="SUP-LEG", role=Role.SUPERVISOR)
    assert dep(actor=legacy_ok) is legacy_ok

    # Unauthorized canonical and legacy roles raise AuthorizationError (HTTP 403).
    for denied in (
        ActorContext(actor_id="OFF-1", role=CanonicalRole.LOCAL_OFFICER),
        ActorContext(actor_id="OFF-LEG", role=Role.OFFICER),
        ActorContext(actor_id="CIT-1", role=CanonicalRole.CITIZEN),
        ActorContext(actor_id="AI-1", role=Role.AI_SYSTEM),
    ):
        with pytest.raises(AuthorizationError):
            dep(actor=denied)

    # Missing actor remains AuthenticationError (HTTP 401).
    with pytest.raises(AuthenticationError):
        dep(actor=None)


def test_complaint_office_only_resolution_and_fail_closed_cases() -> None:
    async def _run() -> None:
        w = await _World().setup()
        await w.assign("OFF-GP-A", CanonicalRole.LOCAL_OFFICER, "off-gp-a-water", "gp-a")
        actor = ActorContext(actor_id="OFF-GP-A", role=CanonicalRole.LOCAL_OFFICER)

        # Valid office-only complaint matching office and department -> allowed.
        assert await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=None,
            complaint_office_id=w.offices["off-gp-a-water"].id,
            complaint_department_code="d002",
            now=_NOW,
        )
        # Wrong department on valid office -> denied.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=None,
            complaint_office_id=w.offices["off-gp-a-water"].id,
            complaint_department_code="d001",
            now=_NOW,
        )
        # Unrelated office (GP-B) -> denied.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=None,
            complaint_office_id=w.offices["off-gp-b"].id,
            complaint_department_code="d002",
            now=_NOW,
        )
        # Missing office UUID -> denied.
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=None,
            complaint_office_id=uuid4(),
            complaint_department_code="d002",
            now=_NOW,
        )
        # Inactive office -> denied.
        inactive_office = w.offices["off-gp-a-water"].model_copy(
            update={"is_active": False, "updated_at": _NOW + timedelta(minutes=1)}
        )
        await w.hierarchy.upsert_office(inactive_office)
        assert not await w.auth.can_access_complaint(
            actor,
            action=ComplaintAccessAction.READ,
            complaint_unit_id=None,
            complaint_office_id=inactive_office.id,
            complaint_department_code="d002",
            now=_NOW + timedelta(minutes=1),
        )

    asyncio.run(_run())


def test_unsupported_role_office_unit_combinations_rejected() -> None:
    async def _run() -> None:
        w = await _World().setup()
        # Local officer cannot be paired with BDO_OFFICE / TALUKA.
        await w.assign("BAD-OFF", CanonicalRole.LOCAL_OFFICER, "off-bdo-a", "tal-a")
        assert (
            await w.auth.resolve_active_scopes(
                ActorContext(actor_id="BAD-OFF", role=CanonicalRole.LOCAL_OFFICER), now=_NOW
            )
            == ()
        )
        # Local supervisor cannot be paired with ULB_HQ / URBAN_LOCAL_BODY.
        await w.assign("BAD-SUP", CanonicalRole.LOCAL_SUPERVISOR, "off-ulb-1", "ulb-1")
        assert (
            await w.auth.resolve_active_scopes(
                ActorContext(actor_id="BAD-SUP", role=CanonicalRole.LOCAL_SUPERVISOR), now=_NOW
            )
            == ()
        )

    asyncio.run(_run())
