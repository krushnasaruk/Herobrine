"""Authenticated staff API for resolution evidence and supervisory review."""

import asyncio
from datetime import UTC, datetime
from math import isfinite
from typing import Annotated
from urllib.parse import quote, unquote
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)

from app.api.container import ServiceContainer
from app.api.dependencies import get_container, get_photo_view, require_canonical_roles
from app.core.errors import AppError, ServiceUnavailableError, ValidationAppError
from app.core.photos import (
    MAX_PHOTO_BYTES,
    PhotoView,
    check_capture,
    clean_photo,
    draw_geotag,
    full_geotag,
    place_label,
)
from app.core.security import ActorContext
from app.infrastructure.postgres_community_repository import PostgresCommunityRepository
from app.models.enums import CanonicalRole
from app.models.execution import (
    MAX_EVIDENCE_BYTES,
    DecideResolutionReview,
    EvidenceItem,
    EvidenceRole,
    ExecutionWorkspace,
    LocationSource,
    PendingReviewPage,
    PhotoCapture,
    ProofState,
    ResolutionReview,
    SubmitResolutionReview,
)
from app.schemas.phase8 import StaffComplaintListItemResponse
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
        )
    ),
]
ReviewActor = Annotated[
    ActorContext,
    Depends(require_canonical_roles(CanonicalRole.LOCAL_SUPERVISOR)),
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
        work_tasks=container.work_order_workflow,
    )


ExecutionService = Annotated[ComplaintExecutionService, Depends(get_execution_service)]


class WorkspaceCase(StaffComplaintListItemResponse, ProofState):
    """One case in an officer's workspace."""


@router.get("/staff/workspace")
async def list_workspace_cases(
    actor: StaffActor,
    service: ExecutionService,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> list[WorkspaceCase]:
    """List the caller's cases with the state of their proof."""
    return [
        WorkspaceCase(
            **StaffComplaintListItemResponse.from_item(item).model_dump(), **state.model_dump()
        )
        for item, state in await service.cases(actor, limit=limit)
    ]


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


def _parse_device_reading(
    *,
    latitude: float | None,
    longitude: float | None,
    accuracy_m: float | None,
    captured_at_raw: str | None,
    completion_at_raw: str | None,
) -> tuple[str | None, datetime | None, datetime | None]:
    device_loc: str | None = None
    if (latitude is None) != (longitude is None):
        raise ValidationAppError(
            "Both device latitude and longitude must be supplied together.",
            code="incomplete_device_location",
        )
    if latitude is not None and longitude is not None:
        if not (isfinite(latitude) and -90.0 <= latitude <= 90.0):
            raise ValidationAppError("Invalid device latitude.", code="invalid_device_location")
        if not (isfinite(longitude) and -180.0 <= longitude <= 180.0):
            raise ValidationAppError("Invalid device longitude.", code="invalid_device_location")
        device_loc = f"{latitude:.5f},{longitude:.5f}"
    if accuracy_m is not None and (not isfinite(accuracy_m) or accuracy_m < 0):
        raise ValidationAppError(
            "Invalid device location accuracy.",
            code="invalid_device_location",
        )

    def _parse_ts(raw: str | None, field: str) -> datetime | None:
        if raw is None or not raw.strip():
            return None
        try:
            parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValidationAppError(
                f"Invalid timestamp format for {field}.", code="invalid_timestamp"
            ) from exc
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)

    return (
        device_loc,
        _parse_ts(captured_at_raw, "X-Device-Captured-At"),
        _parse_ts(completion_at_raw, "X-Completion-At"),
    )


async def _read_limited(request: Request) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_EVIDENCE_BYTES:
            raise AppError(
                "Evidence cannot exceed 5 MiB.", code="evidence_too_large", status_code=413
            )
        content.extend(chunk)
    return bytes(content)


@router.put(_COMPLAINT_EXECUTION + "/evidence/{evidence_id}")
async def upload_evidence(
    complaint_id: str,
    evidence_id: UUID,
    filename: Annotated[str, Header(alias="X-Evidence-Filename", min_length=1, max_length=1920)],
    request: Request,
    actor: StaffActor,
    service: ExecutionService,
    role: Annotated[EvidenceRole, Query()] = "general",
    work_order_id: Annotated[UUID | None, Query()] = None,
    device_latitude: Annotated[float | None, Header(alias="X-Device-Latitude")] = None,
    device_longitude: Annotated[float | None, Header(alias="X-Device-Longitude")] = None,
    device_accuracy_m: Annotated[float | None, Header(alias="X-Device-Accuracy-M")] = None,
    device_captured_at: Annotated[str | None, Header(alias="X-Device-Captured-At")] = None,
    location_source: Annotated[LocationSource | None, Header(alias="X-Location-Source")] = None,
    location_consent: Annotated[bool | None, Header(alias="X-Location-Consent")] = None,
    work_performed: Annotated[str | None, Header(alias="X-Work-Performed", max_length=1500)] = None,
    completion_at: Annotated[str | None, Header(alias="X-Completion-At")] = None,
) -> EvidenceItem:
    cid = complaint_id.strip().upper()
    await service.authorize(actor, cid, action=ComplaintAccessAction.MANAGE)
    device_loc, dev_ts, comp_ts = _parse_device_reading(
        latitude=device_latitude,
        longitude=device_longitude,
        accuracy_m=device_accuracy_m,
        captured_at_raw=device_captured_at,
        completion_at_raw=completion_at,
    )
    content = await _read_limited(request)
    return await service.upload(
        actor,
        cid,
        evidence_id,
        unquote(filename).strip(),
        request.headers.get("content-type", "").split(";")[0].strip().lower(),
        content,
        role,
        device_location=device_loc,
        device_accuracy_m=device_accuracy_m,
        device_captured_at=dev_ts,
        location_source_hint=location_source,
        location_consent_granted=location_consent,
        work_performed=unquote(work_performed).strip() if work_performed else None,
        completion_at=comp_ts,
        work_order_id=work_order_id,
    )


@router.get(_COMPLAINT_EXECUTION + "/evidence/{evidence_id}")
async def download_evidence(
    complaint_id: str,
    evidence_id: UUID,
    actor: StaffActor,
    service: ExecutionService,
    container: Container,
    view: Annotated[PhotoView, Depends(get_photo_view)],
) -> Response:
    item, content = await service.download(actor, complaint_id, evidence_id)
    mark = item.verification
    if mark is not None and mark.capture is not None and container.database_manager is not None:
        # The stored file stays as it was sent; the geotag is drawn on the copy.
        place = mark.capture
        names = await PostgresCommunityRepository(container.database_manager).area_names(
            complaint_id.strip().upper()
        )
        lines = full_geotag(
            place_label(*names),
            place.latitude,
            place.longitude,
            place.accuracy_m,
            place.captured_at,
        )
        if mark.distance_m is not None:
            lines.append(f"{mark.distance_m:.0f} m from the reported photo")
        kind = "Completed" if item.role == "repair_after" else "Reported"
        content = await asyncio.to_thread(draw_geotag, content, lines, kind=kind, view=view)
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(item.filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.put("/staff/work-orders/{task_id}/proof/{evidence_id}")
async def upload_task_proof(
    task_id: UUID,
    evidence_id: UUID,
    request: Request,
    actor: StaffActor,
    service: ExecutionService,
    container: Container,
    device_latitude: Annotated[float | None, Header(alias="X-Device-Latitude")] = None,
    device_longitude: Annotated[float | None, Header(alias="X-Device-Longitude")] = None,
    device_accuracy_m: Annotated[float | None, Header(alias="X-Device-Accuracy-M")] = None,
    device_captured_at: Annotated[str | None, Header(alias="X-Device-Captured-At")] = None,
) -> EvidenceItem:
    """Send the geotagged photo of one department's finished part."""
    await container.complaint_workflow_service.enforce_change_without_department(
        actor, await container.work_order_service.complaint_of_task(task_id)
    )
    place, taken_at, _ = _parse_device_reading(
        latitude=device_latitude,
        longitude=device_longitude,
        accuracy_m=device_accuracy_m,
        captured_at_raw=device_captured_at,
        completion_at_raw=None,
    )
    return await service.upload_task_proof(
        actor,
        task_id,
        evidence_id,
        request.headers.get("content-type", "").split(";")[0].strip().lower(),
        await _read_limited(request),
        device_location=place,
        device_accuracy_m=device_accuracy_m,
        device_captured_at=taken_at,
    )


@router.get("/staff/work-orders/{task_id}/proof")
async def download_task_proof(
    task_id: UUID, actor: StaffActor, service: ExecutionService
) -> Response:
    item, content = await service.task_photo(actor, task_id)
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(item.filename, safe='')}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/staff/complaints/{complaint_id}/completion",
    response_model=ResolutionReview,
    status_code=status.HTTP_201_CREATED,
)
async def submit_completion(
    complaint_id: str,
    actor: StaffActor,
    service: ExecutionService,
    container: Container,
    photo: Annotated[UploadFile, File()],
    latitude: Annotated[float, Form(ge=-90, le=90, allow_inf_nan=False)],
    longitude: Annotated[float, Form(ge=-180, le=180, allow_inf_nan=False)],
    accuracy_m: Annotated[float, Form(ge=0, allow_inf_nan=False)],
    captured_at: Annotated[datetime, Form()],
    resolution_summary: Annotated[str, Form(min_length=5, max_length=3000)],
    operation_id: Annotated[UUID, Form()],
) -> ResolutionReview:
    """Submit finished work with a photo from the place. A supervisor must check it."""
    cid = complaint_id.strip().upper()
    await service.authorize(actor, cid, action=ComplaintAccessAction.MANAGE)
    taken = check_capture(captured_at, accuracy_m, container.clock.now_utc())
    image = await asyncio.to_thread(clean_photo, await photo.read(MAX_PHOTO_BYTES + 1))
    return await service.complete(
        actor,
        cid,
        operation_id,
        image,
        PhotoCapture(
            latitude=latitude, longitude=longitude, accuracy_m=accuracy_m, captured_at=taken
        ),
        SubmitResolutionReview(resolution_summary=resolution_summary),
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
