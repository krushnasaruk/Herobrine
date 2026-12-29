"""Corrections and retries in the web chat intake, which the Sarvam phone agent also uses."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app
from app.models.enums import Environment

URL = "/api/v1/intake/web/chat"
FIRST = "No water in our taps for three days at Vazirabad, Nanded, near Ganesh temple"


def _client() -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(
                environment=Environment.DEVELOPMENT,
                persistence_backend="memory",
                auth_signing_secret=SecretStr("test-signing-secret-at-least-32-chars-long"),
                ai_provider="mock",
                embedding_provider="mock",
                rate_limit_enabled=False,
            )
        )
    )


def _send(client: TestClient, action: str, message: str | None = None) -> dict[str, Any]:
    body = {"session_id": "call-1", "action": action, "message": message, "language": "en"}
    response = client.post(URL, json=body)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def test_corrected_complaint_replaces_the_old_place() -> None:
    with _client() as client:
        assert _send(client, "message", FIRST)["draft"]["location"] == "Vazirabad"
        corrected = _send(client, "message", FIRST.replace("Vazirabad", "Shrinagar"))
        assert "Vazirabad" not in str(corrected)
        assert corrected["draft"]["location"] == "Shrinagar"
        assert "Shrinagar" in corrected["draft"]["description"]


def test_new_text_without_a_place_asks_for_it() -> None:
    with _client() as client:
        _send(client, "message", FIRST)
        reply = _send(client, "message", "The street light in our lane is not working at all")
        assert reply["state"] == "clarification"
        assert reply["draft"]["location"] is None


def test_answer_to_a_follow_up_question_keeps_the_complaint() -> None:
    with _client() as client:
        first = _send(client, "message", "The street light in our lane is not working at all")
        assert first["state"] == "clarification"
        answered = _send(client, "message", "Vazirabad, Nanded")
        assert answered["state"] == "confirmation"
        assert "street light" in answered["draft"]["description"]


def test_resending_after_confirmation_does_not_file_twice() -> None:
    with _client() as client:
        _send(client, "message", FIRST)
        filed = _send(client, "confirm")["complaint_id"]
        _send(client, "message", FIRST)
        assert _send(client, "confirm")["complaint_id"] == filed
