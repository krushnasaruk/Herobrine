"""Corrections and retries in the web chat intake, which the Sarvam phone agent also uses."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.ai.models import ExtractedLocation, StructuredGrievanceExtraction
from app.ai.providers.base import AIProviderUnavailableError
from app.ai.providers.mock import MockAIModelProvider
from app.core.config import Settings
from app.core.security import create_signed_token
from app.main import create_app
from app.models.enums import Environment, Role

URL = "/api/v1/intake/web/chat"
SECRET = "test-signing-secret-at-least-32-chars-long"
AGENT_SECRET = "agent-secret-for-tests"
FIRST = "No water in our taps for three days at Vazirabad, Nanded, near Ganesh temple"


def _client(agent_secret: str | None = AGENT_SECRET) -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(
                environment=Environment.DEVELOPMENT,
                persistence_backend="memory",
                auth_signing_secret=SecretStr(SECRET),
                phone_agent_secret=SecretStr(agent_secret) if agent_secret else None,
                ai_provider="mock",
                embedding_provider="mock",
                rate_limit_enabled=False,
            )
        )
    )


def _send(
    client: TestClient,
    action: str,
    message: str | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    body = {"session_id": "call-1", "action": action, "message": message, "language": "en"}
    response = client.post(URL, json=body, headers=headers)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def _citizen_token(caller_ref: str | None) -> dict[str, str]:
    token = create_signed_token(
        actor_id="account-1",
        role=Role.STUDENT,
        signing_secret=SECRET,
        scopes=("complaints:read",),
        channel="web",
        channel_user_ref="account-1",
        caller_ref=caller_ref,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize(
    ("sent", "in_app"),
    [("+919822011223", True), ("09822011223", True), ("9822011223", True), ("anonymous", False)],
)
def test_a_call_to_the_agent_appears_in_the_app_of_its_number(sent: str, in_app: bool) -> None:
    with _client() as client:
        agent = {"X-Phone-Agent-Secret": AGENT_SECRET, "X-Caller-Number": sent}
        _send(client, "message", FIRST, agent)
        filed = _send(client, "confirm", headers=agent)["complaint_id"]
        assert filed

        def listed(caller_ref: str | None) -> list[str]:
            answer = client.get("/api/v1/citizen/complaints", headers=_citizen_token(caller_ref))
            assert answer.status_code == 200, answer.text
            return [item["complaint_id"] for item in answer.json()["items"]]

        assert listed("919822011223") == ([filed] if in_app else [])
        assert listed("919822011224") == listed(None) == []


@pytest.mark.parametrize("secret", [None, "", "wrong", "wröng"])
def test_a_callers_number_needs_the_secret_of_the_agent(secret: str | None) -> None:
    headers = {"X-Caller-Number": "+919822011223"}
    if secret is not None:
        headers["X-Phone-Agent-Secret"] = secret
    raw = {name: value.encode() for name, value in headers.items()}
    body = {"session_id": "call-1", "action": "message", "message": FIRST}
    for agent_secret in (AGENT_SECRET, None):
        with _client(agent_secret) as client:
            answer = client.post(URL, json=body, headers=cast(Any, raw))
            assert (answer.status_code, answer.json()["code"]) == (
                401,
                "invalid_phone_agent_secret",
            )


def test_corrected_complaint_replaces_the_old_place() -> None:
    with _client() as client:
        first = _send(client, "message", FIRST)
        assert first["draft"]["location"] == "Ganesh temple, Vazirabad, Nanded"
        corrected = _send(client, "message", FIRST.replace("Vazirabad", "Shrinagar"))
        assert "Vazirabad" not in str(corrected)
        assert corrected["draft"]["location"] == "Ganesh temple, Shrinagar, Nanded"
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


def test_a_second_grievance_in_the_same_chat_is_filed_separately() -> None:
    with _client() as client:
        _send(client, "message", FIRST)
        first = _send(client, "confirm")["complaint_id"]
        _send(client, "message", "The street light at Shrinagar, Nanded is broken since Monday")
        second = _send(client, "confirm")["complaint_id"]
        assert second and second != first


def test_short_answer_after_a_finished_draft_keeps_it_and_can_be_filed() -> None:
    with _client() as client:
        first = _send(client, "message", FIRST)["draft"]
        reply = _send(client, "message", "5 days")
        assert reply["state"] == "confirmation"
        assert reply["draft"]["description"] == f"{FIRST}\n5 days"
        assert reply["draft"]["category_code"] == first["category_code"]
        assert reply["draft"]["location"] == first["location"]
        # A repeat of the same words changes nothing.
        assert _send(client, "message", "5 days")["draft"] == reply["draft"]
        assert _send(client, "confirm")["complaint_id"]


@pytest.mark.parametrize(
    ("landmark", "locality", "expected"),
    [
        ("City school", None, "City school, Ganesh temple, Vazirabad, Nanded"),
        (None, "Shrinagar", "Shrinagar"),
        (None, "Vazirabad", "Ganesh temple, Vazirabad, Nanded"),
    ],
)
def test_reply_that_names_only_a_place_updates_the_finished_draft(
    monkeypatch: pytest.MonkeyPatch, landmark: str | None, locality: str | None, expected: str
) -> None:
    text = "Please note the place I just told you"
    original = MockAIModelProvider.generate_structured

    async def names_no_problem(self: MockAIModelProvider, **kwargs: Any) -> Any:
        result = await original(self, **kwargs)
        if isinstance(result.parsed, StructuredGrievanceExtraction) and text in str(kwargs):
            parsed = result.parsed.model_copy(
                update={
                    "missing_information": ("description",),
                    "location": ExtractedLocation(landmark=landmark, locality=locality),
                }
            )
            return replace(result, parsed=parsed)
        return result

    monkeypatch.setattr(MockAIModelProvider, "generate_structured", names_no_problem)
    with _client() as client:
        _send(client, "message", FIRST)
        reply = _send(client, "message", text)
        assert reply["state"] == "confirmation"
        assert reply["draft"]["location"] == expected
        assert text in reply["draft"]["description"]
        assert _send(client, "confirm")["complaint_id"]


def test_problem_type_can_be_given_in_the_callers_own_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def down(*_: Any, **__: Any) -> Any:
        raise AIProviderUnavailableError("offline", code="ai_provider_unavailable")

    with _client() as client:
        with monkeypatch.context() as offline:
            offline.setattr(MockAIModelProvider, "generate_structured", down)
            first = _send(client, "message", "Please help us at Vazirabad, Nanded")
        assert first["state"] == "category"
        # A wrong number is asked again and is not added to the complaint.
        assert _send(client, "message", "999")["draft"] == first["draft"]
        reply = _send(client, "message", "there is no water in our taps near Ganesh temple")
        assert reply["state"] == "confirmation"
        assert reply["draft"]["category_code"]
        assert "Please help us" in reply["draft"]["description"]
        assert _send(client, "confirm")["complaint_id"]
