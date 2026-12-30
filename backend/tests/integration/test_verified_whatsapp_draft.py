"""Run verified evidence intake against disposable PostgreSQL and the mock provider."""

from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pgserver.postgres_server import get_server
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select

from alembic import command
from app.channels.whatsapp.client import MockWhatsAppTransport
from app.core.config import Settings
from app.database.tables import (
    complaint_execution_evidence_table,
    complaints_table,
    notifications_table,
)
from app.main import create_app
from app.models.enums import Environment
from tests.integration.test_phase8_e2e_postgres import (
    _make_alembic_config,
    _sign_wa,
    _wa_text_webhook,
)

pytestmark = pytest.mark.integration


def test_signed_draft_resume_expiration_and_concurrent_confirmation(tmp_path: Path) -> None:
    clock_file = tmp_path / "clock.txt"
    now = datetime.now(UTC)
    clock_file.write_text(now.isoformat(), encoding="utf-8")
    server = get_server(str(tmp_path / "whatsapp-postgres"))
    try:
        dsn = server.get_uri()
        command.upgrade(_make_alembic_config(dsn), "head")
        webhook_secret = "synthetic-whatsapp-webhook-secret"
        settings = Settings.for_testing(
            environment=Environment.DEVELOPMENT,
            database_url=dsn,
            persistence_backend="postgres",
            demo_clock_file=str(clock_file),
            auth_signing_secret=SecretStr("synthetic-whatsapp-session-signing-secret"),
            whatsapp_app_secret=SecretStr(webhook_secret),
            whatsapp_evidence_origin="http://localhost:3000",
            ai_provider="mock",
            embedding_provider="mock",
        )
        app = create_app(settings=settings)
        with TestClient(app) as client:
            transport = app.state.container.whatsapp_transport
            assert isinstance(transport, MockWhatsAppTransport)
            webhook = "/api/v1/channels/whatsapp/webhook"
            drafts = "/api/v1/intake/whatsapp-draft"

            def send(text: str, *, signed: bool = True, sender: str = "15550100001") -> Any:
                payload = _wa_text_webhook(
                    wa_id=sender, msg_id=f"wamid.test.{uuid4().hex}", text=text
                )
                messages = payload["entry"][0]["changes"][0]["value"]["messages"]
                messages[0]["timestamp"] = str(
                    int(datetime.fromisoformat(clock_file.read_text()).timestamp())
                )
                body, headers = _sign_wa(payload, webhook_secret)
                return client.post(webhook, content=body, headers=headers if signed else {})

            def latest_token() -> str:
                return next(
                    message.text.rsplit("#", 1)[1]
                    for message in reversed(transport.sent_messages)
                    if message.text and "/track/whatsapp-evidence#" in message.text
                )

            report = "A synthetic water leak is flooding the public path near the demo entrance."
            assert send(report, signed=False).status_code == 401
            assert not transport.sent_messages
            first = send(report)
            assert first.status_code == 200, first.text
            first_token = latest_token()
            assert client.get(f"{drafts}/redeem", params={"token": first_token}).status_code == 405
            clock_file.write_text((now + timedelta(seconds=61)).isoformat(), encoding="utf-8")
            expired_res = client.post(f"{drafts}/redeem", json={"token": first_token})
            assert expired_res.status_code == 401
            assert expired_res.headers.get("cache-control") == "private, no-store"
            assert expired_res.headers.get("pragma") == "no-cache"

            assert send("RESUME", sender="15550100002").status_code == 200
            assert latest_token() == first_token
            assert not any(
                message.to_wa_id == "15550100002"
                and message.text
                and "/track/whatsapp-evidence#" in message.text
                for message in transport.sent_messages
            )
            assert send("RESUME").status_code == 200
            token = latest_token()
            assert token != first_token
            redeemed = client.post(f"{drafts}/redeem", json={"token": token})
            assert redeemed.status_code == 200, redeemed.text
            assert redeemed.json()["description"] == report
            grant = {"Authorization": f"Bearer {redeemed.json()['grant']}"}
            assert client.post(f"{drafts}/redeem", json={"token": token}).status_code == 401

            photo = io.BytesIO()
            Image.new("RGB", (80, 60), "blue").save(photo, format="PNG")
            evidence_url = f"{drafts}/evidence/{uuid4()}"
            photo_headers = {**grant, "Content-Type": "image/png"}
            for _ in range(2):
                assert client.put(
                    evidence_url, headers=photo_headers, content=photo.getvalue()
                ).is_success
            assert client.get(drafts, headers=grant).json()["files"] == 1

            clock_file.write_text((now + timedelta(minutes=32)).isoformat())
            assert client.get(drafts, headers=grant).status_code == 401
            assert send("RESUME").status_code == 200
            resumed = client.post(f"{drafts}/redeem", json={"token": latest_token()})
            assert resumed.json()["draft_id"] == redeemed.json()["draft_id"]
            assert client.get(drafts, headers=grant).status_code == 401
            active_grant = {"Authorization": f"Bearer {resumed.json()['grant']}"}
            assert client.get(drafts, headers=active_grant).json()["files"] == 1
            payload = {
                "category_code": "hostel_dining",
                "location": "Synthetic Demo Area",
                "confirmed": True,
            }

            def confirm() -> Any:
                return client.post(f"{drafts}/confirm", headers=active_grant, json=payload)

            with ThreadPoolExecutor(max_workers=2) as pool:
                left, right = (pool.submit(confirm), pool.submit(confirm))
                results = [left.result(), right.result()]
            assert all(result.is_success for result in results), [result.text for result in results]
            assert results[0].json() == results[1].json()

            cid = results[0].json()["complaint_id"]
            portal = client.portal
            db = app.state.container.database_manager
            assert portal is not None and db is not None

            async def persisted() -> tuple[list, list, list]:
                async with db.session_scope() as (session, _):
                    complaints = (
                        (
                            await session.execute(
                                select(complaints_table).where(
                                    complaints_table.c.channel_user_key == "15550100001"
                                )
                            )
                        )
                        .mappings()
                        .all()
                    )
                    evidence = (
                        (
                            await session.execute(
                                select(complaint_execution_evidence_table).where(
                                    complaint_execution_evidence_table.c.complaint_id == cid
                                )
                            )
                        )
                        .mappings()
                        .all()
                    )
                    receipts = (
                        (
                            await session.execute(
                                select(notifications_table).where(
                                    notifications_table.c.complaint_id == cid,
                                    notifications_table.c.recipient_channel == "whatsapp",
                                    notifications_table.c.event_type == "complaint_registered",
                                )
                            )
                        )
                        .mappings()
                        .all()
                    )
                    return list(complaints), list(evidence), list(receipts)

            complaints, evidence, receipts = portal.call(persisted)
            assert len(complaints) == len(evidence) == len(receipts) == 1
            assert complaints[0]["complaint_id"] == cid
            assert complaints[0]["channel_identity_verified"] is True
            assert str(evidence[0]["evidence_id"]) == evidence_url.rsplit("/", 1)[1]
            assert evidence[0]["uploaded_by"] == "15550100001"
            assert receipts[0]["recipient_user_ref"] == "15550100001"
            assert receipts[0]["delivery_status"] == "sent"
            delivered = [
                msg
                for msg in transport.sent_messages
                if cid in (msg.text or "") or cid in msg.body_parameters
            ]
            assert [msg.to_wa_id for msg in delivered] == ["15550100001"]

            access = client.post(f"{drafts}/community-session", headers=active_grant)
            assert access.is_success, access.text
            community = {"Authorization": f"Bearer {access.json()['access_token']}"}
            assert client.get("/api/v1/policy/bundles/active", headers=community).status_code == 403
    finally:
        server.cleanup()
