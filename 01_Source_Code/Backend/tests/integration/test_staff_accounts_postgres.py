"""Staff accounts from the administrator down to the officer, and who gets which complaint."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx
import pytest

from app.models.enums import CanonicalRole, Channel, Language, Role, UrgencyLevel
from tests.integration.test_community_postgres import BACKEND_DIR, PIPE_LEAK, POTHOLES, Api, running
from tests.integration.test_community_postgres import pg_uri as pg_uri

sys.path.insert(0, str(BACKEND_DIR.parent / "Other_Files" / "scripts"))
from seed_demo_staff import end_demo_staff

pytestmark = pytest.mark.integration

ADMIN, ADMIN_PASSWORD = "root.admin", "synthetic-admin-pass"
TEMPORARY, OWN = " given for now ", "my own words 1"
ROADS, WATER = "d001", "d002"
Headers = dict[str, str]


class Office:
    """Staff who sign in and add the level below them."""

    def __init__(self, api: Api) -> None:
        self.api = api

    async def sign_in(self, username: str, password: str) -> httpx.Response:
        return await self.api.sign_in(self.api.firebase.staff_token(username, password))

    async def choose_password(self, username: str, old: str, new: str) -> httpx.Response:
        return await self.api.http.post(
            "/api/v1/auth/staff/password",
            json={
                "id_token": self.api.firebase.staff_token(username, old),
                "new_password": new,
            },
        )

    async def admin(self) -> Headers:
        answer = await self.sign_in(ADMIN, ADMIN_PASSWORD)
        assert answer.status_code == 200, answer.text
        return _bearer(answer)

    async def add(
        self, by: Headers, username: str, role: str, area: str | dict[str, Any], **more: Any
    ) -> httpx.Response:
        place = (
            {"new_area": area} if isinstance(area, dict) else {"unit_id": await self.api.unit(area)}
        )
        body = {
            "role": role,
            "display_name": f"Made-up {username}",
            "username": username,
            "password": TEMPORARY,
            **place,
            **more,
        }
        return await self.api.http.post("/api/v1/staff/accounts", headers=by, json=body)

    async def added(
        self, by: Headers, username: str, role: str, area: str | dict[str, Any], **more: Any
    ) -> Headers:
        """Add someone, who then chooses a password and signs in."""
        made = await self.add(by, username, role, area, **more)
        assert made.status_code == 201, made.text
        chosen = await self.choose_password(username, TEMPORARY, OWN)
        assert chosen.status_code == 200, chosen.text
        assert chosen.json()["actor_id"] == username
        return _bearer(chosen)

    async def overview(self, by: Headers) -> dict[str, Any]:
        answer = await self.api.http.get("/api/v1/staff/accounts", headers=by)
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    async def complaint(self, category: str, area: str, words: str = "") -> tuple[str, str | None]:
        """File a complaint like the app, from the citizen's area. Return its number and officer."""
        citizen = await self.api.citizen(area)
        fields = {"location": words} if words else {}
        number = await self.api.reported(citizen, category_code=category, **fields)
        return number, await self.officer_of(number)

    async def by_message(self, category: str, words: str) -> tuple[str, str | None]:
        """File a complaint like WhatsApp or a call: the place is only in the words."""
        record = await self.api.container.intake_service.submit_confirmed_complaint(
            originating_channel=Channel.WHATSAPP,
            channel_user_ref=uuid4().hex,
            language=Language.EN,
            category_code=category,
            description=f"The pipe or road near the well has been broken {uuid4().hex}.",
            location=words,
            urgency=UrgencyLevel.NORMAL,
        )
        return record.complaint_id, await self.officer_of(record.complaint_id)

    async def officer_of(self, number: str) -> str | None:
        rows = await self.api.sql(
            "SELECT assigned_officer_id FROM complaints WHERE complaint_id = :id", id=number
        )
        return rows[0][0] if rows else None

    async def opens(self, by: Headers, number: str) -> int:
        path = f"/api/v1/staff/complaints/{number}"
        return (await self.api.http.get(path, headers=by)).status_code


def _bearer(answer: httpx.Response) -> Headers:
    return {"Authorization": f"Bearer {answer.json()['access_token']}"}


def _refused(answer: httpx.Response, status: int, code: str) -> None:
    assert (answer.status_code, answer.json().get("code")) == (status, code), answer.text


def _panchayat(parent: str, name: str, marathi: str | None = None) -> dict[str, Any]:
    return {
        "kind": "gram_panchayat",
        "name": name,
        "name_mr": marathi,
        "parent_unit_id": parent,
    }


@asynccontextmanager
async def office(uri: str) -> AsyncIterator[Office]:
    async with running(uri) as api:
        api.container.settings.system_admin_username = ADMIN
        await api.firebase.set_staff_password(ADMIN, ADMIN_PASSWORD)
        yield Office(api)


async def test_view_as_local_officer_needs_an_officer_first(pg_uri: str) -> None:
    async with office(pg_uri) as staff:
        staff.api.container.settings.auth_dev_login_enabled = True

        async def view() -> httpx.Response:
            return await staff.api.http.post(
                "/api/v1/auth/prototype-context", json={"role": "officer"}
            )

        # Runs first in this file, so the database has no officer account yet.
        _refused(await view(), 404, "no_local_officer")
        admin = await staff.admin()
        await staff.added(
            admin, "view.one", "local_officer", "gp-kandhar-sample-01", department_code=WATER
        )
        seen = await view()
        assert (seen.json()["actor_id"], seen.json()["department_code"]) == ("view.one", WATER)
        ended = await staff.api.http.post(
            "/api/v1/staff/accounts/view.one/deactivate", headers=admin
        )
        assert ended.status_code == 204, ended.text
        _refused(await view(), 404, "no_local_officer")


async def test_each_level_adds_the_next(pg_uri: str) -> None:
    async with office(pg_uri) as staff:
        admin = await staff.admin()
        _refused(await staff.sign_in(ADMIN, "wrong"), 401, "invalid_sign_in")
        made = await staff.add(admin, "asha.collector", "collector", "dist-nanded")
        assert made.status_code == 201, made.text

        # The temporary password opens nothing until the person chooses their own.
        first = await staff.sign_in("asha.collector", TEMPORARY)
        _refused(first, 403, "password_change_required")
        assert "access_token" not in first.text
        wrong = await staff.choose_password("asha.collector", "not the one", OWN)
        _refused(wrong, 401, "invalid_sign_in")
        assert (await staff.choose_password("asha.collector", TEMPORARY, OWN)).status_code == 200
        _refused(await staff.sign_in("asha.collector", TEMPORARY), 401, "invalid_sign_in")
        signed_in = await staff.sign_in("asha.collector", OWN)
        assert signed_in.json()["role"] == "collector"
        collector = _bearer(signed_in)

        head = await staff.added(collector, "bala.head", "authority_head", "dist-nanded")
        supervisor = await staff.added(head, "chitra.sup", "local_supervisor", "tal-ardhapur")
        officer = await staff.added(
            supervisor,
            "dev.officer",
            "local_officer",
            "gp-ardhapur-sample-01",
            department_code=WATER,
        )

        assert (await staff.overview(admin))["roles"] == [
            "collector",
            "authority_head",
            "local_supervisor",
            "local_officer",
        ]
        for by, role, below in (
            (collector, "authority_head", "bala.head"),
            (head, "local_supervisor", "chitra.sup"),
            (supervisor, "local_officer", "dev.officer"),
        ):
            page = await staff.overview(by)
            assert page["roles"] == [role]
            assert [person["username"] for person in page["accounts"]] == [below]
            assert "password" not in str(page).replace("must_change_password", "")
        mine = await staff.overview(supervisor)
        assert mine["accounts"][0]["department_code"] == WATER
        assert mine["accounts"][0]["area"].startswith("Sample Gram Panchayat 01 (Ardhapur")
        assert {place["name"] for place in mine["parents"]} == {"Ardhapur Taluka"}
        assert "Bhokar" not in str(mine["areas"])

        for nobody in (officer, await staff.api.citizen()):
            path = "/api/v1/staff/accounts"
            assert (await staff.api.http.get(path, headers=nobody)).status_code == 403
            tried = await staff.add(
                nobody,
                "from.below",
                "local_officer",
                "gp-ardhapur-sample-01",
                department_code=WATER,
            )
            assert tried.status_code == 403

        kept = await staff.api.sql(
            "SELECT action, metadata::text FROM audit_logs WHERE action LIKE 'staff_%'"
        )
        assert {"staff_account_created", "staff_password_changed"} <= {row[0] for row in kept}
        assert not any(TEMPORARY in row[1] or OWN in row[1] for row in kept)


async def test_nobody_reaches_past_the_level_below(pg_uri: str) -> None:
    async with office(pg_uri) as staff:
        admin = await staff.admin()
        collector = await staff.added(admin, "r.collector", "collector", "dist-nanded")
        rural = await staff.added(admin, "r.rural", "authority_head", "dist-nanded")
        town = await staff.added(admin, "r.town", "authority_head", "ulb-nanded-sample-01")
        ardhapur = await staff.added(admin, "r.ardhapur", "local_supervisor", "tal-ardhapur")
        zone = await staff.added(admin, "r.zone", "local_supervisor", "zone-nanded-sample-a")

        skipped = await staff.add(collector, "x.one", "local_supervisor", "tal-ardhapur")
        assert skipped.status_code == 403
        assert (
            await staff.add(rural, "x.one", "authority_head", "tal-ardhapur")
        ).status_code == 403
        assert (await staff.add(admin, "x.one", "system_admin", "tal-ardhapur")).status_code == 422
        water = {"department_code": WATER}
        for by, role, area, more in (
            (ardhapur, "local_officer", "gp-bhokar-sample-01", water),
            (ardhapur, "local_officer", "ward-nanded-sample-01", water),
            (zone, "local_officer", "gp-ardhapur-sample-01", water),
            (zone, "local_officer", "ward-nanded-sample-direct-01", water),
            (rural, "local_supervisor", "zone-nanded-sample-a", {}),
            (town, "local_supervisor", "tal-ardhapur", {}),
        ):
            _refused(await staff.add(by, "x.one", role, area, **more), 403, "area_not_yours")
        _refused(
            await staff.add(admin, "x.one", "collector", "tal-ardhapur"), 422, "area_not_possible"
        )
        bhokar = _panchayat(await staff.api.unit("tal-bhokar"), "Elsewhere")
        _refused(
            await staff.add(ardhapur, "x.one", "local_officer", bhokar, **water),
            403,
            "area_not_yours",
        )
        new_town = {
            "kind": "urban_local_body",
            "name": "New Town",
            "parent_unit_id": await staff.api.unit("dist-nanded"),
        }
        _refused(
            await staff.add(ardhapur, "x.one", "local_officer", new_town, **water),
            403,
            "area_not_yours",
        )
        # None of these refusals left an account or a place behind.
        assert not await staff.api.sql("SELECT 1 FROM staff_accounts WHERE username = 'x.one'")
        assert not await staff.api.sql(
            "SELECT 1 FROM administrative_units WHERE name IN ('Elsewhere', 'New Town')"
        )

        gp = "gp-ardhapur-sample-01"
        _refused(
            await staff.add(ardhapur, "x.one", "local_officer", gp), 422, "department_required"
        )
        _refused(
            await staff.add(ardhapur, "x.one", "local_officer", gp, department_code="d999"),
            404,
            "department_not_found",
        )
        _refused(
            await staff.add(rural, "x.one", "local_supervisor", "tal-ardhapur", **water),
            422,
            "department_not_used",
        )
        for taken in (ADMIN, "r.zone"):
            _refused(
                await staff.add(ardhapur, taken, "local_officer", gp, **water),
                409,
                "username_taken",
            )
        for field, value in (
            ("username", "Two Words"),
            ("username", "ends.with."),
            ("username", "two..dots"),
            ("password", "short"),
            ("display_name", "  "),
        ):
            body = {
                "role": "local_officer",
                "display_name": "Made-up person",
                "username": "x.one",
                "password": TEMPORARY,
                "unit_id": await staff.api.unit(gp),
                **water,
                field: value,
            }
            answer = await staff.api.http.post(
                "/api/v1/staff/accounts", headers=ardhapur, json=body
            )
            assert answer.status_code == 422
            assert TEMPORARY not in answer.text

        # The same answer for someone else's staff and for a name that does not exist.
        for username in ("r.zone", "r.ardhapur", "nobody.here"):
            path = f"/api/v1/staff/accounts/{username}"
            _refused(
                await staff.api.http.post(f"{path}/deactivate", headers=ardhapur),
                404,
                "staff_account_not_found",
            )
            _refused(
                await staff.api.http.post(
                    f"{path}/password", headers=ardhapur, json={"password": TEMPORARY}
                ),
                404,
                "staff_account_not_found",
            )


async def test_reset_and_deactivation(pg_uri: str) -> None:
    async with office(pg_uri) as staff:
        admin = await staff.admin()
        ardhapur = await staff.added(admin, "l.sup", "local_supervisor", "tal-kandhar")
        place = _panchayat(await staff.api.unit("tal-kandhar"), "Lock Village")
        officer = await staff.added(
            ardhapur, "l.officer", "local_officer", place, department_code=ROADS
        )
        path = "/api/v1/staff/accounts/l.officer"

        before = staff.api.firebase.staff_token("l.officer", OWN)
        reset = await staff.api.http.post(
            f"{path}/password", headers=ardhapur, json={"password": TEMPORARY}
        )
        assert reset.status_code == 204, reset.text
        # A sign-in from before the reset cannot choose the password any more.
        late = await staff.api.http.post(
            "/api/v1/auth/staff/password", json={"id_token": before, "new_password": OWN}
        )
        _refused(late, 401, "invalid_sign_in")
        _refused(await staff.sign_in("l.officer", OWN), 401, "invalid_sign_in")
        _refused(await staff.sign_in("l.officer", TEMPORARY), 403, "password_change_required")
        assert (await staff.choose_password("l.officer", TEMPORARY, OWN)).status_code == 200

        number, given = await staff.by_message(POTHOLES, "Lock Village, Kandhar")
        assert given == "l.officer"
        assert await staff.opens(officer, number) == 200
        ended = await staff.api.http.post(f"{path}/deactivate", headers=ardhapur)
        assert ended.status_code == 204, ended.text
        _refused(await staff.sign_in("l.officer", OWN), 401, "account_disabled")
        late = await staff.choose_password("l.officer", OWN, "another one")
        _refused(late, 401, "account_disabled")
        assert await staff.officer_of(number) is None
        # The old session still exists, but the posting behind it does not.
        assert await staff.opens(officer, number) == 403
        _, nobody = await staff.by_message(POTHOLES, "Lock Village, Kandhar")
        assert nobody is None
        again = await staff.api.http.post(f"{path}/deactivate", headers=ardhapur)
        _refused(again, 409, "account_inactive")
        _refused(
            await staff.add(ardhapur, "l.officer", "local_officer", place, department_code=ROADS),
            409,
            "username_taken",
        )
        listed = (await staff.overview(ardhapur))["accounts"]
        assert [
            (person["username"], person["is_active"])
            for person in listed
            if person["username"].startswith("l.")
        ] == [("l.officer", False)]


async def test_complaints_reach_the_officer_of_their_area_and_department(pg_uri: str) -> None:
    async with office(pg_uri) as staff:
        admin = await staff.admin()
        supervisor = await staff.added(admin, "m.sup", "local_supervisor", "tal-bhokar")
        other = await staff.added(admin, "m.other", "local_supervisor", "tal-hadgaon")
        gp = "gp-bhokar-sample-01"
        water = await staff.added(supervisor, "m.water", "local_officer", gp, department_code=WATER)
        roads = await staff.added(supervisor, "m.roads", "local_officer", gp, department_code=ROADS)
        bhokar = await staff.api.unit("tal-bhokar")
        typed = await staff.added(
            supervisor,
            "m.typed",
            "local_officer",
            _panchayat(bhokar, "  Navi   Wadi ", "नवी वाडी"),
            department_code=WATER,
        )

        # The area was chosen.
        chosen, given = await staff.complaint(PIPE_LEAK, gp)
        assert given == "m.water"
        assert (await staff.complaint(POTHOLES, gp))[1] == "m.roads"
        # The area is only in the words, also in Marathi, and also for a place typed a moment ago.
        words, given = await staff.by_message(PIPE_LEAK, "Navi Wadi, Bhokar")
        assert given == "m.typed"
        assert (await staff.by_message(PIPE_LEAK, "नवी वाडी, भोकर"))[1] == "m.typed"
        # The citizen chose the new place in the app, or their taluka and typed the place.
        code = await staff.api.sql(
            "SELECT unit_code FROM administrative_units WHERE name = 'Navi Wadi'"
        )
        assert (await staff.complaint(PIPE_LEAK, code[0][0]))[1] == "m.typed"
        assert (await staff.complaint(PIPE_LEAK, "tal-bhokar", "By the well, Navi Wadi"))[
            1
        ] == "m.typed"
        assert (await staff.complaint(PIPE_LEAK, "tal-bhokar"))[1] is None
        # Words that name a place outside the chosen area change nothing.
        assert (await staff.complaint(PIPE_LEAK, gp, "Navi Wadi, Bhokar"))[1] == "m.water"
        # Nobody for this department here, or only the taluka is named.
        assert (await staff.by_message(POTHOLES, "Navi Wadi, Bhokar"))[1] is None
        assert (await staff.by_message(PIPE_LEAK, "Bhokar"))[1] is None

        stored = await staff.api.sql(
            "SELECT administrative_unit_id FROM complaints WHERE complaint_id = :id", id=words
        )
        assert stored[0][0] is None
        reasons = await staff.api.sql(
            "SELECT 1 FROM audit_logs WHERE entity_id = :id "
            "AND action = 'officer_chosen_by_area_and_department'",
            id=words,
        )
        assert len(reasons) == 1

        for by, number, expected in (
            (water, chosen, 200),
            (roads, chosen, 403),
            (typed, chosen, 403),
            (typed, words, 200),
            (water, words, 403),
            (supervisor, chosen, 200),
            (supervisor, words, 200),
            (other, chosen, 403),
            # Without a confirmed area, a supervisor for all departments may only read it.
            (other, words, 200),
        ):
            assert await staff.opens(by, number) == expected

        read_only = await staff.api.http.get(f"/api/v1/staff/complaints/{words}", headers=other)
        assert read_only.json()["can_manage"] is False

        # The supervisor can hand the case only to an officer of that place and department.
        async def give(username: str) -> int:
            answer = await staff.api.http.post(
                f"/api/v1/complaints/{words}/assign",
                headers=supervisor,
                json={
                    "department_code": WATER,
                    "officer_id": username,
                    "reason": "Knows the pipe there.",
                },
            )
            return answer.status_code

        assert await give("m.typed") == 200
        assert await give("m.roads") in {403, 409, 422}

        # A second officer shares the work: the one with fewer open cases gets the next one.
        await staff.added(
            supervisor,
            "m.typed2",
            "local_officer",
            _panchayat(bhokar, "navi wadi"),
            department_code=WATER,
        )
        named = await staff.api.sql(
            "SELECT 1 FROM administrative_units WHERE lower(name) = 'navi wadi'"
        )
        assert len(named) == 1
        assert (await staff.by_message(PIPE_LEAK, "Navi Wadi, Bhokar"))[1] == "m.typed2"


async def test_auto_assign_and_towns(pg_uri: str) -> None:
    async with office(pg_uri) as staff:
        admin = await staff.admin()
        number, given = await staff.by_message(PIPE_LEAK, "Pipe Gaon, Biloli")
        assert given is None
        biloli = await staff.api.unit("tal-biloli")
        far = await staff.api.unit("tal-umri")
        water = {"department_code": WATER}
        await staff.added(admin, "t.far", "local_officer", _panchayat(far, "Far Gaon"), **water)
        path = f"/api/v1/staff/complaints/{number}/auto-assign"
        supervisor = staff.api.staff(None, Role.SUPERVISOR)
        await staff.api.http.post(path, headers=supervisor)
        assert await staff.officer_of(number) != "t.far"
        await staff.added(
            admin, "t.near", "local_officer", _panchayat(biloli, "Pipe Gaon"), **water
        )
        waiting, given = await staff.by_message(PIPE_LEAK, "Pipe Gaon, Biloli")
        assert given == "t.near"
        await staff.api.sql(
            "UPDATE complaints SET assigned_officer_id = NULL WHERE complaint_id = :id", id=waiting
        )
        done = await staff.api.http.post(
            f"/api/v1/staff/complaints/{waiting}/auto-assign", headers=supervisor
        )
        assert done.status_code == 200, done.text
        assert await staff.officer_of(waiting) == "t.near"

        # Only the administrator adds a municipal body. It has an office at once.
        town = {
            "kind": "urban_local_body",
            "name": "Made-up Nagar Parishad",
            "parent_unit_id": await staff.api.unit("dist-nanded"),
        }
        head = await staff.added(admin, "t.head", CanonicalRole.AUTHORITY_HEAD.value, town)
        assert (await staff.overview(head))["roles"] == ["local_supervisor"]
        await staff.added(admin, "t.town", "local_officer", town, **water)
        found = await staff.api.sql(
            "SELECT unit_code FROM administrative_units WHERE name = 'Made-up Nagar Parishad'"
        )
        assert len(found) == 1
        assert (await staff.complaint(PIPE_LEAK, found[0][0]))[1] == "t.town"
        zone = await staff.added(admin, "t.zone", "local_supervisor", "zone-nanded-sample-b")
        await staff.added(
            admin, "t.ward", "local_officer", "ward-nanded-sample-01", department_code=ROADS
        )
        await staff.added(zone, "t.z", "local_officer", "zone-nanded-sample-b", **water)
        ward = await staff.complaint(POTHOLES, "ward-nanded-sample-01")
        assert ward[1] == "t.ward"


async def test_ending_the_demo_staff_frees_their_cases(pg_uri: str) -> None:
    # Last in this file: the other tests may use the made-up posts.
    async with office(pg_uri) as staff:
        db = staff.api.container.database_manager
        assert db is not None
        admin = await staff.admin()
        await staff.added(
            admin, "z.real", "local_officer", "gp-kandhar-sample-01", department_code=WATER
        )
        real, given = await staff.complaint(PIPE_LEAK, "gp-kandhar-sample-01")
        assert given == "z.real"
        case, _ = await staff.complaint(PIPE_LEAK, "tal-umri")
        await staff.api.sql(
            "UPDATE complaints SET assigned_officer_id = 'DEMO-SUPERVISOR-ALL' "
            "WHERE complaint_id = :id",
            id=case,
        )

        planned = await end_demo_staff(db, dry_run=True)
        assert await staff.officer_of(case) == "DEMO-SUPERVISOR-ALL"
        assert await end_demo_staff(db, dry_run=False) == planned
        assert planned["assignments"] > 0 and planned["released_cases"] >= 1
        assert (await staff.officer_of(case), await staff.officer_of(real)) == (None, "z.real")
        left = await staff.api.sql(
            "SELECT 1 FROM user_assignments WHERE is_active AND user_actor_id LIKE 'DEMO-%'"
        )
        assert not left
        assert set((await end_demo_staff(db, dry_run=False)).values()) == {0}
