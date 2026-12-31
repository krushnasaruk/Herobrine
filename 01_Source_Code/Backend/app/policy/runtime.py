"""Organizer policy snapshot parsing and deterministic runtime decisions."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import ValidationAppError

PolicyAnswer = Annotated[str, Field(max_length=1000)] | bool | int | None
PolicyVersion = Literal["V2", "V3", "V4"]
EvidenceMode = Literal["existing", "before_after", "officer_note", "none"]
_LOCAL_CALENDAR = ZoneInfo("Asia/Kolkata")


class PolicyBundleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: PolicyVersion
    departments_csv: str = Field(min_length=1, max_length=1_000_000)
    categories_csv: str = Field(min_length=1, max_length=1_000_000)
    local_rules_csv: str = Field(min_length=1, max_length=1_000_000)
    fields_csv: str = Field(min_length=1, max_length=1_000_000)
    activate: bool = False


class RuntimeField(BaseModel):
    field_id: str
    prompt: str
    kind: Literal["text", "integer", "boolean", "enum"]
    choices: tuple[str, ...] = ()
    minimum: int | None = None
    maximum: int | None = None

    def accepts(self, value: PolicyAnswer) -> bool:
        if self.kind == "text":
            return isinstance(value, str) and bool(value.strip())
        if self.kind == "enum":
            return isinstance(value, str) and value in self.choices
        if self.kind == "boolean":
            return type(value) is bool
        return (
            type(value) is int
            and self.minimum is not None
            and self.maximum is not None
            and self.minimum <= value <= self.maximum
        )


class RuntimeCategory(BaseModel):
    department: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    auto_resolution_allowed: bool
    required_fields: tuple[str, ...]
    evidence_mode: EvidenceMode = "existing"
    escalation_hours: tuple[int, int] = (24, 12)


class LocalRule(BaseModel):
    department: str
    sla_days: int
    require_review: bool


class RuntimeDecision(BaseModel):
    version: PolicyVersion
    category_code: str
    taluka: str | None
    department: str
    department_name: str
    duty_officer: str
    due_at: datetime
    sla_days: int
    local_override: bool
    sensitive: bool
    identity_hiding: bool
    requires_review: bool
    auto_resolution_allowed: bool
    evidence_mode: EvidenceMode
    escalation_hours: tuple[int, int]
    fields: tuple[RuntimeField, ...]
    missing: tuple[str, ...]
    invalid: tuple[str, ...]


class RuntimeBundle(BaseModel):
    version: PolicyVersion
    digest: str
    departments: dict[str, str]
    categories: dict[str, RuntimeCategory]
    local_rules: dict[str, dict[str, LocalRule]]
    fields: dict[str, RuntimeField]

    def evaluate(
        self,
        *,
        category_code: str,
        taluka: str | None,
        submitted_at: datetime,
        answers: dict[str, PolicyAnswer] | None = None,
    ) -> RuntimeDecision | None:
        category_code = category_code.strip().lower()
        category = self.categories.get(category_code)
        if category is None:
            return None
        local = self.local_rules.get(category_code, {}).get((taluka or "").strip().casefold())
        department = local.department if local else category.department
        days = local.sla_days if local else category.sla_days
        protected = category.sensitive or category.identity_hiding
        requires_review = (
            protected
            or not category.auto_resolution_allowed
            or bool(local and local.require_review)
        )
        fields = tuple(self.fields[key] for key in category.required_fields)
        values = answers or {}
        return RuntimeDecision(
            version=self.version,
            category_code=category_code,
            taluka=taluka,
            department=department,
            department_name=self.departments[department],
            duty_officer=f"{self.departments[department]} - Duty Officer (Demo)",
            due_at=(submitted_at.astimezone(_LOCAL_CALENDAR) + timedelta(days=days)).astimezone(
                UTC
            ),
            sla_days=days,
            local_override=local is not None,
            sensitive=category.sensitive,
            identity_hiding=protected or not category.auto_resolution_allowed,
            requires_review=requires_review,
            auto_resolution_allowed=category.auto_resolution_allowed and not requires_review,
            evidence_mode=category.evidence_mode,
            escalation_hours=category.escalation_hours,
            fields=fields,
            missing=tuple(field.field_id for field in fields if field.field_id not in values),
            invalid=tuple(
                field.field_id
                for field in fields
                if field.field_id in values and not field.accepts(values[field.field_id])
            ),
        )


class BundleValidationError(ValidationAppError):
    def __init__(self, filename: str, row: int, field: str, reason: str) -> None:
        super().__init__(
            f"{filename}, row {row}, {field}. {reason}",
            code="policy_bundle_invalid",
            details={"file": filename, "row": row, "field": field, "reason": reason},
        )


class Sheet:
    def __init__(self, filename: str, content: str, required: set[str]) -> None:
        self.filename = filename
        self.line = 1
        self.reader = csv.DictReader(io.StringIO(content.removeprefix("\ufeff")), strict=True)
        headers = self.reader.fieldnames or []
        if len(headers) != len(set(headers)) or not required.issubset(headers):
            self.fail("header", "Required headers must be present exactly once.")

    def fail(self, field: str, reason: str) -> None:
        raise BundleValidationError(self.filename, self.line, field, reason)

    def rows(self) -> list[dict[str, str]]:
        output = []
        try:
            for raw in self.reader:
                self.line = self.reader.line_num
                if any(key is None or value is None for key, value in raw.items()):
                    self.fail("row", "Row columns do not match the headers.")
                output.append({key: value.strip() for key, value in raw.items()})
        except csv.Error:
            self.fail("row", "Malformed CSV quoting.")
        self.line = 2
        return output

    def entries(self) -> list[tuple[int, dict[str, str]]]:
        return list(enumerate(self.rows(), start=2))

    def unique(self, values: object, key: str | tuple[str, str], field: str) -> None:
        if isinstance(values, (dict, set)) and key in values:
            self.fail(field, "Duplicate key.")

    def positive(self, value: str, field: str) -> int:
        if not re.fullmatch(r"[1-9][0-9]{0,4}", value):
            self.fail(field, "Expected a positive whole number.")
        return int(value)

    def flag(self, value: str, field: str) -> bool:
        if value not in {"True", "False"}:
            self.fail(field, "Expected True or False.")
        return value == "True"

    def code(self, value: str, prefix: str, field: str) -> str:
        cleaned = value.lower()
        if not re.fullmatch(prefix + r"[0-9]{3}", cleaned):
            self.fail(field, "Invalid organizer identifier.")
        return cleaned


def _fields(content: str) -> dict[str, RuntimeField]:
    sheet = Sheet("fields.csv", content, {"field_id", "prompt", "type", "constraint"})
    fields: dict[str, RuntimeField] = {}
    for line, row in sheet.entries():
        sheet.line = line
        field_id = row["field_id"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", field_id) or not row["prompt"]:
            sheet.fail("field_id", "Expected a field identifier and a nonempty prompt.")
        sheet.unique(fields, field_id, "field_id")
        kind = row["type"]
        constraint = row["constraint"]
        lower, upper = None, None
        choices: tuple[str, ...] = ()
        if kind == "integer":
            match = re.fullmatch(r"(-?\d{1,6})\.\.(-?\d{1,6})", constraint)
            if match is None:
                raise BundleValidationError(
                    sheet.filename, sheet.line, "constraint", "Expected a..b."
                )
            lower, upper = int(match[1]), int(match[2])
            if lower > upper:
                sheet.fail("constraint", "The integer lower bound exceeds the upper bound.")
        elif kind == "enum":
            choices = tuple(constraint.split("|"))
            if not all(choices) or len(choices) != len(set(choices)):
                sheet.fail("constraint", "Enum options must be present and unique.")
        elif kind not in {"text", "boolean"} or constraint:
            sheet.fail("type", "Invalid field type or constraint.")
        fields[field_id] = RuntimeField.model_validate(
            dict(
                field_id=field_id,
                prompt=row["prompt"],
                kind=kind,
                choices=choices,
                minimum=lower,
                maximum=upper,
            )
        )
    return fields


def _departments(content: str) -> dict[str, str]:
    sheet = Sheet(
        "department_directory.csv",
        content,
        {
            "department_id",
            "department_name",
            "mock_webhook_id",
            "is_real_contact",
            "service_scope",
            "jurisdiction_type",
            "jurisdiction_mapping",
            "contact_email_demo",
            "contact_channel",
            "notes",
        },
    )
    departments: dict[str, str] = {}
    for line, row in sheet.entries():
        sheet.line = line
        code = sheet.code(row["department_id"], "d", "department_id")
        sheet.unique(departments, code, "department_id")
        if not row["department_name"] or sheet.flag(row["is_real_contact"], "is_real_contact"):
            sheet.fail("department_name", "A named, synthetic department is required.")
        if not re.fullmatch(r"MOCK-WEBHOOK-D[0-9]{3}", row["mock_webhook_id"]):
            sheet.fail("mock_webhook_id", "Expected an organizer mock webhook identifier.")
        departments[code] = row["department_name"]
    return departments


def _categories(
    version: PolicyVersion,
    content: str,
    departments: dict[str, str],
    fields: dict[str, RuntimeField],
) -> dict[str, RuntimeCategory]:
    headers = {
        "category_id",
        "category",
        "subcategory",
        "responsible_department_id",
        "responsible_department",
        "default_assignee",
        "sla_days",
        "sensitive",
        "identity_hiding",
        "default_priority",
        "auto_resolution_allowed",
        "policy_note",
        "required_fields",
    }
    if version in {"V3", "V4"}:
        headers.add("evidence_mode")
    if version == "V4":
        headers.add("escalation_hours")
    sheet = Sheet("grievance_category_master.csv", content, headers)
    categories: dict[str, RuntimeCategory] = {}
    for line, row in sheet.entries():
        sheet.line = line
        code = sheet.code(row["category_id"], "c", "category_id")
        sheet.unique(categories, code, "category_id")
        department = sheet.code(row["responsible_department_id"], "d", "responsible_department_id")
        if department not in departments:
            sheet.fail("responsible_department_id", "Unknown department reference.")
        required = tuple(row["required_fields"].split("|")) if row["required_fields"] else ()
        if len(required) != len(set(required)) or any(name not in fields for name in required):
            sheet.fail("required_fields", "Unknown or duplicate field reference.")
        sensitive = sheet.flag(row["sensitive"], "sensitive")
        identity = sheet.flag(row["identity_hiding"], "identity_hiding")
        auto = sheet.flag(row["auto_resolution_allowed"], "auto_resolution_allowed")
        if (sensitive or identity) and auto:
            sheet.fail("auto_resolution_allowed", "A protected category cannot permit automation.")
        evidence = row.get("evidence_mode", "existing")
        if evidence not in {"existing", "before_after", "officer_note", "none"}:
            sheet.fail("evidence_mode", "Unknown evidence requirement.")
        hours = row.get("escalation_hours", "24|12").split("|")
        if len(hours) != 2:
            sheet.fail("escalation_hours", "Exactly two escalation windows are required.")
        categories[code] = RuntimeCategory.model_validate(
            {
                "department": department,
                "sla_days": sheet.positive(row["sla_days"], "sla_days"),
                "sensitive": sensitive,
                "identity_hiding": identity,
                "auto_resolution_allowed": auto,
                "required_fields": required,
                "evidence_mode": evidence,
                "escalation_hours": [sheet.positive(hour, "escalation_hours") for hour in hours],
            }
        )
    return categories


def parse_policy_bundle(payload: PolicyBundleInput) -> RuntimeBundle:
    departments = _departments(payload.departments_csv)
    fields = _fields(payload.fields_csv)
    categories = _categories(payload.version, payload.categories_csv, departments, fields)
    sheet = Sheet(
        "local_rules.csv",
        payload.local_rules_csv,
        {"category_id", "taluka", "department_id", "sla_days", "require_review"},
    )
    rules: dict[str, dict[str, LocalRule]] = {}
    for line, row in sheet.entries():
        sheet.line = line
        category = sheet.code(row["category_id"], "c", "category_id")
        department = sheet.code(row["department_id"], "d", "department_id")
        taluka = row["taluka"].casefold()
        if category not in categories or department not in departments or not taluka:
            sheet.fail("local_rule", "Expected known category, department and nonempty taluka.")
        per_category = rules.setdefault(category, {})
        sheet.unique(per_category, taluka, "taluka")
        per_category[taluka] = LocalRule(
            department=department,
            sla_days=sheet.positive(row["sla_days"], "sla_days"),
            require_review=sheet.flag(row["require_review"], "require_review"),
        )
    if not departments or not categories or not fields or not rules:
        sheet.fail("bundle", "Every snapshot file must contain data.")
    inputs = payload.model_dump(exclude={"activate"}, mode="json")
    digest = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    return RuntimeBundle(
        version=payload.version,
        digest=digest,
        departments=departments,
        categories=categories,
        local_rules=rules,
        fields=fields,
    )
