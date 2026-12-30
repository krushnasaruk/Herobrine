"""PostgreSQL storage for citizen accounts, the area feed, votes and complaint photos."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import (
    ColumnElement,
    DateTime,
    Select,
    and_,
    case,
    cast,
    delete,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import RowMapping

from app.core.security import mask_public_text
from app.database.engine import DatabaseManager
from app.database.tables import (
    administrative_units_table,
    categories_table,
    citizen_accounts_table,
    complaint_completion_photos_table,
    complaint_fix_checks_table,
    complaint_photo_flags_table,
    complaint_photos_table,
    complaint_resolution_reviews_table,
    complaint_runtime_policies_table,
    complaint_votes_table,
    complaints_table,
    departments_table,
    policy_decisions_table,
)
from app.infrastructure.postgres_repositories import routed_department_expression

MAX_FAILED_LOGINS = 5
LOGIN_LOCK = timedelta(minutes=15)

_accounts = citizen_accounts_table
_complaints = complaints_table
_votes = complaint_votes_table
_photos = complaint_photos_table
_flags = complaint_photo_flags_table
_checks = complaint_fix_checks_table
_units = administrative_units_table
_reviews = complaint_resolution_reviews_table
_policies = complaint_runtime_policies_table

_OPEN = _complaints.c.status.notin_(("resolved", "closed"))
_confirmed = _complaints.c.citizen_resolution_confirmed_at
# The reporter confirmed the latest fix and did not dispute it afterwards.
_FIXED = and_(
    ~_OPEN,
    _confirmed.is_not(None),
    _confirmed >= func.coalesce(_complaints.c.resolution_proposed_at, _confirmed),
    _confirmed >= func.coalesce(_complaints.c.last_disputed_at, _confirmed),
)
_FIXED_AT = case((_FIXED, _confirmed), else_=None)
_MIN_FIXES_FOR_USUAL = 3


def _shared() -> ColumnElement[bool]:
    """Public, checked by policy, and never marked sensitive by any decision."""
    decisions = policy_decisions_table
    own = decisions.c.complaint_id == _complaints.c.complaint_id
    return and_(
        _complaints.c.is_public,
        select(decisions.c.decision_id).where(own).exists(),
        ~select(decisions.c.decision_id)
        .where(own, or_(decisions.c.sensitive, decisions.c.identity_hiding_required))
        .exists(),
    )


def _in_area(unit_id: UUID) -> ColumnElement[bool]:
    """The unit itself and everything below it."""
    tree = select(_units.c.id).where(_units.c.id == unit_id).cte("area", recursive=True)
    tree = tree.union(select(_units.c.id).where(_units.c.parent_id == tree.c.id))
    return _complaints.c.administrative_unit_id.in_(select(tree.c.id))


def _vote_count(value: int) -> ColumnElement[int]:
    return (
        select(func.count())
        .where(_votes.c.complaint_id == _complaints.c.id, _votes.c.value == value)
        .scalar_subquery()
    )


def _flag_count() -> ColumnElement[int]:
    return select(func.count()).where(_flags.c.complaint_id == _complaints.c.id).scalar_subquery()


_UP = _vote_count(1)
_DOWN = _vote_count(-1)
_SCORE = _UP - _DOWN


def _current_checks() -> ColumnElement[bool]:
    """Answers about the latest proposed fix. Older ones were about another repair."""
    return and_(
        _checks.c.complaint_id == _complaints.c.id,
        _checks.c.answered_at >= _complaints.c.resolution_proposed_at,
    )


def _check_count(is_fixed: bool) -> ColumnElement[int]:
    return (
        select(func.count())
        .where(_current_checks(), _checks.c.is_fixed.is_(is_fixed))
        .scalar_subquery()
    )


def _ranked_columns() -> Select[Any]:
    return (
        select(
            _complaints.c.id,
            _complaints.c.complaint_id,
            _complaints.c.description,
            _complaints.c.status,
            _complaints.c.created_at,
            categories_table.c.label_en.label("category_label"),
            _units.c.name.label("area_name"),
            select(departments_table.c.department_name)
            .where(
                func.lower(departments_table.c.department_code) == routed_department_expression()
            )
            .order_by(departments_table.c.is_active.desc(), departments_table.c.id)
            .limit(1)
            .scalar_subquery()
            .label("department_name"),
            _UP.label("upvotes"),
            _DOWN.label("downvotes"),
            _SCORE.label("score"),
        )
        .join(categories_table, categories_table.c.code == _complaints.c.category_code)
        .join(_units, _units.c.id == _complaints.c.administrative_unit_id)
    )


def _login_name(phone: str | None, email: str | None) -> ColumnElement[bool]:
    return _accounts.c.phone == phone if phone is not None else _accounts.c.email == email


def _masked(row: RowMapping) -> dict[str, Any]:
    return {**row, "description": mask_public_text(row["description"])}


class PostgresCommunityRepository:
    """Accounts, votes and photos. Every neighbour query goes through _posts."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    # Accounts

    async def create_account(
        self, *, phone: str | None = None, email: str | None = None, password_hash: str
    ) -> UUID | None:
        """Return the new account ID, or None when the number or address is taken."""
        stmt = (
            pg_insert(_accounts)
            .values(id=uuid4(), phone=phone, email=email, password_hash=password_hash)
            .on_conflict_do_nothing()
            .returning(_accounts.c.id)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).scalar_one_or_none()

    async def google_account(self, google_sub: str) -> UUID | None:
        """Return the account of a Google user, made on the first visit. None when disabled."""
        stmt = (
            pg_insert(_accounts)
            .values(id=uuid4(), google_sub=google_sub)
            .on_conflict_do_nothing(index_elements=[_accounts.c.google_sub])
        )
        async with self._db.session_scope() as (session, _):
            await session.execute(stmt)
            return (
                await session.execute(
                    select(_accounts.c.id).where(
                        _accounts.c.google_sub == google_sub, _accounts.c.is_active
                    )
                )
            ).scalar_one_or_none()

    async def begin_login(
        self, *, phone: str | None = None, email: str | None = None, now: datetime
    ) -> tuple[UUID, str] | None:
        """Count the attempt before the password is checked, so parallel guesses also count.

        Returns None for an unknown, disabled or locked account.
        """
        earlier = case((_accounts.c.locked_until.is_not(None), 0), else_=_accounts.c.failed_logins)
        stmt = (
            update(_accounts)
            .where(
                _login_name(phone, email),
                _accounts.c.is_active,
                or_(_accounts.c.locked_until.is_(None), _accounts.c.locked_until <= now),
            )
            .values(
                failed_logins=earlier + 1,
                locked_until=case((earlier + 1 >= MAX_FAILED_LOGINS, now + LOGIN_LOCK), else_=None),
                updated_at=now,
            )
            .returning(_accounts.c.id, _accounts.c.password_hash)
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(stmt)).one_or_none()
        return (row.id, row.password_hash) if row is not None else None

    async def finish_login(self, account_id: UUID) -> None:
        """Clear the attempts after a correct password."""
        async with self._db.session_scope() as (session, _):
            await session.execute(
                update(_accounts)
                .where(_accounts.c.id == account_id)
                .values(failed_logins=0, locked_until=None)
            )

    async def set_password(
        self, *, phone: str | None = None, email: str | None = None, password_hash: str
    ) -> bool:
        """Replace a password and unlock the account."""
        stmt = (
            update(_accounts)
            .where(_login_name(phone, email))
            .values(
                password_hash=password_hash,
                failed_logins=0,
                locked_until=None,
                updated_at=func.now(),
            )
            .returning(_accounts.c.id)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).scalar_one_or_none() is not None

    async def get_account(self, account_id: UUID) -> RowMapping | None:
        """Load an active account with the name of its area."""
        parent = _units.alias("parent")
        stmt = (
            select(
                _accounts.c.id,
                _accounts.c.phone,
                _accounts.c.email,
                _units.c.id.label("unit_id"),
                _units.c.name,
                _units.c.unit_type,
                parent.c.name.label("parent_name"),
            )
            .outerjoin(_units, _units.c.id == _accounts.c.home_unit_id)
            .outerjoin(parent, parent.c.id == _units.c.parent_id)
            .where(_accounts.c.id == account_id, _accounts.c.is_active)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).mappings().one_or_none()

    async def set_area(self, *, account_id: UUID, unit_id: UUID) -> bool:
        """Save the area. Only an active taluka or village is accepted."""
        allowed = select(_units.c.id).where(
            _units.c.id == unit_id,
            _units.c.is_active,
            _units.c.unit_type.in_(("taluka", "village")),
        )
        stmt = (
            update(_accounts)
            .where(_accounts.c.id == account_id, allowed.exists())
            .values(home_unit_id=unit_id, updated_at=func.now())
            .returning(_accounts.c.id)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).scalar_one_or_none() is not None

    # Neighbours

    def _posts(self, *, account_id: UUID, unit_id: UUID) -> Select[Any]:
        my_vote = (
            select(_votes.c.value)
            .where(_votes.c.complaint_id == _complaints.c.id, _votes.c.citizen_id == account_id)
            .scalar_subquery()
        )
        visible_photo = (
            select(_photos.c.complaint_id)
            .where(_photos.c.complaint_id == _complaints.c.id, _photos.c.hidden_at.is_(None))
            .exists()
        )
        visible_completion = (
            select(complaint_completion_photos_table.c.complaint_id)
            .where(
                complaint_completion_photos_table.c.complaint_id == _complaints.c.id,
                complaint_completion_photos_table.c.hidden_at.is_(None),
            )
            .exists()
        )
        return (
            _ranked_columns()
            .add_columns(
                func.coalesce(my_vote, 0).label("my_vote"),
                (_complaints.c.channel_user_key == str(account_id)).label("is_own"),
                visible_photo.label("has_photo"),
                visible_completion.label("has_completion_photo"),
                _FIXED_AT.label("fixed_at"),
                _check_count(True).label("fix_yes"),
                _check_count(False).label("fix_no"),
                select(_checks.c.is_fixed)
                .where(_current_checks(), _checks.c.citizen_id == account_id)
                .scalar_subquery()
                .label("my_fix_check"),
            )
            .where(_shared(), _in_area(unit_id))
        )

    async def feed(
        self,
        *,
        account_id: UUID,
        unit_id: UUID,
        sort: Literal["new", "top", "waiting", "fixed"],
        limit: int,
        offset: int,
    ) -> Sequence[dict[str, Any]]:
        """Shared complaints of the area. "top" holds open ones with more up than down votes."""
        stmt = self._posts(account_id=account_id, unit_id=unit_id)
        if sort == "top":
            stmt = stmt.where(_OPEN, _SCORE > 0).order_by(_SCORE.desc())
        elif sort == "waiting":
            stmt = stmt.where(_OPEN)
        elif sort == "fixed":
            stmt = stmt.where(_FIXED).order_by(_FIXED_AT.desc())
        stmt = (
            stmt.order_by(_complaints.c.created_at.desc(), _complaints.c.id)
            .limit(limit)
            .offset(offset)
        )
        async with self._db.session_scope() as (session, _):
            return [_masked(row) for row in (await session.execute(stmt)).mappings()]

    async def area_summary(
        self, *, unit_id: UUID, month_start: datetime, now: datetime
    ) -> dict[str, int | None]:
        """Count the shared complaints of an area. Private ones are never part of a number."""
        week = now - timedelta(days=7)
        recent = and_(_FIXED, _confirmed >= now - timedelta(days=90))
        seconds = func.extract("epoch", _confirmed - _complaints.c.created_at)
        stmt = select(
            func.count().filter(_FIXED, _confirmed >= month_start).label("fixed_this_month"),
            func.count().filter(_OPEN).label("waiting"),
            func.count().filter(_complaints.c.created_at >= week).label("new_this_week"),
            func.count().filter(_FIXED, _confirmed >= week).label("fixed_this_week"),
            func.count().filter(recent).label("recent"),
            func.percentile_cont(0.5).within_group(seconds).filter(recent).label("middle"),
        ).where(_shared(), _in_area(unit_id))
        async with self._db.session_scope() as (session, _):
            row = dict((await session.execute(stmt)).mappings().one())
        recent_count, middle = row.pop("recent"), row.pop("middle")
        enough = recent_count >= _MIN_FIXES_FOR_USUAL
        return {**row, "usual_days": max(1, round(middle / 86_400)) if enough else None}

    async def set_fix_check(
        self, *, account_id: UUID, post_id: UUID, fixed: bool | None, now: datetime
    ) -> None:
        """Save, change or (with None) remove an answer to "Is it really fixed?"."""
        async with self._db.session_scope() as (session, _):
            if fixed is None:
                await session.execute(
                    delete(_checks).where(
                        _checks.c.complaint_id == post_id, _checks.c.citizen_id == account_id
                    )
                )
                return
            await session.execute(
                pg_insert(_checks)
                .values(
                    complaint_id=post_id, citizen_id=account_id, is_fixed=fixed, answered_at=now
                )
                .on_conflict_do_update(
                    index_elements=[_checks.c.complaint_id, _checks.c.citizen_id],
                    set_={"is_fixed": fixed, "answered_at": now},
                )
            )

    async def get_post(
        self, *, account_id: UUID, unit_id: UUID, post_id: UUID
    ) -> dict[str, Any] | None:
        """One shared complaint, only when it is in the account's area."""
        stmt = self._posts(account_id=account_id, unit_id=unit_id).where(
            _complaints.c.id == post_id
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(stmt)).mappings().one_or_none()
        return _masked(row) if row is not None else None

    async def set_vote(self, *, account_id: UUID, post_id: UUID, value: int) -> None:
        """Save, change or (with 0) remove a vote."""
        async with self._db.session_scope() as (session, _):
            if value == 0:
                await session.execute(
                    delete(_votes).where(
                        _votes.c.complaint_id == post_id, _votes.c.citizen_id == account_id
                    )
                )
                return
            await session.execute(
                pg_insert(_votes)
                .values(complaint_id=post_id, citizen_id=account_id, value=value)
                .on_conflict_do_update(
                    index_elements=[_votes.c.complaint_id, _votes.c.citizen_id],
                    set_={"value": value, "updated_at": func.now()},
                )
            )

    async def flag_photo(self, *, account_id: UUID, post_id: UUID) -> None:
        """Record one flag per account."""
        async with self._db.session_scope() as (session, _):
            await session.execute(
                pg_insert(_flags)
                .values(complaint_id=post_id, citizen_id=account_id)
                .on_conflict_do_nothing()
            )

    # Photos and complaint details

    async def attach(
        self, *, complaint_id: str, is_public: bool, photo: dict[str, Any] | None
    ) -> None:
        """Save the photo and the public marking of a complaint being created."""
        async with self._db.session_scope() as (session, _):
            row_id = (
                await session.execute(
                    update(_complaints)
                    .where(_complaints.c.complaint_id == complaint_id)
                    .values(is_public=is_public)
                    .returning(_complaints.c.id)
                )
            ).scalar_one()
            if photo is not None:
                await session.execute(pg_insert(_photos).values(complaint_id=row_id, **photo))

    async def photo(
        self, *, post_id: UUID | None = None, complaint_id: str | None = None
    ) -> RowMapping | None:
        """Read a stored JPEG with its place and area. The caller must have checked access first."""
        match = (
            _complaints.c.id == post_id
            if post_id is not None
            else _complaints.c.complaint_id == complaint_id
        )
        parent = _units.alias("parent")
        stmt = (
            select(
                _photos.c.image,
                _photos.c.latitude,
                _photos.c.longitude,
                _photos.c.accuracy_m,
                _photos.c.captured_at,
                _units.c.name.label("area_name"),
                parent.c.name.label("parent_name"),
            )
            .join(_complaints, _complaints.c.id == _photos.c.complaint_id)
            .outerjoin(_units, _units.c.id == _complaints.c.administrative_unit_id)
            .outerjoin(parent, parent.c.id == _units.c.parent_id)
            .where(match)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).mappings().one_or_none()

    async def area_names(self, complaint_id: str) -> tuple[str | None, str | None]:
        """The names of a complaint's area and of the unit above it."""
        parent = _units.alias("parent")
        stmt = (
            select(_units.c.name, parent.c.name)
            .select_from(_complaints)
            .outerjoin(_units, _units.c.id == _complaints.c.administrative_unit_id)
            .outerjoin(parent, parent.c.id == _units.c.parent_id)
            .where(_complaints.c.complaint_id == complaint_id)
        )
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(stmt)).one_or_none()
        return (row[0], row[1]) if row is not None else (None, None)

    async def field_details(self, complaint_ids: Sequence[str]) -> dict[str, RowMapping]:
        """Photo place, votes, area and waiting review of several cases, for their department."""
        stmt = (
            select(
                _complaints.c.complaint_id,
                _units.c.name.label("area_name"),
                _UP.label("upvotes"),
                _photos.c.latitude,
                _photos.c.longitude,
                select(_reviews.c.review_id)
                .where(
                    _reviews.c.complaint_id == _complaints.c.complaint_id,
                    _reviews.c.decision.is_(None),
                )
                .exists()
                .label("review_pending"),
                select(cast(_policies.c.effective["due_at"].astext, DateTime(timezone=True)))
                .where(_policies.c.complaint_id == _complaints.c.complaint_id)
                .order_by(_policies.c.applied_at.desc(), _policies.c.policy_version.desc())
                .limit(1)
                .scalar_subquery()
                .label("due_at"),
            )
            .outerjoin(_photos, _photos.c.complaint_id == _complaints.c.id)
            .outerjoin(_units, _units.c.id == _complaints.c.administrative_unit_id)
            .where(_complaints.c.complaint_id.in_(complaint_ids))
        )
        async with self._db.session_scope() as (session, _):
            rows = (await session.execute(stmt)).mappings()
            return {row["complaint_id"]: row for row in rows}

    async def completion_photo_bytes(
        self, *, post_id: UUID | None = None, complaint_id: str | None = None
    ) -> bytes | None:
        """Read a stored public completion JPEG when not hidden."""
        match = (
            _complaints.c.id == post_id
            if post_id is not None
            else _complaints.c.complaint_id == complaint_id
        )
        stmt = (
            select(complaint_completion_photos_table.c.image)
            .join(
                _complaints,
                _complaints.c.id == complaint_completion_photos_table.c.complaint_id,
            )
            .where(match, complaint_completion_photos_table.c.hidden_at.is_(None))
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).scalar_one_or_none()

    async def set_completion_photo_hidden(
        self, *, complaint_id: str, hidden: bool, actor_id: str, now: datetime
    ) -> bool:
        """Hide a completion photo from neighbours or restore it."""
        stmt = (
            update(complaint_completion_photos_table)
            .where(
                complaint_completion_photos_table.c.complaint_id
                == select(_complaints.c.id)
                .where(_complaints.c.complaint_id == complaint_id)
                .scalar_subquery()
            )
            .values(hidden_at=now if hidden else None, hidden_by=actor_id if hidden else None)
            .returning(complaint_completion_photos_table.c.complaint_id)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).scalar_one_or_none() is not None

    async def complaint_details(self, complaint_id: str) -> RowMapping | None:
        """Sharing, votes and photo details of one complaint. The caller checks access."""
        stmt = (
            select(
                _complaints.c.is_public,
                _shared().label("is_shown"),
                _UP.label("upvotes"),
                _DOWN.label("downvotes"),
                _check_count(True).label("fix_yes"),
                _check_count(False).label("fix_no"),
                _flag_count().label("flags"),
                _photos.c.latitude,
                _photos.c.longitude,
                _photos.c.accuracy_m,
                _photos.c.captured_at,
                _photos.c.received_at,
                _photos.c.hidden_at.is_not(None).label("is_hidden"),
            )
            .outerjoin(_photos, _photos.c.complaint_id == _complaints.c.id)
            .where(_complaints.c.complaint_id == complaint_id)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).mappings().one_or_none()

    # Officers

    async def staff_top(
        self, *, department_code: str | None, limit: int, offset: int
    ) -> Sequence[dict[str, Any]]:
        """Shared open complaints with support, for one department or for all."""
        stmt = (
            _ranked_columns()
            .add_columns(_flag_count().label("photo_flags"))
            .where(_shared(), _OPEN, _SCORE > 0)
            .order_by(_SCORE.desc(), _complaints.c.created_at.desc(), _complaints.c.id)
            .limit(limit)
            .offset(offset)
        )
        if department_code:
            stmt = stmt.where(routed_department_expression() == department_code.strip().lower())
        async with self._db.session_scope() as (session, _):
            return [dict(row) for row in (await session.execute(stmt)).mappings()]

    async def set_photo_hidden(
        self, *, complaint_id: str, hidden: bool, actor_id: str, now: datetime
    ) -> bool:
        """Hide a photo from neighbours or show it again."""
        stmt = (
            update(_photos)
            .where(
                _photos.c.complaint_id
                == select(_complaints.c.id)
                .where(_complaints.c.complaint_id == complaint_id)
                .scalar_subquery()
            )
            .values(hidden_at=now if hidden else None, hidden_by=actor_id if hidden else None)
            .returning(_photos.c.complaint_id)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).scalar_one_or_none() is not None
