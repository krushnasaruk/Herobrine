"""Centralized hierarchical authorization service (PR3 Stage 1 foundation).

Enforces server-side RBAC, per-assignment jurisdiction-subtree isolation,
office/department UUID-to-code scoping, and explicit legacy complaint access rules.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from app.core.errors import AuthorizationError, NotFoundError, ValidationAppError
from app.core.security import ActorContext
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.hierarchy import HierarchyRepository
from app.interfaces.master_data import MasterDataRepository
from app.models.audit import AuditEntry
from app.models.enums import ActorType, CanonicalRole, Role
from app.models.hierarchy import (
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    OfficeType,
    UserAssignmentRecord,
)


class ComplaintAccessAction(StrEnum):
    """Explicit action classification keeping scope checks distinct from mutations."""

    # Look only. Weaker than READ, which some changes accept: it never allows a change.
    VIEW = "view"
    READ = "read"
    MANAGE = "manage"
    SIGN_OFF_SENSITIVE = "sign_off_sensitive"


# Role-level sensitive sign-off capability (jurisdiction must STILL be checked separately).
# SYSTEM_ADMIN manages platform configuration and access, never grievance decisions.
SENSITIVE_SIGN_OFF_ROLES: frozenset[CanonicalRole] = frozenset(
    {
        CanonicalRole.LOCAL_SUPERVISOR,
        CanonicalRole.AUTHORITY_HEAD,
        CanonicalRole.COLLECTOR,
    }
)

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

_ALLOWED_ROLE_OFFICE_UNIT_PAIRS: dict[
    CanonicalRole, frozenset[tuple[OfficeType, AdministrativeUnitType]]
] = {
    CanonicalRole.COLLECTOR: frozenset(
        {(OfficeType.COLLECTORATE, AdministrativeUnitType.DISTRICT)}
    ),
    CanonicalRole.AUTHORITY_HEAD: frozenset(
        {
            (OfficeType.ZILLA_PARISHAD, AdministrativeUnitType.DISTRICT),
            (OfficeType.ULB_HQ, AdministrativeUnitType.URBAN_LOCAL_BODY),
        }
    ),
    CanonicalRole.LOCAL_SUPERVISOR: frozenset(
        {
            (OfficeType.BDO_OFFICE, AdministrativeUnitType.TALUKA),
            (OfficeType.MUNICIPAL_ZONE_OFFICE, AdministrativeUnitType.MUNICIPAL_ZONE),
            (OfficeType.ULB_HQ, AdministrativeUnitType.MUNICIPAL_ZONE),
        }
    ),
    CanonicalRole.LOCAL_OFFICER: frozenset(
        {
            (OfficeType.GRAM_PANCHAYAT_OFFICE, AdministrativeUnitType.GRAM_PANCHAYAT),
            (OfficeType.GRAM_PANCHAYAT_OFFICE, AdministrativeUnitType.VILLAGE),
            (OfficeType.MUNICIPAL_DEPT_OFFICE, AdministrativeUnitType.WARD),
            (OfficeType.MUNICIPAL_DEPT_OFFICE, AdministrativeUnitType.MUNICIPAL_ZONE),
            (OfficeType.MUNICIPAL_DEPT_OFFICE, AdministrativeUnitType.URBAN_LOCAL_BODY),
            # Most places have no office of their own, so officers also work from the one above.
            (OfficeType.BDO_OFFICE, AdministrativeUnitType.GRAM_PANCHAYAT),
            (OfficeType.BDO_OFFICE, AdministrativeUnitType.VILLAGE),
            (OfficeType.MUNICIPAL_ZONE_OFFICE, AdministrativeUnitType.MUNICIPAL_ZONE),
            (OfficeType.MUNICIPAL_ZONE_OFFICE, AdministrativeUnitType.WARD),
            (OfficeType.ULB_HQ, AdministrativeUnitType.URBAN_LOCAL_BODY),
            (OfficeType.ULB_HQ, AdministrativeUnitType.MUNICIPAL_ZONE),
            (OfficeType.ULB_HQ, AdministrativeUnitType.WARD),
        }
    ),
}

# Whose accounts and postings each level looks after. The administrator looks after everyone's.
_NEXT_LEVEL: dict[CanonicalRole, CanonicalRole] = {
    CanonicalRole.COLLECTOR: CanonicalRole.AUTHORITY_HEAD,
    CanonicalRole.AUTHORITY_HEAD: CanonicalRole.LOCAL_SUPERVISOR,
    CanonicalRole.LOCAL_SUPERVISOR: CanonicalRole.LOCAL_OFFICER,
}


def roles_managed_by(role: CanonicalRole | None) -> tuple[CanonicalRole, ...]:
    """The staff roles whose accounts this role may create, highest first."""
    if role is CanonicalRole.SYSTEM_ADMIN:
        return (CanonicalRole.COLLECTOR, *_NEXT_LEVEL.values())
    below = _NEXT_LEVEL.get(role) if role is not None else None
    return (below,) if below is not None else ()


def closest_office(
    role: CanonicalRole,
    unit_id: UUID,
    units: Mapping[UUID, AdministrativeUnitRecord],
    offices: Collection[OfficeRecord],
) -> OfficeRecord | None:
    """The office a person of this role works from when they look after this area."""
    target = units.get(unit_id)
    unit = target
    while target is not None and unit is not None:
        here = [
            office
            for office in offices
            if office.administrative_unit_id == unit.id
            and office.is_active
            and office.department_id is None
            and _is_role_office_unit_consistent(
                role=role, office_type=office.office_type, unit_type=target.unit_type
            )
        ]
        if here:
            return min(here, key=lambda office: office.office_code)
        unit = units.get(unit.parent_id) if unit.parent_id is not None else None
    return None


@dataclass(frozen=True, slots=True)
class ResolvedScope:
    """Single immutable, validated active assignment scope.

    Never pool assignment roles separately from their office or jurisdiction unit.
    """

    assignment_id: UUID
    assignment_role: CanonicalRole
    office_id: UUID
    office_type: OfficeType
    office_administrative_unit_id: UUID
    office_department_id: UUID | None
    office_department_code: str | None
    jurisdiction_unit_id: UUID
    jurisdiction_unit_type: AdministrativeUnitType


@dataclass(frozen=True, slots=True)
class ActorReach:
    """An actor's postings with the areas and offices, read once and used for one request."""

    scopes: tuple[ResolvedScope, ...] = ()
    units: Mapping[UUID, AdministrativeUnitRecord] = field(default_factory=dict)
    offices: Mapping[UUID, OfficeRecord] = field(default_factory=dict)
    # For a supervisor: the local officers posted in their area.
    officers: frozenset[str] = frozenset()


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _is_role_office_unit_consistent(
    *,
    role: CanonicalRole,
    office_type: OfficeType,
    unit_type: AdministrativeUnitType,
) -> bool:
    allowed_pairs = _ALLOWED_ROLE_OFFICE_UNIT_PAIRS.get(role)
    if not allowed_pairs:
        return False
    return (office_type, unit_type) in allowed_pairs


def _is_within(
    units: Mapping[UUID, AdministrativeUnitRecord], ancestor_id: UUID, candidate_id: UUID
) -> bool:
    """True when the candidate is the ancestor itself or lies below it."""
    seen: set[UUID] = set()
    cursor: UUID | None = candidate_id
    while cursor is not None and cursor not in seen:
        unit = units.get(cursor)
        if unit is None:
            return False
        if cursor == ancestor_id:
            return True
        seen.add(cursor)
        cursor = unit.parent_id
    return False


class HierarchicalAuthorizationService:
    """Centralized, fail-closed authorization evaluator backed by HierarchyRepository."""

    def __init__(
        self,
        *,
        hierarchy_repo: HierarchyRepository,
        master_data_repo: MasterDataRepository | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._hierarchy = hierarchy_repo
        self._master_data = master_data_repo
        self._clock = clock

    def _now_utc(self, now: datetime | None) -> datetime:
        if now is not None:
            return _ensure_utc(now)
        if self._clock is not None:
            return _ensure_utc(self._clock.now_utc())
        return datetime.now(UTC)

    @staticmethod
    def resolve_canonical_role(actor: ActorContext) -> CanonicalRole | None:
        """Return the actor's normalized canonical human role, or None for AI_SYSTEM."""
        return actor.canonical_role

    @staticmethod
    def can_perform_system_admin_action(actor: ActorContext) -> bool:
        """Only SYSTEM_ADMIN (or legacy ADMIN) may perform system-admin mutations."""
        return actor.canonical_role is CanonicalRole.SYSTEM_ADMIN

    @staticmethod
    def can_sign_off_sensitive_complaint(actor: ActorContext) -> bool:
        """Role-level sensitive sign-off capability only.

        Callers MUST still verify complaint jurisdiction scope separately.
        """
        canonical = actor.canonical_role
        return canonical in SENSITIVE_SIGN_OFF_ROLES if canonical is not None else False

    async def _load_department_code_by_id(self) -> dict[UUID, str]:
        if self._master_data is None:
            return {}
        departments = await self._master_data.list_departments(
            active_only=False,
            limit=1000,
            offset=0,
        )
        return {d.id: d.department_code.strip().lower() for d in departments}

    async def resolve_active_scopes(
        self,
        actor: ActorContext,
        *,
        now: datetime | None = None,
    ) -> tuple[ResolvedScope, ...]:
        """Resolve all valid, active, time-bounded, structurally consistent assignments."""
        return (await self.load_reach(actor, now=now)).scopes

    async def load_reach(self, actor: ActorContext, *, now: datetime | None = None) -> ActorReach:
        """Read the actor's postings once, to check many complaints in the same request."""
        canonical = self.resolve_canonical_role(actor)
        if canonical in (None, CanonicalRole.CITIZEN):
            return ActorReach()

        current_utc = self._now_utc(now)
        assignments = await self._hierarchy.list_user_assignments(
            user_actor_id=actor.actor_id,
            active_only=True,
        )
        if not assignments:
            return ActorReach()

        # Read once: a person can hold many postings, and each lookup is a network round trip.
        units = {unit.id: unit for unit in await self._hierarchy.list_units(active_only=False)}
        offices = {item.id: item for item in await self._hierarchy.list_offices(active_only=False)}
        dept_code_by_id: dict[UUID, str] | None = None
        scopes: list[ResolvedScope] = []
        for assignment in assignments:
            if not assignment.is_active:
                continue
            eff_from = _ensure_utc(assignment.effective_from)
            if eff_from > current_utc:
                continue
            if assignment.effective_to is not None and current_utc > _ensure_utc(
                assignment.effective_to
            ):
                continue

            office = offices.get(assignment.office_id)
            if office is None or not office.is_active:
                continue
            jur_unit = units.get(assignment.jurisdiction_unit_id)
            if jur_unit is None or not jur_unit.is_active:
                continue

            # Reject inconsistent role/office/unit pairings fail-closed.
            if not _is_role_office_unit_consistent(
                role=assignment.canonical_role,
                office_type=office.office_type,
                unit_type=jur_unit.unit_type,
            ):
                continue

            if not _is_within(units, office.administrative_unit_id, jur_unit.id):
                continue

            resolved_dept_code: str | None = None
            if office.department_id is not None:
                if dept_code_by_id is None:
                    dept_code_by_id = await self._load_department_code_by_id()
                resolved_dept_code = dept_code_by_id.get(office.department_id)

            scopes.append(
                ResolvedScope(
                    assignment_id=assignment.id,
                    assignment_role=assignment.canonical_role,
                    office_id=office.id,
                    office_type=office.office_type,
                    office_administrative_unit_id=office.administrative_unit_id,
                    office_department_id=office.department_id,
                    office_department_code=resolved_dept_code,
                    jurisdiction_unit_id=assignment.jurisdiction_unit_id,
                    jurisdiction_unit_type=jur_unit.unit_type,
                )
            )
        officers: frozenset[str] = frozenset()
        if canonical is CanonicalRole.LOCAL_SUPERVISOR and scopes:
            officers = frozenset(
                post.user_actor_id
                for post in await self._hierarchy.list_user_assignments(active_only=True)
                if post.canonical_role is CanonicalRole.LOCAL_OFFICER
                and any(
                    _is_within(units, scope.jurisdiction_unit_id, post.jurisdiction_unit_id)
                    for scope in scopes
                    if scope.assignment_role is canonical
                )
            )
        return ActorReach(tuple(scopes), units, offices, officers)

    async def has_posting(self, actor: ActorContext) -> bool:
        """True when an area posting is on record, even one that ended."""
        return bool(
            await self._hierarchy.list_user_assignments(
                user_actor_id=actor.actor_id, active_only=False
            )
        )

    @staticmethod
    def _department_scope_matches(
        scope: ResolvedScope,
        complaint_department_code: str | None,
    ) -> bool:
        """Check department match without comparing UUIDs directly to string codes.

        If the office is department-scoped and mapping failed (None), fail closed.
        """
        if scope.office_department_id is None:
            return True
        if scope.office_department_code is None:
            return False
        if not complaint_department_code or not complaint_department_code.strip():
            return False
        return scope.office_department_code == complaint_department_code.strip().lower()

    def _scope_allows_complaint(
        self,
        scope: ResolvedScope,
        reach: ActorReach,
        *,
        action: ComplaintAccessAction,
        complaint_unit_id: UUID | None,
        complaint_office_id: UUID | None,
        complaint_department_code: str | None,
    ) -> bool:
        is_legacy = complaint_unit_id is None and complaint_office_id is None

        if is_legacy:
            # Explicit legacy policy: only collector (READ only) with active district assignment.
            return (
                scope.assignment_role is CanonicalRole.COLLECTOR
                and scope.jurisdiction_unit_type is AdministrativeUnitType.DISTRICT
                and action is ComplaintAccessAction.READ
            )

        # If a complaint only carries assigned_office_id, derive its unit from that active office.
        target_unit_id = complaint_unit_id
        if target_unit_id is None and complaint_office_id is not None:
            complaint_office = reach.offices.get(complaint_office_id)
            if complaint_office is None or not complaint_office.is_active:
                return False
            target_unit_id = complaint_office.administrative_unit_id
        if target_unit_id is None:
            return False

        target_unit = reach.units.get(target_unit_id)
        if target_unit is None:
            return False

        if not _is_within(reach.units, scope.jurisdiction_unit_id, target_unit_id):
            return False

        role = scope.assignment_role
        if role is CanonicalRole.COLLECTOR:
            # Collector has district-wide read/oversight and sensitive sign-off capability,
            # NOT direct complaint mutation permissions.
            return action in {
                ComplaintAccessAction.READ,
                ComplaintAccessAction.SIGN_OFF_SENSITIVE,
            }

        if role is CanonicalRole.AUTHORITY_HEAD:
            if scope.office_type is OfficeType.ZILLA_PARISHAD:
                return target_unit.unit_type in _RURAL_UNIT_TYPES
            if scope.office_type is OfficeType.ULB_HQ:
                return target_unit.unit_type in _URBAN_UNIT_TYPES
            return False

        if role is CanonicalRole.LOCAL_SUPERVISOR:
            return self._department_scope_matches(scope, complaint_department_code)

        if role is CanonicalRole.LOCAL_OFFICER:
            if action is ComplaintAccessAction.SIGN_OFF_SENSITIVE:
                return False
            return self._department_scope_matches(scope, complaint_department_code)

        return False

    async def can_access_complaint(
        self,
        actor: ActorContext,
        *,
        action: ComplaintAccessAction = ComplaintAccessAction.READ,
        complaint_unit_id: UUID | None = None,
        complaint_office_id: UUID | None = None,
        complaint_department_code: str | None = None,
        now: datetime | None = None,
        reach: ActorReach | None = None,
    ) -> bool:
        """Evaluate whether actor may perform action on a complaint (fail closed)."""
        canonical = self.resolve_canonical_role(actor)
        if canonical is None or actor.role is Role.AI_SYSTEM:
            return False
        if canonical is CanonicalRole.CITIZEN:
            return False
        # System Admin is restricted to technical administration, never grievance decisions.
        if canonical is CanonicalRole.SYSTEM_ADMIN:
            return False

        reach = reach or await self.load_reach(actor, now=now)
        if not reach.scopes:
            # Unassigned staff always fail closed, regardless of actor.department_code.
            return False

        for scope in reach.scopes:
            if self._scope_allows_complaint(
                scope,
                reach,
                action=action,
                complaint_unit_id=complaint_unit_id,
                complaint_office_id=complaint_office_id,
                complaint_department_code=complaint_department_code,
            ):
                return True
        return False

    async def enforce_complaint_access(
        self,
        actor: ActorContext,
        *,
        action: ComplaintAccessAction = ComplaintAccessAction.READ,
        complaint_unit_id: UUID | None = None,
        complaint_office_id: UUID | None = None,
        complaint_department_code: str | None = None,
        now: datetime | None = None,
    ) -> None:
        """Raise AuthorizationError if actor lacks permission for the complaint action."""
        allowed = await self.can_access_complaint(
            actor,
            action=action,
            complaint_unit_id=complaint_unit_id,
            complaint_office_id=complaint_office_id,
            complaint_department_code=complaint_department_code,
            now=now,
        )
        if not allowed:
            raise AuthorizationError(
                "You do not have permission to access this complaint within your assigned "
                "jurisdiction and role."
            )

    def manages(
        self,
        actor: ActorContext,
        role: CanonicalRole,
        unit_id: UUID,
        reach: ActorReach,
    ) -> bool:
        """May the actor look after the accounts and postings of this role in this area?"""
        own = actor.canonical_role
        if role not in roles_managed_by(own):
            return False
        return own is CanonicalRole.SYSTEM_ADMIN or any(
            scope.assignment_role is own
            and self._scope_allows_complaint(
                scope,
                reach,
                action=ComplaintAccessAction.READ,
                complaint_unit_id=unit_id,
                complaint_office_id=None,
                complaint_department_code=scope.office_department_code,
            )
            for scope in reach.scopes
        )

    async def provision_assignment(
        self,
        actor: ActorContext,
        *,
        user_actor_id: str,
        canonical_role: CanonicalRole,
        office_id: UUID,
        jurisdiction_unit_id: UUID,
        designation: str | None = None,
        is_primary: bool = True,
        effective_from: datetime | None = None,
        effective_to: datetime | None = None,
        reason: str = "Staff assignment provisioned.",
        audit_sink: AuditSink | None = None,
        request_id: str | None = None,
    ) -> UserAssignmentRecord:
        """Provision an official role/office/jurisdiction assignment for a lower level."""
        if not self.can_perform_system_admin_action(actor) and not self.manages(
            actor, canonical_role, jurisdiction_unit_id, await self.load_reach(actor)
        ):
            raise AuthorizationError(
                "You can add staff only one level below you, inside your own area."
            )
        target_actor = user_actor_id.strip()
        if not target_actor:
            raise ValidationAppError("Target actor ID is required.", code="invalid_actor_id")
        if target_actor == actor.actor_id.strip():
            raise AuthorizationError(
                "Administrators cannot self-assign or elevate their own privileges."
            )
        if canonical_role in {CanonicalRole.SYSTEM_ADMIN, CanonicalRole.CITIZEN}:
            raise ValidationAppError(
                "Only operational hierarchy roles may be assigned to offices.",
                code="invalid_assignable_role",
            )
        office = await self._hierarchy.get_office_by_id(office_id)
        if office is None or not office.is_active:
            raise ValidationAppError(
                f"Office '{office_id}' does not exist or is inactive.",
                code="invalid_office",
            )
        unit = await self._hierarchy.get_unit_by_id(jurisdiction_unit_id)
        if unit is None or not unit.is_active:
            raise ValidationAppError(
                f"Jurisdiction unit '{jurisdiction_unit_id}' does not exist or is inactive.",
                code="invalid_administrative_unit",
            )
        if not _is_role_office_unit_consistent(
            role=canonical_role,
            office_type=office.office_type,
            unit_type=unit.unit_type,
        ):
            raise ValidationAppError(
                f"Role '{canonical_role.value}' is incompatible with office type "
                f"'{office.office_type.value}' and unit type '{unit.unit_type.value}'.",
                code="incompatible_role_office_unit",
            )
        now = self._now_utc(None)
        eff_from = _ensure_utc(effective_from) if effective_from is not None else now
        eff_to = _ensure_utc(effective_to) if effective_to is not None else None
        if eff_to is not None and eff_to < eff_from:
            raise ValidationAppError(
                "effective_to cannot precede effective_from.",
                code="invalid_effective_window",
            )
        record = UserAssignmentRecord(
            id=uuid4(),
            user_actor_id=target_actor,
            canonical_role=canonical_role,
            designation=designation.strip() if designation and designation.strip() else None,
            office_id=office_id,
            jurisdiction_unit_id=jurisdiction_unit_id,
            is_primary=is_primary,
            is_active=True,
            effective_from=eff_from,
            effective_to=eff_to,
            created_at=now,
            updated_at=now,
        )
        created = await self._hierarchy.create_user_assignment(record)
        if audit_sink is not None:
            await audit_sink.record(
                AuditEntry(
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="staff_assignment_provisioned",
                    timestamp=now,
                    reason=reason.strip() or "Staff assignment provisioned.",
                    request_id=request_id,
                    metadata={
                        "assignment_id": str(created.id),
                        "target_actor_id": created.user_actor_id,
                        "canonical_role": created.canonical_role.value,
                        "office_id": str(created.office_id),
                        "jurisdiction_unit_id": str(created.jurisdiction_unit_id),
                        "is_primary": created.is_primary,
                    },
                )
            )
        return created

    async def revoke_assignment(
        self,
        actor: ActorContext,
        *,
        assignment_id: UUID,
        reason: str = "Staff assignment revoked.",
        audit_sink: AuditSink | None = None,
        request_id: str | None = None,
    ) -> UserAssignmentRecord:
        """Auditably revoke an active staff assignment of a lower level."""
        existing = await self._hierarchy.get_user_assignment(assignment_id)
        if existing is None:
            raise NotFoundError(f"Assignment '{assignment_id}' was not found.")
        if not self.can_perform_system_admin_action(actor) and not self.manages(
            actor,
            existing.canonical_role,
            existing.jurisdiction_unit_id,
            await self.load_reach(actor),
        ):
            raise AuthorizationError(
                "You can end postings only one level below you, inside your own area."
            )
        if existing.user_actor_id == actor.actor_id.strip():
            raise AuthorizationError("Administrators cannot modify their own assignments.")
        now = self._now_utc(None)
        revoked = await self._hierarchy.deactivate_user_assignment(
            assignment_id,
            updated_at=now,
            effective_to=now,
        )
        if revoked is None:
            raise NotFoundError(f"Assignment '{assignment_id}' was not found.")
        if audit_sink is not None:
            await audit_sink.record(
                AuditEntry(
                    actor_type=ActorType.USER,
                    actor_id=actor.actor_id,
                    action="staff_assignment_revoked",
                    timestamp=now,
                    reason=reason.strip() or "Staff assignment revoked.",
                    request_id=request_id,
                    metadata={
                        "assignment_id": str(revoked.id),
                        "target_actor_id": revoked.user_actor_id,
                        "canonical_role": revoked.canonical_role.value,
                    },
                )
            )
        return revoked
