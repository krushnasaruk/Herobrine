"""App accounts' area feed, votes and on-the-spot photos, with the officers' ranking."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from pydantic import Field, TypeAdapter, ValidationError

from app.api.dependencies import (
    get_audit_sink,
    get_clock,
    get_complaint_service,
    get_complaint_workflow_service,
    get_container,
    get_photo_view,
    require_canonical_roles,
    require_roles,
)
from app.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationAppError,
)
from app.core.logging import request_id_var
from app.core.photos import (
    MAX_PHOTO_BYTES,
    PhotoView,
    check_capture,
    clean_photo,
    draw_geotag,
    full_geotag,
    neighbour_geotag,
    place_label,
)
from app.core.security import COMMUNITY_SCOPE, ActorContext, mask_identifier, mask_public_text
from app.infrastructure.postgres_community_repository import PostgresCommunityRepository
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import (
    ActorType,
    CanonicalRole,
    Channel,
    ComplaintStatus,
    Language,
    Role,
    UrgencyLevel,
)
from app.policy.models import PolicyDecision
from app.policy.runtime import PolicyAnswer
from app.schemas.community import (
    AreaSummaryResponse,
    CitizenArea,
    CitizenProfileResponse,
    CommunityComplaintResponse,
    CommunityFeedResponse,
    CommunityPost,
    ComplaintPhotoDetails,
    DetectAreaRequest,
    DetectAreaResponse,
    FieldCase,
    FieldWorkResponse,
    FixCheckRequest,
    OwnComplaintCommunityResponse,
    PhotoVisibilityRequest,
    PublicTextPreviewRequest,
    PublicTextPreviewResponse,
    SetAreaRequest,
    StaffComplaintCommunityResponse,
    StaffRankedComplaint,
    StaffRankingResponse,
    VoteRequest,
)
from app.schemas.complaint import ComplaintCreateRequest
from app.services.area_inference import infer_area
from app.services.authorization_service import ComplaintAccessAction
from app.services.complaint_service import ComplaintService
from app.services.complaint_workflow_service import ComplaintWorkflowService

router = APIRouter(tags=["community"])

_INDIA = timezone(timedelta(hours=5, minutes=30))
_CHECKABLE = {ComplaintStatus.RESOLUTION_PROPOSED, ComplaintStatus.RESOLVED}
View = Annotated[PhotoView, Depends(get_photo_view)]

_ANSWERS: TypeAdapter[dict[str, PolicyAnswer]] = TypeAdapter(
    Annotated[dict[str, PolicyAnswer], Field(max_length=16)]
)


def get_community_repository(request: Request) -> PostgresCommunityRepository:
    """Provide community storage, which exists only on PostgreSQL."""
    db = get_container(request).database_manager
    if db is None:
        raise ServiceUnavailableError(
            "App accounts and the area feed need PostgreSQL.", code="community_unavailable"
        )
    return PostgresCommunityRepository(db)


Repo = Annotated[PostgresCommunityRepository, Depends(get_community_repository)]
Workflow = Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)]
Citizen = Annotated[ActorContext, Depends(require_roles(Role.STUDENT))]
Staff = Annotated[
    ActorContext,
    Depends(
        require_canonical_roles(
            CanonicalRole.LOCAL_OFFICER,
            CanonicalRole.LOCAL_SUPERVISOR,
            CanonicalRole.SYSTEM_ADMIN,
        )
    ),
]


async def get_account(actor: Citizen, repo: Repo) -> Mapping[Any, Any]:
    """Load the caller's app account. Complaint tracking sessions have none."""
    account = (
        await repo.get_account(UUID(actor.actor_id)) if COMMUNITY_SCOPE in actor.scopes else None
    )
    if account is None:
        raise AuthorizationError("Sign in with an app account.", code="citizen_account_required")
    return account


Account = Annotated[Mapping[Any, Any], Depends(get_account)]


def _area(account: Mapping[Any, Any]) -> UUID:
    unit_id = account["unit_id"]
    if not isinstance(unit_id, UUID):
        raise ConflictError("Choose your village or taluka first.", code="area_required")
    return unit_id


async def _tagged(row: Mapping[Any, Any] | None, *, neighbour: bool, view: PhotoView) -> Response:
    """Send a photo with its geotag drawn on it. Neighbours get no exact place."""
    if row is None:
        raise NotFoundError("Photo not found.", code="photo_not_found")
    taken = row["captured_at"]
    lines: Sequence[str] = (
        neighbour_geotag(row["area_name"] or "Nanded", taken)
        if neighbour
        else full_geotag(
            place_label(row["area_name"], row["parent_name"]),
            row["latitude"],
            row["longitude"],
            row["accuracy_m"],
            taken,
        )
    )
    image = await asyncio.to_thread(draw_geotag, bytes(row["image"]), lines, view=view)
    # Short and private, so a photo that an officer hides also disappears from phones.
    return Response(
        image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"}
    )


def _profile(account: Mapping[Any, Any]) -> CitizenProfileResponse:
    return CitizenProfileResponse(
        phone=(account["contact_phone"] or "").removeprefix("91") or None,
        area=CitizenArea(
            unit_id=account["unit_id"],
            name=account["name"],
            unit_type=account["unit_type"],
            parent_name=account["parent_name"],
        )
        if account["unit_id"] is not None
        else None,
    )


@router.get("/citizen/profile", response_model=CitizenProfileResponse)
async def get_citizen_profile(account: Account) -> CitizenProfileResponse:
    """Return the caller's area."""
    return _profile(account)


@router.put("/citizen/profile/area", response_model=CitizenProfileResponse)
async def set_citizen_area(
    payload: SetAreaRequest, account: Account, actor: Citizen, repo: Repo
) -> CitizenProfileResponse:
    """Save the place whose complaints the caller sees and whose officers get their reports."""
    if not await repo.set_area(account_id=account["id"], unit_id=payload.unit_id):
        raise ValidationAppError("Choose a place from the list.", code="invalid_area")
    return _profile(await get_account(actor, repo))


@router.post("/citizen/detect-area", response_model=DetectAreaResponse)
async def detect_area(
    payload: DetectAreaRequest, _account: Account, request: Request
) -> DetectAreaResponse:
    """Match the place names of the phone's position to a stored place or taluka."""
    if "nanded" not in payload.district.casefold():
        return DetectAreaResponse(area=None)
    units = await get_container(request).hierarchy_repository.list_units(active_only=True)
    found = infer_area(", ".join(payload.places), units)
    if found is None:
        return DetectAreaResponse(area=None)
    parent = next((unit for unit in units if unit.id == found.unit.parent_id), None)
    return DetectAreaResponse(
        area=CitizenArea(
            unit_id=found.unit.id,
            name=found.unit.name,
            unit_type=found.unit.unit_type.value,
            parent_name=parent.name if parent is not None else None,
        )
    )


@router.post("/community/preview", response_model=PublicTextPreviewResponse)
async def preview_public_text(
    payload: PublicTextPreviewRequest, _account: Account
) -> PublicTextPreviewResponse:
    """Return a complaint text exactly as neighbours will read it."""
    return PublicTextPreviewResponse(description=mask_public_text(payload.description.strip()))


def _policy_answers(raw: str) -> dict[str, PolicyAnswer]:
    """Read the answers to the category's rule questions, sent as JSON in the form."""
    try:
        return _ANSWERS.validate_json(raw)
    except ValidationError as exc:
        raise ValidationAppError(
            "The answers to the questions could not be read.", code="invalid_policy_answers"
        ) from exc


async def _photo_row(
    photo: UploadFile,
    *,
    latitude: float | None,
    longitude: float | None,
    accuracy_m: float | None,
    captured_at: datetime | None,
    now: datetime,
) -> dict[str, Any]:
    """Check a photo from the app's camera and return what is stored of it."""
    if latitude is None or longitude is None or accuracy_m is None or captured_at is None:
        raise ValidationAppError(
            "The photo needs the place and time where it was taken.",
            code="photo_location_required",
        )
    taken = check_capture(captured_at, accuracy_m, now)
    raw = await photo.read(MAX_PHOTO_BYTES + 1)
    return {
        "image": await asyncio.to_thread(clean_photo, raw),
        "latitude": latitude,
        "longitude": longitude,
        "accuracy_m": accuracy_m,
        "captured_at": taken,
    }


@router.post(
    "/community/complaints",
    response_model=CommunityComplaintResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_app_complaint(
    account: Account,
    repo: Repo,
    request: Request,
    service: Annotated[ComplaintService, Depends(get_complaint_service)],
    clock: Annotated[Clock, Depends(get_clock)],
    category_code: Annotated[str, Form(min_length=1, max_length=64)],
    description: Annotated[str, Form(min_length=1, max_length=5000)],
    urgency: Annotated[UrgencyLevel, Form()],
    language: Annotated[Language, Form()],
    idempotency_key: Annotated[str, Form(min_length=8, max_length=128)],
    is_public: Annotated[bool, Form()] = False,
    location: Annotated[str | None, Form(max_length=500)] = None,
    policy_answers: Annotated[str, Form(max_length=10_000)] = "{}",
    photo: Annotated[UploadFile | None, File()] = None,
    latitude: Annotated[float | None, Form(ge=-90, le=90, allow_inf_nan=False)] = None,
    longitude: Annotated[float | None, Form(ge=-180, le=180, allow_inf_nan=False)] = None,
    accuracy_m: Annotated[float | None, Form(ge=0, allow_inf_nan=False)] = None,
    captured_at: Annotated[datetime | None, Form()] = None,
) -> CommunityComplaintResponse:
    """Create a complaint with the photo and place captured in the app.

    Sensitive complaints need no photo, are never shared, and use a typed place instead.
    """
    unit_id = _area(account)
    answers = _policy_answers(policy_answers)
    photo_row: dict[str, Any] | None = None
    if photo is not None:
        photo_row = await _photo_row(
            photo,
            latitude=latitude,
            longitude=longitude,
            accuracy_m=accuracy_m,
            captured_at=captured_at,
            now=clock.now_utc(),
        )
    typed_place = (location or "").strip()
    if photo_row is None and not typed_place:
        raise ValidationAppError("Take a photo of the problem.", code="photo_required")

    # The complaint text fields never hold the GPS point: parts of them are shown publicly.
    area_name = ", ".join(part for part in (account["name"], account["parent_name"]) if part)

    async def save_photo(record: ComplaintRecord, decision: PolicyDecision | None) -> None:
        private = decision is not None and (decision.sensitive or decision.identity_hiding_required)
        if photo_row is None and not private:
            raise ValidationAppError("Take a photo of the problem.", code="photo_required")
        await repo.attach(
            complaint_id=record.complaint_id,
            is_public=is_public and decision is not None and not private,
            photo=None if private else photo_row,
        )

    record = await service.create_complaint(
        ComplaintCreateRequest(
            originating_channel=Channel.WEB,
            channel_user_ref=str(account["id"]),
            language=language,
            category_code=category_code,
            description=description,
            location=typed_place or area_name,
            administrative_unit_id=unit_id,
            urgency=urgency,
            confirmed_by_submitter=True,
            idempotency_key=idempotency_key,
            policy_answers=answers,
        ),
        request_id=getattr(request.state, "request_id", None) or request_id_var.get(),
        before_commit=save_photo,
    )
    details = await repo.complaint_details(record.complaint_id)
    return CommunityComplaintResponse(
        complaint_id=record.complaint_id,
        is_public=bool(details and details["is_shown"]),
    )


@router.get("/community/area-feed", response_model=CommunityFeedResponse)
async def get_area_feed(
    account: Account,
    repo: Repo,
    sort: Annotated[Literal["new", "top", "waiting", "fixed"], Query()] = "new",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> CommunityFeedResponse:
    """List complaints that people in the caller's area chose to share."""
    rows = await repo.feed(
        account_id=account["id"], unit_id=_area(account), sort=sort, limit=limit, offset=offset
    )
    return CommunityFeedResponse(items=[_post(row) for row in rows])


@router.get("/community/area-summary", response_model=AreaSummaryResponse)
async def get_area_summary(
    account: Account, repo: Repo, clock: Annotated[Clock, Depends(get_clock)]
) -> AreaSummaryResponse:
    """Count what was fixed and what still waits in the caller's area."""
    now = clock.now_utc()
    month = now.astimezone(_INDIA).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    summary = await repo.area_summary(unit_id=_area(account), month_start=month, now=now)
    return AreaSummaryResponse.model_validate(summary)


def _post(row: Mapping[str, Any]) -> CommunityPost:
    return CommunityPost(
        post_id=row["id"], **{k: row[k] for k in CommunityPost.model_fields if k != "post_id"}
    )


async def _visible_post(
    account: Mapping[Any, Any], repo: PostgresCommunityRepository, post_id: UUID
) -> CommunityPost:
    row = await repo.get_post(account_id=account["id"], unit_id=_area(account), post_id=post_id)
    if row is None:
        raise NotFoundError("This complaint is not in your area feed.", code="post_not_found")
    return _post(row)


@router.get("/community/posts/{post_id}", response_model=CommunityPost)
async def get_post(post_id: UUID, account: Account, repo: Repo) -> CommunityPost:
    """Return one shared complaint from the caller's area."""
    return await _visible_post(account, repo, post_id)


@router.put("/community/posts/{post_id}/vote", response_model=CommunityPost)
async def vote_on_post(
    post_id: UUID, payload: VoteRequest, account: Account, repo: Repo
) -> CommunityPost:
    """Save the caller's vote. Votes change the ranking only, never the complaint."""
    post = await _visible_post(account, repo, post_id)
    if post.is_own:
        raise ConflictError("You cannot vote on your own complaint.", code="own_complaint")
    if post.status in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}:
        raise ConflictError("Voting has ended for this complaint.", code="voting_closed")
    await repo.set_vote(account_id=account["id"], post_id=post_id, value=payload.value)
    return await _visible_post(account, repo, post_id)


@router.get("/community/posts/{post_id}/photo")
async def get_post_photo(post_id: UUID, account: Account, repo: Repo, view: View) -> Response:
    """Return a shared photo to a neighbour while it is shown in their feed."""
    post = await _visible_post(account, repo, post_id)
    row = await repo.photo(post_id=post_id) if post.has_photo else None
    return await _tagged(row, neighbour=True, view=view)


@router.put("/community/posts/{post_id}/fix-check", response_model=CommunityPost)
async def answer_fix_check(
    post_id: UUID,
    payload: FixCheckRequest,
    account: Account,
    repo: Repo,
    clock: Annotated[Clock, Depends(get_clock)],
) -> CommunityPost:
    """Save a neighbour's view of the fix. It is a hint and never changes the complaint."""
    post = await _visible_post(account, repo, post_id)
    if post.is_own:
        raise ConflictError("Answer on your own complaint instead.", code="own_complaint")
    if post.status not in _CHECKABLE:
        raise ConflictError("There is no fix to check now.", code="no_fix_to_check")
    await repo.set_fix_check(
        account_id=account["id"], post_id=post_id, fixed=payload.fixed, now=clock.now_utc()
    )
    return await _visible_post(account, repo, post_id)


@router.get("/community/posts/{post_id}/completion-photo")
async def get_post_completion_photo(post_id: UUID, account: Account, repo: Repo) -> Response:
    """Return the sanitized completion photo when publicly published and not hidden."""
    post = await _visible_post(account, repo, post_id)
    raw = await repo.completion_photo_bytes(post_id=post_id) if post.has_completion_photo else None
    if raw is None:
        raise NotFoundError("Photo not found.", code="photo_not_found")
    return Response(raw, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/community/posts/{post_id}/flag-photo", status_code=status.HTTP_204_NO_CONTENT)
async def flag_post_photo(post_id: UUID, account: Account, repo: Repo) -> None:
    """Tell the department that a photo should not be public."""
    post = await _visible_post(account, repo, post_id)
    if not post.has_photo:
        raise NotFoundError("Photo not found.", code="photo_not_found")
    await repo.flag_photo(account_id=account["id"], post_id=post_id)


@router.get(
    "/citizen/complaints/{complaint_id}/community", response_model=OwnComplaintCommunityResponse
)
async def get_own_complaint_community(
    complaint_id: str, actor: Citizen, repo: Repo, workflow: Workflow
) -> OwnComplaintCommunityResponse:
    """Return whether the caller's complaint is shared, and its votes."""
    record, _ = await workflow.get_citizen_complaint_detail(actor, complaint_id)
    row = await repo.complaint_details(record.complaint_id)
    if row is None:
        raise NotFoundError("Complaint not found.")
    return OwnComplaintCommunityResponse(
        is_public=row["is_shown"],
        upvotes=row["upvotes"],
        downvotes=row["downvotes"],
        has_photo=row["captured_at"] is not None,
        can_share=row["can_share"],
        fix_yes=row["fix_yes"],
        fix_no=row["fix_no"],
    )


def _own_change(actor: ActorContext, complaint_id: str, action: str, now: datetime) -> AuditEntry:
    return AuditEntry(
        complaint_id=complaint_id,
        actor_type=ActorType.USER,
        actor_id=f"web:{mask_identifier(actor.actor_id)}",
        action=action,
        timestamp=now,
        request_id=request_id_var.get(),
    )


@router.post("/citizen/complaints/{complaint_id}/photo", status_code=status.HTTP_204_NO_CONTENT)
async def add_own_photo(
    complaint_id: str,
    actor: Citizen,
    _account: Account,
    repo: Repo,
    workflow: Workflow,
    request: Request,
    clock: Annotated[Clock, Depends(get_clock)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    photo: Annotated[UploadFile, File()],
    latitude: Annotated[float, Form(ge=-90, le=90, allow_inf_nan=False)],
    longitude: Annotated[float, Form(ge=-180, le=180, allow_inf_nan=False)],
    accuracy_m: Annotated[float, Form(ge=0, allow_inf_nan=False)],
    captured_at: Annotated[datetime, Form()],
) -> None:
    """Add the photo that a complaint made by phone call lacks."""
    record, _ = await workflow.get_citizen_complaint_detail(actor, complaint_id)
    details = await repo.complaint_details(record.complaint_id)
    if details is None or not details["can_share"]:
        raise ConflictError(
            "A photo cannot be added to this complaint now.", code="photo_not_possible"
        )
    now = clock.now_utc()
    row = await _photo_row(
        photo,
        latitude=latitude,
        longitude=longitude,
        accuracy_m=accuracy_m,
        captured_at=captured_at,
        now=now,
    )
    async with get_container(request).transaction_manager.transaction():
        if not await repo.add_photo(complaint_id=record.complaint_id, photo=row):
            raise ConflictError("This complaint already has a photo.", code="photo_exists")
        await audit_sink.record(_own_change(actor, record.complaint_id, "photo_added", now))


@router.post("/citizen/complaints/{complaint_id}/publish", status_code=status.HTTP_204_NO_CONTENT)
async def publish_own_complaint(
    complaint_id: str,
    actor: Citizen,
    account: Account,
    repo: Repo,
    workflow: Workflow,
    request: Request,
    clock: Annotated[Clock, Depends(get_clock)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> None:
    """Show the caller's complaint to neighbours."""
    record, _ = await workflow.get_citizen_complaint_detail(actor, complaint_id)
    async with get_container(request).transaction_manager.transaction():
        if not await repo.publish(complaint_id=record.complaint_id, unit_id=_area(account)):
            raise ConflictError("This complaint cannot be made public.", code="cannot_publish")
        await audit_sink.record(
            _own_change(actor, record.complaint_id, "complaint_published", clock.now_utc())
        )


@router.get("/citizen/complaints/{complaint_id}/photo")
async def get_own_photo(
    complaint_id: str, actor: Citizen, repo: Repo, workflow: Workflow, view: View
) -> Response:
    """Return the photo of the caller's own complaint."""
    record, _ = await workflow.get_citizen_complaint_detail(actor, complaint_id)
    row = await repo.photo(complaint_id=record.complaint_id)
    return await _tagged(row, neighbour=False, view=view)


@router.get("/staff/community/top", response_model=StaffRankingResponse)
async def get_staff_ranking(
    actor: Staff,
    repo: Repo,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> StaffRankingResponse:
    """Rank open shared complaints by votes, within the officer's department."""
    rows = await repo.staff_top(
        department_code=None if actor.role == Role.ADMIN else actor.department_code,
        limit=limit,
        offset=offset,
    )
    return StaffRankingResponse(
        items=[
            StaffRankedComplaint(**{k: row[k] for k in StaffRankedComplaint.model_fields})
            for row in rows
        ]
    )


@router.get("/staff/field-work", response_model=FieldWorkResponse)
async def get_field_work(
    actor: Staff, repo: Repo, workflow: Workflow, request: Request
) -> FieldWorkResponse:
    """List the open cases that the caller's department works on, for the officers' app."""
    cases = await workflow.list_open_cases(actor)
    details = await repo.field_details([record.complaint_id for record, _, _ in cases])
    items = []
    for record, decision, protected in cases:
        row = details[record.complaint_id]
        days = decision.sla_days if decision is not None and decision.sla_days else 7
        items.append(
            FieldCase(
                complaint_id=record.complaint_id,
                category_label=record.category_label,
                description=record.description,
                area_name=row["area_name"],
                status=record.status,
                created_at=record.created_at,
                due_at=row["due_at"] or record.created_at + timedelta(days=days),
                upvotes=row["upvotes"],
                latitude=row["latitude"],
                longitude=row["longitude"],
                is_protected=protected,
                review_pending=row["review_pending"],
            )
        )
    department = (
        await get_container(request).master_data_repository.get_department(actor.department_code)
        if actor.department_code
        else None
    )
    return FieldWorkResponse(
        department_name=department.department_name if department is not None else None,
        items=sorted(items, key=lambda item: item.due_at),
    )


@router.get(
    "/staff/complaints/{complaint_id}/community", response_model=StaffComplaintCommunityResponse
)
async def get_staff_complaint_community(
    complaint_id: str, actor: Staff, repo: Repo, workflow: Workflow
) -> StaffComplaintCommunityResponse:
    """Return votes and where the photo was taken, within the officer's department."""
    record = await workflow.enforce_complaint_department_scope(
        actor, complaint_id, action=ComplaintAccessAction.VIEW
    )
    row = await repo.complaint_details(record.complaint_id)
    if row is None:
        raise NotFoundError("Complaint not found.")
    return StaffComplaintCommunityResponse(
        is_public=row["is_shown"],
        upvotes=row["upvotes"],
        downvotes=row["downvotes"],
        fix_yes=row["fix_yes"],
        fix_no=row["fix_no"],
        photo=ComplaintPhotoDetails(**{k: row[k] for k in ComplaintPhotoDetails.model_fields})
        if row["captured_at"] is not None
        else None,
    )


@router.get("/staff/complaints/{complaint_id}/photo")
async def get_staff_photo(
    complaint_id: str, actor: Staff, repo: Repo, workflow: Workflow, view: View
) -> Response:
    """Return the photo, also when it is hidden from neighbours."""
    record = await workflow.enforce_complaint_department_scope(
        actor, complaint_id, action=ComplaintAccessAction.VIEW
    )
    row = await repo.photo(complaint_id=record.complaint_id)
    return await _tagged(row, neighbour=False, view=view)


@router.put(
    "/staff/complaints/{complaint_id}/photo/visibility", status_code=status.HTTP_204_NO_CONTENT
)
async def set_photo_visibility(
    complaint_id: str,
    payload: PhotoVisibilityRequest,
    request: Request,
    actor: Staff,
    repo: Repo,
    workflow: Workflow,
    clock: Annotated[Clock, Depends(get_clock)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> None:
    """Hide a photo from neighbours, or show it again. The complaint and its votes stay."""
    record = await workflow.enforce_complaint_department_scope(actor, complaint_id)
    now = clock.now_utc()
    async with get_container(request).transaction_manager.transaction():
        if not await repo.set_photo_hidden(
            complaint_id=record.complaint_id,
            hidden=payload.hidden,
            actor_id=actor.actor_id,
            now=now,
        ):
            raise NotFoundError("Photo not found.", code="photo_not_found")
        await audit_sink.record(
            AuditEntry(
                complaint_id=record.complaint_id,
                actor_type=ActorType.USER,
                actor_id=actor.actor_id,
                action="photo_hidden" if payload.hidden else "photo_shown",
                timestamp=now,
                request_id=request_id_var.get(),
            )
        )


@router.put(
    "/staff/complaints/{complaint_id}/completion-photo/visibility",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def set_completion_photo_visibility(
    complaint_id: str,
    payload: PhotoVisibilityRequest,
    request: Request,
    actor: Staff,
    repo: Repo,
    workflow: Workflow,
    clock: Annotated[Clock, Depends(get_clock)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> None:
    """Hide a public completion photo from neighbours, or restore it cleanly."""
    record = await workflow.enforce_complaint_department_scope(actor, complaint_id)
    now = clock.now_utc()
    async with get_container(request).transaction_manager.transaction():
        if not await repo.set_completion_photo_hidden(
            complaint_id=record.complaint_id,
            hidden=payload.hidden,
            actor_id=actor.actor_id,
            now=now,
        ):
            raise NotFoundError("Completion photo not found.", code="photo_not_found")
        await audit_sink.record(
            AuditEntry(
                complaint_id=record.complaint_id,
                actor_type=ActorType.USER,
                actor_id=actor.actor_id,
                action="completion_photo_hidden" if payload.hidden else "completion_photo_shown",
                timestamp=now,
                request_id=request_id_var.get(),
            )
        )
