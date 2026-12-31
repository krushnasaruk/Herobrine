"""Load the organisers' synthetic catalogue (and optionally history) into a test container."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.api.container import ServiceContainer
from app.master_data.official_dataset import (
    convert_categories,
    convert_departments,
    convert_history,
)
from app.models.hierarchy import AdministrativeUnitRecord, AdministrativeUnitType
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


async def seed_talukas(container: ServiceContainer, *names: str) -> None:
    """Store Nanded district with these talukas, without any other spelling of their names."""
    now = datetime.now(UTC)

    def unit(code: str, name: str, kind: AdministrativeUnitType) -> AdministrativeUnitRecord:
        return AdministrativeUnitRecord(
            id=uuid4(),
            unit_code=code,
            name=name,
            unit_type=kind,
            parent_id=None,
            source_version="test",
            created_at=now,
            updated_at=now,
        )

    repo = container.hierarchy_repository
    district, _ = await repo.upsert_unit(
        unit("dist-nanded", "Nanded District", AdministrativeUnitType.DISTRICT)
    )
    for name in names:
        taluka = unit(f"tal-{name.lower()}", f"{name} Taluka", AdministrativeUnitType.TALUKA)
        await repo.upsert_unit(taluka.model_copy(update={"parent_id": district.id}))
