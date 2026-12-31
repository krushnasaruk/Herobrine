"""Measure how often the configured AI model picks the right category.

Runs the normal intake reading on the labelled complaints, with the official categories and no
database. Every reading calls the configured provider, so it uses its quota. Run from 01_Source_Code/Backend:
    .venv/bin/python ../Other_Files/scripts/evaluate_ai_accuracy.py [--limit 5]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR / "Backend"))
os.environ.update(DATABASE_URL="", PERSISTENCE_BACKEND="memory")  # never touch a real database

from app.api.container import build_default_container  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.master_data.official_dataset import convert_categories, convert_departments  # noqa: E402
from app.schemas.master_data import MasterDataImportRequest  # noqa: E402

FIELDS = [
    "case_id", "language", "expected_category", "ai_category", "correct", "confidence",
    "human_review", "error",
]  # fmt: skip


async def evaluate(cases: list[dict[str, str]], data_dir: Path, parallel: int) -> list[dict]:
    settings = Settings()
    print("model:", settings.ai_provider, settings.ai_model)
    container = build_default_container(settings)
    try:

        def read(name: str) -> str:
            return (data_dir / name).read_text(encoding="utf-8-sig")

        imported = await container.master_data_service.validate_or_import(
            MasterDataImportRequest(
                departments_csv=convert_departments(read("department_directory.csv")),
                categories_csv=convert_categories(read("grievance_category_master.csv")),
                source_version="accuracy-test",
                update_strategy="overwrite",
                dry_run=False,
            ),
            actor_id="accuracy-test",
        )
        if not imported.valid:
            raise SystemExit("The official categories could not be loaded.")
        gate = asyncio.Semaphore(parallel)

        async def one(case: dict[str, str]) -> dict:
            async with gate:
                result = await container.ai_triage_service.run_triage(
                    message=case["text"],
                    actor_id="accuracy-test",
                    clarification_count=settings.ai_max_clarifications,  # nobody is there to ask
                    include_historical_evidence=False,
                )
            found = result.classification.category_code if result.classification else None
            policy = result.policy_decision
            return {
                "case_id": case["case_id"],
                "language": case["language"],
                "expected_category": case["expected_category"],
                "ai_category": found or "",
                "correct": (found or "") == case["expected_category"],  # empty: not a complaint
                "confidence": policy.confidence_input if policy else "",
                "human_review": policy.requires_human_review if policy else True,
                "error": result.error_code or "",
            }

        return list(await asyncio.gather(*(one(case) for case in cases)))
    finally:
        await container.aclose()


def report(rows: list[dict], sensitive: set[str]) -> None:
    groups: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        groups["all"].append(row["correct"])
        groups[f"language {row['language']}"].append(row["correct"])
        if not row["human_review"]:
            groups["passed without a person"].append(row["correct"])
        if row["expected_category"] in sensitive:
            groups["sensitive, kept for a person"].append(row["human_review"])
    for name, hits in groups.items():
        print(f"{name:30s} {sum(hits):3d} of {len(hits):3d}  {sum(hits) / len(hits):.0%}")
    print("errors:", sum(bool(row["error"]) for row in rows))
    for row in rows:
        if not row["correct"]:
            print(row["case_id"], row["language"], row["expected_category"], "->",
                  row["ai_category"] or "none", row["confidence"], row["error"])  # fmt: skip


def main() -> None:
    samples = ROOT_DIR.parent / "04_Test_Cases" / "Sample_Test_Data"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=samples / "ai_accuracy_complaints.csv")
    parser.add_argument("--out", type=Path, default=samples / "ai_accuracy_results.csv")
    parser.add_argument(
        "--data-dir", type=Path, default=ROOT_DIR / "Database" / "datasets" / "official"
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--parallel", type=int, default=3)
    args = parser.parse_args()
    with args.cases.open(encoding="utf-8") as handle:
        cases = list(csv.DictReader(handle))[: args.limit]
    with (args.data_dir / "grievance_category_master.csv").open(encoding="utf-8-sig") as handle:
        sensitive = {
            row["category_id"].lower()
            for row in csv.DictReader(handle)
            if row["sensitive"].lower() == "true"
        }
    rows = asyncio.run(evaluate(cases, args.data_dir, args.parallel))
    with args.out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    report(rows, sensitive)


if __name__ == "__main__":
    main()
