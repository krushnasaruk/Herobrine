"""Reproducible CLI trainer generating versioned experimental SLA model artifacts."""

from __future__ import annotations

import argparse
import csv
import io
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

BACKEND_DIR = Path(__file__).resolve().parents[2] / "Backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.embeddings.models import compute_content_hash  # noqa: E402
from app.master_data.official_dataset import convert_history  # noqa: E402
from app.models.historical import HistoricalCaseRecord, ResolutionStatus  # noqa: E402
from app.prediction.training.pipeline import train_and_evaluate_sla_models  # noqa: E402


def _parse_optional_dt(raw: str | None) -> datetime | None:
    if not raw or not raw.strip():
        return None
    dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def load_historical_cases_from_csv(csv_path: Path) -> list[HistoricalCaseRecord]:
    """Parse mock historical CSV into typed HistoricalCaseRecord instances."""
    now = datetime(2026, 12, 3, 0, 0, tzinfo=UTC)
    records: list[HistoricalCaseRecord] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            reported = _parse_optional_dt(row["reported_at"])
            if reported is None:
                raise ValueError(f"Missing reported_at on row {row.get('historical_case_id')}")
            resolved = _parse_optional_dt(row.get("resolved_at"))
            cat = row["category_code"].strip().lower()
            desc = row["description"].strip()
            records.append(
                HistoricalCaseRecord(
                    id=uuid4(),
                    historical_case_id=row["historical_case_id"].strip(),
                    category_code=cat,
                    subcategory_code=(row.get("subcategory_code") or "").strip() or None,
                    description=desc,
                    summary=row["summary"].strip(),
                    locality=(row.get("locality") or "").strip() or None,
                    landmark=(row.get("landmark") or "").strip() or None,
                    jurisdiction=row["jurisdiction"].strip(),
                    taluka=(row.get("taluka") or "").strip() or None,
                    reported_at=reported,
                    resolved_at=resolved,
                    resolution_status=ResolutionStatus(row["resolution_status"].strip().lower()),
                    resolution_summary=(row.get("resolution_summary") or "").strip() or None,
                    department_code=(row.get("department_code") or "").strip() or None,
                    is_sensitive=(cat == "synthetic_campus_safety"),
                    source_type=row["source_type"].strip(),
                    is_synthetic=row["is_synthetic"].strip().lower() == "true",
                    source_version="synthetic_seed_v1",
                    raw_record=dict(row),
                    content_hash=compute_content_hash(desc),
                    created_at=now,
                    updated_at=now,
                )
            )
    return records


def load_official_cases(data_dir: Path) -> tuple[list[HistoricalCaseRecord], dict[str, float]]:
    """Read the organisers' 800 Nanded cases and the deadline of each category."""
    with (data_dir / "grievance_category_master.csv").open(encoding="utf-8-sig") as handle:
        sla_days = {
            row["category_id"].lower(): float(row["sla_days"]) for row in csv.DictReader(handle)
        }
    history = (data_dir / "mock_grievance_history.csv").read_text(encoding="utf-8-sig")
    now = datetime.now(UTC)
    records: list[HistoricalCaseRecord] = []
    for row in csv.DictReader(io.StringIO(convert_history(history))):
        reported = _parse_optional_dt(row["reported_at"])
        if reported is None:
            raise ValueError(f"Missing reported_at on row {row['historical_case_id']}")
        records.append(
            HistoricalCaseRecord(
                id=uuid4(),
                historical_case_id=row["historical_case_id"],
                category_code=row["category_code"],
                description=row["description"],
                summary=row["summary"],
                locality=row["locality"] or None,
                jurisdiction=row["jurisdiction"],
                taluka=row["taluka"] or None,
                reported_at=reported,
                resolved_at=_parse_optional_dt(row["resolved_at"]),
                resolution_status=ResolutionStatus(row["resolution_status"]),
                resolution_summary=row["resolution_summary"] or None,
                department_code=row["department_code"] or None,
                is_sensitive=row["is_sensitive"] == "true",
                source_type=row["source_type"],
                is_synthetic=row["is_synthetic"] == "true",
                source_version="nanded-official-v1",
                raw_record=dict(row),
                content_hash=compute_content_hash(row["description"]),
                created_at=now,
                updated_at=now,
            )
        )
    return records, sla_days


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Train and evaluate TakrarSetu Phase 7 SLA model.")
    parser.add_argument(
        "--data-dir", type=Path, default=repo_root / "Database" / "datasets" / "official"
    )
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        default=repo_root / "Backend" / "app" / "prediction" / "artifacts",
    )
    parser.add_argument("--model-version", type=str, default="sla-model-2.0.0")
    args = parser.parse_args()

    cases, sla_days = load_official_cases(args.data_dir)
    result = train_and_evaluate_sla_models(
        cases,
        model_version=args.model_version,
        training_dataset_version="nanded-official-v1",
        trained_by="cli:train_sla_model",
        artifacts_dir=args.artifacts_dir,
        category_sla_overrides=sla_days,
    )
    print(
        f"Selected: {result.model_run.model_family} "
        f"(experimental={result.model_run.is_experimental})"
    )
    print(f"Rationale: {result.selected_rationale}")
    print(
        f"Splits: train={result.model_run.train_sample_count}, "
        f"val={result.model_run.validation_sample_count}, "
        f"test={result.model_run.test_sample_count}"
    )
    for m in result.candidate_metrics:
        print(
            f"  [{m.split_name:10s}] {m.model_family:26s} | "
            f"MAE={m.mae_days:.3f} RMSE={m.rmse_days:.3f} | "
            f"P={m.precision:.3f} R={m.recall:.3f} F1={m.f1_score:.3f} "
            f"AUC={m.roc_auc} Brier={m.brier_score:.4f} ECE={m.expected_calibration_error:.4f}"
        )


if __name__ == "__main__":
    main()
