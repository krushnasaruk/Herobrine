"""Repository protocol for administrative hierarchy, offices, and user assignments."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.models.hierarchy import (
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    UserAssignmentRecord,
)


class HierarchyRepository(Protocol):
    """Persistence contract for administrative units, offices, and user assignments."""

    async def get_unit_by_id(self, unit_id: UUID) -> AdministrativeUnitRecord | None: ...

    async def get_unit_by_code(self, unit_code: str) -> AdministrativeUnitRecord | None: ...

    async def list_units(
        self,
        *,
        unit_type: AdministrativeUnitType | None = None,
        parent_id: UUID | None = None,
        active_only: bool = False,
    ) -> tuple[AdministrativeUnitRecord, ...]: ...

    async def upsert_unit(
        self,
        unit: AdministrativeUnitRecord,
        *,
        preserve_non_synthetic: bool = True,
    ) -> tuple[AdministrativeUnitRecord, bool]:
        """Insert or update an administrative unit. Returns (record, changed)."""
        ...

    async def is_unit_or_descendant(
        self,
        *,
        ancestor_unit_id: UUID,
        candidate_unit_id: UUID,
    ) -> bool:
        """Return True when candidate_unit_id equals ancestor_unit_id or descends from it."""
        ...

    async def get_office_by_id(self, office_id: UUID) -> OfficeRecord | None: ...

    async def get_office_by_code(self, office_code: str) -> OfficeRecord | None: ...

    async def list_offices(
        self,
        *,
        administrative_unit_id: UUID | None = None,
        active_only: bool = False,
    ) -> tuple[OfficeRecord, ...]: ...

    async def upsert_office(
        self,
        office: OfficeRecord,
        *,
        preserve_non_synthetic: bool = True,
    ) -> tuple[OfficeRecord, bool]:
        """Insert or update an office. Returns (record, changed)."""
        ...

    async def create_user_assignment(
        self, assignment: UserAssignmentRecord
    ) -> UserAssignmentRecord: ...

    async def get_user_assignment(self, assignment_id: UUID) -> UserAssignmentRecord | None: ...

    async def deactivate_user_assignment(
        self,
        assignment_id: UUID,
        *,
        updated_at: datetime,
        effective_to: datetime | None = None,
    ) -> UserAssignmentRecord | None: ...

    async def list_user_assignments(
        self,
        *,
        user_actor_id: str | None = None,
        office_id: UUID | None = None,
        active_only: bool = True,
    ) -> tuple[UserAssignmentRecord, ...]: ...
