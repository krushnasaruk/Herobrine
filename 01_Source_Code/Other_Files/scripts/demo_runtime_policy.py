"""Verify the organizer's live policy sequence in a disposable PostgreSQL database."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from typing import Any

from alembic.config import Config
from fastapi.testclient import TestClient
from pgserver.postgres_server import get_server
from pydantic import SecretStr

from alembic import command

_ROOT = Path(__file__).resolve().parents[2]


def _read(folder: Path, filename: str) -> str:
    return (folder / filename).read_text(encoding="utf-8-sig")


def _bundle(folder: Path, version: str) -> dict[str, str | bool]:
    return {
        "version": version,
        "activate": True,
        "departments_csv": _read(folder, "department_directory.csv"),
        "categories_csv": _read(folder, "grievance_category_master.csv"),
        "local_rules_csv": _read(folder, "local_rules.csv"),
        "fields_csv": _read(folder, "fields.csv"),
    }


def run(policy_dir: Path) -> None:
    sys.path.insert(0, str(_ROOT / "Backend"))

    from app.core.config import Settings
    from app.core.security import create_signed_token
    from app.main import create_app
    from app.master_data.official_dataset import convert_categories, convert_departments
    from app.models.enums import Role

    secret = token_urlsafe(48)

    def auth(actor_id: str, role: Role) -> dict[str, str]:
        token = create_signed_token(actor_id=actor_id, role=role, signing_secret=secret)
        return {"Authorization": f"Bearer {token}"}

    admin, citizen = auth("demo-policy-admin", Role.ADMIN), auth("demo-pothole-owner", Role.STUDENT)
    with TemporaryDirectory(prefix="runtime-policy-postgres-") as directory:
        server = get_server(directory)
        try:
            dsn = server.get_uri()
            config = Config(str(_ROOT / "Backend" / "alembic.ini"))
            config.set_main_option("script_location", str(_ROOT / "Backend" / "alembic"))
            config.set_main_option("sqlalchemy.url", dsn)
            command.upgrade(config, "head")
            settings = Settings.for_testing(
                persistence_backend="postgres",
                database_url=dsn,
                auth_signing_secret=SecretStr(secret),
                ai_provider="mock",
                embedding_provider="mock",
                prediction_enabled=False,
            )
            with TestClient(create_app(settings=settings)) as client:
                original = _ROOT / "Database" / "datasets" / "official"
                imported = client.post(
                    "/api/v1/admin/master-data/import",
                    headers=admin,
                    json={
                        "departments_csv": convert_departments(
                            _read(original, "department_directory.csv")
                        ),
                        "categories_csv": convert_categories(
                            _read(original, "grievance_category_master.csv")
                        ),
                        "source_version": "official-v1",
                        "update_strategy": "overwrite",
                    },
                )
                imported.raise_for_status()
                def submit(owner: str, headers: dict[str, str]) -> dict[str, Any]:
                    created = client.post(
                        "/api/v1/complaints",
                        headers=headers,
                        json={
                            "originating_channel": "web",
                            "channel_user_ref": owner,
                            "language": "en",
                            "category_code": "c001",
                            "description": "Synthetic road pothole near the public library.",
                            "location": "Nanded",
                            "urgency": "normal",
                            "confirmed_by_submitter": True,
                        },
                    )
                    created.raise_for_status()
                    return created.json()

                record = submit("demo-pothole-owner", citizen)
                complaint = f"/api/v1/citizen/complaints/{record['complaint_id']}"
                started = datetime.fromisoformat(record["created_at"])
                plan = (
                    ("V2", 4, "landmark", "Public library"),
                    ("V3", 2, "access_blocked", False),
                    ("V4", 3, "days_seen", 2),
                )
                expected_fields: list[str] = []
                for open_count, (version, days, field, value) in enumerate(plan, start=1):
                    expected_fields.append(field)
                    request = _bundle(policy_dir / version, version)
                    activated = client.post("/api/v1/policy/bundles", headers=admin, json=request)
                    if activated.is_error:
                        raise RuntimeError(f"{version}: {activated.status_code} {activated.text}")
                    if not (activated.json()["reconciled_cases"] == open_count):
                        raise RuntimeError(
                            "Demo expectation failed: not all previously open cases reconciled."
                        )
                    detail = client.get(complaint, headers=citizen)
                    detail.raise_for_status()
                    body = detail.json()
                    effective = body["effective_policy"]
                    due = datetime.fromisoformat(body["sla_due_at"])
                    if not (due == started + timedelta(days=days)):
                        raise RuntimeError(
                            "Demo expectation failed: due == started + timedelta(days=days)"
                        )
                    if not (body["complaint_id"] == record["complaint_id"]):
                        raise RuntimeError(
                            "Demo changed the complaint reference."
                        )
                    if not (body["assigned_department_code"] == "d021"):
                        raise RuntimeError(
                            "Demo expectation failed: body['assigned_department_code'] == 'd021'"
                        )
                    if not (effective["missing"] == [field]):
                        raise RuntimeError(
                            "Demo expectation failed: effective['missing'] == [field]"
                        )
                    print(version, body["complaint_id"], effective["department"], due.date(), field)
                    repeat = client.post("/api/v1/policy/bundles", headers=admin, json=request)
                    if not (repeat.json()["reconciled_cases"] == 0):
                        raise RuntimeError(
                            "Demo expectation failed: repeat.json()['reconciled_cases'] == 0"
                        )

                    if version == "V2":
                        for invalid in sorted((policy_dir / "invalid_V3").glob("*.csv")):
                            bad_request = _bundle(policy_dir / "V3", "V3")
                            bad_request["categories_csv"] = invalid.read_text(encoding="utf-8-sig")
                            failed = client.post(
                                "/api/v1/policy/bundles", headers=admin, json=bad_request
                            )
                            if not (failed.status_code == 422):
                                raise RuntimeError(
                                    "Demo expectation failed: failed.status_code == 422"
                                )
                            active = client.get("/api/v1/policy/bundles/active", headers=admin)
                            if not (active.json()["version"] == "V2"):
                                raise RuntimeError(
                                    "Demo expectation failed: active.json()['version'] == 'V2'"
                                )
                            print(invalid.name, "rejected")

                    fresh_owner = f"demo-post-activation-{version.lower()}"
                    fresh_auth = auth(fresh_owner, Role.STUDENT)
                    fresh = submit(fresh_owner, fresh_auth)
                    fresh_id = fresh["complaint_id"]
                    fresh_detail = client.get(
                        f"/api/v1/citizen/complaints/{fresh_id}", headers=fresh_auth
                    )
                    fresh_detail.raise_for_status()
                    fresh_body = fresh_detail.json()
                    fresh_policy = fresh_body["effective_policy"]
                    fresh_due = datetime.fromisoformat(fresh_body["sla_due_at"])
                    fresh_start = datetime.fromisoformat(fresh["created_at"])
                    checks = (
                        fresh_id != record["complaint_id"],
                        fresh_body["assigned_department_code"] == "d021",
                        fresh_due == fresh_start + timedelta(days=days),
                        fresh_policy["version"] == version,
                        fresh_policy["missing"] == expected_fields,
                        [item["field_id"] for item in fresh_policy["fields"]] == expected_fields,
                    )
                    if not all(checks):
                        raise RuntimeError(f"{version}: new case failed policy checks: {checks}")
                    print(version, "new case", fresh_id, fresh_due.date(), fresh_policy["missing"])

                    answered = client.patch(
                        f"{complaint}/policy-answers",
                        headers=citizen,
                        json={"answers": {field: value}},
                    )
                    answered.raise_for_status()
                    if not (answered.json()["missing"] == []):
                        raise RuntimeError(
                            "Demo expectation failed: answered.json()['missing'] == []"
                        )
        finally:
            server.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "policy_dir",
        nargs="?",
        type=Path,
        default=_ROOT.parent / "04_Test_Cases" / "Sample_Test_Data" / "policy_updates",
        help="Organizer bundle directory (default: 04_Test_Cases/Sample_Test_Data/policy_updates).",
    )
    run(parser.parse_args().policy_dir)
