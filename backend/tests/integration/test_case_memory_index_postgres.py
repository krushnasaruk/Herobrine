"""The staged re-index against real PostgreSQL and pgvector."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from pgserver.postgres_server import get_server

from alembic import command
from app.api.container import build_default_container
from app.core.config import Settings
from tests.index_scenario import run_reindex_scenario

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def pg_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A throwaway migrated database."""
    server = get_server(str(tmp_path_factory.mktemp("pg_case_memory")))
    uri = server.get_uri()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", uri)
    command.upgrade(cfg, "head")
    # The new revision can be taken back and applied again on a database that is in use.
    command.downgrade(cfg, "0015_realtime_events")
    command.upgrade(cfg, "head")
    try:
        yield uri
    finally:
        server.cleanup()


async def test_reindex_resumes_switches_at_once_and_can_be_undone(pg_uri: str) -> None:
    container = build_default_container(
        Settings.for_testing(database_url=pg_uri, persistence_backend="postgres")
    )
    assert container.database_manager is not None
    container.database_manager.initialize()
    try:
        await run_reindex_scenario(container)
    finally:
        await container.aclose()
