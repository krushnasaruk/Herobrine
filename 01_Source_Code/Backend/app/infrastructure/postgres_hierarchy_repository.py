"""Async PostgreSQL repository adapter for administrative hierarchy, offices, and assignments."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ValidationAppError
from app.database.engine import DatabaseManager
from app.database.tables import (
    administrative_units_table,
    offices_table,
    user_assignments_table,
)
from app.models.enums import CanonicalRole
from app.models.hierarchy import (
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    OfficeType,
    UserAssignmentRecord,
    validate_parent_child_relationship,
)


def _row_to_unit(row: RowMapping) -> AdministrativeUnitRecord:
    return AdministrativeUnitRecord(
        id=row["id"],
        unit_code=row["unit_code"],
        name=row["name"],
        unit_type=AdministrativeUnitType(row["unit_type"]),
        parent_id=row["parent_id"],
        is_active=row["is_active"],
        is_synthetic=row["is_synthetic"],
        source_version=row["source_version"],
        metadata=dict(row["metadata"] or {}),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_office(row: RowMapping) -> OfficeRecord:
    return OfficeRecord(
        id=row["id"],
        office_code=row["office_code"],
        office_name=row["office_name"],
        office_type=OfficeType(row["office_type"]),
        administrative_unit_id=row["administrative_unit_id"],
        department_id=row["department_id"],
        is_active=row["is_active"],
        is_synthetic=row["is_synthetic"],
        source_version=row["source_version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_assignment(row: RowMapping) -> UserAssignmentRecord:
    return UserAssignmentRecord(
        id=row["id"],
        user_actor_id=row["user_actor_id"],
        canonical_role=CanonicalRole(row["canonical_role"]),
        designation=row["designation"],
        office_id=row["office_id"],
        jurisdiction_unit_id=row["jurisdiction_unit_id"],
        is_primary=row["is_primary"],
        is_active=row["is_active"],
        effective_from=row["effective_from"],
        effective_to=row["effective_to"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class PostgresHierarchyRepository:
    """Async SQLAlchemy Core implementation of HierarchyRepository."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self._db = db_manager

    async def get_unit_by_id(self, unit_id: UUID) -> AdministrativeUnitRecord | None:
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        select(administrative_units_table).where(
                            administrative_units_table.c.id == unit_id
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _row_to_unit(row) if row is not None else None

    async def get_unit_by_code(self, unit_code: str) -> AdministrativeUnitRecord | None:
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        select(administrative_units_table).where(
                            administrative_units_table.c.unit_code == unit_code.strip().lower()
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _row_to_unit(row) if row is not None else None

    async def list_units(
        self,
        *,
        unit_type: AdministrativeUnitType | None = None,
        parent_id: UUID | None = None,
        active_only: bool = False,
    ) -> tuple[AdministrativeUnitRecord, ...]:
        stmt = select(administrative_units_table)
        if unit_type is not None:
            stmt = stmt.where(administrative_units_table.c.unit_type == unit_type.value)
        if parent_id is not None:
            stmt = stmt.where(administrative_units_table.c.parent_id == parent_id)
        if active_only:
            stmt = stmt.where(administrative_units_table.c.is_active.is_(True))
        stmt = stmt.order_by(
            administrative_units_table.c.unit_type.asc(),
            administrative_units_table.c.unit_code.asc(),
        )
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(stmt)).mappings().all()
            return tuple(_row_to_unit(row) for row in rows)

    async def _validate_unit_hierarchy_in_session(
        self, session: AsyncSession, unit: AdministrativeUnitRecord
    ) -> None:
        parent_type: AdministrativeUnitType | None = None
        if unit.parent_id is not None:
            if unit.parent_id == unit.id:
                raise ValidationAppError(
                    "Administrative unit cannot be its own parent.",
                    code="invalid_hierarchy_cycle",
                )
            parent_row = (
                (
                    await session.execute(
                        select(
                            administrative_units_table.c.id,
                            administrative_units_table.c.unit_type,
                            administrative_units_table.c.parent_id,
                        ).where(administrative_units_table.c.id == unit.parent_id)
                    )
                )
                .mappings()
                .one_or_none()
            )
            if parent_row is None:
                raise ValidationAppError(
                    f"Parent administrative unit '{unit.parent_id}' does not exist.",
                    code="parent_unit_not_found",
                )
            parent_type = AdministrativeUnitType(parent_row["unit_type"])

            visited: set[UUID] = {unit.id}
            cursor: UUID | None = parent_row["id"]
            while cursor is not None:
                if cursor in visited:
                    raise ValidationAppError(
                        "Administrative hierarchy cycle detected.",
                        code="invalid_hierarchy_cycle",
                    )
                visited.add(cursor)
                node = (
                    (
                        await session.execute(
                            select(administrative_units_table.c.parent_id).where(
                                administrative_units_table.c.id == cursor
                            )
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                cursor = node["parent_id"] if node is not None else None

        try:
            validate_parent_child_relationship(
                child_type=unit.unit_type,
                parent_type=parent_type,
            )
        except ValueError as exc:
            raise ValidationAppError(str(exc), code="invalid_parent_child_unit") from exc

        child_rows = (
            (
                await session.execute(
                    select(
                        administrative_units_table.c.unit_code,
                        administrative_units_table.c.unit_type,
                    ).where(administrative_units_table.c.parent_id == unit.id)
                )
            )
            .mappings()
            .all()
        )
        for child_row in child_rows:
            child_type = AdministrativeUnitType(child_row["unit_type"])
            try:
                validate_parent_child_relationship(
                    child_type=child_type,
                    parent_type=unit.unit_type,
                )
            except ValueError as exc:
                raise ValidationAppError(
                    f"Cannot set unit '{unit.unit_code}' to type '{unit.unit_type.value}' "
                    f"because existing child '{child_row['unit_code']}' ({child_type.value}) "
                    f"would become invalid: {exc}",
                    code="invalid_child_unit_type",
                ) from exc

    @staticmethod
    def _unit_row_matches(existing: RowMapping, candidate: AdministrativeUnitRecord) -> bool:
        return (
            existing["name"] == candidate.name
            and existing["unit_type"] == candidate.unit_type.value
            and existing["parent_id"] == candidate.parent_id
            and existing["is_active"] == candidate.is_active
            and existing["is_synthetic"] == candidate.is_synthetic
            and existing["source_version"] == candidate.source_version
            and dict(existing["metadata"] or {}) == candidate.metadata
        )

    async def upsert_unit(
        self,
        unit: AdministrativeUnitRecord,
        *,
        preserve_non_synthetic: bool = True,
    ) -> tuple[AdministrativeUnitRecord, bool]:
        async with self._db.session_scope() as (session, _):
            existing = (
                (
                    await session.execute(
                        select(administrative_units_table).where(
                            administrative_units_table.c.unit_code == unit.unit_code
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if preserve_non_synthetic and not existing["is_synthetic"] and unit.is_synthetic:
                    return _row_to_unit(existing), False
                candidate = unit.model_copy(
                    update={"id": existing["id"], "created_at": existing["created_at"]}
                )
                if self._unit_row_matches(existing, candidate):
                    return _row_to_unit(existing), False
                await self._validate_unit_hierarchy_in_session(session, candidate)
                try:
                    row = (
                        (
                            await session.execute(
                                update(administrative_units_table)
                                .where(administrative_units_table.c.id == existing["id"])
                                .values(
                                    name=candidate.name,
                                    unit_type=candidate.unit_type.value,
                                    parent_id=candidate.parent_id,
                                    is_active=candidate.is_active,
                                    is_synthetic=candidate.is_synthetic,
                                    source_version=candidate.source_version,
                                    metadata=candidate.metadata,
                                    updated_at=candidate.updated_at,
                                )
                                .returning(*administrative_units_table.c)
                            )
                        )
                        .mappings()
                        .one()
                    )
                except IntegrityError as exc:
                    raise ConflictError(
                        f"Administrative unit '{candidate.unit_code}' conflicts with an existing "
                        "record or constraint.",
                        code="administrative_unit_conflict",
                    ) from exc
                return _row_to_unit(row), True

            await self._validate_unit_hierarchy_in_session(session, unit)
            try:
                row = (
                    (
                        await session.execute(
                            administrative_units_table.insert()
                            .values(
                                id=unit.id,
                                unit_code=unit.unit_code,
                                name=unit.name,
                                unit_type=unit.unit_type.value,
                                parent_id=unit.parent_id,
                                is_active=unit.is_active,
                                is_synthetic=unit.is_synthetic,
                                source_version=unit.source_version,
                                metadata=unit.metadata,
                                created_at=unit.created_at,
                                updated_at=unit.updated_at,
                            )
                            .returning(*administrative_units_table.c)
                        )
                    )
                    .mappings()
                    .one()
                )
            except IntegrityError as exc:
                raise ConflictError(
                    f"Administrative unit '{unit.unit_code}' conflicts with an existing record "
                    "or constraint.",
                    code="administrative_unit_conflict",
                ) from exc
            return _row_to_unit(row), True

    async def is_unit_or_descendant(
        self,
        *,
        ancestor_unit_id: UUID,
        candidate_unit_id: UUID,
    ) -> bool:
        async with self._db.session_scope() as (session, _):
            return await self._is_unit_or_descendant_in_session(
                session,
                ancestor_unit_id=ancestor_unit_id,
                candidate_unit_id=candidate_unit_id,
            )

    async def _is_unit_or_descendant_in_session(
        self,
        session: AsyncSession,
        *,
        ancestor_unit_id: UUID,
        candidate_unit_id: UUID,
    ) -> bool:
        visited: set[UUID] = set()
        cursor: UUID | None = candidate_unit_id
        while cursor is not None and cursor not in visited:
            visited.add(cursor)
            row = (
                (
                    await session.execute(
                        select(administrative_units_table.c.parent_id).where(
                            administrative_units_table.c.id == cursor
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return False
            if cursor == ancestor_unit_id:
                return True
            cursor = row["parent_id"]
        return False

    async def get_office_by_id(self, office_id: UUID) -> OfficeRecord | None:
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        select(offices_table).where(offices_table.c.id == office_id)
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _row_to_office(row) if row is not None else None

    async def get_office_by_code(self, office_code: str) -> OfficeRecord | None:
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        select(offices_table).where(
                            offices_table.c.office_code == office_code.strip().lower()
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _row_to_office(row) if row is not None else None

    async def list_offices(
        self,
        *,
        administrative_unit_id: UUID | None = None,
        active_only: bool = False,
    ) -> tuple[OfficeRecord, ...]:
        stmt = select(offices_table)
        if administrative_unit_id is not None:
            stmt = stmt.where(offices_table.c.administrative_unit_id == administrative_unit_id)
        if active_only:
            stmt = stmt.where(offices_table.c.is_active.is_(True))
        stmt = stmt.order_by(offices_table.c.office_type.asc(), offices_table.c.office_code.asc())
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(stmt)).mappings().all()
            return tuple(_row_to_office(row) for row in rows)

    @staticmethod
    def _office_row_matches(existing: RowMapping, candidate: OfficeRecord) -> bool:
        return bool(
            existing["office_name"] == candidate.office_name
            and existing["office_type"] == candidate.office_type.value
            and existing["administrative_unit_id"] == candidate.administrative_unit_id
            and existing["department_id"] == candidate.department_id
            and existing["is_active"] == candidate.is_active
            and existing["is_synthetic"] == candidate.is_synthetic
            and existing["source_version"] == candidate.source_version
        )

    async def upsert_office(
        self,
        office: OfficeRecord,
        *,
        preserve_non_synthetic: bool = True,
    ) -> tuple[OfficeRecord, bool]:
        async with self._db.session_scope() as (session, _):
            existing = (
                (
                    await session.execute(
                        select(offices_table).where(
                            offices_table.c.office_code == office.office_code
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if preserve_non_synthetic and not existing["is_synthetic"] and office.is_synthetic:
                    return _row_to_office(existing), False
                if self._office_row_matches(existing, office):
                    return _row_to_office(existing), False
                if office.administrative_unit_id != existing["administrative_unit_id"]:
                    active_assignments = (
                        (
                            await session.execute(
                                select(
                                    user_assignments_table.c.id,
                                    user_assignments_table.c.user_actor_id,
                                    user_assignments_table.c.jurisdiction_unit_id,
                                ).where(
                                    user_assignments_table.c.office_id == existing["id"],
                                    user_assignments_table.c.is_active.is_(True),
                                )
                            )
                        )
                        .mappings()
                        .all()
                    )
                    for row_a in active_assignments:
                        valid_scope = await self._is_unit_or_descendant_in_session(
                            session,
                            ancestor_unit_id=office.administrative_unit_id,
                            candidate_unit_id=row_a["jurisdiction_unit_id"],
                        )
                        if not valid_scope:
                            raise ValidationAppError(
                                f"Cannot move office '{existing['office_code']}' because active "
                                f"assignment '{row_a['id']}' for user '{row_a['user_actor_id']}' "
                                "would fall outside the new administrative unit subtree.",
                                code="office_move_invalidates_assignment",
                            )
                try:
                    row = (
                        (
                            await session.execute(
                                update(offices_table)
                                .where(offices_table.c.id == existing["id"])
                                .values(
                                    office_name=office.office_name,
                                    office_type=office.office_type.value,
                                    administrative_unit_id=office.administrative_unit_id,
                                    department_id=office.department_id,
                                    is_active=office.is_active,
                                    is_synthetic=office.is_synthetic,
                                    source_version=office.source_version,
                                    updated_at=office.updated_at,
                                )
                                .returning(*offices_table.c)
                            )
                        )
                        .mappings()
                        .one()
                    )
                except IntegrityError as exc:
                    raise ValidationAppError(
                        "Referenced administrative unit or department does not exist.",
                        code="office_fk_invalid",
                    ) from exc
                return _row_to_office(row), True

            try:
                row = (
                    (
                        await session.execute(
                            offices_table.insert()
                            .values(
                                id=office.id,
                                office_code=office.office_code,
                                office_name=office.office_name,
                                office_type=office.office_type.value,
                                administrative_unit_id=office.administrative_unit_id,
                                department_id=office.department_id,
                                is_active=office.is_active,
                                is_synthetic=office.is_synthetic,
                                source_version=office.source_version,
                                created_at=office.created_at,
                                updated_at=office.updated_at,
                            )
                            .returning(*offices_table.c)
                        )
                    )
                    .mappings()
                    .one()
                )
            except IntegrityError as exc:
                raise ValidationAppError(
                    "Referenced administrative unit or department does not exist.",
                    code="office_fk_invalid",
                ) from exc
            return _row_to_office(row), True

    async def create_user_assignment(
        self, assignment: UserAssignmentRecord
    ) -> UserAssignmentRecord:
        async with self._db.session_scope() as (session, _):
            office_row = (
                (
                    await session.execute(
                        select(offices_table.c.administrative_unit_id).where(
                            offices_table.c.id == assignment.office_id
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            if office_row is None:
                raise ValidationAppError(
                    f"Office '{assignment.office_id}' does not exist.",
                    code="office_not_found",
                )
            valid_scope = await self._is_unit_or_descendant_in_session(
                session,
                ancestor_unit_id=office_row["administrative_unit_id"],
                candidate_unit_id=assignment.jurisdiction_unit_id,
            )
            if not valid_scope:
                raise ValidationAppError(
                    "Assigned jurisdiction must be the office's administrative unit or one of its "
                    "descendants.",
                    code="invalid_assignment_jurisdiction",
                )
            try:
                row = (
                    (
                        await session.execute(
                            user_assignments_table.insert()
                            .values(
                                id=assignment.id,
                                user_actor_id=assignment.user_actor_id,
                                canonical_role=assignment.canonical_role.value,
                                designation=assignment.designation,
                                office_id=assignment.office_id,
                                jurisdiction_unit_id=assignment.jurisdiction_unit_id,
                                is_primary=assignment.is_primary,
                                is_active=assignment.is_active,
                                effective_from=assignment.effective_from,
                                effective_to=assignment.effective_to,
                                created_at=assignment.created_at,
                                updated_at=assignment.updated_at,
                            )
                            .returning(*user_assignments_table.c)
                        )
                    )
                    .mappings()
                    .one()
                )
            except IntegrityError as exc:
                raise ConflictError(
                    "Assignment conflicts with an existing active primary or office-role "
                    "assignment.",
                    code="assignment_conflict",
                ) from exc
            return _row_to_assignment(row)

    async def get_user_assignment(self, assignment_id: UUID) -> UserAssignmentRecord | None:
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        select(user_assignments_table).where(
                            user_assignments_table.c.id == assignment_id
                        )
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _row_to_assignment(row) if row is not None else None

    async def deactivate_user_assignment(
        self,
        assignment_id: UUID,
        *,
        updated_at: datetime,
        effective_to: datetime | None = None,
    ) -> UserAssignmentRecord | None:
        async with self._db.session_scope() as (session, _):
            row = (
                (
                    await session.execute(
                        update(user_assignments_table)
                        .where(user_assignments_table.c.id == assignment_id)
                        .values(
                            is_active=False,
                            effective_to=effective_to or updated_at,
                            updated_at=updated_at,
                        )
                        .returning(*user_assignments_table.c)
                    )
                )
                .mappings()
                .one_or_none()
            )
            return _row_to_assignment(row) if row is not None else None

    async def list_user_assignments(
        self,
        *,
        user_actor_id: str | None = None,
        office_id: UUID | None = None,
        active_only: bool = True,
    ) -> tuple[UserAssignmentRecord, ...]:
        stmt = select(user_assignments_table)
        if user_actor_id is not None:
            stmt = stmt.where(user_assignments_table.c.user_actor_id == user_actor_id.strip())
        if office_id is not None:
            stmt = stmt.where(user_assignments_table.c.office_id == office_id)
        if active_only:
            stmt = stmt.where(user_assignments_table.c.is_active.is_(True))
        stmt = stmt.order_by(
            user_assignments_table.c.is_primary.desc(),
            user_assignments_table.c.created_at.asc(),
        )
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(stmt)).mappings().all()
            return tuple(_row_to_assignment(row) for row in rows)
