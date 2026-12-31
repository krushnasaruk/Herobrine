"""Load the organisers' synthetic catalogue (and optionally history) into a test container."""

from __future__ import annotations

from pathlib import Path

from app.api.container import ServiceContainer
from app.master_data.official_dataset import (
    convert_categories,
    convert_departments,
    convert_history,
)
from app.schemas.historical import HistoricalImportRequest
from app.schemas.master_data import MasterDataImportRequest

OFFICIAL_DIR = Path(__file__).resolve().parents[2] / "Database" / "datasets" / "official"


def _read(name: str) -> str:
    return (OFFICIAL_DIR / name).read_text(encoding="utf-8-sig")


async def seed_official(
    container: ServiceContainer, *, history: bool = False, embeddings: bool = True
) -> None:
    """Import the official departments and categories, plus past cases when asked."""
    summary = await container.master_data_service.validate_or_import(
        MasterDataImportRequest(
            departments_csv=convert_departments(_read("department_directory.csv")),
            categories_csv=convert_categories(_read("grievance_category_master.csv")),
            source_version="official-test",
        ),
        actor_id="test-admin",
    )
    assert summary.applied, summary
    if history:
        imported = await container.historical_import_service.validate_or_import(
            HistoricalImportRequest(
                csv_content=convert_history(_read("mock_grievance_history.csv")),
                source_version="official-history-test",
                generate_embeddings=embeddings,
            ),
            actor_id="test-admin",
        )
        assert imported.valid, imported.errors[:3]
