"""In-memory repository adapter for administrative hierarchy, offices, and assignments."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.core.errors import ConflictError, ValidationAppError
from app.models.hierarchy import (
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    UserAssignmentRecord,
    validate_parent_child_relationship,
)


class InMemoryHierarchyRepository:
    """In-memory HierarchyRepository enforcing the same invariants as PostgreSQL."""

    def __init__(self) -> None:
        self._units_by_id: dict[UUID, AdministrativeUnitRecord] = {}
        self._unit_id_by_code: dict[str, UUID] = {}
        self._offices_by_id: dict[UUID, OfficeRecord] = {}
        self._office_id_by_code: dict[str, UUID] = {}
        self._assignments_by_id: dict[UUID, UserAssignmentRecord] = {}

    async def get_unit_by_id(self, unit_id: UUID) -> AdministrativeUnitRecord | None:
        return self._units_by_id.get(unit_id)

    async def get_unit_by_code(self, unit_code: str) -> AdministrativeUnitRecord | None:
        uid = self._unit_id_by_code.get(unit_code.strip().lower())
        return self._units_by_id.get(uid) if uid is not None else None

    async def list_units(
        self,
        *,
        unit_type: AdministrativeUnitType | None = None,
        parent_id: UUID | None = None,
        active_only: bool = False,
    ) -> tuple[AdministrativeUnitRecord, ...]:
        items = list(self._units_by_id.values())
        if unit_type is not None:
            items = [u for u in items if u.unit_type is unit_type]
        if parent_id is not None:
            items = [u for u in items if u.parent_id == parent_id]
        if active_only:
            items = [u for u in items if u.is_active]
        items.sort(key=lambda u: (u.unit_type.value, u.unit_code))
        return tuple(items)

    def _validate_unit_hierarchy(self, unit: AdministrativeUnitRecord) -> None:
        parent_type: AdministrativeUnitType | None = None
        if unit.parent_id is not None:
            if unit.parent_id == unit.id:
                raise ValidationAppError(
                    "Administrative unit cannot be its own parent.",
                    code="invalid_hierarchy_cycle",
                )
            parent = self._units_by_id.get(unit.parent_id)
            if parent is None:
                raise ValidationAppError(
                    f"Parent administrative unit '{unit.parent_id}' does not exist.",
                    code="parent_unit_not_found",
                )
            parent_type = parent.unit_type

            # Walk ancestor chain to detect multi-hop cycles.
            visited: set[UUID] = {unit.id}
            cursor: UUID | None = parent.id
            while cursor is not None:
                if cursor in visited:
                    raise ValidationAppError(
                        "Administrative hierarchy cycle detected.",
                        code="invalid_hierarchy_cycle",
                    )
                visited.add(cursor)
                node = self._units_by_id.get(cursor)
                cursor = node.parent_id if node is not None else None

        try:
            validate_parent_child_relationship(
                child_type=unit.unit_type,
                parent_type=parent_type,
            )
        except ValueError as exc:
            raise ValidationAppError(str(exc), code="invalid_parent_child_unit") from exc

        # Validate every existing direct child stays compatible with this unit's resulting type.
        for child in self._units_by_id.values():
            if child.parent_id != unit.id:
                continue
            try:
                validate_parent_child_relationship(
                    child_type=child.unit_type,
                    parent_type=unit.unit_type,
                )
            except ValueError as exc:
                raise ValidationAppError(
                    f"Cannot set unit '{unit.unit_code}' to type '{unit.unit_type.value}' "
                    f"because existing child '{child.unit_code}' ({child.unit_type.value}) "
                    f"would become invalid: {exc}",
                    code="invalid_child_unit_type",
                ) from exc

    @staticmethod
    def _unit_fields_equal(
        existing: AdministrativeUnitRecord, candidate: AdministrativeUnitRecord
    ) -> bool:
        return (
            existing.name == candidate.name
            and existing.unit_type is candidate.unit_type
            and existing.parent_id == candidate.parent_id
            and existing.is_active == candidate.is_active
            and existing.is_synthetic == candidate.is_synthetic
            and existing.source_version == candidate.source_version
            and existing.metadata == candidate.metadata
        )

    async def upsert_unit(
        self,
        unit: AdministrativeUnitRecord,
        *,
        preserve_non_synthetic: bool = True,
    ) -> tuple[AdministrativeUnitRecord, bool]:
        existing_id = self._unit_id_by_code.get(unit.unit_code)
        if existing_id is not None:
            existing = self._units_by_id[existing_id]
            if preserve_non_synthetic and not existing.is_synthetic and unit.is_synthetic:
                return existing, False
            candidate = unit.model_copy(
                update={"id": existing.id, "created_at": existing.created_at}
            )
            if self._unit_fields_equal(existing, candidate):
                return existing, False
            self._validate_unit_hierarchy(candidate)
            self._units_by_id[existing.id] = candidate
            return candidate, True

        self._validate_unit_hierarchy(unit)
        self._units_by_id[unit.id] = unit
        self._unit_id_by_code[unit.unit_code] = unit.id
        return unit, True

    async def is_unit_or_descendant(
        self,
        *,
        ancestor_unit_id: UUID,
        candidate_unit_id: UUID,
    ) -> bool:
        if ancestor_unit_id == candidate_unit_id:
            return candidate_unit_id in self._units_by_id
        visited: set[UUID] = set()
        cursor: UUID | None = candidate_unit_id
        while cursor is not None and cursor not in visited:
            visited.add(cursor)
            if cursor == ancestor_unit_id:
                return True
            node = self._units_by_id.get(cursor)
            if node is None:
                return False
            cursor = node.parent_id
        return False

    async def get_office_by_id(self, office_id: UUID) -> OfficeRecord | None:
        return self._offices_by_id.get(office_id)

    async def get_office_by_code(self, office_code: str) -> OfficeRecord | None:
        oid = self._office_id_by_code.get(office_code.strip().lower())
        return self._offices_by_id.get(oid) if oid is not None else None

    async def list_offices(
        self,
        *,
        administrative_unit_id: UUID | None = None,
        active_only: bool = False,
    ) -> tuple[OfficeRecord, ...]:
        items = list(self._offices_by_id.values())
        if administrative_unit_id is not None:
            items = [o for o in items if o.administrative_unit_id == administrative_unit_id]
        if active_only:
            items = [o for o in items if o.is_active]
        items.sort(key=lambda o: (o.office_type.value, o.office_code))
        return tuple(items)

    @staticmethod
    def _office_fields_equal(existing: OfficeRecord, candidate: OfficeRecord) -> bool:
        return (
            existing.office_name == candidate.office_name
            and existing.office_type is candidate.office_type
            and existing.administrative_unit_id == candidate.administrative_unit_id
            and existing.department_id == candidate.department_id
            and existing.is_active == candidate.is_active
            and existing.is_synthetic == candidate.is_synthetic
            and existing.source_version == candidate.source_version
        )

    async def upsert_office(
        self,
        office: OfficeRecord,
        *,
        preserve_non_synthetic: bool = True,
    ) -> tuple[OfficeRecord, bool]:
        if office.administrative_unit_id not in self._units_by_id:
            raise ValidationAppError(
                f"Administrative unit '{office.administrative_unit_id}' does not exist.",
                code="admin_unit_not_found",
            )
        existing_id = self._office_id_by_code.get(office.office_code)
        if existing_id is not None:
            existing = self._offices_by_id[existing_id]
            if preserve_non_synthetic and not existing.is_synthetic and office.is_synthetic:
                return existing, False
            candidate = office.model_copy(
                update={"id": existing.id, "created_at": existing.created_at}
            )
            if self._office_fields_equal(existing, candidate):
                return existing, False
            if candidate.administrative_unit_id != existing.administrative_unit_id:
                for assignment in self._assignments_by_id.values():
                    if not assignment.is_active or assignment.office_id != existing.id:
                        continue
                    valid_scope = await self.is_unit_or_descendant(
                        ancestor_unit_id=candidate.administrative_unit_id,
                        candidate_unit_id=assignment.jurisdiction_unit_id,
                    )
                    if not valid_scope:
                        raise ValidationAppError(
                            f"Cannot move office '{existing.office_code}' because active "
                            f"assignment '{assignment.id}' for user '{assignment.user_actor_id}' "
                            "would fall outside the new administrative unit subtree.",
                            code="office_move_invalidates_assignment",
                        )
            self._offices_by_id[existing.id] = candidate
            return candidate, True

        self._offices_by_id[office.id] = office
        self._office_id_by_code[office.office_code] = office.id
        return office, True

    async def create_user_assignment(
        self, assignment: UserAssignmentRecord
    ) -> UserAssignmentRecord:
        office = self._offices_by_id.get(assignment.office_id)
        if office is None:
            raise ValidationAppError(
                f"Office '{assignment.office_id}' does not exist.",
                code="office_not_found",
            )
        if assignment.jurisdiction_unit_id not in self._units_by_id:
            raise ValidationAppError(
                f"Jurisdiction unit '{assignment.jurisdiction_unit_id}' does not exist.",
                code="jurisdiction_unit_not_found",
            )
        valid_scope = await self.is_unit_or_descendant(
            ancestor_unit_id=office.administrative_unit_id,
            candidate_unit_id=assignment.jurisdiction_unit_id,
        )
        if not valid_scope:
            raise ValidationAppError(
                "Assigned jurisdiction must be the office's administrative unit or one of its "
                "descendants.",
                code="invalid_assignment_jurisdiction",
            )

        if assignment.is_active:
            for existing in self._assignments_by_id.values():
                if not existing.is_active:
                    continue
                if existing.user_actor_id != assignment.user_actor_id:
                    continue
                if assignment.is_primary and existing.is_primary:
                    raise ConflictError(
                        f"User '{assignment.user_actor_id}' already has an active primary "
                        "assignment.",
                        code="primary_assignment_conflict",
                    )
                if (
                    existing.office_id == assignment.office_id
                    and existing.canonical_role is assignment.canonical_role
                ):
                    raise ConflictError(
                        f"User '{assignment.user_actor_id}' already has an active assignment for "
                        f"this office and role '{assignment.canonical_role.value}'.",
                        code="duplicate_active_assignment",
                    )

        self._assignments_by_id[assignment.id] = assignment
        return assignment

    async def get_user_assignment(self, assignment_id: UUID) -> UserAssignmentRecord | None:
        return self._assignments_by_id.get(assignment_id)

    async def deactivate_user_assignment(
        self,
        assignment_id: UUID,
        *,
        updated_at: datetime,
        effective_to: datetime | None = None,
    ) -> UserAssignmentRecord | None:
        existing = self._assignments_by_id.get(assignment_id)
        if existing is None:
            return None
        updated = existing.model_copy(
            update={
                "is_active": False,
                "effective_to": effective_to or updated_at,
                "updated_at": updated_at,
            }
        )
        self._assignments_by_id[assignment_id] = updated
        return updated

    async def list_user_assignments(
        self,
        *,
        user_actor_id: str | None = None,
        office_id: UUID | None = None,
        active_only: bool = True,
    ) -> tuple[UserAssignmentRecord, ...]:
        items = list(self._assignments_by_id.values())
        if user_actor_id is not None:
            items = [a for a in items if a.user_actor_id == user_actor_id.strip()]
        if office_id is not None:
            items = [a for a in items if a.office_id == office_id]
        if active_only:
            items = [a for a in items if a.is_active]
        items.sort(key=lambda a: (not a.is_primary, a.created_at))
        return tuple(items)
