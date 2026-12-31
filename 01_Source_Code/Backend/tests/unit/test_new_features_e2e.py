"""E2E tests for Phase 3, 6, 7, 8 new features (assignment, fair analytics, feedback, nearby)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _client() -> TestClient:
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
    return TestClient(create_app(settings=settings))


def test_new_features_end_to_end() -> None:
    with _client() as client:
        # 1. Create & confirm a complaint via web chat
        sid = "web-nf-session-01"
        r1 = client.post(
            "/api/v1/intake/web/chat",
            json={
                "session_id": sid,
                "action": "message",
                "message": "Broken water pipe near Vazirabad Chowk Nanded for 3 days",
                "language": "en",
                "location": "Vazirabad Chowk, Nanded",
            },
        )
        assert r1.status_code == 200
        if not r1.json()["requires_confirmation"]:
            r1 = client.post(
                "/api/v1/intake/web/chat",
                json={"session_id": sid, "action": "message", "message": "Vazirabad Chowk, Nanded"},
            )
        r2 = client.post("/api/v1/intake/web/chat", json={"session_id": sid, "action": "confirm"})
        assert r2.status_code == 200
        cid = r2.json()["complaint_id"]

        # 2. Supervisor context: eligible officers & deterministic auto-assign
        sup = client.post("/api/v1/auth/prototype-context", json={"role": "supervisor"})
        assert sup.status_code == 200
        sup_headers = {"Authorization": f"Bearer {sup.json()['access_token']}"}

        elig = client.get("/api/v1/staff/officers/eligible", headers=sup_headers)
        assert elig.status_code == 200
        assert elig.json() == []

        # Nobody chose a department yet, so the button must not guess one.
        no_dept = client.post(
            f"/api/v1/staff/complaints/{cid}/auto-assign",
            headers=sup_headers,
        )
        assert no_dept.status_code == 409
        assert no_dept.json()["code"] == "department_required"
        assert (
            client.post(
                f"/api/v1/complaints/{cid}/assign",
                headers=sup_headers,
                json={"department_code": "d001"},
            ).status_code
            == 200
        )
        auto = client.post(
            f"/api/v1/staff/complaints/{cid}/auto-assign",
            headers=sup_headers,
        )
        assert auto.status_code == 200
        assert auto.json()["assigned"] is False
        assert auto.json()["routing_status"] == "awaiting_officer"

        # 3. Fair workload analytics
        fair = client.get("/api/v1/analytics/fair-workload", headers=sup_headers)
        assert fair.status_code == 200
        assert "methodology_note" in fair.json()

        # 4. Citizen feedback: rejected before resolution
        cit = client.post("/api/v1/auth/dev-login", json={"role": "student"})
        assert cit.status_code == 200
        cit_headers = {"Authorization": f"Bearer {cit.json()['access_token']}"}

        fb_early = client.post(
            f"/api/v1/citizen/complaints/{cid}/feedback",
            json={"rating": 5, "comment": "Too early"},
            headers=cit_headers,
        )
        # Either ownership_required (different channel_user_ref) or feedback_not_eligible
        assert fb_early.status_code in (403, 422)

        # 5. Nearby civic issues public projection (allowlisted, safe empty/disabled state)
        pub = client.get("/api/v1/public/nearby-issues")
        assert pub.status_code == 200
        pub_data = pub.json()
        assert pub_data["min_aggregation_threshold"] == 3
        assert pub_data["gis_map_enabled"] is False
