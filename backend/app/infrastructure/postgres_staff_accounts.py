"""PostgreSQL storage for the accounts that staff sign in with."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime

from sqlalchemy import exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import RowMapping

from app.database.engine import DatabaseManager
from app.database.tables import (
    department_officers_table,
    staff_accounts_table,
    user_assignments_table,
)
from app.models.enums import CanonicalRole

_accounts = staff_accounts_table
_officers = department_officers_table
_SOURCE = "staff-accounts"


class PostgresStaffAccounts:
    """Reads and writes staff accounts. Callers check who may do what."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self._db = db_manager

    async def create(
        self,
        *,
        username: str,
        display_name: str,
        role: CanonicalRole,
        created_by: str,
        department_code: str | None,
        now: datetime,
    ) -> bool:
        """Save the account. False when the username is, or once was, somebody's staff ID."""
        posts = user_assignments_table
        async with self._db.session_scope() as (session, _):
            taken = await session.scalar(
                select(
                    or_(
                        exists().where(posts.c.user_actor_id == username),
                        exists().where(_officers.c.officer_id == username),
                    )
                )
            )
            if taken:
                return False
            made = await session.scalar(
                insert(_accounts)
                .values(
                    username=username,
                    display_name=display_name,
                    canonical_role=role.value,
                    created_by=created_by,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing()
                .returning(_accounts.c.username)
            )
            if made is None:
                return False
            if department_code is not None:
                await session.execute(
                    insert(_officers).values(
                        officer_id=username,
                        display_name=display_name,
                        department_code=department_code,
                        source_version=_SOURCE,
                    )
                )
        return True

    async def active_account(self, username: str) -> RowMapping | None:
        """What a session needs. None for an unknown or deactivated account."""
        stmt = (
            select(
                _accounts.c.username,
                _accounts.c.canonical_role,
                _accounts.c.must_change_password,
                _officers.c.department_code,
            )
            .outerjoin(_officers, _officers.c.officer_id == _accounts.c.username)
            .where(_accounts.c.username == username, _accounts.c.is_active)
        )
        async with self._db.session_scope() as (session, _):
            return (await session.execute(stmt)).mappings().one_or_none()

    async def set_must_change(self, username: str, *, must_change: bool, now: datetime) -> bool:
        """Say whether the next sign-in needs a new password. False when the account ended."""
        async with self._db.session_scope() as (session, _):
            saved = await session.scalar(
                update(_accounts)
                .where(_accounts.c.username == username, _accounts.c.is_active)
                .values(must_change_password=must_change, updated_at=now)
                .returning(_accounts.c.username)
            )
        return saved is not None

    async def deactivate(self, username: str, *, now: datetime) -> bool:
        """Stop sign-in and new cases for good. The username stays taken."""
        async with self._db.session_scope() as (session, _):
            done = await session.scalar(
                update(_accounts)
                .where(_accounts.c.username == username, _accounts.c.is_active)
                .values(is_active=False, updated_at=now)
                .returning(_accounts.c.username)
            )
            await session.execute(
                update(_officers)
                .where(_officers.c.officer_id == username)
                .values(is_active=False, updated_at=now)
            )
        return done is not None

    async def list_accounts(
        self, roles: Collection[CanonicalRole], *, username: str | None = None
    ) -> list[RowMapping]:
        """Accounts of these roles, newest first."""
        stmt = (
            select(
                _accounts.c.username,
                _accounts.c.display_name,
                _accounts.c.canonical_role,
                _accounts.c.must_change_password,
                _accounts.c.is_active,
                _accounts.c.created_by,
                _accounts.c.created_at,
                _officers.c.department_code,
            )
            .outerjoin(_officers, _officers.c.officer_id == _accounts.c.username)
            .where(_accounts.c.canonical_role.in_([role.value for role in roles]))
            .order_by(_accounts.c.created_at.desc(), _accounts.c.username)
        )
        if username is not None:
            stmt = stmt.where(_accounts.c.username == username)
        async with self._db.session_scope() as (session, _):
            return list((await session.execute(stmt)).mappings().all())
