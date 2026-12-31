"""Fill the citizen and staff app with made-up complaints for a demo. LOCAL DATABASES ONLY.

Every complaint text starts with "[DEMO]". The photos are the credited pictures of the website and
show other places. The script stops when DATABASE_URL is not on this computer, and does nothing
when the demo complaints already exist.

Run from the backend directory, after load_official_data.py, seed_nanded_hierarchy.py and
seed_demo_staff.py:
    python ../Other_Files/scripts/seed_app_demo.py
"""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "Backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "Backend"))

import httpx  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.api.container import build_default_container  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.enums import Environment  # noqa: E402

PHOTOS = ROOT_DIR / "Frontend" / "public" / "landing"
# The app's developer sign-in uses the same password and the first three addresses. The accounts are
# made in the Firebase project of the website, whose key is public.
FIREBASE = "https://identitytoolkit.googleapis.com/v1/accounts"
FIREBASE_KEY = "AIzaSyDEsjQyMHpXb9Chg36H7BOBhA0bjVxTIlc"
PASSWORD = "synthetic-demo-1"  # noqa: S105
REPORTER, NEIGHBOUR, STRANGER = (f"demo{n}@citizen.takrarsetu.invalid" for n in (1, 2, 3))
HELPERS = [f"helper{number}@citizen.takrarsetu.invalid" for number in range(12)]
AREA, OTHER_AREA = "loc-bhokar-bhokar_town", "loc-umri-takli"

# email, category, photo, text, votes, days since the report, days until the fix (None: open)
CASES: list[tuple[str, str, str, str, int, float, float | None]] = [
    (HELPERS[0], "c001", "pothole-lane", "Deep potholes near the school. Bikes fall.", 11, 4, None),
    (HELPERS[1], "c008", "broken-drain", "Dirty water stands in the lane after rain.", 7, 1, None),
    (HELPERS[2], "c002", "bus-stand", "The footpath at the bus stand is broken.", 4, 9, None),
    (REPORTER, "c009", "street-lamp", "Three streetlights near the market are off.", 9, 6, None),
    (HELPERS[3], "c009", "street-lamp", "The lamp at the crossing was dark.", 8, 8, 3),
    (HELPERS[4], "c004", "water-tank", "No water came from the tank for days.", 6, 12, 5),
    (HELPERS[5], "c003", "repair-pump", "The main pipe leaked beside the road.", 10, 5, 2),
]


def require_local(url: str) -> None:
    """Refuse every database that is not on this computer."""
    parsed = make_url(url)
    socket = parsed.query.get("host")
    host = parsed.host or (socket if isinstance(socket, str) else "")
    if host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("/"):
        raise SystemExit("Refused: DATABASE_URL is not on this computer. Nothing was changed.")


async def seed() -> str:
    settings = Settings()
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL must point to a local database.")
    require_local(settings.database_url.get_secret_value())
    if settings.environment is Environment.PRODUCTION:
        raise SystemExit("Refused: made-up complaints must never be added in production.")
    container = build_default_container(settings)
    db = container.database_manager
    if db is None:
        raise SystemExit("DATABASE_URL must point to a local database.")
    db.initialize()
    now = datetime.now(UTC)
    try:
        transport = httpx.ASGITransport(app=create_app(container=container))
        async with httpx.AsyncClient(transport=transport, base_url="http://demo/api/v1") as http:
            async with db.session_scope() as (session, _):
                marked = text("SELECT count(*) FROM complaints WHERE description LIKE '[DEMO]%'")
                if await session.scalar(marked):
                    return "The demo complaints already exist. Nothing was changed."

            async def account(email: str, area: str) -> tuple[dict[str, str], str]:
                body = {"email": email, "password": PASSWORD, "returnSecureToken": True}
                async with httpx.AsyncClient(params={"key": FIREBASE_KEY}, timeout=20) as google:
                    known = await google.post(f"{FIREBASE}:signUp", json=body)
                    if known.status_code == 400:  # It exists since an earlier run.
                        known = await google.post(f"{FIREBASE}:signInWithPassword", json=body)
                if known.is_error:
                    raise SystemExit(f"Firebase refused {email}: {known.status_code}")
                made = await http.post("/auth/firebase", json={"id_token": known.json()["idToken"]})
                made.raise_for_status()
                headers = {"Authorization": f"Bearer {made.json()['access_token']}"}
                unit = await container.hierarchy_repository.get_unit_by_code(area)
                if unit is None:
                    raise SystemExit("Areas are missing. Run seed_nanded_hierarchy.py first.")
                saved = await http.put(
                    "/citizen/profile/area", headers=headers, json={"unit_id": str(unit.id)}
                )
                saved.raise_for_status()
                return headers, str(made.json()["actor_id"])

            people = {
                email: await account(email, AREA) for email in (REPORTER, NEIGHBOUR, *HELPERS)
            }
            await account(STRANGER, OTHER_AREA)

            for index, (email, code, photo, words, votes, age, fixed_after) in enumerate(CASES):
                sent = await http.post(
                    "/community/complaints",
                    headers=people[email][0],
                    data={
                        "category_code": code,
                        "description": f"[DEMO] {words}",
                        "urgency": "normal",
                        "language": "en",
                        "idempotency_key": uuid4().hex,
                        "is_public": "true",
                        "latitude": str(19.2190 + index * 0.0021),
                        "longitude": str(77.6700 + index * 0.0017),
                        "accuracy_m": "8",
                        "captured_at": now.isoformat(),
                    },
                    files={"photo": ("photo.jpg", (PHOTOS / f"{photo}.jpg").read_bytes())},
                )
                sent.raise_for_status()
                cid = sent.json()["complaint_id"]
                created = now - timedelta(days=age)
                fixed = created + timedelta(days=fixed_after) if fixed_after else None
                waits_for_reporter = email == REPORTER
                proposed = fixed - timedelta(hours=2) if fixed else now - timedelta(hours=5)
                async with db.session_scope() as (session, _):
                    values = {"id": cid, "created": created}
                    await session.execute(
                        text(
                            "UPDATE complaints SET created_at = :created WHERE complaint_id = :id"
                        ),
                        values,
                    )
                    await session.execute(
                        text(
                            "UPDATE complaint_photos SET captured_at = :created WHERE complaint_id "
                            "= (SELECT id FROM complaints WHERE complaint_id = :id)"
                        ),
                        values,
                    )
                    if fixed or waits_for_reporter:
                        await session.execute(
                            text(
                                "UPDATE complaints SET status = :status, resolution_summary = "
                                "'[DEMO] The team repaired and tested it.', "
                                "resolution_proposed_at = :proposed, "
                                "resolution_proposed_by = 'SUP-ROADS-01', "
                                "citizen_resolution_confirmed_at = :fixed, "
                                "updated_at = :changed WHERE complaint_id = :id"
                            ),
                            {
                                "id": cid,
                                "status": "resolved" if fixed else "resolution_proposed",
                                "proposed": proposed,
                                "fixed": fixed,
                                "changed": fixed or proposed,
                            },
                        )
                    voters = [p for p in (NEIGHBOUR, *HELPERS) if p != email][:votes]
                    await session.execute(
                        text(
                            "INSERT INTO complaint_votes (complaint_id, citizen_id, value) "
                            "SELECT id, CAST(:citizen AS uuid), 1 FROM complaints "
                            "WHERE complaint_id = :id"
                        ),
                        [{"id": cid, "citizen": people[p][1]} for p in voters],
                    )
                    if waits_for_reporter:
                        await session.execute(
                            text(
                                "INSERT INTO complaint_fix_checks "
                                "(complaint_id, citizen_id, is_fixed, answered_at) "
                                "SELECT id, CAST(:citizen AS uuid), :yes, now() FROM complaints "
                                "WHERE complaint_id = :id"
                            ),
                            [
                                {"id": cid, "citizen": people[p][1], "yes": i < 7}
                                for i, p in enumerate(HELPERS[:8])
                            ],
                        )
        return f"Added {len(CASES)} demo complaints in Bhokar Town."
    finally:
        await container.aclose()


if __name__ == "__main__":
    print(asyncio.run(seed()))
