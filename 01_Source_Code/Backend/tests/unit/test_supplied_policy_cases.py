"""Run every supplied policy case (3 x 8,000) through the engine.

The files carry no expected answers, so the expected decision is read here straight from the
CSV rows, without using any of the engine's own parsing.
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.policy.runtime import PolicyBundleInput, RuntimeBundle, parse_policy_bundle

POLICY_DIR = (
    Path(__file__).resolve().parents[4] / "04_Test_Cases" / "Sample_Test_Data" / "policy_updates"
)
INDIA = ZoneInfo("Asia/Kolkata")
FILES = {
    "departments_csv": "department_directory.csv",
    "categories_csv": "grievance_category_master.csv",
    "local_rules_csv": "local_rules.csv",
    "fields_csv": "fields.csv",
}


def _rows(version: str, name: str) -> list[dict[str, str]]:
    with (POLICY_DIR / version / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _engine(version: str) -> RuntimeBundle:
    files = {
        key: (POLICY_DIR / version / name).read_text(encoding="utf-8-sig")
        for key, name in FILES.items()
    }
    return parse_policy_bundle(PolicyBundleInput.model_validate({"version": version, **files}))


def _answer_fits(field: dict[str, str], value: Any) -> bool:
    kind, rule = field["type"], field["constraint"]
    if kind == "boolean":
        return value is True or value is False
    if kind == "integer":
        low, high = (int(part) for part in rule.split(".."))
        return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
    if kind == "enum":
        return value in rule.split("|")
    return isinstance(value, str) and value.strip() != ""


@pytest.mark.parametrize("version", ["V2", "V3", "V4"])
def test_every_supplied_case_gets_the_decision_its_csv_rows_describe(version: str) -> None:
    engine = _engine(version)
    categories = {
        row["category_id"]: row for row in _rows(version, "grievance_category_master.csv")
    }
    departments = {
        row["department_id"]: row["department_name"]
        for row in _rows(version, "department_directory.csv")
    }
    fields = {row["field_id"]: row for row in _rows(version, "fields.csv")}
    local = {(row["category_id"], row["taluka"]): row for row in _rows(version, "local_rules.csv")}
    cases = _rows(version, "policy_cases.csv")
    assert len(cases) == 8000
    overrides = incomplete = 0
    for case in cases:
        category = categories[case["category_id"]]
        rule = local.get((case["category_id"], case["taluka"]))
        answers = json.loads(case["answers_json"])
        day = date.fromisoformat(case["submitted_on"])
        decision = engine.evaluate(
            category_code=case["category_id"],
            taluka=case["taluka"],
            submitted_at=datetime(day.year, day.month, day.day, 9, 0, tzinfo=INDIA),
            answers=answers,
        )
        assert decision is not None, case["test_id"]

        department = rule["department_id"] if rule else category["responsible_department_id"]
        days = int((rule or category)["sla_days"])
        protected = "True" in (category["sensitive"], category["identity_hiding"])
        needs_person = (
            protected
            or category["auto_resolution_allowed"] == "False"
            or (rule is not None and rule["require_review"] == "True")
        )
        asked = [name for name in category["required_fields"].split("|") if name]
        actual = {
            "department": decision.department,
            "name": decision.department_name,
            "days": decision.sla_days,
            "due": decision.due_at.astimezone(INDIA).date(),
            "local": decision.local_override,
            "review": decision.requires_review,
            "auto": decision.auto_resolution_allowed,
            "asked": [field.field_id for field in decision.fields],
            "missing": list(decision.missing),
            "invalid": list(decision.invalid),
            "evidence": decision.evidence_mode,
            "hours": list(decision.escalation_hours),
        }
        assert actual == {
            "department": department.lower(),
            "name": departments[department],
            "days": days,
            "due": day + timedelta(days=days),
            "local": rule is not None,
            "review": needs_person,
            "auto": not needs_person,
            "asked": asked,
            "missing": [name for name in asked if name not in answers],
            "invalid": [
                name
                for name in asked
                if name in answers and not _answer_fits(fields[name], answers[name])
            ],
            "evidence": category.get("evidence_mode", "existing"),
            "hours": [int(part) for part in category.get("escalation_hours", "24|12").split("|")],
        }, case["test_id"]
        overrides += rule is not None
        incomplete += bool(actual["missing"])
    # The package really exercises both paths, so the comparison above is not empty.
    assert 0 < overrides < 8000
    assert 0 < incomplete < 8000


def test_only_the_new_version_changes_a_case_when_policies_are_updated() -> None:
    """The three snapshots differ, so using an old one after an update would be noticed."""
    decisions = [
        _engine(version).evaluate(
            category_code="C001",
            taluka="Ardhapur",
            submitted_at=datetime(2026, 12, 29, 9, 0, tzinfo=INDIA),
        )
        for version in ("V2", "V3", "V4")
    ]
    assert [item.version for item in decisions if item] == ["V2", "V3", "V4"]
    assert len({item.model_dump_json(exclude={"version"}) for item in decisions if item}) > 1
