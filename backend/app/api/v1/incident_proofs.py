"""Endpoints for multimodal citizen incident proofs, agent decoding, and summary reports."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile, status

from app.api.container import ServiceContainer
from app.api.dependencies import get_container, require_canonical_roles, require_roles
from app.core.errors import ServiceUnavailableError, ValidationAppError
from app.core.logging import request_id_var
from app.core.security import ActorContext
from app.models.enums import CanonicalRole, Role
from app.models.incident_proofs import (
    MAX_INCIDENT_PROOF_BYTES,
    ComplaintSummaryReport,
    IncidentProofRecord,
)
from app.services.incident_proof_service import IncidentProofService

router = APIRouter(tags=["incident-proofs-and-summary"])

StaffActor = Annotated[
    ActorContext,
    Depends(
        require_canonical_roles(
            CanonicalRole.LOCAL_OFFICER,
            CanonicalRole.LOCAL_SUPERVISOR,
            CanonicalRole.AUTHORITY_HEAD,
            CanonicalRole.COLLECTOR,
            CanonicalRole.SYSTEM_ADMIN,
        )
    ),
]
AnyAuthenticatedActor = Annotated[
    ActorContext,
    Depends(require_roles(Role.STUDENT, Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
]
CitizenActor = Annotated[
    ActorContext,
    Depends(require_roles(Role.STUDENT)),
]


def _get_proof_service(request: Request) -> IncidentProofService:
    container: ServiceContainer = get_container(request)
    if container.incident_proof_service is None:
        raise ServiceUnavailableError(
            "Incident proof service is not initialized.",
            code="proof_service_unavailable",
        )
    return container.incident_proof_service


ProofServiceDep = Annotated[IncidentProofService, Depends(_get_proof_service)]


@router.get(
    "/staff/complaints/{complaint_id}/summary-report",
    response_model=ComplaintSummaryReport,
)
async def get_staff_complaint_summary_report(
    complaint_id: str,
    actor: StaffActor,
    service: ProofServiceDep,
) -> ComplaintSummaryReport:
    """Return synthesized executive summary report and decoded proofs for a complaint."""
    return await service.build_summary_report(actor, complaint_id)


@router.get(
    "/staff/complaints/{complaint_id}/proofs",
    response_model=list[IncidentProofRecord],
)
async def list_staff_complaint_proofs(
    complaint_id: str,
    actor: StaffActor,
    service: ProofServiceDep,
) -> list[IncidentProofRecord]:
    """List decoded citizen incident proofs for authorized complaint staff."""
    return list(await service.list_for_staff(actor, complaint_id))


@router.get(
    "/citizen/complaints/{complaint_id}/proofs",
    response_model=list[IncidentProofRecord],
)
async def list_citizen_complaint_proofs(
    complaint_id: str,
    actor: CitizenActor,
    service: ProofServiceDep,
) -> list[IncidentProofRecord]:
    """List uploaded proof metadata and decode status for the owning citizen."""
    return list(await service.list_for_citizen(actor, complaint_id))


@router.post(
    "/complaints/{complaint_id}/proofs",
    response_model=IncidentProofRecord,
    status_code=status.HTTP_201_CREATED,
)
async def upload_complaint_proof(
    complaint_id: str,
    actor: AnyAuthenticatedActor,
    service: ProofServiceDep,
    file: Annotated[UploadFile, File()],
    caption: Annotated[str | None, Form()] = None,
) -> IncidentProofRecord:
    """Upload and agent-decode a photo, video, or audio proof on an existing complaint."""
    raw = await file.read(MAX_INCIDENT_PROOF_BYTES + 1)
    if len(raw) > MAX_INCIDENT_PROOF_BYTES:
        max_mib = MAX_INCIDENT_PROOF_BYTES // (1024 * 1024)
        raise ValidationAppError(
            f"Incident proof exceeds maximum allowed size of {max_mib} MiB.",
            code="proof_too_large",
        )
    return await service.upload_proof_for_actor(
        actor,
        complaint_id=complaint_id,
        payload=raw,
        filename=file.filename,
        content_type=file.content_type,
        caption=caption,
        request_id=request_id_var.get() or None,
    )


@router.post(
    "/staff/complaints/{complaint_id}/proofs/{proof_id}/redecode",
    response_model=IncidentProofRecord,
)
async def redecode_staff_complaint_proof(
    complaint_id: str,
    proof_id: UUID,
    actor: StaffActor,
    service: ProofServiceDep,
) -> IncidentProofRecord:
    """Re-run multimodal agent decoding on a citizen proof against complaint context."""
    return await service.redecode_proof_for_staff(
        actor,
        complaint_id=complaint_id,
        proof_id=proof_id,
        request_id=request_id_var.get() or None,
    )


@router.get("/staff/complaints/{complaint_id}/proofs/{proof_id}/media")
async def download_staff_proof_media(
    complaint_id: str,
    proof_id: UUID,
    actor: StaffActor,
    service: ProofServiceDep,
) -> Response:
    """Stream original photo, video, or audio proof bytes to authorized staff."""
    item, raw = await service.read_media_for_staff(actor, complaint_id, proof_id)
    safe_name = quote(item.filename, safe="")
    return Response(
        content=raw,
        media_type=item.media_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{safe_name}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/staff/complaints/{complaint_id}/proofs/{proof_id}/preview")
async def download_staff_proof_preview(
    complaint_id: str,
    proof_id: UUID,
    actor: StaffActor,
    service: ProofServiceDep,
) -> Response:
    """Stream extracted JPEG thumbnail / video keyframe preview to authorized staff."""
    item, jpeg = await service.read_preview_for_staff(actor, complaint_id, proof_id)
    safe_name = quote(f"{item.proof_id}_preview.jpg", safe="")
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{safe_name}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
