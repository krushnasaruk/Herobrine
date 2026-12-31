"""Agent 1 intake behaviour: conversation, overlap, restart, deduplication, voice, and web gaps."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from telegram import Update

from app.ai.providers.base import AIProviderUnavailableError
from app.ai.stt import SpeechTranscriptionResult, build_stt_provider
from app.api.container import ServiceContainer, build_default_container
from app.channels.telegram import handlers as telegram_handlers
from app.channels.telegram.adapter import TelegramBotAdapter
from app.channels.telegram.conversation import ConversationSession, ConversationState
from app.channels.telegram.handlers import (
    IncomingTelegramEvent,
    IncomingTelegramEventType,
    OutgoingTelegramAction,
    TelegramUpdateHandler,
)
from app.channels.telegram.messages import triage_working_message
from app.core.config import Settings
from app.core.errors import ServiceUnavailableError, ValidationAppError
from app.core.security import ActorContext, create_signed_token
from app.main import create_app
from app.models.enums import Channel, Language, Role, UrgencyLevel, WebhookProcessingStatus
from app.models.phase8 import WebhookEventRecord
from tests.official_seed import seed_official, seed_talukas

pytestmark = pytest.mark.unit

GARBAGE_MR = "आमच्या भागात आठवडाभरापासून कचरा उचललेला नाही."


def _event(
    user: str, text: str | None = None, *, cb: str | None = None, cmd: str | None = None
) -> IncomingTelegramEvent:
    kind = (
        IncomingTelegramEventType.CALLBACK
        if cb
        else IncomingTelegramEventType.COMMAND
        if cmd
        else IncomingTelegramEventType.TEXT
    )
    return IncomingTelegramEvent(
        user_key=user, chat_id=user, event_type=kind, text=text, callback_data=cb, command=cmd
    )


async def _container(**overrides: Any) -> ServiceContainer:
    container = build_default_container(
        Settings.for_testing(persistence_backend="memory", **overrides)
    )
    await seed_official(container)
    return container


def _gate_provider(container: ServiceContainer, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Hold each model call until its message is released, to stage overlapping turns."""
    real = container.ai_provider.generate_structured
    gates: dict[str, asyncio.Event] = {}
    started: dict[str, asyncio.Event] = {}

    def flat(text: str) -> str:
        # The advisory filter joins the citizen's lines before the model sees them.
        return " ".join(text.split())

    async def gated(**kwargs: Any) -> Any:
        message = kwargs["input_payload"].get("message")
        if message is not None:
            message = flat(message)
            started.setdefault(message, asyncio.Event()).set()
            await gates.setdefault(message, asyncio.Event()).wait()
        return await real(**kwargs)

    monkeypatch.setattr(container.ai_provider, "generate_structured", gated)
    return SimpleNamespace(
        wait_started=lambda m: started.setdefault(flat(m), asyncio.Event()).wait(),
        release=lambda m: gates.setdefault(flat(m), asyncio.Event()).set(),
    )


async def test_plain_marathi_text_starts_the_conversation_and_asks_for_the_location() -> None:
    container = await _container()
    actions = await container.telegram_handler.handle_event(_event("1", GARBAGE_MR))
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.state == ConversationState.CLARIFICATION
    assert session.pending_clarification_field == "location"
    assert session.asked_fields == ("location",)
    assert "ठिकाण" in actions[0].text

    actions = await container.telegram_handler.handle_event(_event("1", "भोकर, शिवाजी चौक"))
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.state == ConversationState.CONFIRMATION
    assert session.category_code == "c006"
    assert session.location == "भोकर, शिवाजी चौक"
    assert session.ai_decision_id is not None

    done = await container.telegram_handler.handle_event(_event("1", cb="action:confirm"))
    record = (
        await container.complaint_service.list_for_channel_user(
            originating_channel=Channel.TELEGRAM, channel_user_ref="1"
        )
    )[0]
    assert record.complaint_id in done[0].text
    # The confidence of the citizen's own triage, not a missing one, reached the policy.
    decisions = await container.policy_repository.list_decisions_for_complaint(record.complaint_id)
    assert decisions
    assert all(d.confidence_input is not None for d in decisions)


async def test_short_idle_text_and_disabled_ai_do_not_start_a_triage() -> None:
    container = await _container()
    assert "/start" in (await container.telegram_handler.handle_event(_event("1", "hi")))[0].text
    off = await _container(ai_triage_enabled=False)
    reply = await off.telegram_handler.handle_event(_event("1", GARBAGE_MR))
    assert "/start" in reply[0].text


async def test_second_message_during_triage_is_added_and_only_the_last_run_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()
    gate = _gate_provider(container, monkeypatch)
    first, second = "The garbage has not been collected", "It is near Shivaji Chowk, Bhokar"
    run1 = asyncio.create_task(container.telegram_handler.handle_event(_event("1", first)))
    await gate.wait_started(first)
    combined = f"{first}\n{second}"
    run2 = asyncio.create_task(container.telegram_handler.handle_event(_event("1", second)))
    await gate.wait_started(combined)
    gate.release(first)
    assert await run1 == ()
    gate.release(combined)
    review, proof_question = await run2
    assert combined in review.text
    assert "Do you have a photo or a video" in proof_question.text
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.description == combined
    assert session.triage_token is None


async def test_cancel_during_triage_wins_and_files_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()
    gate = _gate_provider(container, monkeypatch)
    text = "Streetlight broken near Shivaji Chowk, Bhokar"
    run = asyncio.create_task(container.telegram_handler.handle_event(_event("1", text)))
    await gate.wait_started(text)
    await container.telegram_handler.handle_event(_event("1", cmd="cancel"))
    gate.release(text)
    await run
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.state == ConversationState.CANCELLED
    assert session.description is None


async def test_restart_during_triage_keeps_what_the_citizen_wrote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()
    gate = _gate_provider(container, monkeypatch)
    text = "Streetlight broken for three days"
    run = asyncio.create_task(container.telegram_handler.handle_event(_event("1", text)))
    await gate.wait_started(text)
    run.cancel()  # the process dies mid-call; only the store survives
    with pytest.raises(asyncio.CancelledError):
        await run

    monkeypatch.undo()
    restarted = TelegramUpdateHandler(
        complaint_service=container.complaint_service,
        conversation_store=container.conversation_store,
        clock=container.clock,
        settings=container.settings,
        ai_triage_service=container.ai_triage_service,
    )
    await restarted.handle_event(_event("1", "Near Shivaji Chowk, Bhokar"))
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.description == f"{text}\nNear Shivaji Chowk, Bhokar"


async def test_two_citizens_at_once_do_not_wait_for_or_see_each_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()
    gate = _gate_provider(container, monkeypatch)
    slow, quick = "Garbage pile near Loha bazaar road", "Streetlight broken at Mukhed bus stand"
    run = asyncio.create_task(container.telegram_handler.handle_event(_event("1", slow)))
    await gate.wait_started(slow)
    gate.release(quick)
    await asyncio.wait_for(container.telegram_handler.handle_event(_event("2", quick)), 5)
    gate.release(slow)
    await run
    one = await container.conversation_store.get("1")
    two = await container.conversation_store.get("2")
    assert one is not None and two is not None
    assert one.description == slow
    assert two.description == quick


async def test_model_failure_falls_back_to_manual_selection_without_losing_the_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()

    async def down(**_: Any) -> Any:
        raise AIProviderUnavailableError("offline", code="ai_provider_busy")

    monkeypatch.setattr(container.ai_provider, "generate_structured", down)
    actions = await container.telegram_handler.handle_event(_event("1", GARBAGE_MR))
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.state == ConversationState.CATEGORY
    assert session.description == GARBAGE_MR
    assert "जतन केलं आहे" in actions[0].text


async def test_slow_triage_sends_one_working_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(telegram_handlers, "_WORKING_NOTICE_AFTER_SECONDS", 0.01)
    container = await _container()
    gate = _gate_provider(container, monkeypatch)
    notices: list[OutgoingTelegramAction] = []

    async def on_progress(action: OutgoingTelegramAction) -> None:
        notices.append(action)
        gate.release(GARBAGE_MR)

    await container.telegram_handler.handle_event(_event("1", GARBAGE_MR), on_progress=on_progress)
    assert [n.text for n in notices] == [triage_working_message(Language.MR)]


async def test_working_notice_uses_the_language_the_citizen_picked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(telegram_handlers, "_WORKING_NOTICE_AFTER_SECONDS", 0.01)
    container = await _container()
    now = container.clock.now_utc()
    await container.conversation_store.save(
        ConversationSession(
            user_key="1",
            state=ConversationState.DESCRIPTION,
            intake_mode="ai",
            language=Language.MR,
            language_chosen=True,
            created_at=now,
            updated_at=now,
        )
    )
    text = "Garbage has not been collected in our lane"
    gate = _gate_provider(container, monkeypatch)
    notices: list[OutgoingTelegramAction] = []

    async def on_progress(action: OutgoingTelegramAction) -> None:
        notices.append(action)
        gate.release(text)

    await container.telegram_handler.handle_event(_event("1", text), on_progress=on_progress)
    assert [n.text for n in notices] == [triage_working_message(Language.MR)]


def _update(update_id: int, message: dict[str, Any]) -> Update:
    update = Update.de_json(
        {
            "update_id": update_id,
            "message": {
                "message_id": update_id,
                "date": 1_700_000_000,
                "chat": {"id": 7, "type": "private"},
                "from": {"id": 7, "is_bot": False, "first_name": "Synthetic"},
                **message,
            },
        },
        bot=None,
    )
    assert update is not None
    return update


async def test_repeated_polled_update_is_processed_once() -> None:
    container = await _container()
    update = _update(501, {"text": "Streetlight broken at Mukhed bus stand"})
    assert await container.telegram_adapter.process_polled_update(update)
    assert await container.telegram_adapter.process_polled_update(update) == ()


async def test_claim_is_reclaimed_only_after_the_first_worker_is_presumed_dead() -> None:
    container = await _container()
    now = datetime(2026, 12, 1, tzinfo=UTC)

    def claim(at: datetime) -> WebhookEventRecord:
        return WebhookEventRecord(
            channel=Channel.TELEGRAM,
            external_message_id="tg:9",
            event_kind="inbound_message",
            channel_user_key_masked="x",
            payload_hash="0" * 64,
            processing_status=WebhookProcessingStatus.RECEIVED,
            received_at=at,
        )

    repo = container.webhook_event_repository
    assert await repo.try_claim_event(claim(now)) is True
    assert await repo.try_claim_event(claim(now + timedelta(minutes=5))) is False
    assert await repo.try_claim_event(claim(now + timedelta(minutes=11))) is True


class _FakeBotSender:
    """Reply sender whose bot returns fixed audio bytes instead of calling Telegram."""

    def __init__(self) -> None:
        self.sent: list[OutgoingTelegramAction] = []

    def _resolve_bot(self) -> Any:
        async def download() -> bytearray:
            return bytearray(b"audio")

        async def get_file(_: str) -> Any:
            return SimpleNamespace(download_as_bytearray=download)

        return SimpleNamespace(get_file=get_file)

    async def send_actions(
        self, actions: tuple[OutgoingTelegramAction, ...], *, callback_query_id: str | None = None
    ) -> None:
        self.sent.extend(actions)


class _FixedSTT:
    def __init__(self, outcome: SpeechTranscriptionResult | Exception) -> None:
        self._outcome = outcome

    async def transcribe(self, **_: Any) -> SpeechTranscriptionResult:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


@pytest.mark.parametrize(
    ("outcome", "expected", "starts"),
    [
        (
            SpeechTranscriptionResult(
                transcript="Streetlight broken at Mukhed bus stand", provider_name="t"
            ),
            "Streetlight broken at Mukhed bus stand",
            True,
        ),
        (
            SpeechTranscriptionResult(transcript="canned", provider_name="m", is_mock=True),
            "I cannot listen to voice notes right now",
            False,
        ),
        (
            ServiceUnavailableError("down", code="stt_unavailable"),
            "I cannot listen to voice notes right now",
            False,
        ),
        (
            ValidationAppError("quiet", code="empty_transcript"),
            "I could not hear that clearly",
            False,
        ),
    ],
)
async def test_voice_note_is_transcribed_or_refused_but_never_invented(
    outcome: SpeechTranscriptionResult | Exception, expected: str, starts: bool
) -> None:
    container = await _container()
    sender = _FakeBotSender()
    adapter = TelegramBotAdapter(
        handler=container.telegram_handler,
        reply_sender=sender,
        settings=container.settings,
        stt_provider=_FixedSTT(outcome),
    )
    voice = {"voice": {"file_id": "f", "file_unique_id": "u", "duration": 4}}
    await adapter.process_update(_update(1, voice))
    assert expected in sender.sent[0].text
    session = await container.conversation_store.get("7")
    assert (session is not None) is starts


async def test_unconfigured_speech_recognition_refuses_instead_of_returning_canned_text() -> None:
    for provider in ("disabled", "openai"):
        stt = build_stt_provider(Settings.for_testing(stt_provider=provider, stt_api_key=None))
        with pytest.raises(ServiceUnavailableError):
            await stt.transcribe(audio_bytes=b"x", filename="a.ogg", content_type="audio/ogg")


def _chat(client: TestClient, session: str, message: str = "", **extra: Any) -> dict[str, Any]:
    body = {"session_id": session, "message": message or None, **extra}
    response = client.post("/api/v1/intake/web/chat", json=body)
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


async def test_web_chat_asks_for_missing_details_and_never_invents_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()

    async def down(**_: Any) -> Any:
        raise AIProviderUnavailableError("offline", code="ai_provider_unavailable")

    monkeypatch.setattr(container.ai_provider, "generate_structured", down)
    with TestClient(create_app(settings=container.settings, container=container)) as client:
        first = _chat(client, "web-gap-1", GARBAGE_MR)
        assert first["state"] == "category"
        assert first["draft"]["category_code"] is None
        assert first["draft"]["location"] is None
        assert "क्रमांक" in first["reply"]

        early = client.post(
            "/api/v1/intake/web/chat", json={"session_id": "web-gap-1", "action": "confirm"}
        )
        assert early.status_code == 422

        assert _chat(client, "web-gap-1", "999")["state"] == "category"
        chosen = _chat(client, "web-gap-1", "c006")
        assert chosen["state"] == "location"
        ready = _chat(client, "web-gap-1", "भोकर")
        assert ready["requires_confirmation"] is True
        assert ready["draft"]["description"] == GARBAGE_MR
        assert ready["draft"]["location"] == "भोकर"

        filed = _chat(client, "web-gap-1", action="confirm")
        assert filed["complaint_id"]


@pytest.mark.parametrize(
    ("answer", "place", "area"),
    [
        ("भोकरमध्ये", "शिवाजी चौक, भोकरमध्ये", "Bhokar, Nanded"),
        ("माहीत नाही", "शिवाजी चौक, माहीत नाही", None),
    ],
)
async def test_unknown_place_asks_the_taluka_once(
    monkeypatch: pytest.MonkeyPatch, answer: str, place: str, area: str | None
) -> None:
    container = await _container()
    await seed_talukas(container, "Bhokar", "Loha")

    async def down(**_: Any) -> Any:
        raise AIProviderUnavailableError("offline", code="ai_provider_unavailable")

    monkeypatch.setattr(container.ai_provider, "generate_structured", down)
    with TestClient(create_app(settings=container.settings, container=container)) as client:
        _chat(client, "web-taluka-1", GARBAGE_MR)
        _chat(client, "web-taluka-1", "c006")
        asked = _chat(client, "web-taluka-1", "शिवाजी चौक")
        assert asked["state"] == "location"
        assert "तालुक्यात" in asked["reply"]
        assert asked["draft"]["location"] == "शिवाजी चौक"
        ready = _chat(client, "web-taluka-1", answer)
        assert ready["requires_confirmation"] is True
        assert ready["draft"]["location"] == place
        filed = _chat(client, "web-taluka-1", action="confirm")

    admin = ActorContext(actor_id="ADM-1", role=Role.ADMIN)
    detail = await container.complaint_workflow_service.get_staff_complaint_detail(
        admin, filed["complaint_id"], include_rag=False
    )
    assert detail.area_name == area
    assert detail.policy_decisions[0].taluka == ("Bhokar" if area else None)
    # Words are not proof of the place, so they never become the stored area.
    assert detail.record.administrative_unit_id is None


async def test_a_phone_agent_may_confirm_without_answering_the_taluka(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = await _container()
    await seed_talukas(container, "Bhokar")

    async def down(**_: Any) -> Any:
        raise AIProviderUnavailableError("offline", code="ai_provider_unavailable")

    monkeypatch.setattr(container.ai_provider, "generate_structured", down)
    with TestClient(create_app(settings=container.settings, container=container)) as client:
        _chat(client, "web-taluka-2", GARBAGE_MR)
        _chat(client, "web-taluka-2", "c006")
        assert _chat(client, "web-taluka-2", "शिवाजी चौक")["state"] == "location"
        assert _chat(client, "web-taluka-2", action="confirm")["complaint_id"]


@pytest.mark.parametrize("use_ai", [True, False])
async def test_telegram_asks_the_taluka_once_and_then_shows_the_draft(use_ai: bool) -> None:
    container = await _container()
    await seed_talukas(container, "Bhokar", "Nanded")
    now = datetime.now(UTC)
    await container.conversation_store.save(
        ConversationSession(
            user_key="1",
            state=ConversationState.LOCATION,
            intake_mode="ai" if use_ai else "manual",
            language=Language.MR,
            description=GARBAGE_MR,
            category_code="c006",
            category_label="Garbage",
            urgency=UrgencyLevel.NORMAL if use_ai else None,
            created_at=now,
            updated_at=now,
        )
    )
    handle = container.telegram_handler.handle_event
    asked = await handle(_event("1", "शिवाजी चौक"))
    if not use_ai:
        asked = await handle(_event("1", cb="urg:normal"))
    assert "तालुक्यात" in asked[0].text
    review = await handle(_event("1", "भोकर"))
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.state == ConversationState.CONFIRMATION
    assert session.location == "शिवाजी चौक, भोकर"
    assert session.pending_clarification_field is None
    assert "शिवाजी चौक, भोकर" in review[0].text


async def test_a_known_place_is_never_asked_for_its_taluka() -> None:
    container = await _container()
    await seed_talukas(container, "Bhokar")
    text = "Streetlight broken near Shivaji Chowk, Bhokar for two days"
    review = await container.telegram_handler.handle_event(_event("1", text))
    session = await container.conversation_store.get("1")
    assert session is not None and session.state == ConversationState.CONFIRMATION
    assert text in review[0].text


WEB_SECRET = "web-chat-test-secret-with-32-characters!"


async def test_web_chat_belongs_to_the_signed_in_citizen() -> None:
    container = await _container(auth_signing_secret=WEB_SECRET)

    def citizen(actor_id: str, role: Role = Role.STUDENT, **claims: Any) -> dict[str, str]:
        token = create_signed_token(
            actor_id=actor_id,
            role=role,
            signing_secret=WEB_SECRET,
            now=container.clock.now_utc(),
            **claims,
        )
        return {"Authorization": f"Bearer {token}"}

    asha, ravi = citizen("citizen-asha"), citizen("citizen-ravi")
    chat, view = "/api/v1/intake/web/chat", "/api/v1/intake/web/session/shared-id-1"
    message = {
        "session_id": "shared-id-1",
        "message": "Garbage not collected near Loha market for two days",
    }
    confirm = {"session_id": "shared-id-1", "action": "confirm"}
    with TestClient(create_app(settings=container.settings, container=container)) as client:
        draft = client.post(chat, json=message, headers=asha).json()
        assert draft["session_id"] == "shared-id-1"
        assert draft["requires_confirmation"], draft

        # The same session ID opens nothing for another citizen or without a sign-in.
        for headers in (ravi, {}):
            other = client.get(view, headers=headers).json()
            assert (other["state"], other["draft"]) == ("idle", None)
            assert client.post(chat, json=confirm, headers=headers).status_code == 422
        # A reload shows the owner the same draft.
        assert client.get(view, headers=asha).json()["draft"] == draft["draft"]

        # An expired sign-in must not file a complaint nobody can follow.
        expired = {"Authorization": "Bearer not-a-valid-token"}
        assert client.post(chat, json=confirm, headers=expired).status_code == 401
        officer = citizen("officer-1", Role.OFFICER, department_code="d003")
        assert client.post(chat, json=confirm, headers=officer).status_code == 403
        telegram = citizen("telegram:1", channel="telegram", channel_user_ref="1")
        assert client.post(chat, json=confirm, headers=telegram).status_code == 403

        done = client.post(chat, json=confirm, headers=asha).json()
        filed = done["complaint_id"]
        assert done["assigned_department_code"] not in done["reply"]  # a name, not a code
        assert client.get(view, headers=asha).json()["complaint_id"] == filed
        own = client.get(f"/api/v1/citizen/complaints/{filed}", headers=asha)
        assert own.status_code == 200
        assert client.get(f"/api/v1/citizen/complaints/{filed}", headers=ravi).status_code == 403

        # Staff see the AI summary beside the citizen's words, with the recorded confidence.
        detail = client.get(
            f"/api/v1/staff/complaints/{filed}", headers=citizen("boss", Role.SUPERVISOR)
        ).json()
        assert detail["ai_summary"] == draft["draft"]["ai_summary"]
        assert detail["originating_channel"] == "web"
        assert detail["policy_decisions"][0]["confidence_input"] is not None


async def test_marathi_citizen_reads_no_codes_or_added_english() -> None:
    container = await _container()
    handle = container.telegram_handler.handle_event
    await handle(_event("1", "तीन दिवसांपासून कचरा उचलला नाही"))
    session = await container.conversation_store.get("1")
    assert session is not None
    assert session.state.value == "clarification"
    await handle(_event("1", "वजिराबाद, नांदेड"))
    await handle(_event("1", cb="action:confirm"))
    [saved] = await container.complaint_service.list_for_channel_user(
        originating_channel=Channel.TELEGRAM, channel_user_ref="1"
    )
    assert "Clarification" not in saved.description
    notices = await container.notification_repository.list_for_recipient(recipient_user_ref="1")
    assert notices
    assert "awaiting_review" not in notices[0].body
    assert "d003" not in notices[0].body
    assert "विभाग: " in notices[0].body


async def test_changed_text_drops_the_old_summary_and_score() -> None:
    container = await _container()
    handle = container.telegram_handler.handle_event
    await handle(_event("1", "Streetlight broken near Shivaji Chowk, Bhokar for two days"))
    before = await container.conversation_store.get("1")
    assert before is not None
    assert before.ai_summary
    await handle(_event("1", cb="action:edit"))
    await handle(_event("1", cb="edit:description"))
    await handle(_event("1", "The street light pole has fallen on the road"))
    after = await container.conversation_store.get("1")
    assert after is not None
    assert after.description == "The street light pole has fallen on the road"
    assert after.ai_summary is None
    assert after.ai_decision_id is None


async def test_web_chat_second_grievance_in_a_session_gets_its_own_complaint() -> None:
    container = await _container()
    with TestClient(create_app(settings=container.settings, container=container)) as client:
        ids = []
        for text in (
            "Streetlight broken at Mukhed bus stand for two days",
            "Garbage not collected near Loha market for two days",
        ):
            reply = _chat(client, "web-two-1", text)
            assert reply["requires_confirmation"], reply
            ids.append(_chat(client, "web-two-1", action="confirm")["complaint_id"])
        assert ids[0] != ids[1]
