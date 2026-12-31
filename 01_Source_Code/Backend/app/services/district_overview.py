"""What a supervisor, an authority head and the collector see of the levels below them.

Everything is read from the live tables. Scope comes from the caller's active assignments, so an
authority head of the Zilla Parishad sees rural areas and one of a town council sees that town.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    DateTime,
    and_,
    case,
    cast,
    false,
    func,
    literal,
    or_,
    select,
    true,
    update,
)

from app.core.errors import AuthorizationError, ConflictError, NotFoundError
from app.core.security import ActorContext
from app.database.engine import DatabaseManager
from app.database.tables import (
    complaint_communications_table,
    complaint_escalations_table,
    complaint_resolution_reviews_table,
    complaint_runtime_policies_table,
    complaints_table,
    department_officers_table,
    departments_table,
    offices_table,
    policy_decisions_table,
    user_assignments_table,
)
from app.infrastructure.postgres_repositories import routed_department_expression
from app.interfaces.clock import Clock
from app.interfaces.hierarchy import HierarchyRepository
from app.models.enums import CanonicalRole
from app.models.hierarchy import AdministrativeUnitRecord, AdministrativeUnitType, OfficeType
from app.services.area_inference import infer_area
from app.services.authorization_service import (
    _RURAL_UNIT_TYPES,
    _URBAN_UNIT_TYPES,
    HierarchicalAuthorizationService,
    ResolvedScope,
)

_c = complaints_table
_events = complaint_escalations_table
_reviews = complaint_resolution_reviews_table
_AREA_TYPES = {AdministrativeUnitType.TALUKA, AdministrativeUnitType.URBAN_LOCAL_BODY}
_CLOSED = ("resolved", "closed")
_ATTENTION_LIMIT = 50
_WORK = ("open", "late", "raised", "check")
AREA_UNKNOWN = "Area not named"
_SENSITIVE_OVERSIGHT_REDACTED = (
    "[Sensitive grievance narrative redacted in oversight view — inspect via authorized "
    "supervisor or officer workspace.]"
)

# The order a case travels in, from the village office to the collector.
_CHAIN: tuple[tuple[str, CanonicalRole, tuple[OfficeType, ...]], ...] = (
    (
        "Local officer",
        CanonicalRole.LOCAL_OFFICER,
        (OfficeType.GRAM_PANCHAYAT_OFFICE, OfficeType.MUNICIPAL_DEPT_OFFICE),
    ),
    (
        "Local supervisor",
        CanonicalRole.LOCAL_SUPERVISOR,
        (OfficeType.BDO_OFFICE, OfficeType.MUNICIPAL_ZONE_OFFICE),
    ),
    (
        "Authority head",
        CanonicalRole.AUTHORITY_HEAD,
        (OfficeType.ZILLA_PARISHAD, OfficeType.ULB_HQ),
    ),
    ("Collector", CanonicalRole.COLLECTOR, (OfficeType.COLLECTORATE,)),
)


_DESK_ROLES = {
    CanonicalRole.LOCAL_SUPERVISOR,
    CanonicalRole.AUTHORITY_HEAD,
    CanonicalRole.COLLECTOR,
}
_RURAL_OFFICES = {
    OfficeType.ZILLA_PARISHAD,
    OfficeType.BDO_OFFICE,
    OfficeType.GRAM_PANCHAYAT_OFFICE,
}
_BELOW: dict[CanonicalRole, tuple[CanonicalRole, ...]] = {
    CanonicalRole.LOCAL_SUPERVISOR: (CanonicalRole.LOCAL_OFFICER,),
    CanonicalRole.AUTHORITY_HEAD: (CanonicalRole.LOCAL_SUPERVISOR, CanonicalRole.LOCAL_OFFICER),
    CanonicalRole.COLLECTOR: (
        CanonicalRole.AUTHORITY_HEAD,
        CanonicalRole.LOCAL_SUPERVISOR,
        CanonicalRole.LOCAL_OFFICER,
    ),
}
HELP_LEVEL = 3


@dataclass(frozen=True, slots=True)
class _Reach:
    """The complaints one caller may see."""

    condition: ColumnElement[bool]
    title: str


def _latest(column: ColumnElement[Any]) -> ColumnElement[Any]:
    return (
        select(column)
        .where(_events.c.complaint_id == _c.c.complaint_id)
        .order_by(_events.c.sequence.desc())
        .limit(1)
        .correlate(_c)
        .scalar_subquery()
    )


def _due() -> ColumnElement[Any]:
    """The current deadline: of the escalation step, else of the rules, else of the category."""
    policies, decisions = complaint_runtime_policies_table, policy_decisions_table
    rules_due = (
        select(cast(policies.c.effective["due_at"].astext, DateTime(timezone=True)))
        .where(policies.c.complaint_id == _c.c.complaint_id)
        .order_by(policies.c.applied_at.desc(), policies.c.policy_version.desc())
        .limit(1)
        .correlate(_c)
        .scalar_subquery()
    )
    target_days = (
        select(decisions.c.sla_days)
        .where(decisions.c.complaint_id == _c.c.complaint_id, decisions.c.sla_days.is_not(None))
        .order_by(decisions.c.created_at.desc())
        .limit(1)
        .correlate(_c)
        .scalar_subquery()
    )
    return func.coalesce(
        _latest(_events.c.due_at),
        rules_due,
        _c.c.created_at + func.make_interval(0, 0, 0, target_days),
    )


def _sensitive() -> ColumnElement[bool]:
    decisions = policy_decisions_table
    return (
        select(decisions.c.decision_id)
        .where(
            decisions.c.complaint_id == _c.c.complaint_id,
            or_(decisions.c.sensitive, decisions.c.identity_hiding_required),
        )
        .correlate(_c)
        .exists()
    )


def _pending_supervisor_review() -> ColumnElement[bool]:
    return (
        select(_reviews.c.complaint_id)
        .where(_reviews.c.complaint_id == _c.c.complaint_id, _reviews.c.decision.is_(None))
        .correlate(_c)
        .exists()
    )


class DistrictOverview:
    """Scoped counts, the chain of command and single cases for the senior roles."""

    def __init__(
        self,
        db: DatabaseManager,
        hierarchy: HierarchyRepository,
        auth: HierarchicalAuthorizationService,
        clock: Clock,
        *,
        legacy_department_access: bool = False,
    ) -> None:
        self._db = db
        self._hierarchy = hierarchy
        self._auth = auth
        self._clock = clock
        self._legacy = legacy_department_access

    async def require_nanded_collector(self, actor: ActorContext) -> UUID:
        """Require an active Collector posting for the district shown on the map."""
        if actor.canonical_role is CanonicalRole.COLLECTOR:
            district = await self._hierarchy.get_unit_by_code("dist-nanded")
            if district is not None and district.is_active and any(
                scope.assignment_role is CanonicalRole.COLLECTOR
                and scope.jurisdiction_unit_id == district.id
                for scope in await self._auth.resolve_active_scopes(actor)
            ):
                return district.id
        raise AuthorizationError("An active Nanded Collector posting is required.")

    async def nanded_taluka_counts(
        self, actor: ActorContext
    ) -> tuple[dict[str, int], int]:
        """Count confirmed submissions using their taluka ancestors where available."""
        async with self._db.read_session():
            district_id = await self.require_nanded_collector(actor)
            units = await self._hierarchy.list_units()
            geography = _AreaNames(units)
            talukas = geography.talukas_in(district_id)
            place = case((_c.c.administrative_unit_id.is_(None), _c.c.location))
            query = (
                select(_c.c.administrative_unit_id, place, func.count())
                .where(
                    _c.c.confirmed_by_submitter.is_(True),
                    or_(
                        _c.c.administrative_unit_id.in_(talukas),
                        _c.c.administrative_unit_id.is_(None),
                    ),
                )
                .group_by(_c.c.administrative_unit_id, place)
            )
            counts: Counter[str] = Counter()
            unmapped = 0
            async with self._db.session_scope() as (session, _):
                for unit_id, location, count in await session.execute(query):
                    if unit_id is None and location:
                        if location.strip().casefold() in {"nanded", "nanded district", "नांदेड"}:
                            unmapped += count
                            continue
                        unit_id = geography.resolve_unit(None, location)
                    if unit_id in talukas:
                        code = talukas[unit_id]
                        if code is None:
                            unmapped += count
                        else:
                            counts[code] += count
            return dict(counts), unmapped

    async def _reach(
        self, actor: ActorContext, units: Sequence[AdministrativeUnitRecord]
    ) -> _Reach:
        if actor.canonical_role not in _DESK_ROLES:
            raise AuthorizationError()
        scopes = [
            scope
            for scope in await self._auth.resolve_active_scopes(actor)
            if scope.assignment_role is actor.canonical_role
        ]
        supervisor = actor.canonical_role is CanonicalRole.LOCAL_SUPERVISOR
        department = (actor.department_code or "").strip().lower()
        if supervisor and self._legacy and not await self._auth.has_posting(actor):
            # The same rule as in the workspace: without a posting, the department decides.
            return _Reach(
                routed_department_expression() == department if department else true(),
                "Your department" if department else "All departments",
            )
        if not scopes:
            raise AuthorizationError(
                "This account has no active post in the district. The level above has to add it.",
                code="no_active_assignment",
            )
        if actor.canonical_role is CanonicalRole.COLLECTOR:
            return _Reach(true(), "Whole district")
        allowed = {unit_id for scope in scopes for unit_id in _units_of(scope, units)}
        offices = offices_table
        in_office = (
            select(offices.c.id)
            .where(
                offices.c.id == _c.c.assigned_office_id,
                offices.c.administrative_unit_id.in_(allowed),
            )
            .correlate(_c)
            .exists()
        )
        names = {
            "Rural areas" if scope.office_type in _RURAL_OFFICES else "Town areas"
            for scope in scopes
        }
        if supervisor:
            by_department = [
                and_(
                    _c.c.administrative_unit_id.in_(_units_of(scope, units)),
                    routed_department_expression() == scope.office_department_code,
                )
                if scope.office_department_id is not None
                else _c.c.administrative_unit_id.in_(_units_of(scope, units))
                for scope in scopes
            ]
            return _Reach(
                or_(
                    *by_department,
                    _c.c.assigned_officer_id == actor.actor_id,
                    # The place is known only from the citizen's words, but the officer is theirs.
                    and_(
                        _c.c.administrative_unit_id.is_(None),
                        _c.c.assigned_office_id.is_(None),
                        _c.c.assigned_officer_id.in_(
                            (await self._auth.load_reach(actor)).officers
                        ),
                    ),
                ),
                " and ".join(sorted(names)),
            )
        return _Reach(
            or_(
                _c.c.administrative_unit_id.in_(allowed),
                and_(_c.c.administrative_unit_id.is_(None), in_office),
                # An escalated case must be readable by the person it was handed to.
                _c.c.assigned_officer_id == actor.actor_id,
            ),
            " and ".join(sorted(names)),
        )

    async def overview(self, actor: ActorContext) -> dict[str, Any]:
        """Counts by area and department, late cases and who is responsible at each level."""
        now = self._clock.now_utc()
        async with self._db.read_session():
            units = await self._hierarchy.list_units(active_only=False)
            reach = await self._reach(actor, units)
            level = func.coalesce(_latest(_events.c.level), 0)
            is_open = _c.c.status.notin_(_CLOSED)
            pending_review = _pending_supervisor_review()
            is_sensitive = _sensitive()
            row_set = (
                select(
                    _c.c.administrative_unit_id.label("unit_id"),
                    case((_c.c.administrative_unit_id.is_(None), _c.c.location)).label("place"),
                    routed_department_expression().label("department"),
                    level.label("level"),
                    is_open.label("open"),
                    and_(is_open, _due() <= now).label("late"),
                    and_(is_open, pending_review).label("pending_review"),
                    and_(is_open, is_sensitive).label("pending_sensitive"),
                    (_c.c.dispute_count >= 2).label("repeatedly_reopened"),
                )
                .where(reach.condition)
                .subquery()
            )
            async with self._db.session_scope() as (session, _):
                groups = (
                    (
                        await session.execute(
                            select(row_set, func.count().label("cases")).group_by(*row_set.c)
                        )
                    )
                    .mappings()
                    .all()
                )
                names = {
                    str(code).lower(): str(name)
                    for code, name in (
                        await session.execute(
                            select(
                                departments_table.c.department_code,
                                departments_table.c.department_name,
                            )
                        )
                    ).all()
                }
                attention = (
                    (
                        await session.execute(
                            self._case_columns(now)
                            .where(reach.condition, is_open, or_(level > 0, _due() <= now))
                            .order_by(level.desc(), _due(), _c.c.complaint_id)
                            .limit(_ATTENTION_LIMIT)
                        )
                    )
                    .mappings()
                    .all()
                )
                reopened_rows = (
                    (
                        await session.execute(
                            self._case_columns(now)
                            .where(
                                reach.condition,
                                is_open,
                                or_(_c.c.dispute_count >= 2, level >= 2, pending_review),
                            )
                            .order_by(
                                _c.c.dispute_count.desc(),
                                level.desc(),
                                _c.c.complaint_id,
                            )
                            .limit(_ATTENTION_LIMIT)
                        )
                    )
                    .mappings()
                    .all()
                )
            chain = await self._chain(now)
        area_of = _AreaNames(units)
        areas: defaultdict[str, Counter[str]] = defaultdict(Counter)
        departments: defaultdict[str, Counter[str]] = defaultdict(Counter)
        totals: Counter[str] = Counter()
        levels: Counter[int] = Counter()
        pending_supervisor_reviews = 0
        pending_sensitive_reviews = 0
        repeatedly_reopened_count = 0
        for group in groups:
            cases = int(group["cases"])
            if group["pending_review"]:
                pending_supervisor_reviews += cases
            if group["pending_sensitive"]:
                pending_sensitive_reviews += cases
            if group["repeatedly_reopened"]:
                repeatedly_reopened_count += cases
            tally = Counter(
                {
                    "total": cases,
                    "open": cases if group["open"] else 0,
                    "late": cases if group["late"] else 0,
                    "escalated": cases if group["open"] and group["level"] > 0 else 0,
                    "reopened": cases if group["repeatedly_reopened"] else 0,
                }
            )
            totals.update(tally)
            areas[area_of(group["unit_id"], group["place"])].update(tally)
            departments[names.get(group["department"] or "", "Not assigned")].update(tally)
            if group["open"]:
                levels[int(group["level"])] += cases
        recurring_areas = [
            {"name": name, **_counts(tally), "reopened": tally["reopened"]}
            for name, tally in sorted(
                (
                    (name, tally)
                    for name, tally in areas.items()
                    if tally["reopened"] > 0
                    or tally["escalated"] > 0
                    or tally["late"] > 0
                    or tally["total"] >= 2
                ),
                key=lambda item: (
                    -item[1]["reopened"],
                    -item[1]["escalated"],
                    -item[1]["late"],
                    -item[1]["open"],
                    item[0],
                ),
            )[:10]
        ]
        return {
            "scope": reach.title,
            "generated_at": now,
            "totals": _counts(totals),
            "levels": [{"level": step, "cases": levels[step]} for step in range(4)],
            "areas": _ranked(areas),
            "departments": _ranked(departments),
            "attention": [self._case(row, names, area_of) for row in attention],
            "chain": chain,
            "pending_supervisor_reviews": pending_supervisor_reviews,
            "pending_sensitive_reviews": pending_sensitive_reviews,
            "repeatedly_reopened_count": repeatedly_reopened_count,
            "recurring_areas": recurring_areas,
            "reopened_cases": [self._case(row, names, area_of) for row in reopened_rows],
        }

    @staticmethod
    def _needs_help() -> ColumnElement[bool]:
        """Every level missed its deadline and nobody has taken the case since."""
        return and_(
            _c.c.status.notin_(_CLOSED),
            _latest(_events.c.level) == HELP_LEVEL,
            _c.c.assigned_officer_id.is_(None),
        )

    def _help_reach(self, actor: ActorContext, reach: _Reach) -> ColumnElement[bool]:
        """A case without a known place belongs to no authority, so any authority head sees it."""
        if actor.canonical_role is not CanonicalRole.AUTHORITY_HEAD:
            return reach.condition
        return or_(
            reach.condition,
            and_(_c.c.administrative_unit_id.is_(None), _c.c.assigned_office_id.is_(None)),
        )

    async def team(self, actor: ActorContext) -> dict[str, Any]:
        """The people below the caller with their work, and the cases that came up to the caller."""
        now = self._clock.now_utc()
        async with self._db.read_session():
            units = await self._hierarchy.list_units(active_only=False)
            reach = await self._reach(actor, units)
            role = actor.canonical_role
            assert role is not None  # noqa: S101 - _reach refused every other caller
            level = func.coalesce(_latest(_events.c.level), 0)
            is_open = _c.c.status.notin_(_CLOSED)
            row_set = (
                select(
                    _c.c.assigned_officer_id.label("owner"),
                    and_(is_open, _due() <= now).label("late"),
                    (level > 0).label("raised"),
                    _pending_supervisor_review().label("check"),
                )
                .where(reach.condition, is_open)
                .subquery()
            )
            columns = self._case_columns(now)
            order = (level.desc(), _due(), _c.c.complaint_id)
            async with self._db.session_scope() as (session, _):
                groups = (
                    (
                        await session.execute(
                            select(row_set, func.count().label("cases")).group_by(*row_set.c)
                        )
                    )
                    .mappings()
                    .all()
                )
                names = {
                    str(code).lower(): str(name)
                    for code, name in (
                        await session.execute(
                            select(
                                departments_table.c.department_code,
                                departments_table.c.department_name,
                            )
                        )
                    ).all()
                }

                async def cases(*where: ColumnElement[bool]) -> list[dict[str, Any]]:
                    rows = await session.execute(
                        columns.where(*where).order_by(*order).limit(_ATTENTION_LIMIT)
                    )
                    return [self._case(row, names, area_of) for row in rows.mappings()]

                area_of = _AreaNames(units)
                mine = await cases(
                    is_open, reach.condition, level > 0, _c.c.assigned_officer_id == actor.actor_id
                )
                unassigned = await cases(
                    is_open, reach.condition, level == 0, _c.c.assigned_officer_id.is_(None)
                )
                help_queue = await cases(self._needs_help(), self._help_reach(actor, reach))
                sensitive = await cases(is_open, reach.condition, _sensitive())
                people = await self._people(session, actor, role, units, now)
        work: defaultdict[str, Counter[str]] = defaultdict(Counter)
        totals: Counter[str] = Counter()
        for group in groups:
            tally = {
                "open": group["cases"],
                **{key: group["cases"] * bool(group[key]) for key in ("late", "raised", "check")},
            }
            totals.update(tally)
            if group["owner"]:
                work[group["owner"]].update(tally)
        return {
            "role": role.value,
            "scope": reach.title,
            "totals": {key: totals[key] for key in ("open", "late", "raised", "check")},
            "people": sorted(
                (
                    {
                        **person,
                        **{key: work[person["actor_id"]][key] for key in _WORK},
                    }
                    for person in people
                ),
                key=lambda p: (-p["late"], -p["open"], not p["posted"], p["actor_id"]),
            ),
            "came_up": mine,
            "unassigned": unassigned,
            "help_queue": help_queue,
            "sensitive": sensitive,
        }

    async def _people(
        self,
        session: Any,
        actor: ActorContext,
        role: CanonicalRole,
        units: Sequence[AdministrativeUnitRecord],
        now: datetime,
    ) -> list[dict[str, Any]]:
        """Posted staff of the levels below, and department staff who have no posting yet."""
        posts, offices = user_assignments_table, offices_table
        below = _BELOW[role]
        query = (
            select(
                posts.c.user_actor_id,
                posts.c.canonical_role,
                posts.c.designation,
                posts.c.jurisdiction_unit_id,
                departments_table.c.department_code,
            )
            .join(offices, offices.c.id == posts.c.office_id)
            .outerjoin(departments_table, departments_table.c.id == offices.c.department_id)
            .where(
                posts.c.is_active,
                posts.c.effective_from <= now,
                or_(posts.c.effective_to.is_(None), posts.c.effective_to >= now),
                posts.c.canonical_role.in_([item.value for item in below]),
                posts.c.user_actor_id != actor.actor_id,
            )
            .order_by(posts.c.user_actor_id)
        )
        scopes = [
            scope
            for scope in await self._auth.resolve_active_scopes(actor)
            if scope.assignment_role is role
        ]
        own = (actor.department_code or "").strip().lower()
        if role is not CanonicalRole.COLLECTOR and scopes:
            allowed = {unit_id for scope in scopes for unit_id in _units_of(scope, units)}
            query = query.where(posts.c.jurisdiction_unit_id.in_(allowed))
        unit_names = {unit.id: unit.name for unit in units}
        found: dict[str, dict[str, Any]] = {}
        for row in (await session.execute(query)).mappings():
            code = str(row["department_code"]).lower() if row["department_code"] else None
            if role is CanonicalRole.LOCAL_SUPERVISOR and own and code and code != own:
                continue
            person = found.setdefault(
                row["user_actor_id"],
                {
                    "actor_id": row["user_actor_id"],
                    "name": row["designation"] or row["user_actor_id"],
                    "role": row["canonical_role"],
                    "department_code": code,
                    "areas": [],
                    "posted": True,
                },
            )
            area = unit_names.get(row["jurisdiction_unit_id"])
            if area and area not in person["areas"]:
                person["areas"].append(area)
        if self._legacy:
            staff = department_officers_table
            directory = select(staff).where(staff.c.is_active, staff.c.officer_id != actor.actor_id)
            if role is CanonicalRole.LOCAL_SUPERVISOR:
                directory = directory.where(staff.c.is_supervisor.is_(False))
                if own:
                    directory = directory.where(func.lower(staff.c.department_code) == own)
            ever_posted = select(posts.c.user_actor_id)
            for row in (
                await session.execute(directory.where(staff.c.officer_id.notin_(ever_posted)))
            ).mappings():
                found.setdefault(
                    row["officer_id"],
                    {
                        "actor_id": row["officer_id"],
                        "name": row["display_name"],
                        "role": (
                            CanonicalRole.LOCAL_SUPERVISOR
                            if row["is_supervisor"]
                            else CanonicalRole.LOCAL_OFFICER
                        ).value,
                        "department_code": str(row["department_code"]).lower(),
                        "areas": [],
                        "posted": False,
                    },
                )
        return list(found.values())

    async def take_from_help_queue(self, actor: ActorContext, complaint_id: str) -> None:
        """An authority head becomes responsible for a case that every level missed."""
        if actor.canonical_role is not CanonicalRole.AUTHORITY_HEAD:
            raise AuthorizationError("Only an authority head can take a case from this queue.")
        now = self._clock.now_utc()
        async with self._db.transaction():
            units = await self._hierarchy.list_units(active_only=False)
            reach = await self._reach(actor, units)
            async with self._db.session_scope() as (session, _):
                visible = await session.scalar(
                    select(_c.c.complaint_id)
                    .where(_c.c.complaint_id == complaint_id, self._help_reach(actor, reach))
                    .with_for_update()
                )
                if visible is None:
                    raise NotFoundError("Complaint not found in your area.")
                waiting = await session.scalar(
                    select(_c.c.complaint_id).where(
                        _c.c.complaint_id == complaint_id, self._needs_help()
                    )
                )
                if waiting is None:
                    raise ConflictError(
                        "This case is not waiting in the human-help queue.", code="not_in_queue"
                    )
                await session.execute(
                    update(_c)
                    .where(_c.c.complaint_id == complaint_id)
                    .values(
                        assigned_officer_id=actor.actor_id,
                        assigned_at=now,
                        updated_at=now,
                        version=_c.c.version + 1,
                    )
                )

    async def case(self, actor: ActorContext, complaint_id: str) -> dict[str, Any]:
        """One case with its escalation steps and the instructions given so far."""
        now = self._clock.now_utc()
        async with self._db.read_session():
            units = await self._hierarchy.list_units(active_only=False)
            reach = await self._reach(actor, units)
            async with self._db.session_scope() as (session, _):
                row = (
                    (
                        await session.execute(
                            self._case_columns(now)
                            .add_columns(
                                _c.c.description, _c.c.created_at, _c.c.urgency, _c.c.channel
                            )
                            .where(
                                _c.c.complaint_id == complaint_id,
                                or_(
                                    reach.condition,
                                    and_(self._needs_help(), self._help_reach(actor, reach)),
                                ),
                            )
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                if row is None:
                    # The same answer for "not yours" and "does not exist".
                    raise NotFoundError("Complaint not found in your area.")
                if actor.canonical_role is CanonicalRole.COLLECTOR:
                    has_oversight_trigger = (
                        int(row["level"] or 0) > 0
                        or bool(row["late"])
                        or int(row["dispute_count"] or 0) >= 2
                        or (bool(row["sensitive"]) and str(row["status"]) not in _CLOSED)
                    )
                    if not has_oversight_trigger:
                        raise AuthorizationError(
                            "District collector individual case access is limited to escalated, "
                            "overdue, repeatedly reopened, or pending sensitive cases.",
                            code="collector_oversight_scope_only",
                        )
                steps = (
                    (
                        await session.execute(
                            select(
                                _events.c.level,
                                _events.c.trigger_reason,
                                _events.c.previous_owner,
                                _events.c.owner_id,
                                _events.c.due_at,
                                _events.c.created_at,
                            )
                            .where(_events.c.complaint_id == complaint_id)
                            .order_by(_events.c.sequence)
                        )
                    )
                    .mappings()
                    .all()
                )
                notes = complaint_communications_table
                instructions = (
                    (
                        await session.execute(
                            select(
                                notes.c.author_actor_id,
                                notes.c.body,
                                notes.c.created_at,
                                notes.c.metadata["kind"].astext.label("kind"),
                                notes.c.metadata["decision"].astext.label("decision"),
                            )
                            .where(
                                notes.c.complaint_id == complaint_id,
                                notes.c.metadata["kind"].astext.in_(
                                    ["senior_instruction", "collector_sign_off"]
                                ),
                            )
                            .order_by(notes.c.created_at)
                        )
                    )
                    .mappings()
                    .all()
                )
                names = {
                    str(code).lower(): str(name)
                    for code, name in (
                        await session.execute(
                            select(
                                departments_table.c.department_code,
                                departments_table.c.department_name,
                            )
                        )
                    ).all()
                }
        return {
            **self._case(row, names, _AreaNames(units)),
            "description": (
                _SENSITIVE_OVERSIGHT_REDACTED
                if bool(row["sensitive"])
                else row["description"]
            ),
            "created_at": row["created_at"],
            "urgency": row["urgency"],
            "channel": row["channel"],
            "steps": [dict(step) for step in steps],
            "instructions": [dict(n) for n in instructions if n["kind"] == "senior_instruction"],
            "sign_offs": [dict(n) for n in instructions if n["kind"] == "collector_sign_off"],
        }

    @staticmethod
    def _case_columns(now: datetime) -> Any:
        due = _due()
        return select(
            _c.c.complaint_id,
            _c.c.category_label,
            _c.c.status,
            _c.c.location,
            _c.c.administrative_unit_id,
            _c.c.assigned_officer_id,
            routed_department_expression().label("department"),
            func.coalesce(_latest(_events.c.level), 0).label("level"),
            due.label("due_at"),
            func.coalesce(and_(_c.c.status.notin_(_CLOSED), due <= literal(now)), false()).label(
                "late"
            ),
            _sensitive().label("sensitive"),
            _c.c.dispute_count,
            _pending_supervisor_review().label("pending_supervisor_review"),
        )

    @staticmethod
    def _case(
        row: Mapping[Any, Any], names: Mapping[str, str], area_of: _AreaNames
    ) -> dict[str, Any]:
        return {
            "complaint_id": row["complaint_id"],
            "category_label": row["category_label"],
            "status": row["status"],
            "area": area_of(row["administrative_unit_id"], row["location"]),
            "department_code": row["department"],
            "department_name": names.get(row["department"] or "", "Not assigned"),
            "owner_id": row["assigned_officer_id"],
            "level": row["level"],
            "due_at": row["due_at"],
            "late": row["late"],
            "sensitive": row["sensitive"],
            "dispute_count": int(row["dispute_count"] or 0),
            "pending_supervisor_review": bool(row["pending_supervisor_review"]),
        }

    async def _chain(self, now: datetime) -> list[dict[str, Any]]:
        offices, posts = offices_table, user_assignments_table
        async with self._db.session_scope() as (session, _):
            office_counts = dict(
                (
                    await session.execute(
                        select(offices.c.office_type, func.count())
                        .where(offices.c.is_active)
                        .group_by(offices.c.office_type)
                    )
                )
                .tuples()
                .all()
            )
            people = dict(
                (
                    await session.execute(
                        select(
                            posts.c.canonical_role, func.count(func.distinct(posts.c.user_actor_id))
                        )
                        .where(
                            posts.c.is_active,
                            posts.c.effective_from <= now,
                            or_(posts.c.effective_to.is_(None), posts.c.effective_to >= now),
                        )
                        .group_by(posts.c.canonical_role)
                    )
                )
                .tuples()
                .all()
            )
        return [
            {
                "title": title,
                "role": role.value,
                "offices": sum(office_counts.get(kind.value, 0) for kind in kinds),
                "people": people.get(role.value, 0),
            }
            for title, role, kinds in _CHAIN
        ]


def _units_of(scope: ResolvedScope, units: Sequence[AdministrativeUnitRecord]) -> set[UUID]:
    """Units below the scope that belong to its side, rural or urban."""
    children: defaultdict[UUID | None, list[AdministrativeUnitRecord]] = defaultdict(list)
    for unit in units:
        children[unit.parent_id].append(unit)
    kinds = (
        _RURAL_UNIT_TYPES if scope.office_type in _RURAL_OFFICES else _URBAN_UNIT_TYPES
    )
    found = {unit.id for unit in units if unit.id == scope.jurisdiction_unit_id}
    waiting = list(found)
    while waiting:
        for child in children[waiting.pop()]:
            if child.id not in found:
                found.add(child.id)
                waiting.append(child.id)
    return {unit.id for unit in units if unit.id in found and unit.unit_type in kinds}


class _AreaNames:
    """Names the taluka or town of a unit, or of the place a citizen typed."""

    def __init__(self, units: Sequence[AdministrativeUnitRecord]) -> None:
        self._units = units
        self._by_id = {unit.id: unit for unit in units}
        self._typed: dict[str, UUID | None] = {}

    def resolve_unit(self, unit_id: UUID | None, place: str | None) -> UUID | None:
        if unit_id is None and place:
            if place not in self._typed:
                area = infer_area(place, self._units)
                self._typed[place] = area.unit.id if area is not None else None
            return self._typed[place]
        return unit_id

    def _ancestors(self, unit_id: UUID | None) -> Iterator[AdministrativeUnitRecord]:
        seen: set[UUID] = set()
        while unit_id is not None and unit_id not in seen:
            seen.add(unit_id)
            unit = self._by_id.get(unit_id)
            if unit is None:
                break
            yield unit
            unit_id = unit.parent_id

    def talukas_in(self, district_id: UUID) -> dict[UUID, str | None]:
        """Map the units in one district to their taluka codes."""
        result: dict[UUID, str | None] = {}
        for unit in self._units:
            taluka = None
            for ancestor in self._ancestors(unit.id):
                if ancestor.unit_type is AdministrativeUnitType.TALUKA:
                    taluka = ancestor.unit_code
                if ancestor.id == district_id:
                    result[unit.id] = taluka
                    break
        return result

    def __call__(self, unit_id: UUID | None, place: str | None) -> str:
        for unit in self._ancestors(self.resolve_unit(unit_id, place)):
            if unit.unit_type in _AREA_TYPES:
                return unit.name
        return AREA_UNKNOWN


def _counts(tally: Counter[str]) -> dict[str, int]:
    return {key: tally[key] for key in ("total", "open", "late", "escalated")}


def _ranked(groups: Mapping[str, Counter[str]]) -> list[dict[str, Any]]:
    return sorted(
        ({"name": name, **_counts(tally)} for name, tally in groups.items()),
        key=lambda row: (-row["late"], -row["open"], row["name"]),
    )
