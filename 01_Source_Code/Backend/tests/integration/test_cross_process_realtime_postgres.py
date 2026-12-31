"""Integration test verifying cross-process PostgreSQL realtime_events relay."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from pgserver.postgres_server import get_server
from pydantic import SecretStr

from alembic import command
from app.api.container import build_default_container
from app.core.config import Settings
from app.core.security import ActorContext
from app.models.enums import Channel, Language, Role, UrgencyLevel
from app.schemas.complaint import ComplaintCreateRequest

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def pg_realtime_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    data_dir = tmp_path_factory.mktemp("pg_realtime")
    server = get_server(str(data_dir))
    uri = server.get_uri()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", uri)
    asyncio.run(asyncio.to_thread(command.upgrade, cfg, "head"))
    try:
        yield uri
    finally:
        server.cleanup()


@pytest.fixture
async def pg_realtime_settings(pg_realtime_uri: str) -> AsyncIterator[Settings]:
    yield Settings.for_testing(
        database_url=pg_realtime_uri,
        persistence_backend="postgres",
        database_pool_size=5,
        database_max_overflow=5,
        embedding_provider="mock",
        ai_provider="mock",
        auth_signing_secret=SecretStr("test-realtime-secret-32-chars-min!!"),
    )


async def test_cross_process_telegram_event_relayed_to_api_broker(
    pg_realtime_settings: Settings,
) -> None:
    """Events published by Telegram polling process must reach API SSE subscribers cleanly."""
    api_container = build_default_container(pg_realtime_settings)
    tg_container = build_default_container(pg_realtime_settings)
    assert api_container.database_manager is not None
    assert tg_container.database_manager is not None
    api_container.database_manager.initialize()
    tg_container.database_manager.initialize()

    await api_container.realtime_broker.initialize_cursor()

    supervisor = ActorContext(actor_id="SUP-RT", role=Role.SUPERVISOR)
    tg_citizen = ActorContext(
        actor_id="tg-user-cross-1",
        role=Role.STUDENT,
        channel="telegram",
        channel_user_ref="tg-user-cross-1",
    )
    other_citizen = ActorContext(
        actor_id="tg-user-cross-2",
        role=Role.STUDENT,
        channel="telegram",
        channel_user_ref="tg-user-cross-2",
    )

    try:
        async with (
            api_container.realtime_broker.subscribe(actor=supervisor) as (_, sup_q),
            api_container.realtime_broker.subscribe(actor=tg_citizen) as (_, cit_q),
            api_container.realtime_broker.subscribe(actor=other_citizen) as (_, other_q),
        ):
            created = await tg_container.complaint_service.create_complaint(
                ComplaintCreateRequest(
                    originating_channel=Channel.TELEGRAM,
                    channel_user_ref="tg-user-cross-1",
                    language=Language.EN,
                    category_code="hostel_dining",
                    description="Cross-process sync test: broken water pipe near Bus Stand Nanded.",
                    location="Bus Stand Road, Nanded",
                    urgency=UrgencyLevel.HIGH,
                    confirmed_by_submitter=True,
                )
            )

            await api_container.realtime_broker._poll_cross_process_events_once()

            sup_events = []
            while not sup_q.empty():
                sup_events.append(sup_q.get_nowait())
            assert any(
                ev.event_type == "complaint.created" and ev.complaint_id == created.complaint_id
                for ev in sup_events
            )

            cit_events = []
            while not cit_q.empty():
                cit_events.append(cit_q.get_nowait())
            assert any(ev.complaint_id == created.complaint_id for ev in cit_events)

            assert other_q.empty()
    finally:
        await api_container.realtime_broker.aclose()
        await tg_container.realtime_broker.aclose()
        await api_container.aclose()
        await tg_container.aclose()
