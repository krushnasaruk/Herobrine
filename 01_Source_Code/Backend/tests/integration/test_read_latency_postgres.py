"""Reads skip transaction round trips but keep locks, atomic writes and stale checks."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Iterator

import pytest
from pgserver.postgres_server import get_server
from sqlalchemy import event, text

from app.core.config import Settings
from app.database import engine as engine_module
from app.database.engine import DatabaseManager, read_only_request

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def pg_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    server = get_server(str(tmp_path_factory.mktemp("pg_read_latency")))
    try:
        yield server.get_uri()
    finally:
        server.cleanup()


@pytest.fixture
async def db(pg_uri: str) -> AsyncIterator[DatabaseManager]:
    manager = DatabaseManager(
        Settings.for_testing(
            database_url=pg_uri,
            persistence_backend="postgres",
            database_pool_size=3,
            database_max_overflow=0,
        )
    )
    async with manager.transaction(), manager.session_scope() as (session, _):
        await session.execute(text("DROP TABLE IF EXISTS notes"))
        await session.execute(text("CREATE TABLE notes (id int PRIMARY KEY)"))
    yield manager
    await manager.dispose()


async def _shares_transaction(db: DatabaseManager) -> bool:
    """True when two statements of one scope run in the same transaction."""
    async with db.session_scope() as (session, _):
        first = await session.scalar(text("SELECT now()"))
        await asyncio.sleep(0.01)
        return bool(first == await session.scalar(text("SELECT now()")))


async def _count(db: DatabaseManager) -> int:
    async with db.session_scope() as (session, _):
        return int(await session.scalar(text("SELECT count(*) FROM notes")) or 0)


async def test_only_reads_skip_the_transaction(db: DatabaseManager) -> None:
    assert await _shares_transaction(db)
    with read_only_request():
        assert not await _shares_transaction(db)
        async with db.transaction():
            assert await _shares_transaction(db)
    async with db.read_session():
        assert not await _shares_transaction(db)
    assert await _shares_transaction(db)


async def test_write_inside_a_read_stays_atomic(db: DatabaseManager) -> None:
    with read_only_request():
        async with db.read_session():
            with pytest.raises(RuntimeError):
                async with db.transaction(), db.session_scope() as (session, _):
                    await session.execute(text("INSERT INTO notes VALUES (1)"))
                    async with db.transaction():
                        await session.execute(text("INSERT INTO notes VALUES (2)"))
                    raise RuntimeError
            assert await _count(db) == 0
            async with db.session_scope() as (session, _), db.savepoint(session):
                await session.execute(text("INSERT INTO notes VALUES (3)"))
    assert await _count(db) == 1


async def test_lock_taken_inside_a_read_is_held(db: DatabaseManager) -> None:
    held = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'")
    with read_only_request():
        async with db.read_session():
            async with db.advisory_lock(4242), db.session_scope() as (session, _):
                assert await session.scalar(held) == 1
            async with db.session_scope() as (session, _):
                assert await session.scalar(held) == 0


async def test_independent_reads_run_together_and_in_order(db: DatabaseManager) -> None:
    async def slow(value: int) -> int:
        async with db.session_scope() as (session, _):
            await session.execute(text("SELECT pg_sleep(0.4)"))
        return value

    await db.warm_up()
    start = time.perf_counter()
    assert await db.gather_reads(*(lambda v=v: slow(v) for v in range(3))) == [0, 1, 2]
    assert time.perf_counter() - start < 1.0
    async with db.read_session():
        assert await db.gather_reads(lambda: slow(7), lambda: slow(8)) == [7, 8]


async def test_dead_idle_connection_is_replaced(
    db: DatabaseManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "_TRUST_IDLE_SECONDS", 0.0)
    connects: list[int] = []
    engine, _ = db._require_factory()
    event.listen(engine.sync_engine, "connect", lambda *_: connects.append(1))
    async with db.session_scope() as (session, _):
        pid = await session.scalar(text("SELECT pg_backend_pid()"))
    other = DatabaseManager(db._settings)
    async with other.session_scope() as (session, _):
        await session.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
    await other.dispose()
    assert await _count(db) == 0
    assert connects
