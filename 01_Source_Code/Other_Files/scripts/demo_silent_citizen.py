"""Extension 5 without the wait: show in the browser what happens when a citizen never replies.

From 01_Source_Code (Windows):
    Backend\\.venv\\Scripts\\python.exe Other_Files\\scripts\\demo_silent_citizen.py

It serves the real API on 127.0.0.1:8000 with a throwaway PostgreSQL database, prepares two repaired
complaints and moves a simulated clock each time you press Enter. The real worker then runs once.
The .env file is not read, so no shared database is touched. Start the website separately with
"npm run dev" in Frontend. Add --auto to run all steps without pressing Enter.

The repair photo is left out here, because Extension 4 shows it.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import socket
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend"))

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from demo_runtime_policy import _bundle  # noqa: E402
from pgserver.postgres_server import get_server  # noqa: E402
from pydantic import SecretStr  # noqa: E402
from sqlalchemy import func, insert, select  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.security import create_signed_token  # noqa: E402
from app.database.tables import (  # noqa: E402
    audit_logs_table,
    complaint_escalations_table,
    department_officers_table,
)
from app.main import create_app  # noqa: E402
from app.models.enums import Environment, Role  # noqa: E402
from app.worker import run_worker_iteration  # noqa: E402

HOST, PORT = "127.0.0.1", 8000
CITIZEN = "demo-silent-citizen"
DEPARTMENT = "d021"  # Road Inspection Cell, which gets potholes under V2.
POLICY = ROOT.parent / "04_Test_Cases" / "Sample_Test_Data" / "policy_updates" / "V2"
# Hours to move, reminders expected so far for each case, and what the step shows.
STEPS = (
    (23, 0, "23 hours of silence: too early for a reminder"),
    (1, 1, "24 hours: both citizens are reminded, the urgent case also goes to a person"),
    (72, 2, "4 days: reminded again, and still nobody closed the cases"),
)


def check(condition: bool, claim: str) -> None:
    if not condition:
        raise SystemExit(f"FAILED  {claim}")
    print(f"  ok  {claim}")


class Demo:
    def __init__(self, app: Any, clock: Path, secret: str) -> None:
        self.container = app.state.container
        self.clock = clock
        self.secret = secret
        self.http = httpx.AsyncClient(base_url=f"http://{HOST}:{PORT}/api/v1", timeout=60)

    def token(self, actor: str, role: Role, department: str | None = None) -> str:
        # Long enough to stay signed in while the clock jumps.
        return create_signed_token(
            actor_id=actor,
            role=role,
            signing_secret=self.secret,
            department_code=department,
            ttl_seconds=30 * 86_400,
            now=self.container.clock.now_utc(),
        )

    async def call(self, method: str, path: str, token: str, body: Any = None) -> Any:
        response = await self.http.request(
            method, path, headers={"Authorization": f"Bearer {token}"}, json=body
        )
        if response.is_error:
            raise SystemExit(f"FAILED  {path}: {response.text}")
        return response.json()

    async def repaired_case(self, urgency: str, place: str) -> str:
        """File a complaint and let the officer report it as repaired."""
        created = await self.call(
            "POST",
            "/complaints",
            self.citizen,
            {
                "originating_channel": "web",
                "channel_user_ref": CITIZEN,
                "category_code": "c001",
                "language": "en",
                "urgency": urgency,
                "description": f"Deep pothole on the road near {place}.",
                "location": f"{place}, Nanded",
                "confirmed_by_submitter": True,
                "policy_answers": {"landmark": place},
            },
        )
        cid = str(created["complaint_id"])
        await self.call(
            "POST",
            f"/complaints/{cid}/propose-resolution",
            self.token("DEMO-OFFICER", Role.OFFICER, DEPARTMENT),
            {"resolution_summary": "The road crew reports that the pothole is filled."},
        )
        return cid

    async def prepare(self) -> None:
        admin = self.token("demo-admin", Role.ADMIN)
        await self.call("POST", "/policy/bundles", admin, _bundle(POLICY, "V2"))
        async with self.container.database_manager.session_scope() as (session, _):
            await session.execute(
                insert(department_officers_table),
                [
                    {
                        "officer_id": officer,
                        "display_name": f"[SYNTHETIC] {officer}",
                        "department_code": DEPARTMENT,
                        "is_supervisor": officer == "DEMO-SUPERVISOR",
                        "source_version": "demo",
                    }
                    for officer in ("DEMO-OFFICER", "DEMO-SUPERVISOR")
                ],
            )
        self.citizen = self.token(CITIZEN, Role.STUDENT)
        self.supervisor = self.token("DEMO-SUPERVISOR", Role.SUPERVISOR, DEPARTMENT)
        self.normal = await self.repaired_case("normal", "Library")
        self.urgent = await self.repaired_case("urgent", "Bus stand")

    async def count(self, statement: Any) -> int:
        async with self.container.database_manager.session_scope() as (session, _):
            return int(await session.scalar(statement) or 0)

    async def step(self, hours: int, reminders: int, title: str) -> None:
        moment = self.container.clock.now_utc() + timedelta(hours=hours)
        self.clock.write_text(moment.isoformat())
        await run_worker_iteration(self.container)
        print(f"\n{title}\n  Simulated time: {moment:%d %b %Y, %H:%M} UTC")
        for name, cid in (("normal", self.normal), ("urgent", self.urgent)):
            audit, moved = audit_logs_table, complaint_escalations_table
            sent = await self.count(
                select(func.count())
                .select_from(audit)
                .where(audit.c.entity_id == cid, audit.c.action == "citizen_reminder_scheduled")
            )
            flagged = await self.count(
                select(func.count())
                .select_from(moved)
                .where(
                    moved.c.complaint_id == cid,
                    moved.c.trigger_reason == "urgent_citizen_silence",
                )
            )
            case = await self.call("GET", f"/citizen/complaints/{cid}", self.citizen)
            check(sent == reminders, f"{cid} ({name}): {sent} reminder(s) so far")
            check(
                flagged == int(name == "urgent" and reminders > 0),
                f"{cid} ({name}): {'sent to a person once' if flagged else 'no person alerted'}",
            )
            check(
                case["status"] == "resolution_proposed",
                f"{cid} ({name}): still waits for the citizen, not closed",
            )

    def explain(self) -> None:
        print(
            f"""
Two complaints are repaired and wait for the citizen's answer:
  {self.normal}  normal
  {self.urgent}  urgent

Open http://localhost:3000/login, staff side, "Use an access token", and paste a token.
Use two windows (one private), so that both people stay signed in.

CITIZEN, then open /track/complaints:
{self.citizen}

SUPERVISOR, then open /dashboard/live (row 5):
{self.supervisor}"""
        )


async def run(folder: Path, dsn: str, *, auto: bool) -> None:
    clock = folder / "clock.txt"
    clock.write_text(datetime.now(UTC).isoformat())
    secret = token_urlsafe(48)
    app = create_app(
        settings=Settings.for_testing(
            environment=Environment.DEVELOPMENT,
            persistence_backend="postgres",
            database_url=dsn,
            demo_clock_file=str(clock),
            auth_signing_secret=SecretStr(secret),
            cors_allowed_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
            ai_provider="mock",
            embedding_provider="mock",
        )
    )
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_config=None))
    serving = asyncio.create_task(server.serve())
    demo = Demo(app, clock, secret)
    try:
        while not server.started:
            if serving.done():
                raise SystemExit("The API did not start.")
            await asyncio.sleep(0.1)
        await demo.prepare()
        demo.explain()
        for hours, reminders, title in STEPS:
            if not auto:
                await asyncio.to_thread(input, f"\nPress Enter to move the clock {hours} hours. ")
            await demo.step(hours, reminders, title)
        print("\nSilence never closed a complaint.")
        if not auto:
            await asyncio.to_thread(input, "The website still works. Press Enter to stop. ")
    finally:
        await demo.http.aclose()
        server.should_exit = True
        await serving


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--auto", action="store_true", help="run all steps without pressing Enter")
    args = parser.parse_args()
    with socket.socket() as probe:
        if probe.connect_ex((HOST, PORT)) == 0:
            raise SystemExit(f"Port {PORT} is in use. Stop the other API first.")
    logging.disable(logging.CRITICAL)
    print("Preparing a temporary database. This takes a moment.")
    with TemporaryDirectory(prefix="silent-citizen-") as folder:
        postgres = get_server(str(Path(folder) / "postgres"))
        try:
            dsn = postgres.get_uri()
            config = Config(str(ROOT / "Backend" / "alembic.ini"))
            config.set_main_option("script_location", str(ROOT / "Backend" / "alembic"))
            config.set_main_option("sqlalchemy.url", dsn)
            command.upgrade(config, "head")
            asyncio.run(run(Path(folder), dsn, auto=args.auto))
        finally:
            postgres.cleanup()


if __name__ == "__main__":
    main()
