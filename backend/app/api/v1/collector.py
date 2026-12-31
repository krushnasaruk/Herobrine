"""Private Nanded taluka complaint map for the assigned Collector."""

from collections import Counter
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import case, func, select

from app.api.container import ServiceContainer
from app.api.dependencies import get_container, require_canonical_roles
from app.core.errors import AuthorizationError, ServiceUnavailableError
from app.core.security import ActorContext
from app.database.tables import complaints_table
from app.models.enums import CanonicalRole
from app.models.hierarchy import AdministrativeUnitRecord, AdministrativeUnitType
from app.services.area_inference import infer_area

router = APIRouter(prefix="/collector/nanded", tags=["collector"])
Collector = Annotated[ActorContext, Depends(require_canonical_roles(CanonicalRole.COLLECTOR))]
Container = Annotated[ServiceContainer, Depends(get_container)]
_PRIVATE = {"Cache-Control": "private, no-store"}
_MAP = Path(__file__).resolve().parents[1] / "assets" / "nanded-tehsil-map.jpg"


class ComplaintMap(BaseModel):
    counts: dict[str, int]
    without_taluka: int


async def _nanded_district(actor: ActorContext, container: ServiceContainer) -> UUID:
    district = await container.hierarchy_repository.get_unit_by_code("dist-nanded")
    scopes = await container.authorization_service.resolve_active_scopes(actor)
    if district is None or not district.is_active or not any(
        scope.assignment_role is CanonicalRole.COLLECTOR
        and scope.jurisdiction_unit_id == district.id
        for scope in scopes
    ):
        raise AuthorizationError("An active Nanded Collector assignment is required.")
    return district.id


def _taluka_and_district(
    unit_id: UUID, units: dict[UUID, AdministrativeUnitRecord]
) -> tuple[str | None, UUID | None]:
    taluka = None
    seen = set()
    while unit_id in units and unit_id not in seen:
        seen.add(unit_id)
        unit = units[unit_id]
        if unit.unit_type is AdministrativeUnitType.DISTRICT:
            return taluka, unit.id
        if unit.unit_type is AdministrativeUnitType.TALUKA:
            taluka = unit.unit_code
        if unit.parent_id is None:
            break
        unit_id = unit.parent_id
    return None, None


@router.get("/complaint-map")
async def complaint_map(actor: Collector, container: Container, response: Response) -> ComplaintMap:
    district_id = await _nanded_district(actor, container)
    db = container.database_manager
    if db is None:
        raise ServiceUnavailableError("The complaint map requires PostgreSQL.")
    response.headers.update(_PRIVATE)
    active = await container.hierarchy_repository.list_units(active_only=True)
    units = {unit.id: unit for unit in active}
    areas = {unit_id: _taluka_and_district(unit_id, units) for unit_id in units}
    table = complaints_table
    # Read free text only for older submissions without a confirmed unit.
    location = case((table.c.administrative_unit_id.is_(None), table.c.location))
    query = (
        select(table.c.administrative_unit_id, location, func.count())
        .where(table.c.confirmed_by_submitter.is_(True))
        .group_by(table.c.administrative_unit_id, location)
    )
    counts: Counter[str] = Counter()
    without_taluka = 0
    async with db.read_session(), db.session_scope() as (session, _):
        for unit_id, text_location, count in (await session.execute(query)):
            if unit_id is None and text_location:
                # A bare district name does not identify Nanded Taluka.
                if text_location.strip().casefold() in {"nanded", "nanded district", "नांदेड"}:
                    without_taluka += count
                    continue
                inferred = infer_area(text_location, active)
                unit_id = inferred.unit.id if inferred else None
            taluka, district = areas.get(unit_id, (None, None))
            if district == district_id:
                if taluka is None:
                    without_taluka += count
                else:
                    counts[taluka] += count
    return ComplaintMap(counts=dict(counts), without_taluka=without_taluka)


@router.get("/tehsil-map.jpg", response_class=FileResponse)
async def tehsil_map_image(actor: Collector, container: Container) -> FileResponse:
    await _nanded_district(actor, container)
    return FileResponse(_MAP, media_type="image/jpeg", headers=_PRIVATE)
