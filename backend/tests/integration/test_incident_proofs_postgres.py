"""PostgreSQL integration tests for citizen incident proofs (0026) and summary reports."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from io import BytesIO
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from pgserver.postgres_server import get_server
from PIL import Image
from pydantic import SecretStr

from alembic import command
from app.api.container import ServiceContainer, build_default_container
from app.channels.telegram.handlers import (
    IncomingTelegramEvent,
    IncomingTelegramEventType,
    IncomingTelegramMediaPayload,
)
from app.core.config import Settings
from app.core.security import create_signed_token
from app.main import create_app
from app.models.enums import Channel, Environment, Language, Role, UrgencyLevel
from app.schemas.complaint import ComplaintCreateRequest
from tests.official_seed import seed_official

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _jpeg_bytes() -> bytes:
    img = Image.new("RGB", (200, 150), color=(40, 110, 180))
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def pg_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    server = get_server(str(tmp_path_factory.mktemp("pg_proofs")))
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
    built = build_default_container(
        Settings.for_testing(
            environment=Environment.DEVELOPMENT,
            database_url=pg_uri,
            persistence_backend="postgres",
            auth_signing_secret=SecretStr("p" * 40),
            auth_dev_login_enabled=True,
        )
    )
    assert built.database_manager is not None
    built.database_manager.initialize()
    await seed_official(built)
    try:
        yield built
    finally:
        await built.aclose()


async def test_postgres_telegram_proof_persistence_worker_and_summary_report(
    container: ServiceContainer,
) -> None:
    """Verify staged Telegram proofs persist in PostgreSQL and serve summary reports."""
    raw_photo = _jpeg_bytes()

    # Stage photo + caption in Telegram intake
    await container.telegram_handler.handle_event(
        IncomingTelegramEvent(
            user_key="771122",
            chat_id="771122",
            event_type=IncomingTelegramEventType.MEDIA,
            media=IncomingTelegramMediaPayload(
                media_kind="photo",
                external_file_id="pg-photo-1",
                filename="leak.jpg",
                content_type="image/jpeg",
                payload=raw_photo,
                caption="Main drinking water pipe leaking near Vazirabad Chowk Nanded.",
            ),
        )
    )
    confirm = await container.telegram_handler.handle_event(
        IncomingTelegramEvent(
            user_key="771122",
            chat_id="771122",
            event_type=IncomingTelegramEventType.CALLBACK,
            callback_data="action:confirm",
        )
    )
    assert "Grievance submitted successfully" in confirm[0].text

    records = await container.complaint_service.list_for_channel_user(
        originating_channel=Channel.TELEGRAM,
        channel_user_ref="771122",
    )
    cid = records[0].complaint_id

    # Run durable post-submission agent workflow (verifies proof consistency in PostgreSQL)
    outcomes = await container.post_submission_workflow.run_due()
    assert outcomes["succeeded"] >= 1

    app = create_app(settings=container.settings, container=container)
    with TestClient(app) as client:
        sup_tok = client.post("/api/v1/auth/dev-login", json={"role": "supervisor"}).json()[
            "access_token"
        ]
        headers = {"Authorization": f"Bearer {sup_tok}"}

        # Multipart upload of an additional audio proof via REST endpoint
        up = client.post(
            f"/api/v1/complaints/{cid}/proofs",
            headers=headers,
            files={
                "file": (
                    "field_audio.ogg",
                    b"MOCK_TRANSCRIPT: Confirmed water pipe burst at Vazirabad junction.",
                    "audio/ogg",
                )
            },
            data={"caption": "Field verification voice clip"},
        )
        assert up.status_code == 201, up.text

        rep = client.get(f"/api/v1/staff/complaints/{cid}/summary-report", headers=headers)
        assert rep.status_code == 200, rep.text
        body = rep.json()
        assert body["complaint_id"] == cid
        assert body["proof_counts"]["total"] == 2
        assert body["proof_counts"]["photo"] == 1
        assert body["proof_counts"]["audio"] == 1


async def test_protected_proofs_hide_the_story_and_keep_to_their_owner(
    container: ServiceContainer,
) -> None:
    """Staff text views, the audit log and other citizens never get a protected story."""
    record = await container.complaint_service.create_complaint(
        ComplaintCreateRequest(
            originating_channel=Channel.WEB,
            channel_user_ref="synthetic-meera",
            language=Language.EN,
            category_code="c017",
            description="Synthetic private story about a staff member.",
            location="Secret lane, Naigaon",
            urgency=UrgencyLevel.HIGH,
            confirmed_by_submitter=True,
        )
    )
    cid = record.complaint_id
    assert await container.complaint_workflow_service.is_protected(cid)
    app = create_app(settings=container.settings, container=container)

    def headers(actor_id: str, role: Role, scope: str | None = None) -> dict[str, str]:
        token = create_signed_token(
            actor_id=actor_id, role=role, signing_secret="p" * 40, scoped_complaint_id=scope
        )
        return {"Authorization": f"Bearer {token}"}

    owner = headers("synthetic-meera", Role.STUDENT)
    admin = headers("synthetic-admin", Role.ADMIN)
    clip = ("Meera_Secret.ogg", b"MOCK_TRANSCRIPT: He waits near the secret gate.", "audio/ogg")
    with TestClient(app) as client:
        path = f"/api/v1/complaints/{cid}/proofs"
        sent = client.post(
            path, headers=owner, files={"file": clip}, data={"caption": "secret caption"}
        )
        assert sent.status_code == 201, sent.text
        for wrong in (
            headers("synthetic-other", Role.STUDENT),
            headers("synthetic-meera", Role.STUDENT, "HF-2026-22222222"),
        ):
            assert client.post(path, headers=wrong, files={"file": clip}).status_code == 403
            assert client.get(f"/api/v1/citizen{path[7:]}", headers=wrong).status_code == 403
        own = client.get(f"/api/v1/citizen{path[7:]}", headers=owner)
        assert "secret gate" in own.text

        staff = f"/api/v1/staff/complaints/{cid}"
        report = client.get(f"{staff}/summary-report", headers=admin)
        listed = client.get(f"{staff}/proofs", headers=admin)
        again = client.post(f"{staff}/proofs/{own.json()[0]['proof_id']}/redecode", headers=admin)
        for response in (report, listed, again):
            assert response.is_success, response.text
            lowered = response.text.lower()
            assert "secret" not in lowered and "private story" not in lowered
        assert report.json()["proof_counts"]["total"] == 1

    audits = await container.audit_sink.list_entries(complaint_id=cid)
    assert {"incident_proof_uploaded", "incident_proof_decoded"} <= {a.action for a in audits}
    assert not any("secret" in str(a.model_dump()).lower() for a in audits)
