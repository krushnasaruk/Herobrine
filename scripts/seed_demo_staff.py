"""Add made-up officers, supervisors, one senior officer and the collector for the demo.

Every person here is SYNTHETIC. The IDs equal the ones of the website's department switcher
(DEMO-OFFICER-D001, DEMO-SUPERVISOR-D001), so each persona sees its own tasks and alerts.
Run it again after a policy update that adds departments; existing rows stay as they are.

Run from the backend directory, after seed_nanded_hierarchy.py:
    python ../scripts/seed_demo_staff.py --dry-run
    python ../scripts/seed_demo_staff.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.dialects.postgresql import insert  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.database.engine import DatabaseManager  # noqa: E402
from app.database.tables import (  # noqa: E402
    administrative_units_table,
    department_officers_table,
    departments_table,
    offices_table,
    user_assignments_table,
)
from app.models.enums import CanonicalRole, Environment  # noqa: E402

SOURCE_VERSION = "demo-staff-v1"
DISTRICT = "Nanded District"
SENIOR_OFFICER = "DEMO-SENIOR-OFFICER"
AREA_SUPERVISOR = "DEMO-SUPERVISOR-ALL"
COLLECTOR = "DEMO-COLLECTOR"
# Who sits in which kind of office. The senior officer heads the Zilla Parishad and the towns.
_POSTS = {
    "collectorate": (COLLECTOR, CanonicalRole.COLLECTOR, "Synthetic demo collector"),
    "zilla_parishad": (
        SENIOR_OFFICER,
        CanonicalRole.AUTHORITY_HEAD,
        "Synthetic demo senior officer",
    ),
    "ulb_hq": (SENIOR_OFFICER, CanonicalRole.AUTHORITY_HEAD, "Synthetic demo senior officer"),
    "bdo_office": (
        AREA_SUPERVISOR,
        CanonicalRole.LOCAL_SUPERVISOR,
        "Synthetic demo area supervisor",
    ),
}
# The department accounts of the staff sign-in, for the officers' app. The permission rules know no
# officer for a whole taluka, so these made-up people hold the supervisor's posting there. Their
# sign-in still says officer, so they cannot approve work. Escalations take the first name in
# alphabetical order, which stays AREA_SUPERVISOR.
FIELD_STAFF = ("OFF-ROADS-01", "OFF-WATER-01", "SUP-ROADS-01", "SUP-WATER-01")


async def seed_demo_staff(db: DatabaseManager, *, dry_run: bool) -> dict[str, int]:
    """Add what is missing and return how many rows were, or would be, written."""
    officers, assignments = department_officers_table, user_assignments_table
    units, offices = administrative_units_table, offices_table
    async with db.transaction(), db.session_scope() as (session, _):
        departments = (
            await session.execute(
                select(departments_table.c.department_code, departments_table.c.department_name)
                .where(
                    departments_table.c.is_active.is_(True),
                    departments_table.c.jurisdiction == DISTRICT,
                )
                .order_by(departments_table.c.department_code)
            )
        ).all()
        posts = (
            await session.execute(
                select(offices.c.id, offices.c.office_type, units.c.id)
                .join(units, units.c.id == offices.c.administrative_unit_id)
                .where(
                    offices.c.is_active.is_(True),
                    offices.c.office_type.in_(list(_POSTS)),
                    units.c.unit_type.in_(["district", "taluka", "urban_local_body"]),
                )
                .order_by(offices.c.office_code)
            )
        ).all()
        if not any(kind == "zilla_parishad" for _, kind, _ in posts):
            raise RuntimeError("Offices are missing. Run seed_nanded_hierarchy.py first.")
        known = set((await session.execute(select(officers.c.officer_id))).scalars())
        people = [
            {
                "officer_id": f"DEMO-{role.upper()}-{code.upper()}",
                "display_name": f"[SYNTHETIC DEMO] {name} {role}"[:160],
                "department_code": code,
                "jurisdiction": DISTRICT,
                "is_supervisor": role == "supervisor",
                "source_version": SOURCE_VERSION,
            }
            for code, name in departments
            for role in ("officer", "supervisor")
            if f"DEMO-{role.upper()}-{code.upper()}" not in known
        ]
        held = set(
            (
                await session.execute(select(assignments.c.user_actor_id, assignments.c.office_id))
            ).tuples()
        )
        duties = []
        for office_id, kind, unit_id in posts:
            actor, role, designation = _POSTS[kind]
            if (actor, office_id) in held:
                continue
            duties.append(
                {
                    "user_actor_id": actor,
                    "canonical_role": role.value,
                    "designation": designation,
                    "office_id": office_id,
                    "jurisdiction_unit_id": unit_id,
                    "is_primary": kind in {"collectorate", "zilla_parishad"},
                }
            )
        duties += [
            {
                "user_actor_id": actor,
                "canonical_role": CanonicalRole.LOCAL_SUPERVISOR.value,
                "designation": "Synthetic demo field staff",
                "office_id": office_id,
                "jurisdiction_unit_id": unit_id,
                "is_primary": False,
            }
            for office_id, kind, unit_id in posts
            if kind == "bdo_office"
            for actor in FIELD_STAFF
            if (actor, office_id) not in held
        ]
        if not dry_run:
            if people:
                await session.execute(insert(officers).on_conflict_do_nothing(), people)
            if duties:
                await session.execute(insert(assignments), duties)
    return {"departments": len(departments), "staff": len(people), "assignments": len(duties)}


async def _run(*, dry_run: bool) -> dict[str, int]:
    settings = Settings()
    if settings.environment is Environment.PRODUCTION:
        raise RuntimeError("Made-up staff must never be added in production.")
    if not settings.is_database_configured:
        raise RuntimeError("DATABASE_URL must be configured.")
    db = DatabaseManager(settings)
    db.initialize()
    try:
        return await seed_demo_staff(db, dry_run=dry_run)
    finally:
        await db.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    counts = asyncio.run(_run(dry_run=args.dry_run))
    print(json.dumps({"dry_run": args.dry_run, **counts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
