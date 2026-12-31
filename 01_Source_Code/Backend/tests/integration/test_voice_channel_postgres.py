"""Phone call intake on real PostgreSQL with the official district categories."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from pgserver.postgres_server import get_server
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command
from app.api.container import ServiceContainer, build_default_container
from app.channels.voice.handlers import MAX_WAITS, CallTurn
from app.core.config import Settings
from app.database.url import build_asyncpg_engine_config
from app.master_data.official_dataset import convert_categories, convert_departments
from app.models.enums import Channel, NotificationChannel, NotificationDeliveryStatus
from app.schemas.master_data import MasterDataImportRequest

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR.parent / "Database" / "datasets" / "official"


def _alembic(dsn: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", dsn)
    return cfg


@pytest.fixture
def pg_uri(tmp_path: Path) -> Iterator[str]:
    server = get_server(str(tmp_path / "pg_voice_data"))
    try:
        uri = server.get_uri()
        asyncio.run(asyncio.to_thread(command.upgrade, _alembic(uri), "head"))
        yield uri
    finally:
        server.cleanup()


def _read(name: str) -> str:
    return (DATA_DIR / name).read_text(encoding="utf-8-sig")


def _container(uri: str) -> ServiceContainer:
    container = build_default_container(
        Settings.for_testing(
            database_url=uri,
            persistence_backend="postgres",
            voice_provider="twilio",
            twilio_auth_token=SecretStr("token"),
            voice_public_base_url="https://calls.example.org",
            voice_fallback_category_code="c028",
        )
    )
    assert container.database_manager is not None
    container.database_manager.initialize()
    return container


async def test_call_survives_a_change_of_backend_process(pg_uri: str) -> None:
    first, second = _container(pg_uri), _container(pg_uri)
    sid, caller = "CA-pg-1", "+919812345678"
    try:
        imported = await first.master_data_service.validate_or_import(
            MasterDataImportRequest(
                departments_csv=convert_departments(_read("department_directory.csv")),
                categories_csv=convert_categories(_read("grievance_category_master.csv")),
                source_version="voice-test",
                dry_run=False,
            ),
            actor_id="ADM-SEED",
        )
        assert imported.valid

        # The first process hears the complaint but gives up waiting immediately.
        first.voice_handler._triage_wait = 0.0
        await first.voice_handler.start(CallTurn(sid, caller))
        await second.voice_handler.respond(CallTurn(sid, caller, digits="3", number=1))
        held = await first.voice_handler.respond(
            CallTurn(
                sid,
                caller,
                speech="वजीराबाद नांदेड येथे रस्त्यावर मोठा खड्डा पडला आहे",
                number=2,
            )
        )
        assert "<Redirect" in held

        reply = await second.voice_handler.resume(CallTurn(sid, caller, number=2), waits=1)
        number = 3
        while 'input="speech"' in reply:
            answer = CallTurn(sid, caller, speech="वजीराबाद चौक, नांदेड", number=number)
            reply = await second.voice_handler.respond(answer)
            number += 1
        assert 'input="dtmf"' in reply

        # Twilio may deliver the same key press twice at once.
        confirm = CallTurn(sid, caller, digits="1", number=number)
        done = await asyncio.gather(
            first.voice_handler.respond(confirm), second.voice_handler.respond(confirm)
        )
        assert all("<Hangup" in item for item in done)

        records = await first.intake_service.list_for_user(
            originating_channel=Channel.VOICE, channel_user_ref="919812345678"
        )
        assert [record.category_code for record in records] == ["c001"]

        # SMS is not configured here, so it is recorded as skipped and the call still succeeds.
        notes = await first.notification_service.list_for_user(
            user_ref="919812345678", channel=NotificationChannel.SMS
        )
        assert [n.delivery_status for n in notes] == [NotificationDeliveryStatus.SKIPPED]
    finally:
        await first.aclose()
        await second.aclose()


async def test_lost_triage_falls_back_to_the_coordination_cell(pg_uri: str) -> None:
    container = _container(pg_uri)
    sid, caller = "CA-pg-2", "+919812345678"
    try:
        await container.master_data_service.validate_or_import(
            MasterDataImportRequest(
                departments_csv=convert_departments(_read("department_directory.csv")),
                categories_csv=convert_categories(_read("grievance_category_master.csv")),
                source_version="voice-test",
                dry_run=False,
            ),
            actor_id="ADM-SEED",
        )
        handler = container.voice_handler
        await handler.start(CallTurn(sid, caller))
        await handler.respond(CallTurn(sid, caller, digits="1", number=1))
        session = await handler._store.get(sid)
        assert session is not None
        # As if the process running triage had been restarted.
        await handler._store.save(
            session.model_copy(
                update={
                    "pending_triage_token": "lost",
                    "description": "Water has not come to our lane for two days",
                    "original_message": "Water has not come to our lane for two days",
                }
            )
        )
        reply = await handler.resume(CallTurn(sid, caller, number=2), waits=MAX_WAITS)
        assert "Where is the problem" in reply
        stored = await handler._store.get(sid)
        assert stored is not None
        assert stored.category_code == "c028"
    finally:
        await container.aclose()


async def test_voice_migration_downgrade_never_drops_phone_rows(pg_uri: str) -> None:
    dsn, connect_args = build_asyncpg_engine_config(pg_uri)
    engine = create_async_engine(dsn, connect_args=connect_args)
    insert = text(
        "INSERT INTO conversation_sessions "
        "(id, channel, channel_user_key, current_state, created_at, updated_at) "
        "VALUES (gen_random_uuid(), 'voice', 'CA-m', 'idle', now(), now())"
    )
    try:
        async with engine.begin() as conn:
            await conn.execute(insert)
        with pytest.raises(DBAPIError):
            await asyncio.to_thread(command.downgrade, _alembic(pg_uri), "0015_realtime_events")
        async with engine.begin() as conn:
            version = await conn.scalar(text("SELECT version_num FROM alembic_version"))
            assert version == ScriptDirectory.from_config(_alembic(pg_uri)).get_current_head()
            await conn.execute(text("DELETE FROM conversation_sessions WHERE channel = 'voice'"))

        await asyncio.to_thread(command.downgrade, _alembic(pg_uri), "0015_realtime_events")
        with pytest.raises(IntegrityError):
            async with engine.begin() as conn:
                await conn.execute(insert)
        await asyncio.to_thread(command.upgrade, _alembic(pg_uri), "head")
        async with engine.begin() as conn:
            await conn.execute(insert)
            checks = await conn.scalar(
                text(
                    "SELECT count(*) FROM pg_constraint "
                    "WHERE conname LIKE 'ck_%_valid_channel' "
                    "AND pg_get_constraintdef(oid) LIKE '%voice%'"
                )
            )
        assert checks == 5
    finally:
        await engine.dispose()
