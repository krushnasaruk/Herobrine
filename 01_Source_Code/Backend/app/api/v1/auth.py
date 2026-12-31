"""Authentication session endpoints issuing short-lived HS256 JWTs when configured."""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.engine import RowMapping

from app.api.dependencies import (
    get_app_settings,
    get_audit_sink,
    get_citizen_challenge_repository,
    get_clock,
    get_complaint_repository,
    get_container,
    get_firebase,
    get_master_data_repository,
    get_notification_service,
)
from app.api.v1.citizen_community import get_community_repository
from app.channels.whatsapp.templates import SIGN_IN_CODE_TEMPLATE
from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.core.logging import request_id_var
from app.core.security import (
    COMMUNITY_SCOPE,
    create_signed_token,
    hash_verification_challenge,
    mask_identifier,
    verify_challenge_hash,
)
from app.infrastructure.postgres_staff_accounts import PostgresStaffAccounts
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.master_data import MasterDataRepository
from app.interfaces.phase8 import CitizenChallengeRepository
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import (
    CANONICAL_TO_LEGACY_ROLE,
    ActorType,
    CanonicalRole,
    Channel,
    Environment,
    NotificationChannel,
    Role,
)
from app.models.ids import parse_complaint_id
from app.models.phase8 import CitizenChallengeRecord
from app.notifications.service import UnifiedNotificationService
from app.schemas.phase8 import (
    AuthTokenResponse,
    CitizenChallengeRequest,
    CitizenChallengeResponse,
    CitizenTrackAuthRequest,
    DevLoginRequest,
    PrototypeContextRequest,
    SignInOptionsResponse,
    SignInRequest,
    StaffPasswordChangeRequest,
)
from app.services.firebase_identity import FirebaseIdentity, staff_username

router = APIRouter(prefix="/auth", tags=["auth"])

_StaffRole = Role | CanonicalRole

# The personas of the developer sign-in, and the scopes of each staff role.
_DEV_STAFF_DIRECTORY: dict[str, tuple[str, _StaffRole, str | None, tuple[str, ...]]] = {
    "officer": (
        "OFF-001",
        Role.OFFICER,
        None,
        ("complaints:read", "complaints:triage", "complaints:manage"),
    ),
    "supervisor": (
        "SUP-001",
        Role.SUPERVISOR,
        None,
        ("complaints:read", "complaints:manage", "supervisor:review", "analytics:read", "ops:read"),
    ),
    "admin": (
        "ADM-001",
        Role.ADMIN,
        None,
        ("complaints:read", "complaints:manage", "admin:all", "ops:read"),
    ),
    # These two act through the assignments that Other_Files/scripts/seed_demo_staff.py writes.
    "authority_head": (
        "DEMO-SENIOR-OFFICER",
        CanonicalRole.AUTHORITY_HEAD,
        None,
        ("complaints:read", "analytics:read"),
    ),
    "collector": (
        "DEMO-COLLECTOR",
        CanonicalRole.COLLECTOR,
        None,
        ("complaints:read", "analytics:read"),
    ),
}

_DEV_CITIZEN_REF = "demo-citizen-1"

_StaffAccount = tuple[str, _StaffRole, str | None, tuple[str, ...]]


async def _staff_post(
    role: str, department_code: str | None, departments: MasterDataRepository
) -> _StaffAccount:
    """The post behind a chosen role. Its IDs equal those of seed_demo_staff.py."""
    _, signed_role, _, scopes = _DEV_STAFF_DIRECTORY[role]
    if isinstance(signed_role, CanonicalRole):
        # A senior post covers areas, not one department.
        return _DEV_STAFF_DIRECTORY[role]
    code = department_code.strip().lower() if department_code else None
    if code:
        department = await departments.get_department(code)
        if department is None or not department.is_active:
            raise NotFoundError(
                f"Department '{code}' not found in official master data.",
                code="department_not_found",
            )
    return f"DEMO-{role.upper()}-{(code or 'ALL').upper()}", signed_role, code, scopes


def _require_signing_secret(settings: Settings) -> str:
    if (
        settings.auth_signing_secret is None
        or not settings.auth_signing_secret.get_secret_value().strip()
    ):
        raise ServiceUnavailableError(
            "Token authentication signing secret is not configured.",
            code="auth_not_configured",
        )
    return settings.auth_signing_secret.get_secret_value().strip()


def _staff_session(
    account: _StaffAccount,
    *,
    signing_secret: str,
    settings: Settings,
    clock: Clock,
) -> AuthTokenResponse:
    actor_id, role, dept_code, scopes = account
    token = create_signed_token(
        actor_id=actor_id,
        role=role,
        signing_secret=signing_secret,
        issuer=settings.auth_issuer,
        ttl_seconds=settings.auth_token_ttl_seconds,
        now=clock.now_utc(),
        department_code=dept_code,
        scopes=scopes,
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in=settings.auth_token_ttl_seconds,
        actor_id=actor_id,
        role=role,
        department_code=dept_code,
        scopes=list(scopes),
    )


@router.get("/options", response_model=SignInOptionsResponse)
async def sign_in_options(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> SignInOptionsResponse:
    """Tell the sign-in page which ways in work on this server."""
    has_accounts = get_container(request).database_manager is not None
    return SignInOptionsResponse(
        accounts=has_accounts and settings.firebase_service_account is not None,
        developer=settings.auth_dev_login_enabled,
    )


def get_staff_account_store(request: Request) -> PostgresStaffAccounts | None:
    """Staff accounts exist only on PostgreSQL. The administrator of the settings always works."""
    db = get_container(request).database_manager
    return PostgresStaffAccounts(db) if db is not None else None


StaffStore = Annotated[PostgresStaffAccounts | None, Depends(get_staff_account_store)]


def _staff_account_session(
    found: RowMapping, *, signing_secret: str, settings: Settings, clock: Clock
) -> AuthTokenResponse:
    canonical = CanonicalRole(found["canonical_role"])
    role = CANONICAL_TO_LEGACY_ROLE.get(canonical, canonical)
    _, _, _, scopes = _DEV_STAFF_DIRECTORY[role.value]
    return _staff_session(
        (found["username"], role, found["department_code"], scopes),
        signing_secret=signing_secret,
        settings=settings,
        clock=clock,
    )


def _account_disabled() -> AuthenticationError:
    return AuthenticationError("This account is disabled.", code="account_disabled")


async def _staff_account(store: PostgresStaffAccounts | None, username: str) -> RowMapping:
    found = await store.active_account(username) if store is not None else None
    if found is None:
        raise _account_disabled()
    return found


@router.post("/firebase", response_model=AuthTokenResponse)
async def firebase_login(
    payload: SignInRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    firebase: Annotated[FirebaseIdentity, Depends(get_firebase)],
    store: StaffStore,
) -> AuthTokenResponse:
    """Open our session for a Firebase sign-in. The role comes from our own account."""
    signing_secret = _require_signing_secret(settings)
    uid = await firebase.user_id(payload.id_token)
    username = staff_username(uid)
    if username is None:
        account = await get_community_repository(request).firebase_account(
            uid, contact_phone=f"91{payload.phone}" if payload.phone else None
        )
        if account is None:
            raise _account_disabled()
        return _app_session(account["id"], account["contact_phone"], settings=settings, clock=clock)
    if username == settings.system_admin_username:
        _, role, department, scopes = _DEV_STAFF_DIRECTORY["admin"]
        return _staff_session(
            (username, role, department, scopes),
            signing_secret=signing_secret,
            settings=settings,
            clock=clock,
        )
    found = await _staff_account(store, username)
    if found["must_change_password"]:
        raise AuthorizationError(
            "Choose your own password to continue.", code="password_change_required"
        )
    return _staff_account_session(
        found, signing_secret=signing_secret, settings=settings, clock=clock
    )


@router.post("/staff/password", response_model=AuthTokenResponse)
async def change_staff_password(
    payload: StaffPasswordChangeRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    firebase: Annotated[FirebaseIdentity, Depends(get_firebase)],
    store: StaffStore,
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> AuthTokenResponse:
    """Replace the password that the level above gave, or an own one, and sign in."""
    signing_secret = _require_signing_secret(settings)
    username = staff_username(await firebase.user_id(payload.id_token))
    db = get_container(request).database_manager
    if username is None or store is None or db is None:
        raise _account_disabled()
    now = clock.now_utc()
    async with db.transaction():
        # This locks the row, so a reset by the level above waits, or has already happened.
        if not await store.set_must_change(username, must_change=False, now=now):
            raise _account_disabled()
        # Checked again behind the lock: after a reset this sign-in no longer counts.
        await firebase.user_id(payload.id_token)
        found = await _staff_account(store, username)
        await audit_sink.record(
            AuditEntry(
                actor_type=ActorType.USER,
                actor_id=username,
                action="staff_password_changed",
                timestamp=now,
                request_id=request_id_var.get(),
            )
        )
        await firebase.set_staff_password(username, payload.new_password)
    return _staff_account_session(
        found, signing_secret=signing_secret, settings=settings, clock=clock
    )


@router.post("/dev-login", response_model=AuthTokenResponse)
async def dev_login(
    payload: DevLoginRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> AuthTokenResponse:
    """Sign a developer in as a role without a password. Settings allow it only in development."""
    if not settings.auth_dev_login_enabled:
        raise NotFoundError(
            "Developer sign-in is off. Set AUTH_DEV_LOGIN_ENABLED=true in Backend/.env.",
            code="dev_login_disabled",
        )
    signing_secret = _require_signing_secret(settings)
    if payload.role != "student":
        return _staff_session(
            _DEV_STAFF_DIRECTORY[payload.role],
            signing_secret=signing_secret,
            settings=settings,
            clock=clock,
        )
    scopes = (
        "complaints:create",
        "complaints:read",
        "complaints:respond",
        "notifications:read",
    )
    token = create_signed_token(
        actor_id=_DEV_CITIZEN_REF,
        role=Role.STUDENT,
        signing_secret=signing_secret,
        issuer=settings.auth_issuer,
        ttl_seconds=settings.auth_token_ttl_seconds,
        now=clock.now_utc(),
        is_confidential_masked=True,
        scopes=scopes,
        channel=Channel.WEB.value,
        channel_user_ref=_DEV_CITIZEN_REF,
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in=settings.auth_token_ttl_seconds,
        actor_id=_DEV_CITIZEN_REF,
        role=Role.STUDENT,
        department_code=None,
        scopes=list(scopes),
    )


@router.post("/prototype-context", response_model=AuthTokenResponse)
async def switch_prototype_context(
    payload: PrototypeContextRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    master_data_repo: Annotated[MasterDataRepository, Depends(get_master_data_repository)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
    store: StaffStore,
) -> AuthTokenResponse:
    """Switch prototype department or supervisor context without a login wall (dev only)."""
    if settings.environment == Environment.PRODUCTION or not settings.auth_dev_login_enabled:
        raise NotFoundError(
            "Prototype context switcher is disabled outside development.",
            code="prototype_context_disabled",
        )
    if payload.role in {Role.STUDENT, Role.AI_SYSTEM}:
        raise AuthenticationError(
            "Prototype switcher supports staff roles only.",
            code="invalid_prototype_role",
        )
    signing_secret = _require_signing_secret(settings)
    if payload.role == Role.OFFICER and not payload.department_code:
        # The officers that supervisors added are the only ones without a department to choose.
        officers = await store.list_accounts([CanonicalRole.LOCAL_OFFICER]) if store else []
        newest = next((person for person in officers if person["is_active"]), None)
        if newest is None:
            raise NotFoundError(
                "No local officer yet. A supervisor adds one under Staff accounts.",
                code="no_local_officer",
            )
        _, role, _, scopes = _DEV_STAFF_DIRECTORY["officer"]
        account: _StaffAccount = (newest["username"], role, newest["department_code"], scopes)
    else:
        account = await _staff_post(payload.role.value, payload.department_code, master_data_repo)
    actor_id, _, dept_code, _ = account
    await audit_sink.record(
        AuditEntry(
            actor_type=ActorType.USER,
            actor_id=actor_id,
            action="prototype_context_switched",
            reason=f"Prototype context switched to {payload.role.value} ({dept_code or 'all'}).",
            request_id=request_id_var.get(),
            metadata={
                "role": payload.role.value,
                "department_code": dept_code or "all",
                "prototype_mode": True,
            },
            timestamp=clock.now_utc(),
        )
    )
    return _staff_session(account, signing_secret=signing_secret, settings=settings, clock=clock)


_APP_SCOPES = (
    "complaints:create",
    "complaints:read",
    "complaints:respond",
    "notifications:read",
    COMMUNITY_SCOPE,
)


def _app_session(
    account_id: UUID, contact_phone: str | None, *, settings: Settings, clock: Clock
) -> AuthTokenResponse:
    # The account ID, not the phone number, is stored as the reporter on every complaint.
    actor_id = str(account_id)
    return AuthTokenResponse(
        access_token=create_signed_token(
            actor_id=actor_id,
            role=Role.STUDENT,
            signing_secret=_require_signing_secret(settings),
            issuer=settings.auth_issuer,
            ttl_seconds=settings.citizen_session_ttl_seconds,
            now=clock.now_utc(),
            is_confidential_masked=True,
            scopes=_APP_SCOPES,
            channel=Channel.WEB.value,
            channel_user_ref=actor_id,
            caller_ref=contact_phone,
        ),
        expires_in=settings.citizen_session_ttl_seconds,
        actor_id=actor_id,
        role=Role.STUDENT,
        scopes=list(_APP_SCOPES),
    )


_CHALLENGE_NOTIFICATION_CHANNELS: dict[Channel, NotificationChannel] = {
    Channel.TELEGRAM: NotificationChannel.TELEGRAM,
    Channel.WHATSAPP: NotificationChannel.WHATSAPP,
    Channel.VOICE: NotificationChannel.SMS,
}


async def _load_verified_complaint_subject(
    *,
    complaint_id: str,
    originating_channel: Channel,
    channel_user_ref: str,
    complaint_repo: ComplaintRepository,
) -> tuple[str, str, ComplaintRecord]:
    cleaned_id = complaint_id.strip().upper()
    try:
        parse_complaint_id(cleaned_id)
    except Exception as exc:
        raise AuthenticationError(
            "Invalid grievance reference or channel identity.",
            code="invalid_citizen_credentials",
        ) from exc

    record = await complaint_repo.get_by_id(cleaned_id)
    provided_ref = channel_user_ref.strip()
    if (
        record is None
        or record.originating_channel != originating_channel
        or not hmac.compare_digest(record.channel_user_ref, provided_ref)
    ):
        raise AuthenticationError(
            "Invalid grievance reference or channel identity.",
            code="invalid_citizen_credentials",
        )
    return cleaned_id, provided_ref, record


async def _record_citizen_auth_audit(
    audit_sink: AuditSink,
    *,
    complaint_id: str,
    channel: Channel,
    channel_user_ref: str,
    action: str,
    reason: str,
    timestamp: datetime,
    challenge_id: str | None = None,
    request_id: str | None = None,
    extra_metadata: dict[str, object] | None = None,
) -> None:
    meta: dict[str, object] = {
        "channel": channel.value,
        **({"challenge_id": challenge_id} if challenge_id else {}),
        **(extra_metadata or {}),
    }
    await audit_sink.record(
        AuditEntry(
            complaint_id=complaint_id,
            actor_type=ActorType.SYSTEM,
            actor_id=f"{channel.value}:{mask_identifier(channel_user_ref)}",
            action=action,
            timestamp=timestamp,
            component_id="citizen_challenge_auth",
            reason=reason,
            request_id=request_id,
            metadata=meta,
        )
    )


@router.post("/citizen/challenge", response_model=CitizenChallengeResponse)
async def issue_citizen_verification_challenge(
    payload: CitizenChallengeRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    complaint_repo: Annotated[ComplaintRepository, Depends(get_complaint_repository)],
    challenge_repo: Annotated[
        CitizenChallengeRepository, Depends(get_citizen_challenge_repository)
    ],
    notification_service: Annotated[UnifiedNotificationService, Depends(get_notification_service)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> CitizenChallengeResponse:
    """Issue a hashed single-use OTP to the verified originating citizen channel."""
    signing_secret = _require_signing_secret(settings)
    cleaned_id, provided_ref, record = await _load_verified_complaint_subject(
        complaint_id=payload.complaint_id,
        originating_channel=payload.originating_channel,
        channel_user_ref=payload.channel_user_ref,
        complaint_repo=complaint_repo,
    )
    notif_channel = _CHALLENGE_NOTIFICATION_CHANNELS.get(record.originating_channel)
    if notif_channel is None:
        raise ServiceUnavailableError(
            "Out-of-band citizen verification is unavailable for this submission channel.",
            code="citizen_challenge_channel_unsupported",
        )

    now = clock.now_utc()
    code = f"{100_000 + secrets.randbelow(900_000)}"
    challenge_stub = CitizenChallengeRecord(
        complaint_id=cleaned_id,
        originating_channel=record.originating_channel,
        channel_user_ref=provided_ref,
        code_hash="0" * 64,
        max_attempts=settings.citizen_challenge_max_attempts,
        expires_at=now + timedelta(seconds=settings.citizen_challenge_ttl_seconds),
        created_at=now,
    )
    challenge = challenge_stub.model_copy(
        update={
            "code_hash": hash_verification_challenge(
                code=code,
                challenge_id=str(challenge_stub.challenge_id),
                secret=signing_secret,
            )
        }
    )
    await challenge_repo.invalidate_active_for_subject(
        complaint_id=cleaned_id,
        originating_channel=record.originating_channel,
        channel_user_ref=provided_ref,
        invalidated_at=now,
    )
    await challenge_repo.create(challenge)

    outcome = await notification_service.dispatch_ephemeral_channel_message(
        recipient_channel=notif_channel,
        recipient_user_ref=provided_ref,
        subject=f"TakrarSetu Verification Code ({cleaned_id})",
        body=(
            f"Your single-use verification code for grievance {cleaned_id} is {code}. "
            f"It expires in {settings.citizen_challenge_ttl_seconds // 60} minutes."
        ),
        language=record.language,
        complaint_id=cleaned_id,
        metadata={
            "whatsapp_template_name": SIGN_IN_CODE_TEMPLATE,
            "whatsapp_params": (code,),
        },
    )
    if not outcome.accepted:
        await challenge_repo.invalidate_active_for_subject(
            complaint_id=cleaned_id,
            originating_channel=record.originating_channel,
            channel_user_ref=provided_ref,
            invalidated_at=now,
        )
        raise ServiceUnavailableError(
            "Unable to deliver citizen verification code via configured channel.",
            code="citizen_challenge_delivery_unavailable",
        )
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    await _record_citizen_auth_audit(
        audit_sink,
        complaint_id=cleaned_id,
        channel=record.originating_channel,
        channel_user_ref=provided_ref,
        action="citizen_challenge_issued",
        reason="Single-use citizen verification challenge dispatched via origin channel.",
        timestamp=now,
        challenge_id=str(challenge.challenge_id),
        request_id=req_id,
    )
    return CitizenChallengeResponse(
        challenge_id=challenge.challenge_id,
        complaint_id=cleaned_id,
        originating_channel=record.originating_channel,
        expires_in_seconds=settings.citizen_challenge_ttl_seconds,
        delivery_status="sent",
    )


@router.post("/citizen/session", response_model=AuthTokenResponse)
async def citizen_tracking_login(
    payload: CitizenTrackAuthRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    complaint_repo: Annotated[ComplaintRepository, Depends(get_complaint_repository)],
    challenge_repo: Annotated[
        CitizenChallengeRepository, Depends(get_citizen_challenge_repository)
    ],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> AuthTokenResponse:
    """Verify complaint ownership and single-use OTP, issuing a complaint-scoped token."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    signing_secret = _require_signing_secret(settings)
    cleaned_id, provided_ref, record = await _load_verified_complaint_subject(
        complaint_id=payload.complaint_id,
        originating_channel=payload.originating_channel,
        channel_user_ref=payload.channel_user_ref,
        complaint_repo=complaint_repo,
    )

    now = clock.now_utc()
    challenge = await challenge_repo.get_by_id(payload.challenge_id)
    if (
        challenge is None
        or challenge.complaint_id != cleaned_id
        or challenge.originating_channel != payload.originating_channel
        or not hmac.compare_digest(challenge.channel_user_ref, provided_ref)
        or challenge.consumed_at is not None
        or challenge.invalidated_at is not None
        or now >= challenge.expires_at
        or challenge.attempt_count >= challenge.max_attempts
    ):
        raise AuthenticationError(
            "Verification challenge is invalid, expired, or already used.",
            code="invalid_citizen_challenge",
        )

    if not verify_challenge_hash(
        code=payload.verification_code,
        challenge_id=str(challenge.challenge_id),
        expected_hash=challenge.code_hash,
        secret=signing_secret,
    ):
        updated_chal = await challenge_repo.increment_failed_attempt(
            challenge_id=challenge.challenge_id,
            max_attempts=challenge.max_attempts,
            attempted_at=now,
        )
        await _record_citizen_auth_audit(
            audit_sink,
            complaint_id=cleaned_id,
            channel=record.originating_channel,
            channel_user_ref=provided_ref,
            action="citizen_challenge_failed",
            reason="Citizen verification challenge code mismatch.",
            timestamp=now,
            challenge_id=str(challenge.challenge_id),
            request_id=req_id,
            extra_metadata={"attempt_count": updated_chal.attempt_count},
        )
        raise AuthenticationError(
            "Invalid verification code.",
            code="invalid_citizen_challenge",
        )

    consumed = await challenge_repo.mark_consumed(
        challenge_id=challenge.challenge_id,
        consumed_at=now,
    )
    if consumed is None:
        raise AuthenticationError(
            "Verification challenge has already been redeemed.",
            code="invalid_citizen_challenge",
        )

    scopes = ("complaints:read", "complaints:respond", "notifications:read")
    token = create_signed_token(
        actor_id=record.channel_user_ref,
        role=Role.STUDENT,
        signing_secret=signing_secret,
        issuer=settings.auth_issuer,
        ttl_seconds=settings.auth_token_ttl_seconds,
        now=now,
        is_confidential_masked=True,
        scopes=scopes,
        channel=record.originating_channel.value,
        channel_user_ref=record.channel_user_ref,
        scoped_complaint_id=cleaned_id,
    )
    await _record_citizen_auth_audit(
        audit_sink,
        complaint_id=cleaned_id,
        channel=record.originating_channel,
        channel_user_ref=provided_ref,
        action="citizen_session_verified",
        reason="Citizen verification challenge redeemed for scoped tracking session.",
        timestamp=now,
        challenge_id=str(challenge.challenge_id),
        request_id=req_id,
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in=settings.auth_token_ttl_seconds,
        actor_id=record.channel_user_ref,
        role=Role.STUDENT,
        department_code=None,
        scopes=list(scopes),
    )
