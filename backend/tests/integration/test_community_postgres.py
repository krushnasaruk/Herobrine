"""App accounts, area feed, votes and on-the-spot photos on real PostgreSQL."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
from alembic.config import Config
from pgserver.postgres_server import get_server
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import text

from alembic import command
from app.api.container import ServiceContainer, build_default_container
from app.core.config import Settings
from app.core.security import create_signed_token
from app.main import create_app
from app.master_data.official_dataset import convert_categories, convert_departments
from app.models.enums import Role
from app.schemas.master_data import MasterDataImportRequest

BACKEND_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND_DIR.parent))

from scripts.seed_nanded_hierarchy import (  # type: ignore[import-not-found]  # noqa: E402
    apply_official_localities,
    apply_synthetic_seed_to_repo,
    build_synthetic_nanded_seed,
)

pytestmark = pytest.mark.integration

DATA_DIR = BACKEND_DIR.parent / "datasets" / "official"
SECRET = "community-test-secret-0123456789abcdef"
PASSWORD = "correct horse"
POTHOLES, PIPE_LEAK, WOMEN_SAFETY = "c001", "c003", "c017"
TEXT = "Deep potholes full of water for a week near the school."


def _alembic(dsn: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", dsn)
    return cfg


def _container(uri: str) -> ServiceContainer:
    container = build_default_container(
        Settings.for_testing(
            database_url=uri,
            persistence_backend="postgres",
            auth_signing_secret=SecretStr(SECRET),
            rate_limit_enabled=False,
        )
    )
    assert container.database_manager is not None
    container.database_manager.initialize()
    return container


def _read(name: str) -> str:
    return (DATA_DIR / name).read_text(encoding="utf-8-sig")


async def _seed(uri: str) -> None:
    container = _container(uri)
    try:
        imported = await container.master_data_service.validate_or_import(
            MasterDataImportRequest(
                departments_csv=convert_departments(_read("department_directory.csv")),
                categories_csv=convert_categories(_read("grievance_category_master.csv")),
                source_version="community-test",
                dry_run=False,
            ),
            actor_id="ADM-SEED",
        )
        assert imported.valid
        await apply_synthetic_seed_to_repo(
            container.hierarchy_repository, *build_synthetic_nanded_seed()
        )
        assert await apply_official_localities(container.hierarchy_repository) == 50
        assert await apply_official_localities(container.hierarchy_repository) == 0
    finally:
        await container.aclose()


@pytest.fixture(scope="module")
def pg_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    server = get_server(str(tmp_path_factory.mktemp("community") / "pg"))
    try:
        uri = server.get_uri()
        command.upgrade(_alembic(uri), "head")
        asyncio.run(_seed(uri))
        yield uri
    finally:
        server.cleanup()


class Api:
    """The running application with shortcuts for app accounts and officers."""

    def __init__(self, http: httpx.AsyncClient, container: ServiceContainer) -> None:
        self.http = http
        self.container = container
        self._phone = 9_000_000_000 + uuid4().int % 900_000_000

    async def sql(self, statement: str, **params: Any) -> Any:
        assert self.container.database_manager is not None
        async with self.container.database_manager.session_scope() as (session, _):
            result = await session.execute(text(statement), params)
            return result.all() if statement.startswith("SELECT") else None

    async def unit(self, code: str) -> str:
        unit = await self.container.hierarchy_repository.get_unit_by_code(code)
        assert unit is not None
        return str(unit.id)

    async def citizen(self, area: str | None = None) -> dict[str, str]:
        self._phone += 1
        made = await self.http.post(
            "/api/v1/auth/citizen/register",
            json={"phone": str(self._phone), "password": PASSWORD},
        )
        assert made.status_code == 201, made.text
        headers = {"Authorization": f"Bearer {made.json()['access_token']}"}
        if area is not None:
            saved = await self.http.put(
                "/api/v1/citizen/profile/area",
                headers=headers,
                json={"unit_id": await self.unit(area)},
            )
            assert saved.status_code == 200, saved.text
        return headers

    def staff(self, department: str | None, role: Role = Role.OFFICER) -> dict[str, str]:
        token = create_signed_token(
            actor_id=f"OFF-{department}",
            role=role,
            signing_secret=SECRET,
            department_code=department,
        )
        return {"Authorization": f"Bearer {token}"}

    async def report(
        self,
        headers: dict[str, str],
        *,
        photo: bytes | None = None,
        no_photo: bool = False,
        **fields: Any,
    ) -> httpx.Response:
        data: dict[str, Any] = {
            "category_code": POTHOLES,
            "description": TEXT,
            "urgency": "normal",
            "language": "en",
            "idempotency_key": uuid4().hex,
            "is_public": "true",
        }
        files = None
        if not no_photo:
            data |= {
                "latitude": "19.219012",
                "longitude": "77.670034",
                "accuracy_m": "8",
                "captured_at": datetime.now(UTC).isoformat(),
            }
            files = {"photo": ("photo.jpg", photo or jpeg(), "image/jpeg")}
        return await self.http.post(
            "/api/v1/community/complaints", headers=headers, data=data | fields, files=files
        )

    async def reported(self, headers: dict[str, str], **fields: Any) -> str:
        response = await self.report(headers, **fields)
        assert response.status_code == 201, response.text
        return str(response.json()["complaint_id"])

    async def feed(self, headers: dict[str, str], sort: str = "new") -> list[dict[str, Any]]:
        response = await self.http.get(
            "/api/v1/community/area-feed", headers=headers, params={"sort": sort}
        )
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        return items

    async def vote(self, headers: dict[str, str], post_id: str, value: int) -> httpx.Response:
        return await self.http.put(
            f"/api/v1/community/posts/{post_id}/vote", headers=headers, json={"value": value}
        )


@asynccontextmanager
async def running(uri: str) -> AsyncIterator[Api]:
    container = _container(uri)
    transport = httpx.ASGITransport(app=create_app(container=container))
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, container)
    finally:
        await container.aclose()


def jpeg() -> bytes:
    """A photo as a phone writes it, with a GPS point and a comment inside the file."""
    image = Image.new("RGB", (2400, 1200), "sienna")
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    exif.get_ifd(0x8825).update({1: "N", 2: (19.0, 13.0, 8.4), 3: "E", 4: (77.0, 40.0, 12.0)})
    out = BytesIO()
    image.save(out, format="JPEG", exif=exif, comment=b"SECRET-COMMENT")
    assert b"PhoneMaker" in out.getvalue()
    return out.getvalue()


async def test_accounts_register_sign_in_and_lock(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        account = {"phone": "+91 98765-43210", "password": PASSWORD}
        made = await api.http.post("/api/v1/auth/citizen/register", json=account)
        assert made.status_code == 201
        assert made.json()["expires_in"] == 604_800
        # The phone number must not travel as the identity stored on complaints.
        UUID(made.json()["actor_id"])
        again = await api.http.post(
            "/api/v1/auth/citizen/register", json={**account, "phone": "09876543210"}
        )
        assert (again.status_code, again.json()["code"]) == (409, "phone_taken")
        for bad in ({**account, "phone": "12345"}, {**account, "password": "short"}):
            refused = await api.http.post("/api/v1/auth/citizen/register", json=bad)
            assert refused.status_code == 422

        async def sign_in(phone: str, password: str) -> httpx.Response:
            return await api.http.post(
                "/api/v1/auth/citizen/login", json={"phone": phone, "password": password}
            )

        assert (await sign_in("9876543210", PASSWORD)).status_code == 200
        unknown = await sign_in("9876500000", PASSWORD)
        wrong = [await sign_in("9876543210", "wrong password") for _ in range(5)]
        locked = await sign_in("9876543210", PASSWORD)
        assert {r.status_code for r in (unknown, *wrong, locked)} == {401}
        messages = {r.json()["message"] for r in (unknown, *wrong, locked)}
        assert len(messages) == 1

        await api.sql(
            "UPDATE citizen_accounts SET locked_until = now() - interval '1 second' "
            "WHERE phone = '+919876543210'"
        )
        assert (await sign_in("9876543210", "wrong password")).status_code == 401
        assert (await sign_in("9876543210", PASSWORD)).status_code == 200

        await api.sql("UPDATE citizen_accounts SET is_active = false WHERE phone = '+919876543210'")
        headers = {"Authorization": f"Bearer {made.json()['access_token']}"}
        assert (await sign_in("9876543210", PASSWORD)).status_code == 401
        profile = await api.http.get("/api/v1/citizen/profile", headers=headers)
        assert profile.status_code == 403


async def test_email_accounts_sign_in_and_report(pg_uri: str) -> None:
    async with running(pg_uri) as api:

        async def call(action: str, **body: str) -> httpx.Response:
            return await api.http.post(f"/api/v1/auth/citizen/{action}", json=body)

        made = await call("register", email=" Asha.Patil@Example.org ", password=PASSWORD)
        assert made.status_code == 201, made.text
        taken = await call("register", email="asha.patil@example.org", password=PASSWORD)
        assert (taken.status_code, taken.json()["code"]) == (409, "email_taken")
        bad: tuple[dict[str, str], ...] = (
            {},
            {"email": "asha"},
            {"email": "asha@localhost"},
            {"email": "a@b.org", "phone": "9876512345"},
        )
        for body in bad:
            assert (await call("register", password=PASSWORD, **body)).status_code == 422
            assert (await call("login", password=PASSWORD, **body)).status_code == 422

        signed_in = await call("login", email="ASHA.patil@example.org", password=PASSWORD)
        assert signed_in.status_code == 200
        assert signed_in.json()["actor_id"] == made.json()["actor_id"]
        headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
        profile = (await api.http.get("/api/v1/citizen/profile", headers=headers)).json()
        assert (profile["signs_in_with"], profile["email"], profile["phone"]) == (
            "email",
            "asha.patil@example.org",
            None,
        )
        saved = await api.http.put(
            "/api/v1/citizen/profile/area",
            headers=headers,
            json={"unit_id": await api.unit("tal-kandhar")},
        )
        assert saved.status_code == 200, saved.text
        # The address never becomes part of a complaint.
        number = await api.reported(headers, policy_answers='{"landmark": "Old well"}')
        stored = await api.sql(
            "SELECT c::text FROM complaints c WHERE complaint_id = :id", id=number
        )
        assert "asha" not in stored[0][0]
        unread = await api.report(headers, policy_answers="[1]")
        assert (unread.status_code, unread.json()["code"]) == (422, "invalid_policy_answers")

        wrong = [
            await call("login", email="asha.patil@example.org", password="wrong password")
            for _ in range(5)
        ]
        locked = await call("login", email="asha.patil@example.org", password=PASSWORD)
        unknown = await call("login", email="nobody@example.org", password=PASSWORD)
        assert {r.status_code for r in (*wrong, locked, unknown)} == {401}
        assert len({r.json()["message"] for r in (*wrong, locked, unknown)}) == 1


async def test_area_must_be_a_taluka_or_village(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        citizen = await api.citizen()
        feed = await api.http.get("/api/v1/community/area-feed", headers=citizen)
        assert (feed.status_code, feed.json()["code"]) == (409, "area_required")
        for unit in (await api.unit("dist-nanded"), str(uuid4())):
            refused = await api.http.put(
                "/api/v1/citizen/profile/area", headers=citizen, json={"unit_id": unit}
            )
            assert refused.status_code == 422
        saved = await api.http.put(
            "/api/v1/citizen/profile/area",
            headers=citizen,
            json={"unit_id": await api.unit("loc-bhokar-bhokar_town")},
        )
        area = saved.json()["area"]
        assert (area["name"], area["parent_name"]) == ("Bhokar Town", "Bhokar Taluka")


async def test_feed_shows_neighbours_only_what_was_shared(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        asha, ravi = await api.citizen("loc-umri-takli"), await api.citizen("loc-umri-takli")
        taluka, other = await api.citizen("tal-umri"), await api.citizen("loc-umri-sindhi")
        await api.reported(asha, is_public="false")
        shared = await api.reported(
            asha,
            description=(
                "Potholes here. Call ९८२२० ११२२३ or a.b@example.org, Aadhaar 1234-5678-9012."
            ),
        )

        for viewer in (ravi, taluka):
            items = await api.feed(viewer)
            assert len(items) == 1
        post = items[0]
        assert post["description"] == (
            "Potholes here. Call [number hidden] or [contact hidden] Aadhaar [number hidden]."
        )
        assert post["category_label"] == "Roads and Infrastructure: Potholes / damaged roads"
        assert (post["area_name"], post["department_name"]) == ("Takli", "Public Works Department")
        assert (post["is_own"], post["has_photo"], post["score"]) == (False, True, 0)
        reporter = await api.sql("SELECT phone, id FROM citizen_accounts ORDER BY created_at")
        body = str(items)
        for secret in (shared, "19.219", "77.67", *(str(v) for row in reporter for v in row)):
            assert secret not in body
        assert (await api.feed(asha))[0]["is_own"] is True

        # Outside the area nothing can be read, voted on or opened.
        assert await api.feed(other) == []
        for path in ("", "/photo"):
            hidden = await api.http.get(
                f"/api/v1/community/posts/{post['post_id']}{path}", headers=other
            )
            assert hidden.status_code == 404
        assert (await api.vote(other, post["post_id"], 1)).status_code == 404

        # A complaint tracking session or a developer citizen has no account.
        token = create_signed_token(actor_id="demo", role=Role.STUDENT, signing_secret=SECRET)
        for headers, code in ({"Authorization": f"Bearer {token}"}, 403), ({}, 401):
            refused = await api.http.get("/api/v1/community/area-feed", headers=headers)
            assert refused.status_code == code


async def test_sensitive_complaints_never_reach_the_feed(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        asha, ravi = await api.citizen("loc-loha-malgund"), await api.citizen("loc-loha-malgund")
        response = await api.report(
            asha,
            category_code=WOMEN_SAFETY,
            description="A man follows women near the well every evening.",
            location="Near the old well",
            no_photo=True,
        )
        assert response.status_code == 201, response.text
        assert response.json()["is_public"] is False
        with_photo = await api.reported(asha, category_code=WOMEN_SAFETY)
        kept = await api.http.get(f"/api/v1/citizen/complaints/{with_photo}/photo", headers=asha)
        assert kept.status_code == 404
        assert await api.feed(ravi) == []

        # A later decision hides a complaint that was already shared, together with its photo.
        complaint_id = await api.reported(asha)
        post = (await api.feed(ravi))[0]
        await api.sql(
            "INSERT INTO policy_decisions (decision_id, complaint_id, policy_version, "
            "confidence_threshold, requires_human_review, identity_hiding_required, sensitive, "
            "auto_resolution_allowed, requested_by_actor_id, requested_by_actor_type, "
            "evaluated_by_component, created_at) SELECT gen_random_uuid(), complaint_id, "
            "policy_version, confidence_threshold, true, true, true, false, "
            "requested_by_actor_id, requested_by_actor_type, evaluated_by_component, now() "
            "FROM policy_decisions WHERE complaint_id = :id",
            id=complaint_id,
        )
        assert await api.feed(ravi) == []
        photo = await api.http.get(f"/api/v1/community/posts/{post['post_id']}/photo", headers=ravi)
        assert photo.status_code == 404
        own = await api.http.get(
            f"/api/v1/citizen/complaints/{complaint_id}/community", headers=asha
        )
        assert own.json()["is_public"] is False


async def test_photo_is_required_and_checked(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        asha = await api.citizen("loc-biloli-gunj")
        now = datetime.now(UTC)
        refused = [
            (await api.report(asha, no_photo=True), "photo_required"),
            (await api.report(asha, no_photo=True, location="Near school"), "photo_required"),
            (await api.report(asha, photo=b"not a photo"), "invalid_photo"),
            (await api.report(asha, photo=b"\xff\xd8" + b"0" * 8_400_000), "photo_too_large"),
            (await api.report(asha, accuracy_m="900"), "location_not_exact"),
            (
                await api.report(asha, captured_at=(now - timedelta(days=2)).isoformat()),
                "invalid_photo_time",
            ),
        ]
        png = BytesIO()
        Image.new("RGB", (20, 20)).save(png, format="PNG")
        refused.append((await api.report(asha, photo=png.getvalue()), "invalid_photo"))
        for response, code in refused:
            assert (response.status_code, response.json()["code"]) == (422, code)
        for field, value in (("latitude", "91"), ("longitude", "nan")):
            assert (await api.report(asha, **cast(Any, {field: value}))).status_code == 422
        # The rule cannot be avoided through the older endpoint.
        direct = await api.http.post(
            "/api/v1/complaints",
            headers=asha,
            json={
                "originating_channel": "web",
                "channel_user_ref": await _account_id(api),
                "language": "en",
                "category_code": POTHOLES,
                "description": TEXT,
                "location": "Near school",
                "urgency": "normal",
                "confirmed_by_submitter": True,
            },
        )
        assert (direct.status_code, direct.json()["code"]) == (403, "photo_required")
        mine = await api.http.get("/api/v1/citizen/complaints", headers=asha)
        assert mine.json()["items"] == []

        key = uuid4().hex
        first = await api.reported(asha, idempotency_key=key)
        assert await api.reported(asha, idempotency_key=key) == first
        stored = await api.http.get(f"/api/v1/citizen/complaints/{first}/photo", headers=asha)
        assert stored.headers["content-type"] == "image/jpeg"
        assert "private" in stored.headers["cache-control"]
        assert b"PhoneMaker" not in stored.content
        assert b"SECRET-COMMENT" not in stored.content
        with Image.open(BytesIO(stored.content)) as image:
            assert image.size == (1600, 800)
            assert not image.getexif()
            assert "comment" not in image.info


async def _account_id(api: Api) -> str:
    rows = await api.sql("SELECT id FROM citizen_accounts ORDER BY created_at DESC LIMIT 1")
    return str(rows[0][0])


async def test_votes_rank_the_top_page(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        asha, ravi, meera = [await api.citizen("loc-kinwat-islapur") for _ in range(3)]
        low = await api.reported(asha, description="Small potholes near the temple gate.")
        high = await api.reported(asha, description="Large potholes near the bus stand.")
        await api.reported(asha, description="Potholes that nobody has voted for yet.")
        posts = {p["description"][:5]: p["post_id"] for p in await api.feed(ravi)}

        own = await api.vote(asha, posts["Large"], 1)
        assert (own.status_code, own.json()["code"]) == (409, "own_complaint")
        assert (await api.vote(ravi, posts["Large"], 5)).status_code == 422
        await api.vote(ravi, posts["Small"], 1)
        await api.vote(ravi, posts["Large"], -1)
        changed = (await api.vote(ravi, posts["Large"], 1)).json()
        assert (changed["upvotes"], changed["downvotes"], changed["my_vote"]) == (1, 0, 1)
        voted = (await api.vote(meera, posts["Large"], 1)).json()
        assert voted["score"] == 2
        top = [p["post_id"] for p in await api.feed(meera, "top")]
        assert top == [posts["Large"], posts["Small"]]
        removed = (await api.vote(ravi, posts["Small"], 0)).json()
        assert (removed["score"], removed["my_vote"]) == (0, 0)
        assert [p["post_id"] for p in await api.feed(meera, "top")] == [posts["Large"]]

        support = await api.http.get(f"/api/v1/citizen/complaints/{high}/community", headers=asha)
        assert support.json()["upvotes"] == 2
        for complaint_id in (low, high):
            other = await api.http.get(
                f"/api/v1/citizen/complaints/{complaint_id}/photo", headers=ravi
            )
            assert other.status_code == 403

        await api.sql("UPDATE complaints SET status = 'closed' WHERE complaint_id = :id", id=high)
        ended = await api.vote(ravi, posts["Large"], -1)
        assert (ended.status_code, ended.json()["code"]) == (409, "voting_closed")
        assert await api.feed(meera, "top") == []


async def test_officers_see_their_department_and_can_hide_a_photo(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        asha, ravi = await api.citizen("loc-mahur-wai"), await api.citizen("loc-mahur-wai")
        road = await api.reported(asha)
        leak = await api.reported(asha, category_code=PIPE_LEAK)
        for post in await api.feed(ravi):
            assert (await api.vote(ravi, post["post_id"], 1)).status_code == 200

        async def ranking(headers: dict[str, str]) -> set[str]:
            response = await api.http.get("/api/v1/staff/community/top", headers=headers)
            assert response.status_code == 200, response.text
            return {item["complaint_id"] for item in response.json()["items"]}

        roads_officer, water_officer = api.staff("d001"), api.staff("d002")
        assert road in await ranking(roads_officer) and leak not in await ranking(roads_officer)
        assert leak in await ranking(water_officer) and road not in await ranking(water_officer)
        assert {road, leak} <= await ranking(api.staff(None, Role.ADMIN))
        citizen_try = await api.http.get("/api/v1/staff/community/top", headers=ravi)
        assert citizen_try.status_code == 403

        for path in ("community", "photo"):
            url = f"/api/v1/staff/complaints/{road}/{path}"
            assert (await api.http.get(url, headers=roads_officer)).status_code == 200
            assert (await api.http.get(url, headers=water_officer)).status_code == 403

        post_id = next(
            p["post_id"]
            for p in await api.feed(ravi)
            if p["category_label"].endswith("damaged roads")
        )
        photo_url = f"/api/v1/community/posts/{post_id}/photo"
        assert (await api.http.get(photo_url, headers=ravi)).status_code == 200
        for _ in range(2):
            flagged = await api.http.post(
                f"/api/v1/community/posts/{post_id}/flag-photo", headers=ravi
            )
            assert flagged.status_code == 204
        visibility = f"/api/v1/staff/complaints/{road}/photo/visibility"
        blocked = await api.http.put(visibility, headers=water_officer, json={"hidden": True})
        assert blocked.status_code == 403
        done = await api.http.put(visibility, headers=roads_officer, json={"hidden": True})
        assert done.status_code == 204

        assert (await api.http.get(photo_url, headers=ravi)).status_code == 404
        post = (await api.http.get(f"/api/v1/community/posts/{post_id}", headers=ravi)).json()
        assert (post["has_photo"], post["upvotes"]) == (False, 1)
        details = await api.http.get(
            f"/api/v1/staff/complaints/{road}/community", headers=roads_officer
        )
        photo = details.json()["photo"]
        assert (photo["latitude"], photo["longitude"]) == (19.219012, 77.670034)
        assert (photo["is_hidden"], photo["flags"]) == (True, 1)
        actions = await api.sql(
            "SELECT action FROM audit_logs WHERE entity_id = :id AND action = 'photo_hidden'",
            id=road,
        )
        assert len(actions) == 1
        await api.http.put(visibility, headers=roads_officer, json={"hidden": False})
        assert (await api.http.get(photo_url, headers=ravi)).status_code == 200


def test_migration_down_and_up(tmp_path: Path) -> None:
    server = get_server(str(tmp_path / "pg"))
    try:
        cfg = _alembic(server.get_uri())
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "0016_voice_channel")
        command.upgrade(cfg, "head")
    finally:
        server.cleanup()
