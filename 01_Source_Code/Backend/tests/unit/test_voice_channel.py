"""Phone call intake: signatures, conversation flow, privacy, and SMS."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
from collections.abc import Iterator, Mapping
from dataclasses import replace
from typing import Any, Literal, TypeVar
from urllib.parse import parse_qsl, urlencode, urlsplit
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr, ValidationError

from app.ai.providers.base import AIModelProvider, AIProviderUnavailableError
from app.ai.providers.mock import MockAIModelProvider
from app.api.container import ServiceContainer
from app.channels.voice.client import SmsTransportError, TwilioSmsTransport
from app.channels.voice.handlers import caller_number
from app.channels.voice.messages import spell
from app.core.config import Settings
from app.main import create_app
from app.models.complaint import ComplaintRecord
from app.models.enums import Channel, Environment, Language, NotificationChannel
from tests.conftest import make_test_container
from tests.official_seed import seed_talukas

pytestmark = pytest.mark.unit

TModel = TypeVar("TModel", bound=BaseModel)

BASE_URL = "https://calls.example.org"
AUTH_TOKEN = "test-twilio-token"
PHONE = "+919812345678"
OWNER = "919812345678"
CLEAR_COMPLAINT = "The WiFi in the library reading room, Block B has not worked for four days"


def signature(url: str, form: Mapping[str, str], token: str = AUTH_TOKEN) -> str:
    """Sign independently of the application, following Twilio's published algorithm."""
    text = url + "".join(key + form[key] for key in sorted(form))
    digest = hmac.new(token.encode(), text.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


class RecordingSms:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send_sms(self, *, to_number: str, body: str) -> str:
        self.sent.append((to_number, body))
        return f"SM{len(self.sent)}"


class ScriptedAI(MockAIModelProvider):
    """Mock AI that can be slow, down, or unable to choose a category."""

    def __init__(self, *, delay: float = 0.0, down: bool = False, no_category: bool = False):
        super().__init__(model_name="scripted")
        self.delay = delay
        self.down = down
        self.no_category = no_category

    async def generate_structured(
        self,
        *,
        task: Literal["extract", "classify"],
        prompt_version: str,
        system_prompt: str,
        input_payload: Mapping[str, Any],
        output_schema: type[TModel],
    ) -> Any:
        await asyncio.sleep(self.delay)
        if self.down:
            raise AIProviderUnavailableError("down", code="ai_down")
        result = await super().generate_structured(
            task=task,
            prompt_version=prompt_version,
            system_prompt=system_prompt,
            input_payload=input_payload,
            output_schema=output_schema,
        )
        if self.no_category and task == "classify":
            unknown = result.parsed.model_copy(update={"category_code": None})
            return replace(result, parsed=unknown)
        return result


class Phone:
    """Plays Twilio: signs each webhook and follows the action URL in the last TwiML."""

    def __init__(self, client: TestClient, *, sid: str = "CA1", raw_from: str = PHONE) -> None:
        self.client = client
        self.identity = {"CallSid": sid, "From": raw_from}
        self.url = f"{BASE_URL}/api/v1/channels/voice/incoming"
        self.root = ET.Element("Response")
        self.raw = ""

    def post(self, **fields: str) -> Phone:
        form = {**self.identity, **fields}
        parts = urlsplit(self.url)
        response = self.client.post(
            f"{parts.path}?{parts.query}" if parts.query else parts.path,
            content=urlencode(form),
            headers={
                "content-type": "application/x-www-form-urlencoded",
                "x-twilio-signature": signature(self.url, form),
            },
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("application/xml")
        self.raw = response.text
        self.root = ET.fromstring(response.text)  # noqa: S314 - our own output
        gather = self.root.find("Gather")
        redirect = self.root.find("Redirect")
        if gather is not None:
            self.url = gather.attrib["action"]
        elif redirect is not None:
            self.url = redirect.text or ""
        return self

    def press(self, digit: str) -> Phone:
        return self.post(Digits=digit)

    def say(self, words: str) -> Phone:
        return self.post(SpeechResult=words, Confidence="0.9")

    def wait_for_ai(self, limit: int = 10) -> Phone:
        for _ in range(limit):
            if self.root.find("Redirect") is None:
                return self
            self.post()
        raise AssertionError("the call never left the wait step")

    @property
    def gather(self) -> dict[str, str]:
        gather = self.root.find("Gather")
        assert gather is not None, self.raw
        return gather.attrib

    @property
    def spoken(self) -> str:
        return " ".join(say.text or "" for say in self.root.iter("Say"))

    @property
    def ended(self) -> bool:
        return self.root.find("Hangup") is not None


def voice_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "voice_provider": "twilio",
        "twilio_account_sid": "AC123",
        "twilio_auth_token": SecretStr(AUTH_TOKEN),
        "twilio_phone_number": "+15005550006",
        "voice_public_base_url": BASE_URL,
        "voice_fallback_category_code": "other_general",
        **overrides,
    }
    return Settings.for_testing(**values)


class Line:
    """A running app plus the doubles a test wants to inspect."""

    def __init__(
        self, *, ai: AIModelProvider | None = None, settings: Settings | None = None
    ) -> None:
        self.sms = RecordingSms()
        self.settings = settings or voice_settings()
        self.container: ServiceContainer = make_test_container(
            self.settings, ai_provider=ai, sms_transport=self.sms
        )
        self.client = TestClient(create_app(settings=self.settings, container=self.container))

    def complaints(self, owner: str = OWNER) -> list[ComplaintRecord]:
        found = asyncio.run(
            self.container.complaint_repository.list_by_channel_user(
                originating_channel=Channel.VOICE, channel_user_ref=owner, limit=50
            )
        )
        return list(found)


@pytest.fixture
def line() -> Iterator[Line]:
    running = Line()
    with running.client:
        yield running


def test_signature_rejects_missing_tampered_and_wrong_token(line: Line) -> None:
    path = "/api/v1/channels/voice/incoming"
    form = {"CallSid": "CA1", "From": PHONE}
    good = signature(f"{BASE_URL}{path}", form)
    for sent_form, header in (
        (form, None),
        ({**form, "From": "+911111111111"}, good),
        (form, signature(f"{BASE_URL}{path}", form, token="wrong")),
        (form, "ünsigned".encode().decode("latin-1")),
    ):
        headers = {b"x-twilio-signature": header.encode("latin-1")} if header else None
        response = line.client.post(path, data=sent_form, headers=headers)
        assert response.status_code == 401
        assert response.json()["code"] == "invalid_twilio_signature"
    # The turn counter is part of the signed address.
    turn = "/api/v1/channels/voice/turn"
    signed = signature(f"{BASE_URL}{turn}?n=5&m=0", form)
    response = line.client.post(
        f"{turn}?n=1&m=0", data=form, headers={"x-twilio-signature": signed}
    )
    assert response.status_code == 401


def test_channel_is_off_by_default_and_oversized_bodies_are_refused(line: Line) -> None:
    settings = Settings.for_testing()
    app = create_app(settings=settings, container=make_test_container(settings))
    with TestClient(app) as client:
        assert client.post("/api/v1/channels/voice/incoming").status_code == 503
    too_big = line.client.post("/api/v1/channels/voice/incoming", content=b"a" * 70_000)
    assert too_big.json()["code"] == "webhook_payload_too_large"


@pytest.mark.parametrize(
    ("key", "language", "locale", "words"),
    [
        ("1", Language.EN, "en-IN", CLEAR_COMPLAINT),
        ("2", Language.HI, "hi-IN", "पुस्तकालय ब्लॉक B में चार दिनों से वाईफाई नहीं चल रहा है"),
        ("3", Language.MR, "mr-IN", "ग्रंथालय ब्लॉक B मध्ये चार दिवसांपासून वायफाय बंद आहे"),
    ],
)
def test_caller_files_a_complaint_in_each_language(
    line: Line, key: str, language: Language, locale: str, words: str
) -> None:
    phone = Phone(line.client).post()
    assert phone.gather["input"] == "dtmf"
    assert {say.attrib["language"] for say in phone.root.iter("Say")} == {"en-IN", "hi-IN", "mr-IN"}

    phone.press(key)
    assert phone.gather["input"] == "dtmf speech"
    assert phone.gather["language"] == locale
    phone.say(words).wait_for_ai()
    while phone.gather["input"] == "speech":
        assert phone.gather["language"] == locale
        phone.say("Block B, Nanded").wait_for_ai()

    assert words in phone.spoken
    assert not line.complaints()
    phone.press("1")
    assert phone.ended

    [record] = line.complaints()
    assert record.language == language
    assert record.originating_channel == Channel.VOICE
    assert phone.spoken.count(spell(record.complaint_id)) == 2
    [(to_number, body)] = line.sms.sent
    assert to_number == PHONE
    assert record.complaint_id in body
    assert words not in body


def reach_confirmation(phone: Phone, words: str = CLEAR_COMPLAINT) -> Phone:
    phone.post().press("1").say(words).wait_for_ai()
    while phone.gather["input"] == "speech":
        phone.say("Block B, Nanded").wait_for_ai()
    assert phone.gather["input"] == "dtmf"
    return phone


def test_repeated_confirm_files_one_complaint(line: Line) -> None:
    phone = reach_confirmation(Phone(line.client))
    confirm_url = phone.url
    phone.press("1")
    phone.url = confirm_url
    phone.press("1")
    assert phone.ended
    assert len(line.complaints()) == 1
    assert len(line.sms.sent) == 1


def test_missing_location_is_asked_and_kept(line: Line) -> None:
    phone = Phone(line.client).post().press("1").say("The garbage has not been collected at all")
    phone.wait_for_ai()
    assert "Where is the problem" in phone.spoken
    phone.say("Vazirabad Chowk").wait_for_ai()
    while phone.gather["input"] == "speech":
        phone.say("since four days").wait_for_ai()
    phone.press("1")
    assert line.complaints()[0].location == "Vazirabad Chowk"


@pytest.mark.parametrize(
    ("answer", "place"),
    [("Bhokar", "Vazirabad Chowk, Bhokar"), ("", "Vazirabad Chowk")],
)
def test_unknown_place_asks_the_taluka_once_and_silence_is_accepted(
    line: Line, answer: str, place: str
) -> None:
    asyncio.run(seed_talukas(line.container, "Bhokar"))
    # The shared test container leaves this out; the real one has it.
    line.container.complaint_service._routing_service = line.container.routing_service
    phone = Phone(line.client).post().press("1").say("The garbage has not been collected at all")
    phone.wait_for_ai()
    phone.say("Vazirabad Chowk").wait_for_ai()
    while "Which taluka" not in phone.spoken:
        assert phone.gather["input"] == "speech"
        phone.say("since four days").wait_for_ai()
    phone.say(answer)
    assert phone.gather["input"] == "dtmf"
    phone.press("1")
    assert line.complaints()[0].location == place


def test_say_again_and_cancel(line: Line) -> None:
    phone = reach_confirmation(Phone(line.client))
    phone.press("2")
    assert phone.gather["input"] == "dtmf speech"
    second = "The street light near the main gate, Block C has been broken for a week"
    phone.say(second).wait_for_ai()
    while phone.gather["input"] == "speech":
        phone.say("Block C").wait_for_ai()
    assert second in phone.spoken
    assert CLEAR_COMPLAINT not in phone.spoken
    phone.press("3")
    assert phone.ended
    assert "cancelled" in phone.spoken
    assert not line.complaints()


def test_silence_ends_the_call_and_long_calls_are_capped(line: Line) -> None:
    silent = Phone(line.client).post().press("1")
    silent.post()
    assert "did not get that" in silent.spoken
    silent.post().post()
    assert silent.ended

    chatty = Phone(line.client, sid="CA2").post().press("1")
    for _ in range(20):
        if chatty.ended:
            break
        chatty.press("2")
    assert chatty.ended


def test_slow_ai_keeps_the_caller_on_the_line() -> None:
    line = Line(ai=ScriptedAI(delay=0.2))
    with line.client:
        phone = Phone(line.client).post().press("1").say(CLEAR_COMPLAINT)
        assert "One moment" in phone.spoken
        phone.wait_for_ai()
        assert not phone.ended


@pytest.mark.parametrize("ai", [ScriptedAI(down=True), ScriptedAI(delay=30)])
def test_complaint_is_still_registered_without_ai(ai: ScriptedAI) -> None:
    line = Line(ai=ai)
    with line.client:
        phone = Phone(line.client).post().press("1").say(CLEAR_COMPLAINT).wait_for_ai()
        assert "Where is the problem" in phone.spoken
        phone.say("Block B, Nanded")
        assert "An officer will choose" in phone.spoken
        phone.press("1")
        [record] = line.complaints()
        assert record.category_code == "other_general"
        assert record.description == CLEAR_COMPLAINT


def test_unknown_category_asks_once_then_falls_back() -> None:
    line = Line(ai=ScriptedAI(no_category=True))
    with line.client:
        phone = Phone(line.client).post().press("1").say(CLEAR_COMPLAINT).wait_for_ai()
        heard = [phone.spoken]
        while phone.gather["input"] == "speech":
            phone.say("It is in Block B").wait_for_ai()
            heard.append(phone.spoken)
        assert sum("other words" in text for text in heard) == 1
        assert "An officer will choose" in phone.spoken
        assert f"{CLEAR_COMPLAINT} It is in Block B" in phone.spoken


def test_no_fallback_category_apologises_instead_of_guessing() -> None:
    line = Line(ai=ScriptedAI(down=True), settings=voice_settings(voice_fallback_category_code=""))
    with line.client:
        phone = Phone(line.client).post().press("1").say(CLEAR_COMPLAINT).wait_for_ai()
        assert phone.ended
        assert "could not register" in phone.spoken


@pytest.mark.parametrize("raw_from", ["anonymous", "", "+266696687", "client:web"])
def test_hidden_callers_never_share_an_identity(line: Line, raw_from: str) -> None:
    assert caller_number(raw_from) is None
    first = reach_confirmation(Phone(line.client, sid="CA10", raw_from=raw_from)).press("1")
    assert "SMS" not in first.spoken
    second = Phone(line.client, sid="CA11", raw_from=raw_from).post().press("1").press("2")
    assert "hidden" in second.spoken
    assert len(line.complaints("anonymous:CA10")) == 1
    assert not line.sms.sent


def test_two_calls_from_one_number_do_not_mix(line: Line) -> None:
    first = reach_confirmation(Phone(line.client, sid="CA20"))
    second = Phone(line.client, sid="CA21").post().press("3")
    assert second.gather["language"] == "mr-IN"
    first.press("1")
    assert line.complaints()[0].language == Language.EN


def test_status_covers_only_the_callers_own_complaints(line: Line) -> None:
    reach_confirmation(Phone(line.client, sid="CA30")).press("1")
    [record] = line.complaints()

    own = Phone(line.client, sid="CA31").post().press("1").press("2")
    assert spell(record.complaint_id) in own.spoken
    assert record.category_label in own.spoken
    assert record.description not in own.spoken
    assert own.gather["input"] == "dtmf speech"

    other = Phone(line.client, sid="CA32", raw_from="+919800000000").post().press("1").press("2")
    assert "no complaints" in other.spoken


def test_status_hides_the_topic_of_protected_complaints(
    line: Line, monkeypatch: pytest.MonkeyPatch
) -> None:
    reach_confirmation(Phone(line.client, sid="CA40")).press("1")
    [record] = line.complaints()

    async def protected(**_: object) -> bool:
        return True

    monkeypatch.setattr(line.container.notification_service, "is_complaint_sensitive", protected)
    phone = Phone(line.client, sid="CA41").post().press("1").press("2")
    assert spell(record.complaint_id) in phone.spoken
    assert record.category_label not in phone.spoken


def test_failures_are_spoken_not_returned_as_http_errors(
    line: Line, monkeypatch: pytest.MonkeyPatch
) -> None:
    phone = reach_confirmation(Phone(line.client))

    async def broken(**_: object) -> None:
        raise RuntimeError("database down")

    monkeypatch.setattr(line.container.intake_service, "submit_confirmed_complaint", broken)
    phone.press("1")
    assert phone.ended
    assert "technical problem" in phone.spoken


def test_abandoned_calls_are_deleted_after_half_an_hour(line: Line) -> None:
    store = line.container.voice_handler._store
    Phone(line.client, sid="CA50").post().press("1").say(CLEAR_COMPLAINT)
    line.container.clock.advance(seconds=31 * 60)  # type: ignore[attr-defined]
    Phone(line.client, sid="CA51").post()
    assert asyncio.run(store.get("CA50")) is None
    assert asyncio.run(store.get("CA51")) is not None


def test_sms_is_on_by_default_only_for_phone_complaints(line: Line) -> None:
    service = line.container.notification_service
    for channel in Channel:
        prefs = asyncio.run(service.get_preferences(channel=channel, user_ref=OWNER))
        assert prefs.sms_enabled is (channel == Channel.VOICE)
        chosen = service._resolve_default_channels(originating_channel=channel, prefs=None)
        assert (NotificationChannel.SMS in chosen) is (channel == Channel.VOICE)


def test_caller_can_sign_in_on_the_web_with_a_code_sent_by_sms() -> None:
    line = Line(settings=voice_settings(auth_signing_secret=SecretStr("s" * 40)))
    with line.client:
        reach_confirmation(Phone(line.client)).press("1")
        [record] = line.complaints()
        response = line.client.post(
            "/api/v1/auth/citizen/challenge",
            json={
                "complaint_id": record.complaint_id,
                "originating_channel": "voice",
                "channel_user_ref": OWNER,
            },
        )
        assert response.status_code < 300, response.text
        assert "verification code" in line.sms.sent[-1][1]


@pytest.mark.parametrize(
    ("status", "retryable"), [(201, None), (400, False), (429, True), (503, True)]
)
async def test_twilio_sms_request_and_errors(status: int, retryable: bool | None) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={"sid": "SM9"})

    transport = TwilioSmsTransport(
        account_sid="AC123",
        auth_token=SecretStr(AUTH_TOKEN),
        from_number="+15005550006",
        http_transport=httpx.MockTransport(answer),
    )
    if retryable is None:
        assert await transport.send_sms(to_number=PHONE, body="नमस्कार") == "SM9"
    else:
        with pytest.raises(SmsTransportError) as error:
            await transport.send_sms(to_number=PHONE, body="hello")
        assert error.value.retryable is retryable
        assert AUTH_TOKEN not in str(error.value)
    assert seen[0].url.path == "/2010-04-01/Accounts/AC123/Messages.json"
    assert dict(parse_qsl(seen[0].content.decode()))["To"] == PHONE


def test_production_refuses_plain_http_callbacks() -> None:
    with pytest.raises(ValidationError, match="VOICE_PUBLIC_BASE_URL"):
        voice_settings(
            environment=Environment.PRODUCTION,
            persistence_backend="postgres",
            rate_limit_enabled=True,
            cors_allowed_origins=["https://example.org"],
            database_ssl_mode="require",
            voice_public_base_url="http://example.org",
        )
