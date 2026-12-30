"""Read-only administrative hierarchy lookup endpoints (PR3 Stage 2)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import update

from app.api.dependencies import (
    get_audit_sink,
    get_authorization_service,
    get_container,
    get_hierarchy_repository,
    require_canonical_roles,
)
from app.core.errors import AuthorizationError
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.database.tables import complaints_table
from app.interfaces.audit import AuditSink
from app.interfaces.hierarchy import HierarchyRepository
from app.models.audit import AuditEntry
from app.models.enums import ActorType, CanonicalRole
from app.models.hierarchy import (
    AdministrativeUnitRecord,
    AdministrativeUnitType,
    OfficeRecord,
    OfficeType,
    UserAssignmentRecord,
)
from app.services.authorization_service import (
    _RURAL_UNIT_TYPES,
    _URBAN_UNIT_TYPES,
    HierarchicalAuthorizationService,
    ResolvedScope,
)

router = APIRouter(prefix="/hierarchy", tags=["hierarchy"])


class AdministrativeUnitItemResponse(BaseModel):
    """Sanitized administrative unit node returned to authenticated clients."""

    id: UUID
    unit_code: str
    name: str
    unit_type: AdministrativeUnitType
    parent_id: UUID | None = None
    is_active: bool
    is_synthetic: bool

    @classmethod
    def from_record(cls, record: AdministrativeUnitRecord) -> AdministrativeUnitItemResponse:
        return cls(
            id=record.id,
            unit_code=record.unit_code,
            name=record.name,
            unit_type=record.unit_type,
            parent_id=record.parent_id,
            is_active=record.is_active,
            is_synthetic=record.is_synthetic,
        )


class AdministrativeUnitListResponse(BaseModel):
    """Collection of administrative units matching filter criteria."""

    items: list[AdministrativeUnitItemResponse]


class OfficeItemResponse(BaseModel):
    """Sanitized office item returned to authenticated clients."""

    id: UUID
    office_code: str
    office_name: str
    office_type: OfficeType
    administrative_unit_id: UUID
    department_id: UUID | None = None
    is_active: bool
    is_synthetic: bool

    @classmethod
    def from_record(cls, record: OfficeRecord) -> OfficeItemResponse:
        return cls(
            id=record.id,
            office_code=record.office_code,
            office_name=record.office_name,
            office_type=record.office_type,
            administrative_unit_id=record.administrative_unit_id,
            department_id=record.department_id,
            is_active=record.is_active,
            is_synthetic=record.is_synthetic,
        )


class OfficeListResponse(BaseModel):
    """Collection of offices matching filter criteria."""

    items: list[OfficeItemResponse]


@router.get("/units", response_model=AdministrativeUnitListResponse)
async def list_administrative_units(
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(
                CanonicalRole.CITIZEN,
                CanonicalRole.LOCAL_OFFICER,
                CanonicalRole.LOCAL_SUPERVISOR,
                CanonicalRole.AUTHORITY_HEAD,
                CanonicalRole.COLLECTOR,
                CanonicalRole.SYSTEM_ADMIN,
            )
        ),
    ],
    hierarchy_repo: Annotated[HierarchyRepository, Depends(get_hierarchy_repository)],
    unit_type: Annotated[AdministrativeUnitType | None, Query()] = None,
    parent_id: Annotated[UUID | None, Query()] = None,
    active_only: Annotated[bool, Query()] = True,
) -> AdministrativeUnitListResponse:
    """List administrative units for cascading rural/urban jurisdiction selection."""
    effective_active_only = True if actor.canonical_role is CanonicalRole.CITIZEN else active_only
    units = await hierarchy_repo.list_units(
        unit_type=unit_type,
        parent_id=parent_id,
        active_only=effective_active_only,
    )
    return AdministrativeUnitListResponse(
        items=[AdministrativeUnitItemResponse.from_record(u) for u in units]
    )


async def _scope_allows_office(
    scope: ResolvedScope,
    office: OfficeRecord,
    office_unit_type: AdministrativeUnitType,
    hierarchy_repo: HierarchyRepository,
) -> bool:
    """Evaluate whether a single validated assignment scope grants visibility to an office."""
    if office.id == scope.office_id:
        return True

    in_subtree = await hierarchy_repo.is_unit_or_descendant(
        ancestor_unit_id=scope.jurisdiction_unit_id,
        candidate_unit_id=office.administrative_unit_id,
    )
    if not in_subtree:
        return False

    role = scope.assignment_role
    if role is CanonicalRole.COLLECTOR:
        return scope.jurisdiction_unit_type is AdministrativeUnitType.DISTRICT

    if role is CanonicalRole.AUTHORITY_HEAD:
        if scope.office_type is OfficeType.ZILLA_PARISHAD:
            return office_unit_type in _RURAL_UNIT_TYPES
        if scope.office_type is OfficeType.ULB_HQ:
            return office_unit_type in _URBAN_UNIT_TYPES
        return False

    if role in (CanonicalRole.LOCAL_SUPERVISOR, CanonicalRole.LOCAL_OFFICER):
        if scope.office_department_id is not None:
            return office.department_id == scope.office_department_id
        return True

    return False


@router.get("/offices", response_model=OfficeListResponse)
async def list_offices(
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(
                CanonicalRole.LOCAL_OFFICER,
                CanonicalRole.LOCAL_SUPERVISOR,
                CanonicalRole.AUTHORITY_HEAD,
                CanonicalRole.COLLECTOR,
                CanonicalRole.SYSTEM_ADMIN,
            )
        ),
    ],
    hierarchy_repo: Annotated[HierarchyRepository, Depends(get_hierarchy_repository)],
    auth_service: Annotated[
        HierarchicalAuthorizationService, Depends(get_authorization_service)
    ],
    administrative_unit_id: Annotated[UUID | None, Query()] = None,
    active_only: Annotated[bool, Query()] = True,
) -> OfficeListResponse:
    """List institutional offices scoped strictly to the caller's hierarchical assignments."""
    is_admin = actor.canonical_role is CanonicalRole.SYSTEM_ADMIN
    effective_active_only = active_only if is_admin else True
    offices = await hierarchy_repo.list_offices(
        administrative_unit_id=administrative_unit_id,
        active_only=effective_active_only,
    )
    if is_admin:
        return OfficeListResponse(items=[OfficeItemResponse.from_record(o) for o in offices])

    scopes = await auth_service.resolve_active_scopes(actor)
    if not scopes:
        return OfficeListResponse(items=[])

    unit_type_cache: dict[UUID, AdministrativeUnitType | None] = {}
    visible_offices: list[OfficeRecord] = []
    for office in offices:
        unit_id = office.administrative_unit_id
        if unit_id not in unit_type_cache:
            unit = await hierarchy_repo.get_unit_by_id(unit_id)
            unit_type_cache[unit_id] = unit.unit_type if unit is not None else None
        office_unit_type = unit_type_cache[unit_id]
        if office_unit_type is None:
            continue
        for scope in scopes:
            if await _scope_allows_office(scope, office, office_unit_type, hierarchy_repo):
                visible_offices.append(office)
                break

    return OfficeListResponse(items=[OfficeItemResponse.from_record(o) for o in visible_offices])


class AssignmentItemResponse(BaseModel):
    """Sanitized staff assignment record."""

    id: UUID
    user_actor_id: str
    canonical_role: CanonicalRole
    designation: str | None = None
    office_id: UUID
    jurisdiction_unit_id: UUID
    is_primary: bool
    is_active: bool
    effective_from: datetime
    effective_to: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: UserAssignmentRecord) -> AssignmentItemResponse:
        return cls(
            id=record.id,
            user_actor_id=record.user_actor_id,
            canonical_role=record.canonical_role,
            designation=record.designation,
            office_id=record.office_id,
            jurisdiction_unit_id=record.jurisdiction_unit_id,
            is_primary=record.is_primary,
            is_active=record.is_active,
            effective_from=record.effective_from,
            effective_to=record.effective_to,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )


class AssignmentCreateRequest(BaseModel):
    """Admin request to provision a verified staff hierarchy assignment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_actor_id: str = Field(min_length=2, max_length=128)
    canonical_role: CanonicalRole
    office_id: UUID
    jurisdiction_unit_id: UUID
    designation: str | None = Field(default=None, max_length=120)
    is_primary: bool = True
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    reason: str = Field(default="Staff assignment provisioned.", min_length=3, max_length=500)


class AssignmentRevokeRequest(BaseModel):
    """Admin request to revoke an active staff assignment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(default="Staff assignment revoked.", min_length=3, max_length=500)


class ResolvedScopeItem(BaseModel):
    """Authoritative active posting resolved for the caller on the server."""

    assignment_id: UUID
    assignment_role: CanonicalRole
    office_id: UUID
    office_type: OfficeType
    office_administrative_unit_id: UUID
    office_department_code: str | None = None
    jurisdiction_unit_id: UUID
    jurisdiction_unit_type: AdministrativeUnitType


@router.get("/my-scopes", response_model=list[ResolvedScopeItem])
async def get_my_active_scopes(
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(
                CanonicalRole.LOCAL_OFFICER,
                CanonicalRole.LOCAL_SUPERVISOR,
                CanonicalRole.AUTHORITY_HEAD,
                CanonicalRole.COLLECTOR,
                CanonicalRole.SYSTEM_ADMIN,
            )
        ),
    ],
    auth_service: Annotated[
        HierarchicalAuthorizationService, Depends(get_authorization_service)
    ],
) -> list[ResolvedScopeItem]:
    """Return server-verified active hierarchy scopes for the authenticated staff caller."""
    scopes = await auth_service.resolve_active_scopes(actor)
    return [
        ResolvedScopeItem(
            assignment_id=s.assignment_id,
            assignment_role=s.assignment_role,
            office_id=s.office_id,
            office_type=s.office_type,
            office_administrative_unit_id=s.office_administrative_unit_id,
            office_department_code=s.office_department_code,
            jurisdiction_unit_id=s.jurisdiction_unit_id,
            jurisdiction_unit_type=s.jurisdiction_unit_type,
        )
        for s in scopes
    ]


@router.get("/assignments", response_model=list[AssignmentItemResponse])
async def list_staff_assignments(
    actor: Annotated[
        ActorContext,
        Depends(require_canonical_roles(CanonicalRole.SYSTEM_ADMIN)),
    ],
    hierarchy_repo: Annotated[HierarchyRepository, Depends(get_hierarchy_repository)],
    auth_service: Annotated[
        HierarchicalAuthorizationService, Depends(get_authorization_service)
    ],
    user_actor_id: Annotated[str | None, Query(max_length=128)] = None,
    office_id: Annotated[UUID | None, Query()] = None,
    active_only: Annotated[bool, Query()] = True,
) -> list[AssignmentItemResponse]:
    """List official hierarchy staff assignments (System Admin only)."""
    if not auth_service.can_perform_system_admin_action(actor):
        raise AuthorizationError()
    rows = await hierarchy_repo.list_user_assignments(
        user_actor_id=user_actor_id,
        office_id=office_id,
        active_only=active_only,
    )
    return [AssignmentItemResponse.from_record(row) for row in rows]


@router.post(
    "/assignments",
    response_model=AssignmentItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def provision_staff_assignment(
    payload: AssignmentCreateRequest,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_canonical_roles(CanonicalRole.SYSTEM_ADMIN)),
    ],
    auth_service: Annotated[
        HierarchicalAuthorizationService, Depends(get_authorization_service)
    ],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> AssignmentItemResponse:
    """Provision an official role, office, and jurisdiction assignment (System Admin only)."""
    container = get_container(request)
    async with container.transaction_manager.transaction():
        created = await auth_service.provision_assignment(
            actor,
            user_actor_id=payload.user_actor_id,
            canonical_role=payload.canonical_role,
            office_id=payload.office_id,
            jurisdiction_unit_id=payload.jurisdiction_unit_id,
            designation=payload.designation,
            is_primary=payload.is_primary,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            reason=payload.reason,
            audit_sink=audit_sink,
            request_id=request_id_var.get(),
        )
    return AssignmentItemResponse.from_record(created)


@router.post("/assignments/{assignment_id}/revoke", response_model=AssignmentItemResponse)
async def revoke_staff_assignment(
    assignment_id: UUID,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_canonical_roles(CanonicalRole.SYSTEM_ADMIN)),
    ],
    auth_service: Annotated[
        HierarchicalAuthorizationService, Depends(get_authorization_service)
    ],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    hierarchy_repo: Annotated[HierarchyRepository, Depends(get_hierarchy_repository)],
    payload: AssignmentRevokeRequest | None = None,
) -> AssignmentItemResponse:
    """Revoke an active staff assignment with full audit history (System Admin only)."""
    container = get_container(request)
    reason = payload.reason if payload is not None else "Staff assignment revoked."
    async with container.transaction_manager.transaction():
        revoked = await auth_service.revoke_assignment(
            actor,
            assignment_id=assignment_id,
            reason=reason,
            audit_sink=audit_sink,
            request_id=request_id_var.get(),
        )
        still_posted = await hierarchy_repo.list_user_assignments(
            user_actor_id=revoked.user_actor_id, active_only=True
        )
        if not still_posted and container.database_manager is not None:
            now = container.clock.now_utc()
            async with container.database_manager.session_scope() as (session, _):
                released = (
                    await session.scalars(
                        update(complaints_table)
                        .where(
                            complaints_table.c.assigned_officer_id == revoked.user_actor_id,
                            complaints_table.c.status.notin_(["resolved", "closed"]),
                        )
                        .values(
                            assigned_officer_id=None,
                            routing_status="awaiting_officer",
                            routing_failure_reason="The posting of the last officer ended.",
                            updated_at=now,
                            version=complaints_table.c.version + 1,
                        )
                        .returning(complaints_table.c.complaint_id)
                    )
                ).all()
            for complaint_id in released:
                await audit_sink.record(
                    AuditEntry(
                        complaint_id=complaint_id,
                        actor_type=ActorType.USER,
                        actor_id=actor.actor_id,
                        action="case_released_posting_ended",
                        timestamp=now,
                        reason=reason,
                        request_id=request_id_var.get(),
                        metadata={"previous_officer_id": revoked.user_actor_id},
                    )
                )
    return AssignmentItemResponse.from_record(revoked)
