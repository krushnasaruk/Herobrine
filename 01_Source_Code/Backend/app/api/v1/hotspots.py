"""Hotspots of problems that come back, and the inspection visits to them."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.container import ServiceContainer
from app.api.dependencies import get_container, require_canonical_roles
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.models.enums import CanonicalRole
from app.services.hotspots import Hotspot, HotspotService

router = APIRouter(prefix="/staff/hotspots", tags=["hotspots"])


def _service(container: ServiceContainer) -> HotspotService:
    return HotspotService(
        container.recurrence_prediction_service,
        container.complaint_workflow_service,
        container.work_order_service,
        container.audit_sink,
        container.clock,
    )


@router.get("", response_model=list[Hotspot])
async def list_hotspots(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(
            require_canonical_roles(CanonicalRole.LOCAL_OFFICER, CanonicalRole.LOCAL_SUPERVISOR)
        ),
    ],
) -> list[Hotspot]:
    """List places where a problem was reported again after a verified repair."""
    return await _service(get_container(request)).list(actor)


class SendInspection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_key: str = Field(min_length=3, max_length=400)


@router.post("/inspections", response_model=Hotspot)
async def send_inspection_officer(
    payload: SendInspection,
    request: Request,
    actor: Annotated[
        ActorContext, Depends(require_canonical_roles(CanonicalRole.LOCAL_SUPERVISOR))
    ],
) -> Hotspot:
    """Approve the visit of an inspection officer to one hotspot."""
    return await _service(get_container(request)).send_officer(
        actor, payload.subject_key, request_id=request_id_var.get()
    )
