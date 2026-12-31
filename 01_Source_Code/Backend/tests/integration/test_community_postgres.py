"""App accounts, area feed, votes and on-the-spot photos on real PostgreSQL."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, timezone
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
from app.api.dependencies import get_firebase
from app.core.config import Settings
from app.core.security import create_signed_token
from app.main import create_app
from app.master_data.official_dataset import convert_categories, convert_departments
from app.models.enums import Channel, Language, Role, UrgencyLevel
from app.schemas.master_data import MasterDataImportRequest
from app.services.firebase_identity import STAFF_EMAIL_DOMAIN
from tests.fake_firebase import FakeFirebase

BACKEND_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND_DIR.parent / "Other_Files"))

from scripts.seed_demo_staff import seed_demo_staff  # type: ignore[import-not-found]  # noqa: E402
from scripts.seed_nanded_hierarchy import (  # type: ignore[import-not-found]  # noqa: E402
    apply_official_localities,
    apply_synthetic_seed_to_repo,
    build_synthetic_nanded_seed,
)

pytestmark = pytest.mark.integration

DATA_DIR = BACKEND_DIR.parent / "Database" / "datasets" / "official"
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
        assert container.database_manager is not None
        await seed_demo_staff(container.database_manager, dry_run=False)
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

    def __init__(
        self, http: httpx.AsyncClient, container: ServiceContainer, firebase: FakeFirebase
    ) -> None:
        self.http = http
        self.container = container
        self.firebase = firebase

    async def sign_in(self, id_token: str, **fields: str) -> httpx.Response:
        return await self.http.post("/api/v1/auth/firebase", json={"id_token": id_token} | fields)

    async def sql(self, statement: str, **params: Any) -> Any:
        assert self.container.database_manager is not None
        async with self.container.database_manager.session_scope() as (session, _):
            result = await session.execute(text(statement), params)
            return result.all() if statement.startswith("SELECT") else None

    async def unit(self, code: str) -> str:
        unit = await self.container.hierarchy_repository.get_unit_by_code(code)
        assert unit is not None
        return str(unit.id)

    async def citizen(self, area: str | None = None, **fields: str) -> dict[str, str]:
        email = f"{uuid4().hex}@example.org"
        self.firebase.register(email, PASSWORD)
        made = await self.sign_in(self.firebase.token(email, PASSWORD), **fields)
        assert made.status_code == 200, made.text
        headers = {"Authorization": f"Bearer {made.json()['access_token']}"}
        if area is not None:
            saved = await self.http.put(
                "/api/v1/citizen/profile/area",
                headers=headers,
                json={"unit_id": await self.unit(area)},
            )
            assert saved.status_code == 200, saved.text
        return headers

    def staff(
        self, department: str | None, role: Role = Role.OFFICER, actor: str | None = None
    ) -> dict[str, str]:
        token = create_signed_token(
            actor_id=actor or f"OFF-{department}",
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
    firebase = FakeFirebase()
    app = create_app(container=container)
    app.dependency_overrides[get_firebase] = lambda: firebase
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, container, firebase)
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


async def test_citizens_sign_in_through_firebase_and_report(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        assert (await api.http.get("/api/v1/auth/options")).json() == {
            "accounts": False,
            "developer": False,
        }
        api.container.settings.firebase_service_account = SecretStr("{}")
        assert (await api.http.get("/api/v1/auth/options")).json()["accounts"] is True

        email = "asha.patil@example.org"
        api.firebase.register(email, PASSWORD)
        wrong = await api.sign_in(api.firebase.token(email, "wrong password"))
        assert (wrong.status_code, wrong.json()["code"]) == (401, "invalid_sign_in")
        first = await api.sign_in(api.firebase.token(email, PASSWORD))
        again = await api.sign_in(api.firebase.token(email, PASSWORD))
        assert first.status_code == again.status_code == 200, first.text
        assert (first.json()["role"], first.json()["expires_in"]) == ("student", 604_800)
        # Neither the address nor the Firebase user travels as the identity on complaints.
        UUID(first.json()["actor_id"])
        assert first.json()["actor_id"] == again.json()["actor_id"]

        headers = {"Authorization": f"Bearer {first.json()['access_token']}"}
        saved = await api.http.put(
            "/api/v1/citizen/profile/area",
            headers=headers,
            json={"unit_id": await api.unit("tal-kandhar")},
        )
        assert saved.status_code == 200, saved.text
        await api.reported(headers, policy_answers='{"landmark": "Old well"}')
        unread = await api.report(headers, policy_answers="[1]")
        assert (unread.status_code, unread.json()["code"]) == (422, "invalid_policy_answers")

        await api.sql(
            "UPDATE citizen_accounts SET is_active = false WHERE id = :id",
            id=UUID(first.json()["actor_id"]),
        )
        refused = await api.sign_in(api.firebase.token(email, PASSWORD))
        assert (refused.status_code, refused.json()["code"]) == (401, "account_disabled")
        profile = await api.http.get("/api/v1/citizen/profile", headers=headers)
        assert profile.status_code == 403


async def test_a_staff_address_alone_opens_no_staff_account(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        email = f"root.admin@{STAFF_EMAIL_DOMAIN}"
        api.container.settings.system_admin_username = "root.admin"
        api.firebase.register(email, PASSWORD)
        stranger = await api.sign_in(api.firebase.token(email, PASSWORD))
        assert (stranger.status_code, stranger.json()["role"]) == (200, "student")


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
        reporter = await api.sql("SELECT phone, email, id FROM citizen_accounts")
        body = str(items)
        for secret in (shared, "19.219", "77.67", *(str(v) for row in reporter for v in row if v)):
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
            "evaluated_by_component, blocked_actions, created_at) "
            "SELECT gen_random_uuid(), complaint_id, policy_version, confidence_threshold, "
            "true, true, true, false, "
            "requested_by_actor_id, requested_by_actor_type, evaluated_by_component, "
            "blocked_actions, now() "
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


async def _call(api: Api, caller: str, category: str = POTHOLES) -> str:
    """A complaint exactly as the phone channel files it at the end of a call."""
    record = await api.container.intake_service.submit_confirmed_complaint(
        originating_channel=Channel.VOICE,
        channel_user_ref=caller,
        language=Language.EN,
        category_code=category,
        description=TEXT + " Call me on 98220 11223.",
        location="Bhokar Town",
        urgency=UrgencyLevel.NORMAL,
        idempotency_key=f"voice:{uuid4().hex}",
        ai_decision_id=None,
        ai_summary=None,
        original_message=TEXT,
        request_id=None,
    )
    return str(record.complaint_id)


async def test_calls_from_the_own_number_appear_and_can_be_shared(pg_uri: str) -> None:
    area, number = "loc-bhokar-bhokar_town", "9822011223"
    async with running(pg_uri) as api:
        # The village is shared with other tests, so only this complaint is looked at.
        asha, family = await api.citizen(area, phone=number), await api.citizen(area, phone=number)
        ravi = await api.citizen(area, phone="9822011224")
        profile = await api.http.get("/api/v1/citizen/profile", headers=asha)
        assert profile.json()["phone"] == number

        in_app = await api.reported(asha, is_public="false")
        called = await _call(api, f"91{number}")
        latest = await api.reported(asha, is_public="false")
        assigned = "SELECT assigned_officer_id, administrative_unit_id FROM complaints "
        assigned += "WHERE complaint_id = :id"
        before = await api.sql(assigned, id=called)

        async def listed(headers: dict[str, str], **page: int) -> list[str]:
            answer = await api.http.get(
                "/api/v1/citizen/complaints", headers=headers, params=cast(Any, page)
            )
            return [item["complaint_id"] for item in answer.json()["items"]]

        assert await listed(asha) == [latest, called, in_app]
        assert await listed(asha, limit=1, offset=1) == [called]
        assert await listed(asha, limit=2, offset=2) == [in_app]
        assert await listed(family) == [called]
        assert await listed(ravi) == []

        path = f"/api/v1/citizen/complaints/{called}"
        place = {
            "latitude": "19.219012",
            "longitude": "77.670034",
            "accuracy_m": "8",
            "captured_at": datetime.now(UTC).isoformat(),
        }

        async def add_photo(headers: dict[str, str]) -> httpx.Response:
            files = {"photo": ("photo.jpg", jpeg(), "image/jpeg")}
            return await api.http.post(f"{path}/photo", headers=headers, data=place, files=files)

        for refused in (
            await api.http.get(path, headers=ravi),
            await add_photo(ravi),
            await api.http.post(f"{path}/publish", headers=ravi),
        ):
            assert refused.status_code == 403

        def neighbours_see(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [item for item in items if "Call me on" in item["description"]]

        assert neighbours_see(await api.feed(ravi)) == []
        own = await api.http.get(f"{path}/community", headers=asha)
        assert (own.json()["can_share"], own.json()["has_photo"]) == (True, False)
        assert (await api.http.post(f"{path}/publish", headers=asha)).status_code == 204
        (post,) = neighbours_see(await api.feed(ravi))
        assert (post["area_name"], post["has_photo"], post["is_own"]) == (
            "Bhokar Town",
            False,
            False,
        )
        assert number not in str(post) and "98220 11223" not in str(post)

        assert (await add_photo(asha)).status_code == 204
        again = await add_photo(asha)
        assert (again.status_code, again.json()["code"]) == (409, "photo_exists")
        photo = await api.http.get(f"/api/v1/community/posts/{post['post_id']}/photo", headers=ravi)
        assert photo.status_code == 200
        assert (await api.vote(ravi, post["post_id"], 1)).status_code == 200
        for owner in (asha, family):
            voted = await api.vote(owner, post["post_id"], 1)
            assert (voted.status_code, voted.json()["code"]) == (409, "own_complaint")

        # Sharing changes nothing about who works on the case.
        assert await api.sql(assigned, id=called) == before
        assert before[0].administrative_unit_id is None

        await api.sql(
            "UPDATE complaints SET status = 'resolution_proposed' WHERE complaint_id = :id",
            id=called,
        )
        own = await api.http.get(f"{path}/community", headers=asha)
        assert own.json()["can_share"] is False
        late = await api.http.post(f"{path}/publish", headers=asha)
        assert (late.status_code, late.json()["code"]) == (409, "cannot_publish")


async def test_a_sensitive_call_stays_private(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        asha = await api.citizen("loc-loha-malgund", phone="9822011225")
        path = f"/api/v1/citizen/complaints/{await _call(api, '919822011225', WOMEN_SAFETY)}"
        own = await api.http.get(f"{path}/community", headers=asha)
        assert own.json()["can_share"] is False
        assert (await api.http.post(f"{path}/publish", headers=asha)).status_code == 409


async def test_the_number_is_checked_and_saved_once(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        email = "caller@example.org"
        api.firebase.register(email, PASSWORD)
        token = api.firebase.token(email, PASSWORD)
        for wrong in ("12345", "5822011223", "+919822011223"):
            assert (await api.sign_in(token, phone=wrong)).status_code == 422

        async def number() -> str | None:
            rows = await api.sql(
                "SELECT contact_phone FROM citizen_accounts ORDER BY created_at DESC LIMIT 1"
            )
            return cast("str | None", rows[0][0])

        # A sign-up that stopped before the number was saved can be finished.
        assert (await api.sign_in(token)).status_code == 200
        assert await number() is None
        for phone in ("9822011226", "9822011227"):
            assert (await api.sign_in(token, phone=phone)).status_code == 200
            assert await number() == "919822011226"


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


async def _complete(
    api: Api,
    headers: dict[str, str],
    complaint_id: str,
    *,
    operation_id: str | None = None,
    **fields: Any,
) -> httpx.Response:
    data = {
        # About 18 m from the citizen's photo.
        "latitude": "19.219152",
        "longitude": "77.670124",
        "accuracy_m": "6",
        "captured_at": datetime.now(UTC).isoformat(),
        "resolution_summary": "Filled the potholes and laid new tar.",
        "operation_id": operation_id or str(uuid4()),
    }
    photo = BytesIO()
    Image.effect_noise((1200, 1600), 90).convert("RGB").save(photo, format="JPEG")
    return await api.http.post(
        f"/api/v1/staff/complaints/{complaint_id}/completion",
        headers=headers,
        data=data | fields,
        files={"photo": ("photo.jpg", fields.pop("photo", photo.getvalue()), "image/jpeg")},
    )


async def _start(api: Api, headers: dict[str, str], complaint_id: str) -> None:
    started = await api.http.post(
        f"/api/v1/complaints/{complaint_id}/status",
        headers=headers,
        json={"status": "under_review", "reason": "Work started."},
    )
    assert started.status_code == 200, started.text


async def _approve(api: Api, complaint_id: str, review_id: str, **decision: Any) -> None:
    supervisor = api.staff("d001", Role.SUPERVISOR, "SUP-ROADS-01")
    decided = await api.http.put(
        f"/api/v1/staff/complaints/{complaint_id}/execution/reviews/{review_id}/decision",
        headers=supervisor,
        json={"decision": "approved", "remarks": "Checked both photos."} | decision,
    )
    assert decided.status_code == 200, decided.text


def _strip(content: bytes) -> list[tuple[int, int, int]]:
    """The left edge of the tag, which holds no letters."""
    with Image.open(BytesIO(content)) as image:
        pixels = image.convert("RGB")
        return [
            cast(tuple[int, int, int], pixels.getpixel((2, y))) for y in range(pixels.height - 1)
        ]


async def test_neighbours_get_a_shorter_geotag_without_the_place(
    pg_uri: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.api.v1.citizen_community as endpoints

    drawn: list[list[str]] = []
    draw = endpoints.draw_geotag

    def spy(image: bytes, lines: list[str], **options: Any) -> bytes:
        drawn.append(list(lines))
        return draw(image, lines, **options)

    monkeypatch.setattr(endpoints, "draw_geotag", spy)
    async with running(pg_uri) as api:
        asha, ravi = await api.citizen("loc-naigaon-narsi"), await api.citizen("loc-naigaon-narsi")
        cid = await api.reported(asha)
        post = (await api.feed(ravi))[0]["post_id"]
        seen = await api.http.get(f"/api/v1/community/posts/{post}/photo", headers=ravi)
        own = await api.http.get(f"/api/v1/citizen/complaints/{cid}/photo", headers=asha)
        staff = await api.http.get(
            f"/api/v1/staff/complaints/{cid}/photo",
            headers=api.staff("d001"),
            params={"small": 1, "crop": 1},
        )
        neighbour, reporter, officer = drawn
        assert neighbour[0] == "Narsi" and len(neighbour) == 2
        assert "19.2" not in str(neighbour) and "77.6" not in str(neighbour)
        assert ":" not in neighbour[1]
        assert reporter == officer
        assert reporter[0] == "Narsi, Naigaon, Nanded"
        assert reporter[1].startswith("19.21901° N, 77.67003° E (within 8 m)")
        assert reporter[2].endswith("IST")
        dark = [sum(max(pixel) < 80 for pixel in _strip(r.content)) for r in (seen, own)]
        assert 0 < dark[0] < dark[1]
        with Image.open(BytesIO(staff.content)) as small:
            assert small.size == (800, 800)
        plain = await api.http.get(
            f"/api/v1/community/posts/{post}/photo", headers=ravi, params={"tag": 0}
        )
        assert not any(max(pixel) < 80 for pixel in _strip(plain.content))


async def test_area_numbers_count_only_confirmed_shared_fixes(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        place = "loc-hadgaon-tamsa"
        asha, ravi = await api.citizen(place), await api.citizen(place)

        async def summary() -> dict[str, Any]:
            answer = await api.http.get("/api/v1/community/area-summary", headers=ravi)
            assert answer.status_code == 200, answer.text
            return cast(dict[str, Any], answer.json())

        async def fix(
            cid: str, created: datetime, confirmed: datetime, disputed: datetime | None = None
        ) -> None:
            await api.sql(
                "UPDATE complaints SET status = 'resolved', created_at = :created, "
                "resolution_proposed_at = :proposed, citizen_resolution_confirmed_at = :confirmed, "
                "last_disputed_at = :disputed WHERE complaint_id = :id",
                id=cid,
                created=created,
                proposed=confirmed - timedelta(hours=1),
                confirmed=confirmed,
                disputed=disputed,
            )

        now = datetime.now(UTC)
        cases = [await api.reported(asha) for _ in range(6)]
        await api.reported(asha, is_public="false")
        assert await summary() == {
            "fixed_this_month": 0,
            "usual_days": None,
            "waiting": 6,
            "new_this_week": 6,
            "fixed_this_week": 0,
        }
        for cid, days in zip(cases[:2], (3, 5), strict=True):
            await fix(cid, now - timedelta(days=days), now)
        # Closed without the citizen's yes, and disputed after the yes: neither is fixed.
        await api.sql("UPDATE complaints SET status = 'closed' WHERE complaint_id = :i", i=cases[2])
        await fix(cases[3], now - timedelta(days=9), now, now + timedelta(minutes=1))
        two = await summary()
        assert (two["fixed_this_month"], two["usual_days"], two["waiting"]) == (2, None, 2)

        # The month starts at midnight in India, which is still the evening before in UTC.
        india = timezone(timedelta(hours=5, minutes=30))
        month = now.astimezone(india).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        await fix(cases[4], month - timedelta(days=10), month - timedelta(seconds=1))
        three = await summary()
        assert (three["fixed_this_month"], three["usual_days"], three["waiting"]) == (2, 5, 1)

        fixed = await api.feed(ravi, "fixed")
        assert len(fixed) == 3 and all(post["fixed_at"] for post in fixed)
        waiting = await api.feed(ravi, "waiting")
        assert len(waiting) == 1 and waiting[0]["fixed_at"] is None


async def test_completion_photo_must_come_from_the_reported_place(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        asha, ravi = [await api.citizen("loc-degloor-hanegaon") for _ in range(2)]
        cid = await api.reported(asha)
        officer = api.staff("d001", actor="OFF-ROADS-01")
        # An officer without a posting in this taluka cannot add evidence.
        assert (await _complete(api, api.staff("d001"), cid)).status_code == 403
        early = await _complete(api, officer, cid)
        assert early.status_code == 409
        await _start(api, officer, cid)

        listed = await api.http.get("/api/v1/staff/field-work", headers=officer)
        assert listed.status_code == 200, listed.text
        case = next(i for i in listed.json()["items"] if i["complaint_id"] == cid)
        assert (case["latitude"], case["review_pending"]) == (19.219012, False)
        assert listed.json()["department_name"] == "Public Works Department"
        other = await api.http.get("/api/v1/staff/field-work", headers=api.staff("d002"))
        assert cid not in {i["complaint_id"] for i in other.json()["items"]}
        assert (await api.http.get("/api/v1/staff/field-work", headers=ravi)).status_code == 403

        # About 130 m north is refused by the server, whatever the app shows.
        far = await _complete(api, officer, cid, latitude="19.220182", longitude="77.670034")
        assert (far.status_code, far.json()["code"]) == (422, "too_far_from_report")
        vague = await _complete(api, officer, cid, accuracy_m="80")
        assert (vague.status_code, vague.json()["code"]) == (422, "location_not_exact")
        old = await _complete(
            api, officer, cid, captured_at=(datetime.now(UTC) - timedelta(hours=2)).isoformat()
        )
        assert (old.status_code, old.json()["code"]) == (422, "invalid_photo_time")
        assert (await _complete(api, api.staff("d002"), cid)).status_code == 403
        workspace = f"/api/v1/staff/complaints/{cid}/execution"
        assert (await api.http.get(workspace, headers=officer)).json()["evidence"] == []

        operation = str(uuid4())
        noise = BytesIO()
        Image.effect_noise((900, 1200), 90).convert("RGB").save(noise, format="JPEG")
        sent = await _complete(api, officer, cid, operation_id=operation, photo=noise.getvalue())
        assert sent.status_code == 201, sent.text
        assert sent.json()["decision"] is None
        again = await _complete(api, officer, cid, operation_id=operation, photo=noise.getvalue())
        assert again.json()["review_id"] == sent.json()["review_id"]

        saved = (await api.http.get(workspace, headers=officer)).json()
        roles = {item["role"]: item for item in saved["evidence"]}
        assert set(roles) == {"repair_before", "repair_after"}
        assert 15 < roles["repair_after"]["verification"]["distance_m"] < 21
        assessment = saved["latest_review"]["assessment"]
        assert "location_metadata_match" in assessment["matching_evidence"]
        photo = await api.http.get(
            f"{workspace}/evidence/{roles['repair_after']['evidence_id']}", headers=officer
        )
        assert max(_strip(photo.content)[-1]) < 80

        # Only a supervisor's yes sends the fix to the citizen, and only the citizen ends the case.
        status = await api.sql("SELECT status FROM complaints WHERE complaint_id = :i", i=cid)
        assert status[0][0] == "under_review"
        decision = f"{workspace}/reviews/{sent.json()['review_id']}/decision"
        body = {"decision": "approved", "remarks": "Looks good."}
        assert (await api.http.put(decision, headers=officer, json=body)).status_code == 403
        await _approve(api, cid, sent.json()["review_id"])
        status = await api.sql("SELECT status FROM complaints WHERE complaint_id = :i", i=cid)
        assert status[0][0] == "resolution_proposed"


async def test_neighbours_see_only_a_checked_photo_of_the_latest_fix(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        place = "loc-degloor-hanegaon"
        asha, ravi = [await api.citizen(place) for _ in range(2)]
        cid = await api.reported(asha)
        officer = api.staff("d001", actor="OFF-ROADS-01")

        async def fix(**decision: Any) -> None:
            await _start(api, officer, cid)
            sent = await _complete(api, officer, cid)
            assert sent.status_code == 201, sent.text
            await _approve(api, cid, sent.json()["review_id"], **decision)

        async def seen() -> tuple[bool, int]:
            post = next(p for p in await api.feed(ravi) if p["description"].startswith("Deep"))
            photo = await api.http.get(
                f"/api/v1/community/posts/{post['post_id']}/completion-photo", headers=ravi
            )
            return post["has_completion_photo"], photo.status_code

        await fix(photo_may_be_public=True)
        assert await seen() == (True, 200)
        disputed = await api.http.post(
            f"/api/v1/citizen/complaints/{cid}/resolution/dispute",
            headers=asha,
            json={"reason": "The hole is open again."},
        )
        assert disputed.status_code == 200, disputed.text
        # The supervisor did not say that this photo is safe, and the first one is outdated.
        await fix()
        assert await seen() == (False, 404)


async def test_neighbours_check_the_latest_fix_only(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        place = "loc-mukhed-jamb"
        asha, ravi, meera = [await api.citizen(place) for _ in range(3)]
        stranger = await api.citizen("loc-umri-sindhi")
        cid = await api.reported(asha)
        post = (await api.feed(ravi))[0]["post_id"]
        url = f"/api/v1/community/posts/{post}/fix-check"

        async def answer(headers: dict[str, str], fixed: bool | None) -> httpx.Response:
            return await api.http.put(url, headers=headers, json={"fixed": fixed})

        early = await answer(ravi, True)
        assert (early.status_code, early.json()["code"]) == (409, "no_fix_to_check")
        await api.sql(
            "UPDATE complaints SET status = 'resolution_proposed', "
            "resolution_proposed_at = now() - interval '1 minute' WHERE complaint_id = :i",
            i=cid,
        )
        assert (await answer(stranger, True)).status_code == 404
        own = await answer(asha, True)
        assert (own.status_code, own.json()["code"]) == (409, "own_complaint")
        await answer(ravi, True)
        changed = (await answer(ravi, False)).json()
        assert (changed["fix_yes"], changed["fix_no"], changed["my_fix_check"]) == (0, 1, False)
        both = (await answer(meera, True)).json()
        assert (both["fix_yes"], both["fix_no"], both["status"]) == (1, 1, "resolution_proposed")
        for path, headers in (
            (f"/api/v1/citizen/complaints/{cid}/community", asha),
            (f"/api/v1/staff/complaints/{cid}/community", api.staff("d001")),
        ):
            seen = (await api.http.get(path, headers=headers)).json()
            assert (seen["fix_yes"], seen["fix_no"]) == (1, 1)
        assert (await answer(meera, None)).json()["fix_yes"] == 0

        # A second repair starts with no answers.
        await api.sql(
            "UPDATE complaints SET resolution_proposed_at = now() + interval '1 second' "
            "WHERE complaint_id = :i",
            i=cid,
        )
        renewed = (await api.feed(ravi))[0]
        assert (renewed["fix_no"], renewed["my_fix_check"]) == (0, None)


async def test_the_phone_place_names_find_the_area(pg_uri: str) -> None:
    async with running(pg_uri) as api:
        citizen = await api.citizen()

        async def detect(places: list[str], district: str = "Nanded") -> dict[str, Any] | None:
            found = await api.http.post(
                "/api/v1/citizen/detect-area",
                headers=citizen,
                json={"places": places, "district": district},
            )
            assert found.status_code == 200, found.text
            return cast(dict[str, Any] | None, found.json()["area"])

        village = await detect(["Takli", "Umri"])
        assert village and (village["name"], village["parent_name"]) == ("Takli", "Umri Taluka")
        taluka = await detect(["Unknown Wadi", "Bhokar"])
        assert taluka and (taluka["name"], taluka["unit_type"]) == ("Bhokar Taluka", "taluka")
        # A taluka of the same name in another district, and a place that is not stored.
        assert await detect(["Umri"], district="Nagpur") is None
        assert await detect(["Unknown Wadi"]) is None
