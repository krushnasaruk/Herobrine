"""The active rules as one page can show them, and what the last update changed."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime

from pydantic import BaseModel

from app.policy.runtime import RuntimeBundle


class LiveLocalRule(BaseModel):
    taluka: str
    department_name: str
    sla_days: int


class LiveCategory(BaseModel):
    category_code: str
    name: str
    department_code: str
    department_name: str
    sla_days: int
    # Only a person may decide these cases, and the citizen's identity stays hidden.
    protected: bool
    needs_photo: bool
    needs_note: bool
    questions: list[str]
    escalation_hours: tuple[int, int]
    local_rules: list[LiveLocalRule]


class RuleChange(BaseModel):
    category_code: str
    name: str
    field: str
    before: str | None
    after: str


class LiveVersion(BaseModel):
    version: str
    effective_at: datetime
    active: bool


class LiveRules(BaseModel):
    version: str
    digest: str | None = None
    effective_at: datetime | None = None
    previous_version: str | None = None
    department_count: int = 0
    categories: list[LiveCategory] = []
    changes: list[RuleChange] = []
    versions: list[LiveVersion] = []


def live_categories(bundle: RuntimeBundle, names: Mapping[str, str]) -> list[LiveCategory]:
    return [
        LiveCategory(
            category_code=code,
            name=names.get(code, code.upper()),
            department_code=rule.department,
            department_name=bundle.departments[rule.department],
            sla_days=rule.sla_days,
            protected=rule.sensitive or rule.identity_hiding,
            needs_photo=rule.evidence_mode == "before_after"
            or not (rule.sensitive or rule.identity_hiding),
            needs_note=rule.evidence_mode == "officer_note",
            questions=[bundle.fields[key].prompt for key in rule.required_fields],
            escalation_hours=rule.escalation_hours,
            local_rules=[
                LiveLocalRule(
                    taluka=taluka.title(),
                    department_name=bundle.departments[local.department],
                    sla_days=local.sla_days,
                )
                for taluka, local in sorted(bundle.local_rules.get(code, {}).items())
            ],
        )
        for code, rule in sorted(bundle.categories.items())
    ]


def _shown(category: LiveCategory) -> dict[str, str]:
    return {
        "department": category.department_name,
        "deadline": f"{category.sla_days} days",
        "questions": "; ".join(category.questions) or "none",
        "proof": " and ".join(
            text
            for text, needed in (
                ("photo with place and time", category.needs_photo),
                ("note of the officer", category.needs_note),
            )
            if needed
        )
        or "none",
        "handling": "only by a person" if category.protected else "normal",
        "next level after": f"{category.escalation_hours[0]} h, {category.escalation_hours[1]} h",
        "local rules": "; ".join(
            f"{rule.taluka}: {rule.department_name}, {rule.sla_days} days"
            for rule in category.local_rules
        )
        or "none",
    }


def rule_changes(before: Sequence[LiveCategory], after: Sequence[LiveCategory]) -> list[RuleChange]:
    """List every difference between two versions, one line for each changed rule."""
    known = {category.category_code: _shown(category) for category in before}
    changes = []
    for category in after:
        old, new = known.get(category.category_code), _shown(category)
        if old is None:
            changes.append(
                RuleChange(
                    category_code=category.category_code,
                    name=category.name,
                    field="new category",
                    before=None,
                    after=f"{new['department']}, {new['deadline']}",
                )
            )
            continue
        changes += [
            RuleChange(
                category_code=category.category_code,
                name=category.name,
                field=field,
                before=old[field],
                after=value,
            )
            for field, value in new.items()
            if old[field] != value
        ]
    return changes
