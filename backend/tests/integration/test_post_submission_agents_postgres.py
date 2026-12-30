"""The agent workflow on real PostgreSQL: atomic queueing, leases, grouping and recovery."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from pgserver.postgres_server import get_server

from alembic import command
from app.api.container import ServiceContainer, build_default_container
from app.core.config import Settings
from app.interfaces.agent_jobs import AgentJobLeaseLostError
from tests.agent_scenario import job_of, run_agent_story, submit, with_clock
from tests.official_seed import seed_official

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def pg_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """A throwaway migrated database."""
    server = get_server(str(tmp_path_factory.mktemp("pg_agents")))
    uri = server.get_uri()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", uri)
    command.upgrade(cfg, "head")
    try:
        yield uri
    finally:
        server.cleanup()


@pytest.fixture
async def container(pg_uri: str) -> AsyncIterator[ServiceContainer]:
    """The production wiring on that database."""
    built = build_default_container(
        Settings.for_testing(database_url=pg_uri, persistence_backend="postgres")
    )
    assert built.database_manager is not None
    built.database_manager.initialize()
    await seed_official(built)
    try:
        yield built
    finally:
        await built.aclose()


async def test_agent_story(container: ServiceContainer) -> None:
    await run_agent_story(container)


async def test_job_is_saved_with_the_complaint_or_not_at_all(
    container: ServiceContainer, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("queue write failed")

    before = len(await container.complaint_repository.list_filtered(limit=100))
    monkeypatch.setattr(container.agent_job_repository, "enqueue", broken)
    with pytest.raises(RuntimeError):
        await submit(container, location="Loha", user="800100")
    assert len(await container.complaint_repository.list_filtered(limit=100)) == before


async def test_job_survives_a_restart_and_has_one_owner(
    container: ServiceContainer, pg_uri: str
) -> None:
    complaint = await submit(container, location="Mukhed bus stand", user="800200")
    now = container.clock.now_utc()
    claims = await asyncio.gather(
        *(
            container.agent_job_repository.claim_next(now=now, lease=timedelta(minutes=10))
            for _ in range(4)
        )
    )
    [dead] = [c for c in claims if c is not None]

    # A new process with nothing in memory finds the job once the old lease has ended.
    restarted = build_default_container(
        Settings.for_testing(database_url=pg_uri, persistence_backend="postgres")
    )
    assert restarted.database_manager is not None
    restarted.database_manager.initialize()
    try:
        workflow, clock = with_clock(restarted)
        assert await workflow.run_next() is None
        clock.offset = timedelta(minutes=11)
        assert await workflow.run_next() == "succeeded"
    finally:
        await restarted.aclose()
    with pytest.raises(AgentJobLeaseLostError):
        await container.agent_job_repository.finish(dead, now=now)
    job = await job_of(container, complaint)
    assert (job.status, job.attempts) == ("succeeded", 2)
    assert job.checkpoint["action"]["outcome"] == "executed"


async def test_effect_is_undone_when_its_checkpoint_cannot_be_saved(
    container: ServiceContainer, monkeypatch: pytest.MonkeyPatch
) -> None:
    complaint = await submit(container, location="Deglur chowk", user="800300")

    async def lost(*args: Any, **kwargs: Any) -> None:
        raise AgentJobLeaseLostError

    save = container.agent_job_repository.save_checkpoint
    predictions = container.prediction_repository

    async def lose_after_duplicates(job: Any, checkpoint: Any, **kwargs: Any) -> None:
        if "prediction" in checkpoint:
            await lost()
        await save(job, checkpoint, **kwargs)

    monkeypatch.setattr(container.agent_job_repository, "save_checkpoint", lose_after_duplicates)
    assert await container.post_submission_workflow.run_next() == "lost"
    assert await predictions.get_latest_prediction_for_complaint(complaint.complaint_id) is None
