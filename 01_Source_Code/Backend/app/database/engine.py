"""Async PostgreSQL engine, connection pool lifecycle, transaction scope, and readiness."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, contextmanager, nullcontext
from contextvars import ContextVar
from typing import Any, Protocol

from sqlalchemy import event, text
from sqlalchemy.exc import DisconnectionError, SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError
from app.core.logging import APP_LOGGER_NAME
from app.database.url import build_asyncpg_engine_config
from app.interfaces.database import DatabaseHealthResult
from app.models.enums import HealthStatus

_db_logger = logging.getLogger(f"{APP_LOGGER_NAME}.database")

# A connection used this recently is trusted; an older one is checked with one round trip.
_TRUST_IDLE_SECONDS = 30.0
_PING_TIMEOUT_SECONDS = 5.0
# Waiting for a free connection is normal under load and must outlast a slow connect.
_POOL_WAIT_SECONDS = 30.0

_read_only_request: ContextVar[bool] = ContextVar("db_read_only_request", default=False)


@contextmanager
def read_only_request() -> Iterator[None]:
    """Mark the current request as a read, so its lookups skip BEGIN and COMMIT.

    Under READ COMMITTED each statement sees its own snapshot anyway, so the results are the
    same. The database may be far away, and every skipped message saves a full round trip.
    An explicit transaction() or advisory_lock() still opens a real transaction.
    """
    token = _read_only_request.set(True)
    try:
        yield
    finally:
        _read_only_request.reset(token)


def _install_connection_check(engine: AsyncEngine) -> None:
    """Replace pool_pre_ping, which costs several round trips on every single checkout."""

    @event.listens_for(engine.sync_engine, "checkin")
    def _remember_use(_dbapi_connection: Any, record: Any) -> None:
        record.info["last_used"] = time.monotonic()

    @event.listens_for(engine.sync_engine, "checkout")
    def _check(dbapi_connection: Any, record: Any, _proxy: Any) -> None:
        if dbapi_connection.driver_connection.is_closed():
            raise DisconnectionError("Pooled connection was closed.")
        # asyncpg connections work only on the event loop that opened them.
        loop = asyncio.get_running_loop()
        if record.info.setdefault("loop", loop) is not loop:
            raise DisconnectionError("Pooled connection belongs to another event loop.")
        last_used = record.info.get("last_used")
        if last_used is None or time.monotonic() - last_used < _TRUST_IDLE_SECONDS:
            return
        try:
            dbapi_connection.run_async(
                lambda conn: conn.execute("SELECT 1", timeout=_PING_TIMEOUT_SECONDS)
            )
        except Exception as exc:
            raise DisconnectionError("Pooled connection is stale.") from exc


class TransactionManager(Protocol):
    """Protocol providing atomic transaction boundaries across repositories."""

    @asynccontextmanager
    def transaction(self) -> AsyncIterator[None]:
        """Execute wrapped operations atomically, rolling back on error."""
        ...

    @asynccontextmanager
    def read_session(self) -> AsyncIterator[None]:
        """Optionally share one read-only session across sequential lookups."""
        ...

    async def gather_reads(self, *reads: Callable[[], Awaitable[Any]]) -> list[Any]:
        """Run independent lookups, at the same time when that is possible."""
        ...

    def after_commit(self, callback: Callable[[], Awaitable[None]]) -> None:
        """Schedule an async callback to execute strictly after outermost transaction commit."""
        ...


class NoOpTransactionManager:
    """No-op transaction manager for explicit in-memory mode."""

    def __init__(self) -> None:
        self._after_commit_frames: ContextVar[list[list[Callable[[], Awaitable[None]]]] | None] = (
            ContextVar("noop_after_commit_frames", default=None)
        )

    def after_commit(self, callback: Callable[[], Awaitable[None]]) -> None:
        frames = self._after_commit_frames.get()
        if frames:
            frames[-1].append(callback)

    @asynccontextmanager
    async def read_session(self) -> AsyncIterator[None]:
        """No-op read session scope for in-memory mode."""
        yield

    async def gather_reads(self, *reads: Callable[[], Awaitable[Any]]) -> list[Any]:
        """Run the lookups in order; memory has no round trips to save."""
        return [await read() for read in reads]

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        """Yield without creating a database transaction while honoring after_commit hooks."""
        existing_frames = self._after_commit_frames.get()
        if existing_frames is not None:
            existing_frames.append([])
            committed = False
            try:
                yield
                committed = True
            finally:
                frame = existing_frames.pop()
                if committed and existing_frames:
                    existing_frames[-1].extend(frame)
            return

        new_frames: list[list[Callable[[], Awaitable[None]]]] = [[]]
        token = self._after_commit_frames.set(new_frames)
        callbacks: list[Callable[[], Awaitable[None]]] = []
        try:
            yield
            callbacks = new_frames[0]
        finally:
            self._after_commit_frames.reset(token)
        for cb in callbacks:
            await cb()


class DatabaseManager:
    """Lazy-connecting, lifespan-managed async PostgreSQL engine and session manager."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None
        self._read_factory: async_sessionmaker[AsyncSession] | None = None
        self._active_session: ContextVar[AsyncSession | None] = ContextVar(
            "active_db_session",
            default=None,
        )
        self._active_readonly: ContextVar[bool] = ContextVar(
            "active_db_readonly",
            default=False,
        )
        self._after_commit_frames: ContextVar[list[list[Callable[[], Awaitable[None]]]] | None] = (
            ContextVar("db_after_commit_frames", default=None)
        )

    def after_commit(self, callback: Callable[[], Awaitable[None]]) -> None:
        """Register callback to run strictly after the outermost PostgreSQL commit."""
        frames = self._after_commit_frames.get()
        if frames:
            frames[-1].append(callback)

    @property
    def is_initialized(self) -> bool:
        """Return True when the async engine pool has been constructed."""
        return self._engine is not None and self._session_factory is not None

    def initialize(self) -> None:
        """Create the shared async engine pool without blocking on startup network calls."""
        if self._engine is not None and self._session_factory is not None:
            return
        if not self._settings.is_database_configured or self._settings.database_url is None:
            raise ServiceUnavailableError(
                "PostgreSQL persistence is active, but DATABASE_URL is not configured.",
                code="database_not_configured",
            )

        dsn, connect_args = build_asyncpg_engine_config(
            self._settings.database_url.get_secret_value(),
            ssl_mode=self._settings.database_ssl_mode,
            connect_timeout=self._settings.database_connect_timeout,
            require_tls=self._settings.is_production,
        )
        self._engine = create_async_engine(
            dsn,
            pool_size=self._settings.database_pool_size,
            max_overflow=self._settings.database_max_overflow,
            pool_timeout=max(self._settings.database_connect_timeout, _POOL_WAIT_SECONDS),
            pool_recycle=1800,
            # The most recently used connection has the statements prepared already.
            pool_use_lifo=True,
            connect_args={"prepared_statement_cache_size": 500, **connect_args},
        )
        _install_connection_check(self._engine)
        self._session_factory = async_sessionmaker(
            self._engine,
            expire_on_commit=False,
            class_=AsyncSession,
        )
        self._read_factory = async_sessionmaker(
            self._engine.execution_options(isolation_level="AUTOCOMMIT"),
            expire_on_commit=False,
            class_=AsyncSession,
        )

    async def warm_up(self) -> None:
        """Open the pool's connections early, so the first visitor does not wait for them."""
        engine, _ = self._require_factory()

        async def open_one() -> None:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))

        results = await asyncio.gather(
            *(open_one() for _ in range(self._settings.database_pool_size)),
            return_exceptions=True,
        )
        failed = sum(isinstance(result, Exception) for result in results)
        if failed:
            _db_logger.warning(
                "Some database connections could not be opened early",
                extra={"context": {"failed": failed}},
            )

    async def dispose(self) -> None:
        """Close all pooled database connections during application shutdown."""
        if self._engine is not None:
            await self._engine.dispose()
        self._engine = None
        self._session_factory = None
        self._read_factory = None

    def _require_factory(self) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
        if self._engine is None or self._session_factory is None:
            self.initialize()
        if self._engine is None or self._session_factory is None:
            raise ServiceUnavailableError(
                "Database engine failed to initialize.",
                code="database_unavailable",
            )
        return self._engine, self._session_factory

    @asynccontextmanager
    async def read_session(self) -> AsyncIterator[None]:
        """Share one pooled session across sequential read queries in a request."""
        ambient = self._active_session.get()
        if ambient is not None:
            yield
            return

        _, default_factory = self._require_factory()
        factory = self._read_factory or default_factory
        try:
            async with factory() as session, session.begin():
                sess_token = self._active_session.set(session)
                ro_token = self._active_readonly.set(True)
                try:
                    yield
                finally:
                    self._active_readonly.reset(ro_token)
                    self._active_session.reset(sess_token)
        except ServiceUnavailableError:
            raise
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            _db_logger.error(
                "Database read session failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            raise ServiceUnavailableError(
                "Database service is temporarily unavailable.",
                code="database_unavailable",
            ) from exc

    async def gather_reads(self, *reads: Callable[[], Awaitable[Any]]) -> list[Any]:
        """Run independent lookups at the same time, each on its own pooled connection.

        Inside an open session they run in order, because one connection does one thing at a time.
        """
        if self._active_session.get() is not None:
            return [await read() for read in reads]

        async def run(read: Callable[[], Awaitable[Any]]) -> Any:
            async with self.read_session():
                return await read()

        return list(await asyncio.gather(*(run(read) for read in reads)))

    def savepoint(self, session: AsyncSession) -> AbstractAsyncContextManager[Any]:
        """Isolate one failing statement; in a read session every statement stands alone already."""
        if session.bind is not None and self._reads_with(session):
            return nullcontext()
        return session.begin_nested()

    def _reads_with(self, session: AsyncSession) -> bool:
        return self._read_factory is not None and session.bind is self._read_factory.kw["bind"]

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        """Run multiple repository operations within one atomic PostgreSQL transaction."""
        ambient = self._active_session.get()
        if ambient is not None and not self._active_readonly.get():
            frames = self._after_commit_frames.get()
            if frames is not None:
                frames.append([])
            committed = False
            try:
                async with ambient.begin_nested():
                    yield
                committed = True
            finally:
                if frames is not None and len(frames) > 1:
                    savepoint_cbs = frames.pop()
                    if committed:
                        frames[-1].extend(savepoint_cbs)
            return

        _, factory = self._require_factory()
        new_frames: list[list[Callable[[], Awaitable[None]]]] = [[]]
        callbacks: list[Callable[[], Awaitable[None]]] = []
        frames_token = self._after_commit_frames.set(new_frames)
        try:
            async with factory() as session, session.begin():
                token = self._active_session.set(session)
                ro_token = self._active_readonly.set(False)
                try:
                    yield
                finally:
                    self._active_readonly.reset(ro_token)
                    self._active_session.reset(token)
            callbacks = new_frames[0]
        except ServiceUnavailableError:
            raise
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            _db_logger.error(
                "Database transaction failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            raise ServiceUnavailableError(
                "Database service is temporarily unavailable.",
                code="database_unavailable",
            ) from exc
        finally:
            self._after_commit_frames.reset(frames_token)
        for cb in callbacks:
            await cb()

    @asynccontextmanager
    async def session_scope(self) -> AsyncIterator[tuple[AsyncSession, bool]]:
        """Yield (session, owns_transaction) participating in ambient transaction if present."""
        ambient = self._active_session.get()
        if ambient is not None:
            yield ambient, False
            return

        _, factory = self._require_factory()
        if _read_only_request.get() and self._read_factory is not None:
            factory = self._read_factory
        try:
            async with factory() as session, session.begin():
                yield session, True
        except ServiceUnavailableError:
            raise
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            _db_logger.error(
                "Database session failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            raise ServiceUnavailableError(
                "Database service is temporarily unavailable.",
                code="database_unavailable",
            ) from exc

    @asynccontextmanager
    async def advisory_lock(self, lock_key: int) -> AsyncIterator[None]:
        """Acquire a transaction-scoped PostgreSQL advisory lock (pg_advisory_xact_lock).

        Transaction-scoped locks bind to the enclosing transaction and are released
        automatically by PostgreSQL on COMMIT or ROLLBACK (including exceptions,
        task cancellation, or disconnects), preventing pooled connection lock leaks.
        """
        ambient = self._active_session.get()
        if ambient is not None and not self._active_readonly.get():
            await self._acquire_xact_lock(ambient, lock_key)
            yield
            return

        async with self.transaction():
            session = self._active_session.get()
            if session is None:  # pragma: no cover - guarded by self.transaction()
                raise ServiceUnavailableError(
                    "Database transaction failed to initialize.",
                    code="database_unavailable",
                )
            await self._acquire_xact_lock(session, lock_key)
            yield

    async def _acquire_xact_lock(self, session: AsyncSession, lock_key: int) -> None:
        try:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": lock_key},
            )
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            _db_logger.error(
                "Database advisory lock acquisition failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            raise ServiceUnavailableError(
                "Database service is temporarily unavailable.",
                code="database_unavailable",
            ) from exc

    async def ping(self) -> None:
        """Verify live PostgreSQL connectivity via SELECT 1."""
        engine, _ = self._require_factory()
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            _db_logger.warning(
                "PostgreSQL health probe failed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
            raise ServiceUnavailableError(
                "Database health probe failed.",
                code="database_unavailable",
            ) from exc


class PostgreSQLDatabaseProbe:
    """Real readiness probe verifying PostgreSQL connectivity."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self._db_manager = db_manager

    async def check_health(self) -> DatabaseHealthResult:
        """Run SELECT 1 against PostgreSQL and return sanitized readiness status."""
        try:
            await self._db_manager.ping()
        except ServiceUnavailableError:
            return DatabaseHealthResult(
                status=HealthStatus.UNHEALTHY,
                backend="postgresql",
                detail="Database connectivity check failed.",
            )
        return DatabaseHealthResult(
            status=HealthStatus.OK,
            backend="postgresql",
            detail="PostgreSQL database is reachable.",
        )


class InMemoryDatabaseProbe:
    """Readiness probe when explicit in-memory persistence is active."""

    async def check_health(self) -> DatabaseHealthResult:
        """Report healthy status for explicit non-production in-memory mode."""
        return DatabaseHealthResult(
            status=HealthStatus.OK,
            backend="memory",
            detail="Explicit in-memory persistence adapter active.",
        )
