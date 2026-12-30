"""Single-use verified WhatsApp evidence link endpoints."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, Field

from app.api.dependencies import get_container
from app.channels.whatsapp.verified_drafts import VerifiedDraftConfirmation, VerifiedWhatsAppDrafts
from app.core.errors import AppError, AuthenticationError, ServiceUnavailableError
from app.core.security import create_signed_token
from app.models.enums import Language, Role
from app.models.execution import MAX_EVIDENCE_BYTES


def _no_store_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


router = APIRouter(
    prefix="/intake/whatsapp-draft",
    tags=["verified-whatsapp"],
    dependencies=[Depends(_no_store_headers)],
)


class RedeemRequest(BaseModel):
    token: str = Field(min_length=43, max_length=43, pattern=r"^[A-Za-z0-9_-]+$")


def _drafts(request: Request) -> VerifiedWhatsAppDrafts:
    service = get_container(request).verified_whatsapp_drafts
    if service is None:
        raise ServiceUnavailableError("Verified WhatsApp drafts are unavailable.")
    return service


def _grant(authorization: str) -> str:
    scheme, sep, value = authorization.partition(" ")
    if not sep or scheme.casefold() != "bearer":
        raise AuthenticationError("An evidence grant is required.")
    return value


Authorization = Annotated[str, Header()]


@router.post("/redeem")
async def redeem(payload: RedeemRequest, request: Request) -> dict[str, str]:
    grant, description, draft_id = await _drafts(request).redeem(payload.token)
    return {"grant": grant, "description": description, "draft_id": draft_id}


@router.get("")
async def get_draft(request: Request, authorization: Authorization) -> dict[str, Any]:
    return await _drafts(request).inspect(_grant(authorization))


@router.get("/categories")
async def draft_categories(request: Request, authorization: Authorization) -> dict[str, Any]:
    await _drafts(request).inspect(_grant(authorization))
    categories = await get_container(request).complaint_service.list_categories()
    return {
        "items": [
            {"category_code": category.code, "category_name": category.label_for(Language.EN)}
            for category in categories
        ]
    }


@router.put("/evidence/{evidence_id}")
async def upload_draft_evidence(
    evidence_id: UUID,
    request: Request,
    authorization: Authorization,
) -> dict[str, bool]:
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > MAX_EVIDENCE_BYTES:
            raise AppError(
                "Evidence cannot exceed 5 MiB.", code="evidence_too_large", status_code=413
            )
        body.extend(part)
    await _drafts(request).upload(
        _grant(authorization),
        evidence_id,
        request.headers.get("content-type", ""),
        bytes(body),
    )
    return {"saved": True}


@router.post("/confirm")
async def confirm_draft(
    payload: VerifiedDraftConfirmation,
    request: Request,
    authorization: Authorization,
) -> dict[str, str]:
    cid, _ = await _drafts(request).confirm(_grant(authorization), payload)
    return {"complaint_id": cid}


@router.post("/community-session")
async def community_session(request: Request, authorization: Authorization) -> dict[str, Any]:
    container = get_container(request)
    authority = container.settings.auth_signing_secret
    if authority is None:
        raise ServiceUnavailableError("Citizen session signing is unavailable.")
    user_ref = await _drafts(request).verified_user(_grant(authorization))
    return {
        "access_token": create_signed_token(
            actor_id=f"verified-whatsapp:{user_ref}",
            role=Role.STUDENT,
            issuer=container.settings.auth_issuer,
            signing_secret=authority.get_secret_value(),
            scopes=("community:participate",),
            channel="whatsapp",
            ttl_seconds=600,
            now=container.clock.now_utc(),
        ),
        "expires_in": 600,
    }


@router.get("/duplicate-preview")
async def preview_duplicates(
    category_code: str, unit_id: UUID, request: Request, authorization: Authorization,
) -> dict[str, object]:
    container = get_container(request)
    draft = await _drafts(request).inspect(_grant(authorization))
    return await container.intake_service.pre_triage_duplicate_check(
        description=str(draft["description"]), category_code=category_code, unit_id=unit_id,
    )
