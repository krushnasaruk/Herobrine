"""Create, reset and end staff accounts. Each level looks after the level below it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import update

from app.core.errors import AuthorizationError, ConflictError, NotFoundError, ValidationAppError
from app.core.security import ActorContext
from app.database.engine import DatabaseManager
from app.database.tables import complaints_table
from app.infrastructure.postgres_staff_accounts import PostgresStaffAccounts
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.hierarchy import HierarchyRepository
from app.interfaces.master_data import MasterDataRepository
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
    ActorReach,
    HierarchicalAuthorizationService,
    closest_office,
    roles_managed_by,
)
from app.services.firebase_identity import FirebaseIdentity

_SOURCE = "staff-accounts"
_GP = AdministrativeUnitType.GRAM_PANCHAYAT
_TOWN = AdministrativeUnitType.URBAN_LOCAL_BODY


@dataclass(frozen=True, slots=True)
class NewArea:
    """A gram panchayat or municipal body that is not stored yet."""

    kind: Literal["gram_panchayat", "urban_local_body"]
    name: str
    parent_unit_id: UUID
    name_mr: str | None = None


async def release_open_cases(
    db: DatabaseManager,
    audit: AuditSink,
    *,
    officer_id: str,
    actor_id: str,
    now: datetime,
    reason: str,
    request_id: str | None = None,
) -> int:
    """Put the open cases of someone who left back into the list without an officer."""
    async with db.session_scope() as (session, _):
        released = (
            await session.scalars(
                update(complaints_table)
                .where(
                    complaints_table.c.assigned_officer_id == officer_id,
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
        await audit.record(
            AuditEntry(
                complaint_id=complaint_id,
                actor_type=ActorType.USER,
                actor_id=actor_id,
                action="case_released_posting_ended",
                timestamp=now,
                reason=reason,
                request_id=request_id,
                metadata={"previous_officer_id": officer_id},
            )
        )
    return len(released)


class StaffAccountService:
    """The rules for staff accounts on top of the stored postings and areas."""

    def __init__(
        self,
        db: DatabaseManager,
        hierarchy: HierarchyRepository,
        master_data: MasterDataRepository,
        auth: HierarchicalAuthorizationService,
        audit: AuditSink,
        clock: Clock,
        firebase: FirebaseIdentity,
        *,
        reserved_username: str | None,
    ) -> None:
        self._db = db
        self._hierarchy = hierarchy
        self._master_data = master_data
        self._auth = auth
        self._audit = audit
        self._clock = clock
        self._firebase = firebase
        self._reserved = reserved_username
        self._accounts = PostgresStaffAccounts(db)

    async def overview(self, actor: ActorContext) -> dict[str, Any]:
        """What the caller can create, where, and the accounts they look after."""
        roles = roles_managed_by(actor.canonical_role)
        async with self._db.read_session():
            reach = await self._auth.load_reach(actor)
            units, offices = await self._places()
            accounts = await self._accounts.list_accounts(roles)
            posts = await self._latest_posts()
        areas = []
        for unit in units.values():
            allowed = [
                role
                for role in roles
                if unit.is_active
                and self._auth.manages(actor, role, unit.id, reach)
                and closest_office(role, unit.id, units, offices.values()) is not None
            ]
            if allowed:
                areas.append(
                    {
                        "unit_id": unit.id,
                        "name": unit.name,
                        "unit_type": unit.unit_type,
                        "parent_id": unit.parent_id,
                        "roles": allowed,
                    }
                )
        people = []
        for account in accounts:
            post = posts.get(account["username"])
            if not self._looks_after(actor, account, post, reach):
                continue
            place = units.get(post.jurisdiction_unit_id) if post is not None else None
            people.append({**account, "area": place.name if place is not None else None})
        return {
            "roles": roles,
            "areas": sorted(areas, key=lambda area: area["name"]),
            "parents": [
                {"unit_id": u.id, "name": u.name, "unit_type": u.unit_type, "adds": kind}
                for u in sorted(units.values(), key=lambda unit: unit.name)
                for kind in (_GP, _TOWN)
                if u.is_active and self._may_add_area(actor, kind, u, reach)
            ],
            "accounts": people,
        }

    async def create(
        self,
        actor: ActorContext,
        *,
        role: CanonicalRole,
        display_name: str,
        username: str,
        password: str,
        area: UUID | NewArea,
        department_code: str | None,
        request_id: str | None,
    ) -> None:
        """Save the account and its posting together, and the area when it is new."""
        if role not in roles_managed_by(actor.canonical_role):
            raise AuthorizationError("You can add staff only one level below you.")
        if username == self._reserved:
            raise ConflictError("This username is taken. Choose another.", code="username_taken")
        officer = role is CanonicalRole.LOCAL_OFFICER
        department = department_code.strip().lower() if department_code else None
        if officer != (department is not None):
            raise ValidationAppError(
                "Choose the officer's department."
                if officer
                else "Only a local officer belongs to one department.",
                code="department_required" if officer else "department_not_used",
            )
        if department is not None:
            found = await self._master_data.get_department(department, active_only=True)
            if found is None:
                raise NotFoundError("This department does not exist.", code="department_not_found")
        now = self._clock.now_utc()
        async with self._db.transaction():
            reach = await self._auth.load_reach(actor)
            if isinstance(area, NewArea):
                unit_id = await self._area(actor, area, role, reach, now, request_id)
                # Load again: the first reach does not know the new area.
                reach = await self._auth.load_reach(actor)
            else:
                unit_id = area
            if not self._auth.manages(actor, role, unit_id, reach):
                raise AuthorizationError("This area is not yours.", code="area_not_yours")
            units, offices = await self._places()
            office = closest_office(role, unit_id, units, offices.values())
            if office is None:
                raise ValidationAppError(
                    "This level cannot look after this area.", code="area_not_possible"
                )
            saved = await self._accounts.create(
                username=username,
                display_name=display_name,
                role=role,
                created_by=actor.actor_id,
                department_code=department,
                now=now,
            )
            if not saved:
                raise ConflictError(
                    "This username is taken. Choose another.", code="username_taken"
                )
            await self._auth.provision_assignment(
                actor,
                user_actor_id=username,
                canonical_role=role,
                office_id=office.id,
                jurisdiction_unit_id=unit_id,
                designation=display_name,
                reason="Posted with a new staff account.",
                audit_sink=self._audit,
                request_id=request_id,
            )
            await self._record(actor, "staff_account_created", username, role, now, request_id)
            # Last, so that a refusal above leaves nothing at Firebase.
            await self._firebase.set_staff_password(username, password)

    async def reset_password(
        self, actor: ActorContext, *, username: str, password: str, request_id: str | None
    ) -> None:
        """Give a temporary password. The person must choose their own at the next sign-in."""
        now = self._clock.now_utc()
        async with self._db.transaction():
            role, _ = await self._managed(actor, username)
            if not await self._accounts.set_must_change(username, must_change=True, now=now):
                raise ConflictError("This account is deactivated.", code="account_inactive")
            await self._record(actor, "staff_password_reset", username, role, now, request_id)
            await self._firebase.set_staff_password(username, password)

    async def deactivate(
        self, actor: ActorContext, *, username: str, request_id: str | None
    ) -> None:
        """End the account and its postings, and give the open cases back."""
        now = self._clock.now_utc()
        async with self._db.transaction():
            role, posts = await self._managed(actor, username)
            if not await self._accounts.deactivate(username, now=now):
                raise ConflictError("This account is deactivated.", code="account_inactive")
            for post in posts:
                await self._auth.revoke_assignment(
                    actor,
                    assignment_id=post.id,
                    reason="The staff account was deactivated.",
                    audit_sink=self._audit,
                    request_id=request_id,
                )
            await release_open_cases(
                self._db,
                self._audit,
                officer_id=username,
                actor_id=actor.actor_id,
                now=now,
                reason="The staff account was deactivated.",
                request_id=request_id,
            )
            await self._record(actor, "staff_account_deactivated", username, role, now, request_id)

    async def _places(
        self,
    ) -> tuple[dict[UUID, AdministrativeUnitRecord], dict[UUID, OfficeRecord]]:
        return (
            {unit.id: unit for unit in await self._hierarchy.list_units(active_only=False)},
            {office.id: office for office in await self._hierarchy.list_offices(active_only=True)},
        )

    async def _latest_posts(self) -> dict[str, UserAssignmentRecord]:
        """The current posting of each person, or the last one."""
        latest: dict[str, UserAssignmentRecord] = {}
        for post in await self._hierarchy.list_user_assignments(active_only=False):
            known = latest.get(post.user_actor_id)
            if known is None or (post.is_active, post.created_at) > (
                known.is_active,
                known.created_at,
            ):
                latest[post.user_actor_id] = post
        return latest

    def _looks_after(
        self,
        actor: ActorContext,
        account: Mapping[Any, Any],
        post: UserAssignmentRecord | None,
        reach: ActorReach,
    ) -> bool:
        if actor.canonical_role is CanonicalRole.SYSTEM_ADMIN:
            return True
        return post is not None and self._auth.manages(
            actor, CanonicalRole(account["canonical_role"]), post.jurisdiction_unit_id, reach
        )

    async def _managed(
        self, actor: ActorContext, username: str
    ) -> tuple[CanonicalRole, list[UserAssignmentRecord]]:
        """The role and active postings of an account the caller looks after."""
        roles = roles_managed_by(actor.canonical_role)
        accounts = await self._accounts.list_accounts(roles, username=username)
        posts = await self._hierarchy.list_user_assignments(
            user_actor_id=username, active_only=False
        )
        latest = max(posts, key=lambda post: (post.is_active, post.created_at), default=None)
        reach = await self._auth.load_reach(actor)
        if not accounts or not self._looks_after(actor, accounts[0], latest, reach):
            # The same answer for "not yours" and "does not exist".
            raise NotFoundError("No such account below you.", code="staff_account_not_found")
        return (
            CanonicalRole(accounts[0]["canonical_role"]),
            [post for post in posts if post.is_active],
        )

    def _may_add_area(
        self,
        actor: ActorContext,
        kind: AdministrativeUnitType,
        parent: AdministrativeUnitRecord,
        reach: ActorReach,
    ) -> bool:
        if kind is _TOWN:
            return (
                actor.canonical_role is CanonicalRole.SYSTEM_ADMIN
                and parent.unit_type is AdministrativeUnitType.DISTRICT
            )
        return parent.unit_type is AdministrativeUnitType.TALUKA and self._auth.manages(
            actor, CanonicalRole.LOCAL_OFFICER, parent.id, reach
        )

    async def _area(
        self,
        actor: ActorContext,
        area: NewArea,
        role: CanonicalRole,
        reach: ActorReach,
        now: datetime,
        request_id: str | None,
    ) -> UUID:
        """Find the named area below the parent, or store it."""
        kind = AdministrativeUnitType(area.kind)
        parent = await self._hierarchy.get_unit_by_id(area.parent_unit_id)
        if (
            parent is None
            or not parent.is_active
            or not self._may_add_area(actor, kind, parent, reach)
        ):
            raise AuthorizationError("You cannot add a place here.", code="area_not_yours")
        if kind is _GP and role is not CanonicalRole.LOCAL_OFFICER:
            raise ValidationAppError(
                "This level cannot look after this area.", code="area_not_possible"
            )
        name = " ".join(area.name.split())
        for unit in await self._hierarchy.list_units(parent_id=parent.id, active_only=True):
            same_kind = unit.unit_type is kind or (
                kind is _GP and unit.unit_type is AdministrativeUnitType.VILLAGE
            )
            if same_kind and unit.name.casefold() == name.casefold():
                return unit.id
        unit_id = uuid4()
        spelling = " ".join((area.name_mr or "").split())
        code = f"{'gp' if kind is _GP else 'ulb'}-{unit_id.hex[:12]}"
        await self._hierarchy.upsert_unit(
            AdministrativeUnitRecord(
                id=unit_id,
                unit_code=code,
                name=name,
                unit_type=kind,
                parent_id=parent.id,
                source_version=_SOURCE,
                metadata={"aliases": [spelling]} if spelling else {},
                created_at=now,
                updated_at=now,
            )
        )
        if kind is _TOWN:
            await self._hierarchy.upsert_office(
                OfficeRecord(
                    id=uuid4(),
                    office_code=f"off-{code}",
                    office_name=f"{name} head office",
                    office_type=OfficeType.ULB_HQ,
                    administrative_unit_id=unit_id,
                    source_version=_SOURCE,
                    created_at=now,
                    updated_at=now,
                )
            )
        await self._audit.record(
            AuditEntry(
                actor_type=ActorType.USER,
                actor_id=actor.actor_id,
                action="administrative_unit_added",
                timestamp=now,
                reason=f"{name} was not in the list.",
                request_id=request_id,
                metadata={"unit_code": code, "name": name, "parent": parent.unit_code},
            )
        )
        return unit_id

    async def _record(
        self,
        actor: ActorContext,
        action: str,
        username: str,
        role: CanonicalRole,
        now: datetime,
        request_id: str | None,
    ) -> None:
        await self._audit.record(
            AuditEntry(
                actor_type=ActorType.USER,
                actor_id=actor.actor_id,
                action=action,
                timestamp=now,
                request_id=request_id,
                metadata={"username": username, "canonical_role": role.value},
            )
        )
