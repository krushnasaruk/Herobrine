"""Deterministic jurisdiction-to-office routing service (PR3 Stage 2).

Resolves an active administrative office from a verified administrative unit and
optional department code without crossing rural/urban boundaries or assigning
individual officers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from sqlalchemy import func, select

from app.core.errors import ValidationAppError
from app.core.photos import place_label
from app.core.security import ActorContext
from app.database.tables import complaints_table, department_officers_table
from app.interfaces.clock import Clock
from app.interfaces.hierarchy import HierarchyRepository
from app.interfaces.master_data import MasterDataRepository
from app.models.enums import CanonicalRole
from app.models.hierarchy import AdministrativeUnitRecord, AdministrativeUnitType, OfficeType
from app.services.area_inference import infer_area
from app.services.authorization_service import (
    ComplaintAccessAction,
    HierarchicalAuthorizationService,
)

if TYPE_CHECKING:
    from app.database.engine import DatabaseManager

ResolutionStatus = Literal["exact", "parent_fallback", "unresolved"]

_RURAL_UNIT_TYPES: frozenset[AdministrativeUnitType] = frozenset(
    {
        AdministrativeUnitType.TALUKA,
        AdministrativeUnitType.GRAM_PANCHAYAT,
        AdministrativeUnitType.VILLAGE,
    }
)

_URBAN_UNIT_TYPES: frozenset[AdministrativeUnitType] = frozenset(
    {
        AdministrativeUnitType.URBAN_LOCAL_BODY,
        AdministrativeUnitType.MUNICIPAL_ZONE,
        AdministrativeUnitType.WARD,
    }
)

_RURAL_OFFICE_TYPES: frozenset[OfficeType] = frozenset(
    {
        OfficeType.GRAM_PANCHAYAT_OFFICE,
        OfficeType.BDO_OFFICE,
        OfficeType.ZILLA_PARISHAD,
    }
)

_URBAN_OFFICE_TYPES: frozenset[OfficeType] = frozenset(
    {
        OfficeType.MUNICIPAL_DEPT_OFFICE,
        OfficeType.MUNICIPAL_ZONE_OFFICE,
        OfficeType.ULB_HQ,
    }
)

_DISTRICT_OFFICE_TYPES: frozenset[OfficeType] = frozenset(
    {
        OfficeType.ZILLA_PARISHAD,
        OfficeType.COLLECTORATE,
    }
)


@dataclass(frozen=True, slots=True)
class OfficeResolutionResult:
    """Immutable outcome of deterministic office resolution."""

    office_id: UUID | None
    office_code: str | None
    resolved_unit_id: UUID | None
    department_code: str | None
    resolution_status: ResolutionStatus
    reason: str


@dataclass(frozen=True, slots=True)
class OfficerResolutionResult:
    """Immutable outcome of jurisdiction- and workload-aware local officer assignment."""

    officer_id: str | None
    routing_status: Literal["assigned", "awaiting_officer"]
    reason: str


def _normalize_taluka_name(raw_name: str) -> str:
    cleaned = raw_name.strip()
    if cleaned.lower().endswith(" taluka"):
        return cleaned[: -len(" taluka")].strip()
    return cleaned


def _allowed_office_types_for_boundary(
    start_type: AdministrativeUnitType,
) -> frozenset[OfficeType]:
    if start_type in _RURAL_UNIT_TYPES:
        return _RURAL_OFFICE_TYPES
    if start_type in _URBAN_UNIT_TYPES:
        return _URBAN_OFFICE_TYPES
    return _DISTRICT_OFFICE_TYPES


class JurisdictionRoutingService:
    """Deterministic office resolver backed by HierarchyRepository and MasterDataRepository."""

    def __init__(
        self,
        *,
        hierarchy_repo: HierarchyRepository,
        master_data_repo: MasterDataRepository | None = None,
        authorization_service: HierarchicalAuthorizationService | None = None,
        db_manager: DatabaseManager | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._hierarchy = hierarchy_repo
        self._master_data = master_data_repo
        self._auth = authorization_service
        self._db = db_manager
        self._clock = clock

    async def validate_active_unit(self, administrative_unit_id: UUID) -> AdministrativeUnitRecord:
        """Return the active administrative unit or raise ValidationAppError."""
        unit = await self._hierarchy.get_unit_by_id(administrative_unit_id)
        if unit is None or not unit.is_active:
            raise ValidationAppError(
                f"Administrative unit '{administrative_unit_id}' does not exist or is inactive.",
                code="invalid_administrative_unit",
            )
        return unit

    async def infer_unit(self, location: str) -> UUID | None:
        """Return the one stored area the citizen's text names. It never proves jurisdiction."""
        area = infer_area(location, await self._hierarchy.list_units(active_only=True))
        return area.unit.id if area is not None else None

    async def place_for_officer(self, unit_id: UUID | None, location: str) -> UUID | None:
        """Where to look for an officer: the chosen area, or a place inside it that the text names.

        The result only finds who is responsible. It is never stored as confirmed.
        """
        named = await self.infer_unit(location)
        if unit_id is None or named is None:
            return unit_id or named
        cursor = await self._hierarchy.get_unit_by_id(named)
        while cursor is not None and cursor.id != unit_id:
            cursor = (
                await self._hierarchy.get_unit_by_id(cursor.parent_id) if cursor.parent_id else None
            )
        return named if cursor is not None else unit_id

    async def names_no_area(self, location: str) -> bool:
        """Say whether the text names no stored area. Never true while no talukas are stored."""
        units = await self._hierarchy.list_units(active_only=True)
        return (
            any(unit.unit_type is AdministrativeUnitType.TALUKA for unit in units)
            and infer_area(location, units) is None
        )

    async def area_label(self, unit_id: UUID | None, location: str) -> str | None:
        """Name the chosen area, or the one the text names, such as "Tamsa, Hadgaon, Nanded"."""
        place_id = await self.place_for_officer(unit_id, location)
        unit = await self._hierarchy.get_unit_by_id(place_id) if place_id is not None else None
        if unit is None:
            return None
        _, taluka = await self.extract_policy_geography(unit.id)
        return place_label(unit.name, taluka)

    async def infer_taluka(self, location: str) -> str | None:
        """Return the taluka the text names, for the policy's local rules."""
        _, taluka = await self.extract_policy_geography(await self.infer_unit(location))
        return taluka

    async def extract_policy_geography(
        self,
        administrative_unit_id: UUID | None,
    ) -> tuple[str | None, str | None]:
        """Return (jurisdiction, taluka) derived from a verified administrative unit chain."""
        if administrative_unit_id is None:
            return None, None
        jurisdiction: str | None = None
        taluka: str | None = None
        visited: set[UUID] = set()
        cursor_id: UUID | None = administrative_unit_id
        while cursor_id is not None and cursor_id not in visited:
            visited.add(cursor_id)
            unit = await self._hierarchy.get_unit_by_id(cursor_id)
            if unit is None:
                break
            if unit.unit_type is AdministrativeUnitType.TALUKA and taluka is None:
                taluka = _normalize_taluka_name(unit.name)
            elif unit.unit_type is AdministrativeUnitType.DISTRICT and jurisdiction is None:
                jurisdiction = unit.name.strip()
            cursor_id = unit.parent_id
        return jurisdiction, taluka

    async def resolve_office(
        self,
        *,
        administrative_unit_id: UUID | None,
        department_code: str | None = None,
    ) -> OfficeResolutionResult:
        """Resolve the closest eligible active office without crossing rural/urban boundaries."""
        norm_dept = (
            department_code.strip().lower()
            if department_code and department_code.strip()
            else None
        )
        if administrative_unit_id is None:
            return OfficeResolutionResult(
                office_id=None,
                office_code=None,
                resolved_unit_id=None,
                department_code=norm_dept,
                resolution_status="unresolved",
                reason="No administrative_unit_id was supplied.",
            )

        start_unit = await self._hierarchy.get_unit_by_id(administrative_unit_id)
        if start_unit is None or not start_unit.is_active:
            return OfficeResolutionResult(
                office_id=None,
                office_code=None,
                resolved_unit_id=None,
                department_code=norm_dept,
                resolution_status="unresolved",
                reason="Administrative unit does not exist or is inactive.",
            )

        target_dept_id: UUID | None = None
        if norm_dept is not None:
            if self._master_data is None:
                return OfficeResolutionResult(
                    office_id=None,
                    office_code=None,
                    resolved_unit_id=None,
                    department_code=norm_dept,
                    resolution_status="unresolved",
                    reason=(
                        f"Department '{norm_dept}' cannot be resolved without master-data "
                        "repository."
                    ),
                )
            dept = await self._master_data.get_department(norm_dept, active_only=True)
            if dept is None:
                return OfficeResolutionResult(
                    office_id=None,
                    office_code=None,
                    resolved_unit_id=None,
                    department_code=norm_dept,
                    resolution_status="unresolved",
                    reason=f"Department '{norm_dept}' does not exist or is inactive.",
                )
            target_dept_id = dept.id

        allowed_office_types = _allowed_office_types_for_boundary(start_unit.unit_type)
        is_urban_boundary = start_unit.unit_type in _URBAN_UNIT_TYPES

        visited: set[UUID] = set()
        cursor: AdministrativeUnitRecord | None = start_unit
        while cursor is not None and cursor.id not in visited:
            visited.add(cursor.id)
            if cursor.is_active:
                offices = await self._hierarchy.list_offices(
                    administrative_unit_id=cursor.id,
                    active_only=True,
                )
                eligible = [
                    o
                    for o in offices
                    if o.is_active and o.office_type in allowed_office_types
                ]
                exact_dept_matches = (
                    sorted(
                        (o for o in eligible if o.department_id == target_dept_id),
                        key=lambda o: o.office_code,
                    )
                    if target_dept_id is not None
                    else []
                )
                general_matches = sorted(
                    (o for o in eligible if o.department_id is None),
                    key=lambda o: o.office_code,
                )

                chosen = (
                    exact_dept_matches[0]
                    if exact_dept_matches
                    else (general_matches[0] if general_matches else None)
                )
                if chosen is not None:
                    status: ResolutionStatus = (
                        "exact" if cursor.id == start_unit.id else "parent_fallback"
                    )
                    match_kind = "department match" if exact_dept_matches else "general office"
                    return OfficeResolutionResult(
                        office_id=chosen.id,
                        office_code=chosen.office_code,
                        resolved_unit_id=cursor.id,
                        department_code=norm_dept,
                        resolution_status=status,
                        reason=(
                            f"Resolved {status} {match_kind} '{chosen.office_code}' "
                            f"at unit '{cursor.unit_code}'."
                        ),
                    )

            # Urban requests must never escalate above urban_local_body into district rural HQ.
            if is_urban_boundary and cursor.unit_type is AdministrativeUnitType.URBAN_LOCAL_BODY:
                break
            if cursor.parent_id is None:
                break
            cursor = await self._hierarchy.get_unit_by_id(cursor.parent_id)

        return OfficeResolutionResult(
            office_id=None,
            office_code=None,
            resolved_unit_id=None,
            department_code=norm_dept,
            resolution_status="unresolved",
            reason=(
                f"No eligible active office found for unit '{start_unit.unit_code}' "
                "within its administrative boundary."
            ),
        )

    async def resolve_officer(
        self,
        *,
        administrative_unit_id: UUID | None,
        assigned_office_id: UUID | None,
        department_code: str | None,
        sensitive: bool = False,
    ) -> OfficerResolutionResult:
        """Select the lowest-workload active Local Officer within the verified jurisdiction."""
        if sensitive:
            return OfficerResolutionResult(
                officer_id=None,
                routing_status="awaiting_officer",
                reason=(
                    "Sensitive grievance retained in human-review queue prior to individual "
                    "officer assignment."
                ),
            )
        if administrative_unit_id is None and assigned_office_id is None:
            return OfficerResolutionResult(
                officer_id=None,
                routing_status="awaiting_officer",
                reason="No confirmed jurisdiction unit or office is attached to this complaint.",
            )
        auth = self._auth or HierarchicalAuthorizationService(
            hierarchy_repo=self._hierarchy,
            master_data_repo=self._master_data,
            clock=self._clock,
        )
        assignments = await self._hierarchy.list_user_assignments(active_only=True)
        candidate_ids = sorted(
            {
                a.user_actor_id
                for a in assignments
                if a.canonical_role is CanonicalRole.LOCAL_OFFICER
            }
        )
        eligible_ids: list[str] = []
        now = self._clock.now_utc() if self._clock is not None else None
        for actor_id in candidate_ids:
            allowed = await auth.can_access_complaint(
                ActorContext(actor_id=actor_id, role=CanonicalRole.LOCAL_OFFICER),
                action=ComplaintAccessAction.MANAGE,
                complaint_unit_id=administrative_unit_id,
                complaint_office_id=assigned_office_id,
                complaint_department_code=department_code,
                now=now,
            )
            if allowed:
                eligible_ids.append(actor_id)

        if not eligible_ids:
            return OfficerResolutionResult(
                officer_id=None,
                routing_status="awaiting_officer",
                reason=(
                    "No active local officer holding matching office and jurisdiction "
                    "assignment was found."
                ),
            )

        chosen_id: str | None = None
        if self._db is not None:
            open_statuses = (
                "awaiting_review",
                "under_review",
                "clarification_requested",
                "resolution_proposed",
                "reopened",
            )
            async with self._db.session_scope() as (session, _):
                officer_rows = (
                    (
                        await session.execute(
                            select(
                                department_officers_table.c.officer_id,
                                department_officers_table.c.department_code,
                                department_officers_table.c.is_active,
                                department_officers_table.c.is_available,
                                department_officers_table.c.max_active_workload,
                            ).where(department_officers_table.c.officer_id.in_(eligible_ids))
                        )
                    )
                    .mappings()
                    .all()
                )
                profile_by_id = {str(r["officer_id"]): r for r in officer_rows}
                counts = dict(
                    (
                        await session.execute(
                            select(
                                complaints_table.c.assigned_officer_id,
                                func.count(),
                            )
                            .where(
                                complaints_table.c.assigned_officer_id.in_(eligible_ids),
                                complaints_table.c.status.in_(open_statuses),
                            )
                            .group_by(complaints_table.c.assigned_officer_id)
                        )
                    )
                    .tuples()
                    .all()
                )
            wanted = (department_code or "").strip().lower()
            ranked: list[tuple[int, str]] = []
            for oid in eligible_ids:
                prof = profile_by_id.get(oid)
                if prof is not None and (not prof["is_active"] or not prof["is_available"]):
                    continue
                if prof is not None and prof["department_code"].lower() != wanted:
                    continue
                cap = int(prof["max_active_workload"]) if prof is not None else 25
                open_load = int(counts.get(oid, 0))
                if open_load >= cap:
                    continue
                ranked.append((open_load, oid))
            ranked.sort(key=lambda pair: (pair[0], pair[1]))
            chosen_id = ranked[0][1] if ranked else None
            if chosen_id is None:
                return OfficerResolutionResult(
                    officer_id=None,
                    routing_status="awaiting_officer",
                    reason=(
                        "No local officer of this area and department is available with free "
                        "capacity."
                    ),
                )
        else:
            chosen_id = eligible_ids[0]

        return OfficerResolutionResult(
            officer_id=chosen_id,
            routing_status="assigned",
            reason=f"Assigned to lowest-workload eligible Local Officer '{chosen_id}'.",
        )
