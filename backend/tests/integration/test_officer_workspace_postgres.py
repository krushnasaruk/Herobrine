"""The officer's workspace, department transfers and the message that a problem is solved."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from app.api.v1.auth import get_google_verifier
from app.channels.telegram.handlers import IncomingTelegramEvent, IncomingTelegramEventType
from app.channels.telegram.keyboards import KeyboardMarkupSpec
from app.core.config import GoogleStaffAccount
from app.core.security import create_signed_token
from app.models.enums import NotificationChannel, Role
from app.notifications.channels import TelegramNotificationSender
from app.services.google_identity import GoogleIdentityVerifier
from tests.integration.test_community_postgres import (
    SECRET,
    WOMEN_SAFETY,
    Api,
    jpeg,
    running,
)
from tests.integration.test_community_postgres import pg_uri as pg_uri
from tests.integration.test_district_and_google_postgres import (
    COLLECTOR_LOGIN,
    SENIOR_LOGIN,
    _get,
    district,
)
from tests.unit.test_google_identity import CLIENT_ID, LocalKeys, token

pytestmark = pytest.mark.integration

PDF = b"%PDF-1.4\nMaterial receipt\n%%EOF"
FIXED = "Filled the potholes and rolled the surface."


def _staff(name: str, role: Role, department: str | None) -> dict[str, str]:
    signed = create_signed_token(
        actor_id=name, role=role, signing_secret=SECRET, department_code=department
    )
    return {"Authorization": f"Bearer {signed}"}


ROADS = _staff("ROADS-1", Role.OFFICER, "d001")
ROADS_HEAD = _staff("ROADS-HEAD", Role.SUPERVISOR, "d001")
WATER = _staff("WATER-1", Role.OFFICER, "d002")
WATER_HEAD = _staff("WATER-HEAD", Role.SUPERVISOR, "d002")
ADMIN = _staff("ADMIN-1", Role.ADMIN, None)


async def _send(api: Api, method: str, path: str, headers: dict[str, str], **kw: Any) -> Any:
    return await api.http.request(method, f"/api/v1{path}", headers=headers, **kw)


async def _move(api: Api, case: str, to: str, headers: dict[str, str], **extra: Any) -> Any:
    body = {"department_code": to, "reason": "This is not our work.", **extra}
    return await _send(api, "POST", f"/complaints/{case}/assign", headers, json=body)


async def _solve(api: Api, case: str) -> None:
    """An officer starts, proves the work with a photo and a file, and a supervisor approves."""
    took = await _send(
        api,
        "POST",
        f"/complaints/{case}/assign",
        ROADS,
        json={"department_code": "d001", "officer_id": "ROADS-1", "reason": "I take this case."},
    )
    assert took.json()["status"] == "under_review", took.text
    base = f"/staff/complaints/{case}/execution"
    for role, name, kind, content in (
        ("repair_after", "after.jpg", "image/jpeg", jpeg()),
        ("general", "receipt.pdf", "application/pdf", PDF),
    ):
        saved = await _send(
            api,
            "PUT",
            f"{base}/evidence/{uuid4()}?role={role}",
            {**ROADS, "X-Evidence-Filename": name, "Content-Type": kind},
            content=content,
        )
        assert saved.status_code == 200, saved.text
    review = f"{base}/reviews/{uuid4()}"
    sent = await _send(api, "PUT", review, ROADS, json={"resolution_summary": FIXED})
    assert sent.status_code == 200, sent.text
    row = next(c for c in await _get(api, "/staff/workspace", ROADS) if c["complaint_id"] == case)
    assert (row["evidence_count"], row["review"], row["assigned_officer_id"]) == (
        2,
        "pending",
        "ROADS-1",
    )
    waiting = await _move(api, case, "d002", ROADS_HEAD)
    assert (waiting.status_code, waiting.json()["code"]) == (409, "transfer_not_allowed")
    # System Admin cannot decide grievance evidence reviews (technical admin separation).
    assert (
        await _send(
            api,
            "PUT",
            f"{review}/decision",
            ADMIN,
            json={"decision": "approved", "remarks": "Admin cannot decide."},
        )
    ).status_code == 403
    decided = await _send(
        api,
        "PUT",
        f"{review}/decision",
        ROADS_HEAD,
        json={"decision": "approved", "remarks": "Checked the photos."},
    )
    assert decided.status_code == 200, decided.text


async def test_a_citizen_report_reaches_everyone_responsible_and_nobody_else(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        case = await api.reported(await api.citizen("tal-loha"))
        # Officers see a complaint when the agents have checked it.
        assert case not in {c["complaint_id"] for c in await _get(api, "/staff/workspace", ROADS)}
        await api.container.post_submission_workflow.run_due()
        filing = await _get(api, "/staff/filing", COLLECTOR_LOGIN)
        assert case in {item["complaint_id"] for item in filing["items"]}
        for headers in (ROADS, ROADS_HEAD):
            for path in ("/staff/complaints?limit=200", "/staff/workspace"):
                answer = await _get(api, path, headers)
                rows = answer["items"] if isinstance(answer, dict) else answer
                assert case in {row["complaint_id"] for row in rows}
        # System Admin cannot enter officer/supervisor execution workspace or district oversight.
        assert (await _send(api, "GET", "/staff/workspace", ADMIN)).status_code == 403
        assert (await _send(api, "GET", "/district/overview", ADMIN)).status_code == 403
        district_case = f"/district/complaints/{case}"
        await _get(api, district_case, SENIOR_LOGIN)
        routine = await _send(api, "GET", district_case, COLLECTOR_LOGIN)
        assert (routine.status_code, routine.json()["code"]) == (
            403,
            "collector_oversight_scope_only",
        )
        assert case not in {
            row["complaint_id"] for row in await _get(api, "/staff/workspace", WATER)
        }
        assert (await _send(api, "GET", f"/staff/complaints/{case}", WATER)).status_code == 403

        await api.sql(
            "UPDATE complaints SET created_at = now() - interval '40 days' "
            "WHERE complaint_id = :id",
            id=case,
        )
        assert (await _get(api, district_case, COLLECTOR_LOGIN))["late"] is True


async def test_solved_message_goes_to_the_account_that_reported(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        citizen, neighbour = await api.citizen("tal-loha"), await api.citizen("tal-loha")
        case = await api.reported(citizen)
        await _solve(api, case)
        alerts = (await _get(api, "/notifications", citizen))["items"]
        solved = [a for a in alerts if a["event_type"] == "resolution_proposed"]
        assert len(solved) == 1 and solved[0]["recipient_channel"] == "in_app"
        assert solved[0]["subject"].startswith("Your problem is solved")
        assert FIXED in solved[0]["body"] and case in solved[0]["body"]
        assert (await _get(api, "/notifications", neighbour))["items"] == []
        confirmed = await _send(
            api, "POST", f"/citizen/complaints/{case}/resolution/confirm", citizen
        )
        assert confirmed.status_code == 200, confirmed.text


async def test_solved_message_on_telegram_can_be_answered_there(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        sent: list[tuple[str, str, KeyboardMarkupSpec | None]] = []

        async def send(to: str, body: str, keyboard: KeyboardMarkupSpec | None = None) -> str:
            sent.append((to, body, keyboard))
            return "1"

        api.container.notification_service._senders[NotificationChannel.TELEGRAM] = (
            TelegramNotificationSender(send, buttons_dispatcher=send)
        )
        case = await api.reported(await api.citizen("tal-loha"))
        await api.sql(
            "UPDATE complaints SET channel = 'telegram', channel_user_key = '4242', "
            "language = 'mr' WHERE complaint_id = :id",
            id=case,
        )
        await _solve(api, case)
        to, body, keyboard = sent[-1]
        assert to == "4242" and FIXED in body and "सोडवली" in body
        assert keyboard is not None
        yes, no = keyboard[0][0].callback_data, keyboard[1][0].callback_data

        async def tap(data: str, who: str = "4242") -> Any:
            (reply,) = await api.container.telegram_adapter._handler.handle_event(
                IncomingTelegramEvent(
                    user_key=who,
                    chat_id=who,
                    event_type=IncomingTelegramEventType.CALLBACK,
                    callback_data=data,
                )
            )
            return reply

        async def status() -> str:
            rows = await api.sql("SELECT status FROM complaints WHERE complaint_id = :id", id=case)
            return str(rows[0][0])

        # Someone else cannot answer, whatever data their app sends.
        await tap(yes, who="999")
        assert await status() == "resolution_proposed"
        why = await tap(no)
        assert len(why.keyboard) == 3 and await status() == "resolution_proposed"
        await tap(why.keyboard[1][0].callback_data)
        assert await status() == "reopened"
        assert "/status" in (await tap(yes)).text
        for junk in ("fix:", "fix:yes:xx:nothing", "fix:evil:en:" + case):
            await tap(junk)
        assert await status() == "reopened"


async def test_transfer_follows_the_authority_level(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        citizen = await api.citizen("tal-loha")
        case = await api.reported(citizen)
        assert (await _get(api, f"/staff/complaints/{case}/transfer", ROADS))["allowed"] is True
        assert (await _move(api, case, "d002", WATER)).status_code == 403
        named = await _move(api, case, "d002", ROADS, officer_id="WATER-1")
        assert (named.status_code, named.json()["code"]) == (403, "officer_choice_not_allowed")
        moved = await _move(api, case, "d002", ROADS)
        assert moved.status_code == 200, moved.text
        assert case in {c["complaint_id"] for c in await _get(api, "/staff/workspace", WATER)}
        assert case not in {c["complaint_id"] for c in await _get(api, "/staff/workspace", ROADS)}
        told = [
            a
            for a in (await _get(api, "/notifications", WATER))["items"]
            if a["complaint_id"] == case
        ]
        assert told and "This is not our work." in told[0]["body"]
        # Back to the sender only through a supervisor, who may also name the officer.
        right = await _get(api, f"/staff/complaints/{case}/transfer", WATER)
        assert (right["came_from"], right["may_name_officer"]) == ("d001", False)
        back = await _move(api, case, "d001", WATER)
        assert (back.status_code, back.json()["code"]) == (409, "transfer_back_needs_supervisor")
        returned = await _move(api, case, "d001", WATER_HEAD, officer_id="ROADS-1")
        assert returned.status_code == 200, returned.text

        # A case that was raised, or that is protected, is above an officer's level.
        raised = await _send(
            api, "POST", f"/complaints/{case}/escalate", ROADS, json={"reason": "Needs you."}
        )
        assert raised.status_code == 201, raised.text
        assert (await _move(api, case, "d003", ROADS)).status_code == 409
        assert (await _move(api, case, "d003", ROADS_HEAD)).status_code == 200
        private = await api.reported(citizen, category_code=WOMEN_SAFETY, is_public="false")
        owner = await api.sql(
            "SELECT assigned_department_code FROM complaints WHERE complaint_id = :id", id=private
        )
        officer = _staff("PRIVATE-1", Role.OFFICER, str(owner[0][0]))
        refused = await _get(api, f"/staff/complaints/{private}/transfer", officer)
        assert refused["allowed"] is False and "protected" in refused["reason"]


async def test_one_google_person_can_choose_every_role(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        app = api.http._transport.app  # type: ignore[attr-defined]
        app.dependency_overrides[get_google_verifier] = lambda: GoogleIdentityVerifier(
            CLIENT_ID, LocalKeys()
        )
        api.container.settings.google_staff_accounts = {
            "boss@example.org": GoogleStaffAccount(actor_id="BOSS", role="all"),
            "one@example.org": GoogleStaffAccount(actor_id="SUP-1", role="supervisor"),
        }

        async def sign_in(email: str, **chosen: str) -> Any:
            credential = token(sub=f"g-{email}", email=email, hd="example.org")
            return await api.http.post(
                "/api/v1/auth/google", json={"credential": credential, **chosen}
            )

        names = await _get(api, "/auth/departments", {})
        assert {"department_code": "d002", "department_name": "Water Supply Department"} in names
        expected = {
            "supervisor": "DEMO-SUPERVISOR-ALL",
            "admin": "DEMO-ADMIN-ALL",
            "authority_head": "DEMO-SENIOR-OFFICER",
            "collector": "DEMO-COLLECTOR",
        }
        for role, actor in expected.items():
            made = (await sign_in("boss@example.org", role=role)).json()
            assert (made["role"], made["actor_id"]) == (role, actor)
        officer = (await sign_in("boss@example.org", role="officer", department_code="d002")).json()
        assert (officer["role"], officer["department_code"]) == ("officer", "d002")
        assert (await sign_in("boss@example.org", role="officer")).status_code == 401
        named = await api.sql(
            "SELECT count(*) FROM audit_logs WHERE action = 'staff_signed_in_with_google' "
            "AND actor_id = 'BOSS'"
        )
        assert named[0][0] == 5

        assert (await sign_in("one@example.org", role="supervisor")).json()["actor_id"] == "SUP-1"
        higher = await sign_in("one@example.org", role="admin")
        assert (higher.status_code, higher.json()["code"]) == (403, "role_not_allowed")
        # The staff form never turns a stranger into a citizen account.
        stranger = await sign_in("who@example.org", role="officer", department_code="d002")
        assert (stranger.status_code, stranger.json()["code"]) == (403, "not_staff")
        accounts = await api.sql(
            "SELECT count(*) FROM citizen_accounts WHERE google_sub = 'g-who@example.org'"
        )
        assert accounts[0][0] == 0
