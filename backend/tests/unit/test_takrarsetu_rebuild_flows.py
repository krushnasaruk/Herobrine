"""End-to-end tests for TakrarSetu rebuild capabilities & judging scenarios A, B, C."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_dev_client() -> TestClient:
    settings = Settings(
        environment="development",
        persistence_backend="memory",
        auth_signing_secret="test-signing-secret-at-least-32-chars-long",
        auth_dev_login_enabled=True,
        ai_provider="mock",
        embedding_provider="mock",
        stt_provider="mock",
        rate_limit_enabled=False,
    )
    app = create_app(settings=settings)
    return TestClient(app)


def test_prototype_context_switcher_and_department_scope() -> None:
    with _make_dev_client() as client:
        # Supervisor context
        sup = client.post("/api/v1/auth/prototype-context", json={"role": "supervisor"})
        assert sup.status_code == 200
        sup_data = sup.json()
        assert sup_data["role"] == "supervisor"
        assert sup_data["department_code"] is None

        # Officer without department_code is rejected
        bad_off = client.post("/api/v1/auth/prototype-context", json={"role": "officer"})
        assert bad_off.status_code == 401

        # Unknown department is rejected
        bad_dept = client.post(
            "/api/v1/auth/prototype-context",
            json={"role": "officer", "department_code": "nonexistent_dept"},
        )
        assert bad_dept.status_code == 404


def test_voice_transcribe_and_web_chat_intake_flow() -> None:
    with _make_dev_client() as client:
        # 1. Voice upload & transcription (English & Marathi)
        resp = client.post(
            "/api/v1/intake/voice/transcribe",
            files={
                "file": (
                    "voice.ogg",
                    b"MOCK_TRANSCRIPT:Water pipe broken at Vazirabad Nanded",
                    "audio/ogg",
                )
            },
            data={"language_hint": "en"},
        )
        assert resp.status_code == 200
        stt_data = resp.json()
        assert stt_data["is_mock"] is True
        assert "Vazirabad" in stt_data["transcript"]

        # 2. Web chat message -> draft -> explicit confirm -> idempotent replay
        session_id = "web-test-session-001"
        chat1 = client.post(
            "/api/v1/intake/web/chat",
            json={
                "session_id": session_id,
                "action": "message",
                "message": (
                    "Main water pipeline broken near Vazirabad Chowk Nanded "
                    "for 2 days affecting entire ward"
                ),
                "language": "en",
            },
        )
        assert chat1.status_code == 200
        c1_data = chat1.json()
        assert c1_data["complaint_id"] is None  # Never created before confirmation

        # If clarification was requested, provide follow-up
        if not c1_data["requires_confirmation"]:
            chat_follow = client.post(
                "/api/v1/intake/web/chat",
                json={
                    "session_id": session_id,
                    "action": "message",
                    "message": "Near Vazirabad Chowk, Nanded, urgent issue",
                    "language": "en",
                },
            )
            assert chat_follow.status_code == 200
            c1_data = chat_follow.json()

        assert c1_data["requires_confirmation"] is True
        assert c1_data["draft"] is not None

        # Explicit confirmation creates ticket
        confirm1 = client.post(
            "/api/v1/intake/web/chat",
            json={"session_id": session_id, "action": "confirm"},
        )
        assert confirm1.status_code == 200
        confirmed = confirm1.json()
        cid = confirmed["complaint_id"]
        assert cid is not None
        assert cid.startswith("HF-")

        # Idempotent retry returns the same complaint_id
        confirm2 = client.post(
            "/api/v1/intake/web/chat",
            json={"session_id": session_id, "action": "confirm"},
        )
        assert confirm2.status_code == 200
        assert confirm2.json()["complaint_id"] == cid

        # Priority breakdown includes severity, urgency, sentiment, and affected population
        prio = client.get(f"/api/v1/complaints/{cid}/priority")
        assert prio.status_code == 200
        prio_data = prio.json()
        assert prio_data["breakdown"]["estimated_affected_people"] >= 100
        assert 0.0 < prio_data["breakdown"]["priority_score"] <= 1.0

        # Public read-only trace works without authentication
        trace = client.get(f"/api/v1/observability/public/complaints/{cid}")
        assert trace.status_code == 200
        trace_data = trace.json()
        assert trace_data["complaint_id"] == cid
        assert trace_data["redacted_for_privacy"] is True
        assert len(trace_data["ai_audit_events"]) >= 1
        assert all(
            set(item) == {"actor_type", "action", "timestamp", "reason_code"}
            for item in trace_data["ai_audit_events"]
        )
        assert all(
            set(item) == {"status", "span_count", "started_at"} for item in trace_data["executions"]
        )


def test_work_orders_mock_webhook_and_ai_resolution_draft() -> None:
    with _make_dev_client() as client:
        # Create complaint via web chat
        sid = "web-wo-session-002"
        r1 = client.post(
            "/api/v1/intake/web/chat",
            json={
                "session_id": sid,
                "action": "message",
                "message": "Streetlight not working near Shivaji Nagar Nanded since 3 days",
                "language": "en",
                "location": "Shivaji Nagar, Nanded",
            },
        )
        assert r1.status_code == 200
        if not r1.json()["requires_confirmation"]:
            r1 = client.post(
                "/api/v1/intake/web/chat",
                json={"session_id": sid, "action": "message", "message": "Shivaji Nagar, Nanded"},
            )
        r2 = client.post("/api/v1/intake/web/chat", json={"session_id": sid, "action": "confirm"})
        cid = r2.json()["complaint_id"]

        # Switch to supervisor prototype context
        sup = client.post("/api/v1/auth/prototype-context", json={"role": "supervisor"})
        token = sup.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Dispatch work order with idempotency
        wo_req = {
            "title": "Replace streetlight fuse",
            "instructions": "Inspect pole #14 at Shivaji Nagar and restore supply.",
            "priority": "normal",
            "idempotency_key": "wo-test-idem-1",
        }
        wo1 = client.post(
            f"/api/v1/staff/complaints/{cid}/work-orders",
            json=wo_req,
            headers=headers,
        )
        assert wo1.status_code == 201
        wo_ref = wo1.json()["work_order_ref"]
        assert wo_ref.startswith("WO-")

        # Retry returns same work order
        wo2 = client.post(
            f"/api/v1/staff/complaints/{cid}/work-orders",
            json=wo_req,
            headers=headers,
        )
        assert wo2.status_code == 201
        assert wo2.json()["work_order_ref"] == wo_ref

        # Mock webhook delivery recorded
        whs = client.get(
            f"/api/v1/staff/webhooks/deliveries?complaint_id={cid}",
            headers=headers,
        )
        assert whs.status_code == 200
        assert len(whs.json()) >= 1
        assert whs.json()[0]["delivery_status"] == "delivered"

        # Mock webhook sink endpoint responds 200
        sink = client.post(
            "/api/v1/webhooks/mock-sink",
            json={
                "complaint_id": cid,
                "department_code": "d001",
                "event_type": "work_order_dispatched",
                "payload": {"work_order_ref": wo_ref},
            },
        )
        assert sink.status_code == 200
        assert sink.json()["received"] is True

        changed = client.post(
            f"/api/v1/staff/complaints/{cid}/work-orders",
            json={**wo_req, "instructions": "Different task with the same key."},
            headers=headers,
        )
        assert changed.status_code == 409

        # The resolution checklist must not claim an inspection occurred.
        draft = client.post(
            f"/api/v1/staff/complaints/{cid}/ai-resolution-draft",
            headers=headers,
        )
        assert draft.status_code == 200
        d_data = draft.json()
        assert d_data["is_ai_generated"] is False
        assert d_data["source"] == "deterministic_template"
        assert d_data["confidence"] is None
        assert "Inspected" not in d_data["proposed_summary"]
