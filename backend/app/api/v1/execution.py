"""Authenticated staff API for resolution evidence and supervisory review."""

from typing import Annotated
from urllib.parse import quote, unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.container import ServiceContainer
from app.api.dependencies import get_container, require_canonical_roles
from app.core.errors import AppError, ServiceUnavailableError
from app.core.security import ActorContext
from app.models.enums import CanonicalRole
from app.models.execution import (
    MAX_EVIDENCE_BYTES,
    DecideResolutionReview,
    EvidenceItem,
    EvidenceRole,
    ExecutionWorkspace,
    PendingReviewPage,
    ResolutionReview,
    SubmitResolutionReview,
)
from app.services.authorization_service import ComplaintAccessAction
from app.services.complaint_execution_service import ComplaintExecutionService

router = APIRouter(tags=["resolution-review"])
_COMPLAINT_EXECUTION = "/staff/complaints/{complaint_id}/execution"

StaffActor = Annotated[
    ActorContext,
    Depends(
        require_canonical_roles(
            CanonicalRole.LOCAL_OFFICER,
            CanonicalRole.LOCAL_SUPERVISOR,
            CanonicalRole.SYSTEM_ADMIN,
        )
    ),
]
ReviewActor = Annotated[
    ActorContext,
    Depends(require_canonical_roles(CanonicalRole.LOCAL_SUPERVISOR, CanonicalRole.SYSTEM_ADMIN)),
]
Container = Annotated[ServiceContainer, Depends(get_container)]


def get_execution_service(container: Container) -> ComplaintExecutionService:
    db = container.database_manager
    if db is None:
        raise ServiceUnavailableError("Evidence review requires PostgreSQL persistence.")
    return ComplaintExecutionService(
        db,
        container.complaint_workflow_service,
        container.authorization_service,
        container.audit_sink,
        container.clock,
        container.policy_service,
        photo_ai=container.ai_provider if container.settings.is_ai_triage_active else None,
    )


ExecutionService = Annotated[ComplaintExecutionService, Depends(get_execution_service)]


@router.get("/staff/resolution-reviews")
async def list_pending_reviews(
    actor: ReviewActor,
    container: Container,
    after: Annotated[int, Query(ge=0)] = 0,
) -> PendingReviewPage:
    if container.database_manager is None:
        return PendingReviewPage(available=False)
    return await get_execution_service(container).pending_reviews(actor, after)


@router.get(_COMPLAINT_EXECUTION)
async def get_workspace(
    complaint_id: str,
    actor: StaffActor,
    container: Container,
) -> ExecutionWorkspace:
    if container.database_manager is None:
        return ExecutionWorkspace(available=False)
    return await get_execution_service(container).workspace(actor, complaint_id)


@router.put(_COMPLAINT_EXECUTION + "/evidence/{evidence_id}")
async def upload_evidence(
    complaint_id: str,
    evidence_id: UUID,
    filename: Annotated[str, Header(alias="X-Evidence-Filename", min_length=1, max_length=1920)],
    request: Request,
    actor: StaffActor,
    service: ExecutionService,
    role: Annotated[EvidenceRole, Query()] = "general",
) -> EvidenceItem:
    cid = complaint_id.strip().upper()
    await service.authorize(actor, cid, action=ComplaintAccessAction.MANAGE)
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_EVIDENCE_BYTES:
            raise AppError(
                "Evidence cannot exceed 5 MiB.", code="evidence_too_large", status_code=413
            )
        content.extend(chunk)
    return await service.upload(
        actor,
        cid,
        evidence_id,
        unquote(filename).strip(),
        request.headers.get("content-type", "").split(";")[0].strip().lower(),
        bytes(content),
        role,
    )


@router.get(_COMPLAINT_EXECUTION + "/evidence/{evidence_id}")
async def download_evidence(
    complaint_id: str,
    evidence_id: UUID,
    actor: StaffActor,
    service: ExecutionService,
) -> Response:
    item, content = await service.download(actor, complaint_id, evidence_id)
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(item.filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.put(_COMPLAINT_EXECUTION + "/reviews/{review_id}")
async def submit_for_review(
    complaint_id: str,
    review_id: UUID,
    payload: SubmitResolutionReview,
    actor: StaffActor,
    service: ExecutionService,
) -> ResolutionReview:
    return await service.submit(actor, complaint_id.strip().upper(), review_id, payload)


@router.put(_COMPLAINT_EXECUTION + "/reviews/{review_id}/decision")
async def decide_review(
    complaint_id: str,
    review_id: UUID,
    payload: DecideResolutionReview,
    actor: ReviewActor,
    service: ExecutionService,
) -> ResolutionReview:
    return await service.decide(actor, complaint_id.strip().upper(), review_id, payload)
