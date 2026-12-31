"""Google accounts, the district view and location checks on real PostgreSQL."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import pytest
from alembic.script import ScriptDirectory

from app.api.v1.auth import get_google_verifier
from app.core.config import GoogleStaffAccount
from app.core.security import create_signed_token
from app.models.enums import CanonicalRole, Role
from app.services.google_identity import GoogleIdentityVerifier
from tests.integration.test_community_postgres import BACKEND_DIR, SECRET, Api, _alembic, running
from tests.integration.test_community_postgres import pg_uri as pg_uri
from tests.unit.test_google_identity import CLIENT_ID, LocalKeys, token

sys.path.insert(0, str(BACKEND_DIR.parent / "scripts"))
from seed_demo_staff import COLLECTOR, SENIOR_OFFICER, seed_demo_staff

pytestmark = pytest.mark.integration


def _senior(actor_id: str, role: CanonicalRole) -> dict[str, str]:
    signed = create_signed_token(actor_id=actor_id, role=role, signing_secret=SECRET)
    return {"Authorization": f"Bearer {signed}"}


COLLECTOR_LOGIN = _senior(COLLECTOR, CanonicalRole.COLLECTOR)
SENIOR_LOGIN = _senior(SENIOR_OFFICER, CanonicalRole.AUTHORITY_HEAD)


@asynccontextmanager
async def district(uri: str) -> AsyncIterator[Api]:
    async with running(uri) as api:
        assert api.container.database_manager is not None
        await seed_demo_staff(api.container.database_manager, dry_run=False)
        yield api


async def _get(api: Api, path: str, headers: dict[str, str]) -> Any:
    response = await api.http.get(f"/api/v1{path}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_google_citizen_and_staff_sign_in(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        app = api.http._transport.app  # type: ignore[attr-defined]
        options = await _get(api, "/auth/options", {})
        assert options["google_client_id"] is None and options["citizen_password"] is True
        off = await api.http.post("/api/v1/auth/google", json={"credential": token()})
        assert (off.status_code, off.json()["code"]) == (404, "google_sign_in_off")

        app.dependency_overrides[get_google_verifier] = lambda: GoogleIdentityVerifier(
            CLIENT_ID, LocalKeys()
        )
        api.container.settings.google_staff_accounts = {
            "officer@example.org": GoogleStaffAccount(
                actor_id="OFF-G1", role="officer", department_code="d001"
            ),
            "head@example.org": GoogleStaffAccount(actor_id=COLLECTOR, role="collector"),
        }

        async def sign_in(**claims: Any) -> Any:
            return await api.http.post("/api/v1/auth/google", json={"credential": token(**claims)})

        first, again = await sign_in(sub="g-1"), await sign_in(sub="g-1")
        assert first.status_code == again.status_code == 200, first.text
        assert first.json()["role"] == "student"
        assert first.json()["actor_id"] == again.json()["actor_id"]
        UUID(first.json()["actor_id"])
        headers = {"Authorization": f"Bearer {first.json()['access_token']}"}
        profile = await _get(api, "/citizen/profile", headers)
        assert (profile["signs_in_with"], profile["phone"], profile["email"]) == (
            "google",
            None,
            None,
        )
        # A Google account can do everything a phone account can.
        await api.http.put(
            "/api/v1/citizen/profile/area",
            headers=headers,
            json={"unit_id": await api.unit("tal-loha")},
        )
        await api.reported(headers)

        # The listed address only counts when Google vouches for its domain.
        stranger = await sign_in(sub="g-2", email="officer@example.org")
        assert stranger.json()["role"] == "student"
        officer = await sign_in(sub="g-3", email="officer@example.org", hd="example.org")
        assert officer.json()["role"] == "officer"
        assert officer.json()["department_code"] == "d001"
        head = await sign_in(sub="g-4", email="head@example.org", hd="example.org")
        assert (head.json()["role"], head.json()["actor_id"]) == ("collector", COLLECTOR)

        await api.sql("UPDATE citizen_accounts SET is_active = false WHERE google_sub = 'g-1'")
        assert (await sign_in(sub="g-1")).status_code == 401


async def test_district_view_is_scoped_and_instructions_reach_the_owner(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        before = await _get(api, "/district/overview", COLLECTOR_LOGIN)
        rural = await api.citizen("tal-mudkhed")
        case = await api.reported(rural, no_photo=False)
        town = await api.reported(rural)
        await api.sql(
            "UPDATE complaints SET administrative_unit_id = :unit WHERE complaint_id = :id",
            unit=UUID(await api.unit("ulb-nanded-sample-01")),
            id=town,
        )
        # Named only in the citizen's own words, late, and at the first escalation level.
        await api.sql(
            "UPDATE complaints SET created_at = now() - interval '40 days' "
            "WHERE complaint_id = :id",
            id=case,
        )
        view = await _get(api, "/district/overview", COLLECTOR_LOGIN)
        assert view["totals"]["total"] == before["totals"]["total"] + 2
        assert view["totals"]["late"] == before["totals"]["late"] + 1
        assert {a["name"] for a in view["areas"]} >= {"Mudkhed Taluka"}
        assert sum(step["cases"] for step in view["levels"]) == view["totals"]["open"]
        assert sum(area["total"] for area in view["areas"]) == view["totals"]["total"]
        assert case in {row["complaint_id"] for row in view["attention"]}
        assert [step["people"] for step in view["chain"]][2:] == [1, 1]

        # The senior officer holds both the rural and the town post here; drop the town one.
        await api.sql(
            "UPDATE user_assignments SET is_active = false WHERE user_actor_id = :who "
            "AND office_id = (SELECT id FROM offices WHERE office_code = 'off-ulb-nanded-hq-01')",
            who=SENIOR_OFFICER,
        )
        scoped = await _get(api, "/district/overview", SENIOR_LOGIN)
        assert scoped["scope"] == "Rural areas"
        assert (await _get(api, f"/district/complaints/{case}", SENIOR_LOGIN))["late"] is True
        path = f"/api/v1/district/complaints/{town}"
        assert (await api.http.get(path, headers=SENIOR_LOGIN)).status_code == 404

        nobody = _senior("SOMEONE-ELSE", CanonicalRole.COLLECTOR)
        refused = await api.http.get("/api/v1/district/overview", headers=nobody)
        assert (refused.status_code, refused.json()["code"]) == (403, "no_active_assignment")
        for headers in (rural, api.staff("d001"), api.staff(None, Role.SUPERVISOR)):
            answer = await api.http.get("/api/v1/district/overview", headers=headers)
            assert answer.status_code == 403

        await api.sql(
            "UPDATE complaints SET assigned_officer_id = 'DEMO-OFFICER-D001' "
            "WHERE complaint_id = :id",
            id=case,
        )
        status = await api.sql("SELECT status FROM complaints WHERE complaint_id = :id", id=case)
        order = f"/api/v1/district/complaints/{case}/instructions"
        text = {"text": "Inspect the road today and report back."}
        given = await api.http.post(order, headers=COLLECTOR_LOGIN, json=text)
        assert given.status_code == 201, given.text
        assert given.json()["instructions"][0]["body"] == text["text"]
        assert "channel_user" not in given.text and "phone" not in given.text
        same = await api.sql("SELECT status FROM complaints WHERE complaint_id = :id", id=case)
        assert same == status
        notices = await api.sql(
            "SELECT recipient_user_ref FROM notifications WHERE complaint_id = :id "
            "AND event_type = 'escalation'",
            id=case,
        )
        assert [row[0] for row in notices] == ["DEMO-OFFICER-D001"]
        audits = await api.sql(
            "SELECT actor_id FROM audit_logs WHERE action = 'senior_instruction_given' "
            "AND entity_id = :id",
            id=case,
        )
        assert [row[0] for row in audits] == [COLLECTOR]
        # Reading only: neither senior role can use the officers' actions.
        assign = await api.http.post(
            f"/api/v1/complaints/{case}/assign",
            headers=COLLECTOR_LOGIN,
            json={"department_code": "d001", "reason": "Not allowed."},
        )
        assert assign.status_code == 403
        for shared in ("/notifications", "/departments", "/auth/context"):
            await _get(api, shared, COLLECTOR_LOGIN)


async def test_nanded_map_is_collector_only_and_counts_new_complaints(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        citizen = await api.citizen("tal-mudkhed")
        counts_path = "/district/nanded/complaint-map"
        image_path = "/district/nanded/tehsil-map.jpg"
        unposted = _senior("UNPOSTED", CanonicalRole.COLLECTOR)
        for path in (counts_path, image_path):
            assert (await api.http.get(f"/api/v1{path}")).status_code == 401
            for headers in (citizen, SENIOR_LOGIN, api.staff(None, Role.ADMIN), unposted):
                assert (await api.http.get(f"/api/v1{path}", headers=headers)).status_code == 403

        before = await _get(api, counts_path, COLLECTOR_LOGIN)
        await api.reported(citizen)
        legacy = await api.reported(citizen)
        await api.sql(
            "UPDATE complaints SET administrative_unit_id = NULL, location = 'Mudkhed, Nanded' "
            "WHERE complaint_id = :id",
            id=legacy,
        )
        outside = await api.reported(citizen)
        await api.sql(
            "INSERT INTO administrative_units (id, unit_code, name, unit_type, source_version) "
            "VALUES ('9871660f-8a82-49be-8b4a-e246bec1bafa', 'dist-other', 'Other District', "
            "'district', 'test')"
        )
        await api.sql(
            "UPDATE complaints SET administrative_unit_id = "
            "'9871660f-8a82-49be-8b4a-e246bec1bafa', location = 'Mudkhed' WHERE complaint_id = :id",
            id=outside,
        )
        after = await api.http.get(f"/api/v1{counts_path}", headers=COLLECTOR_LOGIN)
        assert after.status_code == 200, after.text
        expected = {**before["counts"], "tal-mudkhed": before["counts"].get("tal-mudkhed", 0) + 2}
        assert after.json() == {"counts": expected, "without_taluka": before["without_taluka"]}
        assert after.headers["cache-control"] == "private, no-store"

        image = await api.http.get(f"/api/v1{image_path}", headers=COLLECTOR_LOGIN)
        assert image.headers["content-type"] == "image/jpeg"
        assert image.content.startswith(b"\xff\xd8\xff")
        assert image.headers["cache-control"] == "private, no-store"
        await api.sql(
            "UPDATE user_assignments SET is_active = false WHERE user_actor_id = :who",
            who=COLLECTOR,
        )
        for path in (counts_path, image_path):
            revoked = await api.http.get(f"/api/v1{path}", headers=COLLECTOR_LOGIN)
            assert revoked.status_code == 403


async def test_location_signals_for_staff(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        spammer = await api.citizen("tal-hadgaon")
        ids = [await api.reported(spammer) for _ in range(3)]
        supervisor = api.staff(None, Role.SUPERVISOR)
        found = await _get(api, f"/staff/complaints/{ids[0]}/location-signals", supervisor)
        assert [signal["code"] for signal in found["signals"]] == ["repeated_place"]
        assert sorted(found["signals"][0]["related"]) == sorted(ids[1:])
        listed = await _get(api, "/staff/location-signals", supervisor)
        assert set(ids) <= {item["complaint_id"] for item in listed["items"]}
        other = await _get(api, "/staff/location-signals", api.staff("d009", Role.SUPERVISOR))
        assert not set(ids) & {item["complaint_id"] for item in other["items"]}
        one = f"/api/v1/staff/complaints/{ids[0]}/location-signals"
        assert (await api.http.get(one, headers=api.staff("d009"))).status_code == 403
        assert (await api.http.get(one, headers=spammer)).status_code == 403
        # A signal is advice only: the complaints themselves are untouched.
        rows = await api.sql("SELECT status FROM complaints WHERE complaint_id = :id", id=ids[0])
        assert rows[0][0] == "awaiting_review"


async def test_whatsapp_setup_names_settings_but_never_values(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        setup = await _get(api, "/ops/whatsapp-setup", api.staff(None, Role.ADMIN))
        assert setup["ready"] is False and len(setup["steps"]) == 5
        assert setup["webhook_path"] == "/api/v1/channels/whatsapp/webhook"
        supervisor = api.staff(None, Role.SUPERVISOR)
        refused = await api.http.get("/api/v1/ops/whatsapp-setup", headers=supervisor)
        assert refused.status_code == 403


def test_there_is_one_migration_head(pg_uri: str) -> None:
    heads = ScriptDirectory.from_config(_alembic(pg_uri)).get_heads()
    assert heads == ["0032_merge_fix_checks"]
