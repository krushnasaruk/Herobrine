"""Write 02_Documentation/Project_Docs/ER-DIAGRAM.md from the SQLAlchemy tables.

Run it from 01_Source_Code after a schema change:
    Backend/.venv/Scripts/python.exe Other_Files/scripts/generate_er_diagram.py
A unit test fails when the file no longer matches the tables.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend"))

from sqlalchemy import Table, UniqueConstraint  # noqa: E402

from app.database.tables import metadata  # noqa: E402

TARGET = ROOT.parent / "02_Documentation" / "Project_Docs" / "ER-DIAGRAM.md"

GROUPS: dict[str, tuple[str, ...]] = {
    "District, departments and posts": (
        "administrative_units",
        "departments",
        "offices",
        "department_officers",
        "user_assignments",
        "staff_accounts",
        "grievance_categories",
        "category_department_mappings",
    ),
    "Complaint and citizen": (
        "categories",
        "complaints",
        "citizen_accounts",
        "complaint_communications",
        "citizen_verification_challenges",
        "conversation_sessions",
        "verified_whatsapp_drafts",
        "complaint_votes",
        "complaint_photos",
        "complaint_photo_flags",
        "complaint_incident_proofs",
    ),
    "Work, evidence and escalation": (
        "complaint_assignments",
        "work_orders",
        "work_order_dependencies",
        "work_order_events",
        "department_webhook_deliveries",
        "complaint_execution_evidence",
        "complaint_resolution_reviews",
        "complaint_completion_photos", "complaint_fix_checks",
        "complaint_feedback",
        "complaint_escalations",
    ),
    "Incidents and prediction": (
        "incidents",
        "incident_complaints",
        "duplicate_candidates",
        "incident_community_interactions",
        "complaint_sla_predictions",
        "proactive_recommendations",
        "predictive_model_runs",
    ),
    "Policy, AI and audit": (
        "policy_versions",
        "policy_decisions",
        "complaint_runtime_policies",
        "agent_jobs",
        "ai_execution_traces",
        "audit_logs",
    ),
    "Case memory": (
        "historical_imports",
        "historical_cases",
        "historical_case_embeddings",
        "complaint_embeddings",
        "embedding_staging",
    ),
    "Messages and operations": (
        "notifications",
        "notification_preferences",
        "webhook_events",
        "realtime_events",
        "worker_heartbeats",
    ),
}


def _unique_columns(table: Table) -> set[str]:
    """Columns that are unique on their own."""
    found = {column.name for column in table.columns if column.unique}
    for constraint in table.constraints:
        if isinstance(constraint, UniqueConstraint) and len(constraint.columns) == 1:
            found.add(next(iter(constraint.columns)).name)
    for index in table.indexes:
        if index.unique and len(index.columns) == 1 and not index.dialect_kwargs:
            found.add(next(iter(index.columns)).name)
    return found


def _type_name(column_type: object) -> str:
    return type(column_type).__name__.lower()


def render() -> str:
    """Return the whole document. It fails when a table has no group."""
    grouped = [name for names in GROUPS.values() for name in names]
    if sorted(grouped) != sorted(metadata.tables):
        difference = sorted(set(grouped) ^ set(metadata.tables))
        raise SystemExit(f"Update GROUPS in {Path(__file__).name}: {', '.join(difference)}")

    lines = [
        "# ER diagram",
        "",
        "Made from `01_Source_Code/Backend/app/database/tables.py` by "
        "`01_Source_Code/Other_Files/scripts/generate_er_diagram.py`. Do not edit it by hand.",
        "",
        f"All {len(grouped)} tables. Each box shows the keys only; the purpose of each table is in "
        "[DB-SCHEMA.md](DB-SCHEMA.md). A box without columns belongs to another diagram. "
        "Audit records and AI traces name a complaint without a foreign key, so they stay when "
        "anything else changes.",
    ]
    for title, names in GROUPS.items():
        lines += ["", f"## {title}", "", "```mermaid", "erDiagram"]
        relations: set[str] = set()
        for name in names:
            table = metadata.tables[name]
            unique = _unique_columns(table)
            lines.append(f"    {name} {{")
            for column in table.columns:
                keys = [
                    key
                    for key, present in (
                        ("PK", column.primary_key),
                        ("FK", bool(column.foreign_keys)),
                        ("UK", column.name in unique and not column.primary_key),
                    )
                    if present
                ]
                if keys:
                    kind = _type_name(column.type)
                    lines.append(f"        {kind} {column.name} {', '.join(keys)}")
                for key in column.foreign_keys:
                    parent = "|o" if column.nullable else "||"
                    alone = column.name in unique or (
                        column.primary_key and len(table.primary_key.columns) == 1
                    )
                    child = "o|" if alone else "o{"
                    relations.add(
                        f"    {key.column.table.name} {parent}--{child} {name} : {column.name}"
                    )
            lines.append("    }")
        lines += [*sorted(relations), "```"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.relative_to(ROOT.parent)}")
