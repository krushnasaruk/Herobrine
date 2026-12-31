"""Unit tests for PR2 administrative hierarchy models, repositories, and Nanded seed."""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.errors import ConflictError, ValidationAppError
from app.database.tables import administrative_units_table, offices_table
from app.infrastructure.hierarchy_repository import InMemoryHierarchyRepository
from app.models.enums import CanonicalRole
from app.models.hierarchy import (
    ASSIGNABLE_CANONICAL_ROLES,
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    OfficeType,
    UserAssignmentRecord,
    validate_parent_child_relationship,
)

ROOT_DIR = Path(__file__).resolve().parents[3] / "Other_Files"
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.seed_nanded_hierarchy import (  # noqa: E402
    NANDED_TALUKAS,
    apply_synthetic_seed_to_repo,
    build_synthetic_nanded_seed,
)

_NOW = datetime(2026, 12, 28, 5, 0, 0, tzinfo=UTC)


def _make_unit(
    code: str,
    unit_type: AdministrativeUnitType,
    *,
    parent_id=None,
    is_synthetic: bool = True,
    uid=None,
) -> AdministrativeUnitRecord:
    return AdministrativeUnitRecord(
        id=uid or uuid4(),
        unit_code=code,
        name=f"Name {code}",
        unit_type=unit_type,
        parent_id=parent_id,
        is_synthetic=is_synthetic,
        source_version="test-v1",
        created_at=_NOW,
        updated_at=_NOW,
    )


def _make_office(
    code: str,
    office_type: OfficeType,
    unit_id,
    *,
    is_synthetic: bool = True,
) -> OfficeRecord:
    return OfficeRecord(
        id=uuid4(),
        office_code=code,
        office_name=f"Office {code}",
        office_type=office_type,
        administrative_unit_id=unit_id,
        is_synthetic=is_synthetic,
        source_version="test-v1",
        created_at=_NOW,
        updated_at=_NOW,
    )


def _make_assignment(
    actor_id: str,
    role: CanonicalRole,
    office_id,
    jurisdiction_unit_id,
    *,
    is_primary: bool = False,
    is_active: bool = True,
    effective_to: datetime | None = None,
) -> UserAssignmentRecord:
    return UserAssignmentRecord(
        id=uuid4(),
        user_actor_id=actor_id,
        canonical_role=role,
        designation="Test Designation",
        office_id=office_id,
        jurisdiction_unit_id=jurisdiction_unit_id,
        is_primary=is_primary,
        is_active=is_active,
        effective_from=_NOW,
        effective_to=effective_to,
        created_at=_NOW,
        updated_at=_NOW,
    )


@pytest.mark.parametrize(
    ("parent_type", "child_type"),
    [
        (None, AdministrativeUnitType.DISTRICT),
        (AdministrativeUnitType.DISTRICT, AdministrativeUnitType.TALUKA),
        (AdministrativeUnitType.DISTRICT, AdministrativeUnitType.URBAN_LOCAL_BODY),
        (AdministrativeUnitType.TALUKA, AdministrativeUnitType.GRAM_PANCHAYAT),
        (AdministrativeUnitType.GRAM_PANCHAYAT, AdministrativeUnitType.VILLAGE),
        (AdministrativeUnitType.TALUKA, AdministrativeUnitType.VILLAGE),
        (AdministrativeUnitType.URBAN_LOCAL_BODY, AdministrativeUnitType.MUNICIPAL_ZONE),
        (AdministrativeUnitType.URBAN_LOCAL_BODY, AdministrativeUnitType.WARD),
        (AdministrativeUnitType.MUNICIPAL_ZONE, AdministrativeUnitType.WARD),
    ],
)
def test_valid_parent_child_relationships(
    parent_type: AdministrativeUnitType | None,
    child_type: AdministrativeUnitType,
) -> None:
    validate_parent_child_relationship(child_type=child_type, parent_type=parent_type)


@pytest.mark.parametrize(
    ("parent_type", "child_type"),
    [
        (AdministrativeUnitType.DISTRICT, AdministrativeUnitType.DISTRICT),
        (AdministrativeUnitType.TALUKA, AdministrativeUnitType.DISTRICT),
        (None, AdministrativeUnitType.TALUKA),
        (None, AdministrativeUnitType.URBAN_LOCAL_BODY),
        (AdministrativeUnitType.DISTRICT, AdministrativeUnitType.GRAM_PANCHAYAT),
        (AdministrativeUnitType.DISTRICT, AdministrativeUnitType.VILLAGE),
        (AdministrativeUnitType.DISTRICT, AdministrativeUnitType.WARD),
        (AdministrativeUnitType.TALUKA, AdministrativeUnitType.MUNICIPAL_ZONE),
        (AdministrativeUnitType.GRAM_PANCHAYAT, AdministrativeUnitType.WARD),
        (AdministrativeUnitType.MUNICIPAL_ZONE, AdministrativeUnitType.GRAM_PANCHAYAT),
        (AdministrativeUnitType.WARD, AdministrativeUnitType.VILLAGE),
    ],
)
def test_invalid_parent_child_relationships_rejected(
    parent_type: AdministrativeUnitType | None,
    child_type: AdministrativeUnitType,
) -> None:
    with pytest.raises(ValueError):
        validate_parent_child_relationship(child_type=child_type, parent_type=parent_type)


def test_self_parenting_and_district_parent_rejected_in_model() -> None:
    uid = uuid4()
    with pytest.raises(ValidationError):
        _make_unit("self-node", AdministrativeUnitType.TALUKA, parent_id=uid, uid=uid)
    with pytest.raises(ValidationError):
        _make_unit("bad-dist", AdministrativeUnitType.DISTRICT, parent_id=uuid4())


def test_database_is_synthetic_default_is_false() -> None:
    for table in (administrative_units_table, offices_table):
        default = table.c.is_synthetic.server_default
        assert default is not None
        assert str(default.arg).strip().lower() == "false"


def test_multi_hop_cycle_rejected_in_repository() -> None:
    async def _run() -> None:
        repo = InMemoryHierarchyRepository()
        dist, _ = await repo.upsert_unit(_make_unit("dist-1", AdministrativeUnitType.DISTRICT))
        tal, _ = await repo.upsert_unit(
            _make_unit("tal-1", AdministrativeUnitType.TALUKA, parent_id=dist.id)
        )
        gp, _ = await repo.upsert_unit(
            _make_unit("gp-1", AdministrativeUnitType.GRAM_PANCHAYAT, parent_id=tal.id)
        )
        vil, _ = await repo.upsert_unit(
            _make_unit("vil-1", AdministrativeUnitType.VILLAGE, parent_id=gp.id)
        )
        # Attempt to reparent taluka beneath its descendant village (multi-hop cycle).
        with pytest.raises(ValidationAppError):
            await repo.upsert_unit(tal.model_copy(update={"parent_id": vil.id}))

    asyncio.run(_run())


def test_assignable_roles_exclude_citizen_system_admin_and_ai_system() -> None:
    assert frozenset(
        {
            CanonicalRole.LOCAL_OFFICER,
            CanonicalRole.LOCAL_SUPERVISOR,
            CanonicalRole.AUTHORITY_HEAD,
            CanonicalRole.COLLECTOR,
        }
    ) == ASSIGNABLE_CANONICAL_ROLES
    office_id = uuid4()
    unit_id = uuid4()
    for forbidden in (CanonicalRole.CITIZEN, CanonicalRole.SYSTEM_ADMIN):
        with pytest.raises(ValidationError):
            _make_assignment("USR-1", forbidden, office_id, unit_id)
    with pytest.raises(ValidationError):
        _make_assignment("USR-1", "ai_system", office_id, unit_id)  # type: ignore[arg-type]


def test_assignment_requires_explicit_jurisdiction_and_valid_window() -> None:
    with pytest.raises(ValidationError):
        UserAssignmentRecord(
            id=uuid4(),
            user_actor_id="OFF-1",
            canonical_role=CanonicalRole.LOCAL_OFFICER,
            office_id=uuid4(),
            jurisdiction_unit_id=None,  # type: ignore[arg-type]
            effective_from=_NOW,
            created_at=_NOW,
            updated_at=_NOW,
        )
    with pytest.raises(ValidationError):
        _make_assignment(
            "OFF-1",
            CanonicalRole.LOCAL_OFFICER,
            uuid4(),
            uuid4(),
            effective_to=_NOW - timedelta(seconds=1),
        )


def test_multiple_assignments_primary_uniqueness_and_jurisdiction_scope() -> None:
    async def _run() -> None:
        repo = InMemoryHierarchyRepository()
        dist, _ = await repo.upsert_unit(_make_unit("dist-n", AdministrativeUnitType.DISTRICT))
        tal_a, _ = await repo.upsert_unit(
            _make_unit("tal-a", AdministrativeUnitType.TALUKA, parent_id=dist.id)
        )
        tal_b, _ = await repo.upsert_unit(
            _make_unit("tal-b", AdministrativeUnitType.TALUKA, parent_id=dist.id)
        )
        gp_a, _ = await repo.upsert_unit(
            _make_unit("gp-a", AdministrativeUnitType.GRAM_PANCHAYAT, parent_id=tal_a.id)
        )
        off_tal_a, _ = await repo.upsert_office(
            _make_office("off-tal-a", OfficeType.BDO_OFFICE, tal_a.id)
        )
        off_tal_b, _ = await repo.upsert_office(
            _make_office("off-tal-b", OfficeType.BDO_OFFICE, tal_b.id)
        )

        # Descendant jurisdiction (GP inside Taluka A) is valid.
        a1 = await repo.create_user_assignment(
            _make_assignment(
                "SUP-001",
                CanonicalRole.LOCAL_SUPERVISOR,
                off_tal_a.id,
                gp_a.id,
                is_primary=True,
            )
        )
        assert a1.is_primary is True

        # Second active non-primary assignment to a different office is permitted.
        await repo.create_user_assignment(
            _make_assignment(
                "SUP-001",
                CanonicalRole.LOCAL_SUPERVISOR,
                off_tal_b.id,
                tal_b.id,
                is_primary=False,
            )
        )

        # Second active primary assignment for the same user must fail.
        with pytest.raises(ConflictError):
            await repo.create_user_assignment(
                _make_assignment(
                    "SUP-001",
                    CanonicalRole.AUTHORITY_HEAD,
                    off_tal_b.id,
                    tal_b.id,
                    is_primary=True,
                )
            )

        # Duplicate active (user, office, role) must fail.
        with pytest.raises(ConflictError):
            await repo.create_user_assignment(
                _make_assignment(
                    "SUP-001",
                    CanonicalRole.LOCAL_SUPERVISOR,
                    off_tal_a.id,
                    tal_a.id,
                    is_primary=False,
                )
            )

        # Ancestor (dist) and sibling (tal_b) are outside off_tal_a's subtree.
        with pytest.raises(ValidationAppError):
            await repo.create_user_assignment(
                _make_assignment(
                    "SUP-002",
                    CanonicalRole.LOCAL_SUPERVISOR,
                    off_tal_a.id,
                    dist.id,
                )
            )
        with pytest.raises(ValidationAppError):
            await repo.create_user_assignment(
                _make_assignment(
                    "SUP-002",
                    CanonicalRole.LOCAL_SUPERVISOR,
                    off_tal_a.id,
                    tal_b.id,
                )
            )

        assignments = await repo.list_user_assignments(user_actor_id="SUP-001")
        assert len(assignments) == 2

    asyncio.run(_run())


def test_synthetic_nanded_seed_is_valid_idempotent_and_preserves_real_records() -> None:
    units, offices = build_synthetic_nanded_seed(now=_NOW)
    assert all(u.is_synthetic is True for u in units)
    assert all(o.is_synthetic is True for o in offices)
    talukas = [u for u in units if u.unit_type is AdministrativeUnitType.TALUKA]
    assert len(talukas) == 16
    assert {t.name.removesuffix(" Taluka") for t in talukas} == set(NANDED_TALUKAS)
    assert len(offices) > 0

    async def _run() -> None:
        repo = InMemoryHierarchyRepository()
        # First pass inserts everything cleanly.
        for u in units:
            _, changed = await repo.upsert_unit(u, preserve_non_synthetic=True)
            assert changed is True
        for o in offices:
            _, changed = await repo.upsert_office(o, preserve_non_synthetic=True)
            assert changed is True

        # Replace one unit with a genuine non-synthetic record.
        real_dist = await repo.get_unit_by_code("dist-nanded")
        assert real_dist is not None
        await repo.upsert_unit(
            real_dist.model_copy(update={"name": "Official Nanded", "is_synthetic": False}),
            preserve_non_synthetic=False,
        )

        # Re-run synthetic seed: genuine non-synthetic record MUST be preserved.
        for u in units:
            saved, changed = await repo.upsert_unit(u, preserve_non_synthetic=True)
            if u.unit_code == "dist-nanded":
                assert changed is False
                assert saved.name == "Official Nanded"
                assert saved.is_synthetic is False

        assert len(await repo.list_units()) == len(units)
        assert len(await repo.list_offices()) == len(offices)

    asyncio.run(_run())


def test_unit_type_and_parent_update_preserve_hierarchy_integrity() -> None:
    async def _run() -> None:
        repo = InMemoryHierarchyRepository()
        dist, _ = await repo.upsert_unit(_make_unit("dist-1", AdministrativeUnitType.DISTRICT))
        tal, _ = await repo.upsert_unit(
            _make_unit("tal-1", AdministrativeUnitType.TALUKA, parent_id=dist.id)
        )
        gp, _ = await repo.upsert_unit(
            _make_unit("gp-1", AdministrativeUnitType.GRAM_PANCHAYAT, parent_id=tal.id)
        )
        # Valid update: changing metadata/name while keeping compatible type and parent.
        updated_tal, changed = await repo.upsert_unit(
            tal.model_copy(
                update={"name": "Updated Taluka Name", "updated_at": _NOW + timedelta(minutes=5)}
            )
        )
        assert changed is True
        assert updated_tal.name == "Updated Taluka Name"

        # Invalid unit_type update: taluka has gram_panchayat child, cannot become urban_local_body.
        with pytest.raises(ValidationAppError):
            await repo.upsert_unit(
                updated_tal.model_copy(
                    update={"unit_type": AdministrativeUnitType.URBAN_LOCAL_BODY}
                )
            )
        # Existing unit and child must remain unchanged.
        persisted_tal = await repo.get_unit_by_id(tal.id)
        persisted_gp = await repo.get_unit_by_id(gp.id)
        assert (
            persisted_tal is not None and persisted_tal.unit_type is AdministrativeUnitType.TALUKA
        )
        assert persisted_gp is not None and persisted_gp.parent_id == tal.id

        # Invalid parent update: gram_panchayat cannot move directly under district.
        with pytest.raises(ValidationAppError):
            await repo.upsert_unit(gp.model_copy(update={"parent_id": dist.id}))
        assert (await repo.get_unit_by_id(gp.id)).parent_id == tal.id  # type: ignore[union-attr]

    asyncio.run(_run())


def test_seed_resolves_actual_uuid_of_non_synthetic_parent_and_noop_second_run() -> None:
    units, offices = build_synthetic_nanded_seed(now=_NOW)

    async def _run() -> None:
        repo = InMemoryHierarchyRepository()
        random_real_dist_id = uuid4()
        real_district = AdministrativeUnitRecord(
            id=random_real_dist_id,
            unit_code="dist-nanded",
            name="Official Nanded District",
            unit_type=AdministrativeUnitType.DISTRICT,
            parent_id=None,
            is_active=True,
            is_synthetic=False,
            source_version="official-v1",
            created_at=_NOW,
            updated_at=_NOW,
        )
        await repo.upsert_unit(real_district, preserve_non_synthetic=False)

        first = await apply_synthetic_seed_to_repo(repo, units, offices)
        assert first["units_preserved_non_synthetic"] == 1
        assert first["units_changed"] == len(units) - 1
        assert first["offices_changed"] == len(offices)

        # Genuine district must remain untouched with its original random UUID.
        saved_dist = await repo.get_unit_by_code("dist-nanded")
        assert saved_dist is not None
        assert saved_dist.id == random_real_dist_id
        assert saved_dist.name == "Official Nanded District"
        assert saved_dist.is_synthetic is False

        # Every seeded taluka and district office must point to the actual random UUID.
        talukas = await repo.list_units(unit_type=AdministrativeUnitType.TALUKA)
        assert len(talukas) == 16
        assert all(t.parent_id == random_real_dist_id for t in talukas)

        collectorate = await repo.get_office_by_code("off-dist-nanded-collectorate")
        assert collectorate is not None
        assert collectorate.administrative_unit_id == random_real_dist_id

        # Second seed run with later timestamps must be a pure no-op (no duplicates/updates).
        later_units, later_offices = build_synthetic_nanded_seed(now=_NOW + timedelta(hours=1))
        second = await apply_synthetic_seed_to_repo(repo, later_units, later_offices)
        assert second["units_changed"] == 0
        assert second["offices_changed"] == 0
        assert second["units_preserved_non_synthetic"] == 1
        assert (await repo.get_office_by_code("off-dist-nanded-collectorate")).updated_at == _NOW  # type: ignore[union-attr]
        assert len(await repo.list_units()) == len(units)
        assert len(await repo.list_offices()) == len(offices)

    asyncio.run(_run())


def test_office_move_rejected_when_active_assignment_falls_outside_new_subtree() -> None:
    async def _run() -> None:
        repo = InMemoryHierarchyRepository()
        dist, _ = await repo.upsert_unit(_make_unit("dist-m", AdministrativeUnitType.DISTRICT))
        tal_a, _ = await repo.upsert_unit(
            _make_unit("tal-ma", AdministrativeUnitType.TALUKA, parent_id=dist.id)
        )
        tal_b, _ = await repo.upsert_unit(
            _make_unit("tal-mb", AdministrativeUnitType.TALUKA, parent_id=dist.id)
        )
        gp_a, _ = await repo.upsert_unit(
            _make_unit("gp-ma", AdministrativeUnitType.GRAM_PANCHAYAT, parent_id=tal_a.id)
        )
        office, _ = await repo.upsert_office(
            _make_office("off-mv", OfficeType.BDO_OFFICE, tal_a.id)
        )
        await repo.create_user_assignment(
            _make_assignment(
                "SUP-MV-1",
                CanonicalRole.LOCAL_SUPERVISOR,
                office.id,
                gp_a.id,
                is_primary=True,
            )
        )

        # Moving office to sibling taluka B invalidates gp_a assignment -> must fail.
        with pytest.raises(ValidationAppError):
            await repo.upsert_office(
                office.model_copy(
                    update={
                        "administrative_unit_id": tal_b.id,
                        "updated_at": _NOW + timedelta(minutes=5),
                    }
                )
            )
        assert (await repo.get_office_by_id(office.id)).administrative_unit_id == tal_a.id  # type: ignore[union-attr]

        # Moving office up to district keeps gp_a inside its subtree -> allowed.
        moved, changed = await repo.upsert_office(
            office.model_copy(
                update={
                    "administrative_unit_id": dist.id,
                    "updated_at": _NOW + timedelta(minutes=10),
                }
            )
        )
        assert changed is True
        assert moved.administrative_unit_id == dist.id

    asyncio.run(_run())


def test_noop_upsert_does_not_bump_updated_at() -> None:
    async def _run() -> None:
        repo = InMemoryHierarchyRepository()
        dist, changed1 = await repo.upsert_unit(
            _make_unit("dist-np", AdministrativeUnitType.DISTRICT)
        )
        assert changed1 is True
        same, changed2 = await repo.upsert_unit(
            dist.model_copy(update={"updated_at": _NOW + timedelta(days=1)})
        )
        assert changed2 is False
        assert same.updated_at == _NOW

        off, changed3 = await repo.upsert_office(
            _make_office("off-np", OfficeType.COLLECTORATE, dist.id)
        )
        assert changed3 is True
        same_off, changed4 = await repo.upsert_office(
            off.model_copy(update={"updated_at": _NOW + timedelta(days=1)})
        )
        assert changed4 is False
        assert same_off.updated_at == _NOW

    asyncio.run(_run())


def test_postgres_upsert_unit_translates_integrity_error_to_conflict_error() -> None:
    from contextlib import asynccontextmanager

    from sqlalchemy.exc import IntegrityError

    from app.infrastructure.postgres_hierarchy_repository import PostgresHierarchyRepository

    class _FakeResult:
        def mappings(self) -> _FakeResult:
            return self

        def one_or_none(self) -> None:
            return None

        def all(self) -> list[object]:
            return []

    class _FakeSession:
        async def execute(self, stmt: object) -> _FakeResult:
            if stmt.__class__.__name__ == "Insert":
                raise IntegrityError("INSERT", {}, Exception("duplicate key"))
            return _FakeResult()

    class _FakeDb:
        @asynccontextmanager
        async def session_scope(self):
            yield _FakeSession(), True

    async def _run() -> None:
        repo = PostgresHierarchyRepository(_FakeDb())  # type: ignore[arg-type]
        with pytest.raises(ConflictError):
            await repo.upsert_unit(_make_unit("dist-dup", AdministrativeUnitType.DISTRICT))

    asyncio.run(_run())
