"""Authentication session endpoints issuing short-lived HS256 JWTs when configured."""

from __future__ import annotations

import asyncio
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.api.dependencies import (
    get_app_settings,
    get_audit_sink,
    get_citizen_challenge_repository,
    get_clock,
    get_complaint_repository,
    get_container,
    get_master_data_repository,
    get_notification_service,
)
from app.api.v1.citizen_community import get_community_repository
from app.channels.whatsapp.templates import SIGN_IN_CODE_TEMPLATE
from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.core.logging import request_id_var
from app.core.security import (
    COMMUNITY_SCOPE,
    create_signed_token,
    hash_password,
    hash_verification_challenge,
    mask_identifier,
    verify_challenge_hash,
    verify_password,
)
from app.infrastructure.postgres_community_repository import PostgresCommunityRepository
from app.interfaces.audit import AuditSink
from app.interfaces.clock import Clock
from app.interfaces.complaint import ComplaintRepository
from app.interfaces.master_data import MasterDataRepository
from app.interfaces.phase8 import CitizenChallengeRepository
from app.models.audit import AuditEntry
from app.models.complaint import ComplaintRecord
from app.models.enums import (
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
from app.schemas.community import CitizenLoginRequest, CitizenRegisterRequest
from app.schemas.phase8 import (
    AuthTokenResponse,
    CitizenChallengeRequest,
    CitizenChallengeResponse,
    CitizenTrackAuthRequest,
    DevLoginRequest,
    GoogleLoginRequest,
    PrototypeContextRequest,
    SignInDepartment,
    SignInOptionsResponse,
    StaffLoginRequest,
)
from app.services.google_identity import GoogleIdentityVerifier

router = APIRouter(prefix="/auth", tags=["auth"])

_StaffRole = Role | CanonicalRole

# Department accounts: "roads" (D001) and "water" (D002) match the official directory, "hostel" the
# test fixtures. scripts/seed_demo_staff.py gives the first two their talukas.
_DEV_STAFF_DIRECTORY: dict[str, tuple[str, _StaffRole, str | None, tuple[str, ...]]] = {
    "officer": (
        "OFF-001",
        Role.OFFICER,
        None,
        ("complaints:read", "complaints:triage", "complaints:manage"),
    ),
    "officer_roads": (
        "OFF-ROADS-01",
        Role.OFFICER,
        "d001",
        ("complaints:read", "complaints:triage", "complaints:manage"),
    ),
    "officer_water": (
        "OFF-WATER-01",
        Role.OFFICER,
        "d002",
        ("complaints:read", "complaints:triage", "complaints:manage"),
    ),
    "officer_hostel": (
        "OFF-HOSTEL-01",
        Role.OFFICER,
        "hostel",
        ("complaints:read", "complaints:triage", "complaints:manage"),
    ),
    "supervisor": (
        "SUP-001",
        Role.SUPERVISOR,
        None,
        ("complaints:read", "complaints:manage", "supervisor:review", "analytics:read", "ops:read"),
    ),
    "supervisor_roads": (
        "SUP-ROADS-01",
        Role.SUPERVISOR,
        "d001",
        ("complaints:read", "complaints:manage", "supervisor:review", "analytics:read"),
    ),
    "supervisor_water": (
        "SUP-WATER-01",
        Role.SUPERVISOR,
        "d002",
        ("complaints:read", "complaints:manage", "supervisor:review", "analytics:read"),
    ),
    "supervisor_hostel": (
        "SUP-HOSTEL-01",
        Role.SUPERVISOR,
        "hostel",
        ("complaints:read", "complaints:manage", "supervisor:review", "analytics:read"),
    ),
    "admin": (
        "ADM-001",
        Role.ADMIN,
        None,
        ("complaints:read", "complaints:manage", "admin:all", "ops:read"),
    ),
    # These two act through the assignments that scripts/seed_demo_staff.py writes.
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
    """The post behind a chosen role. Its IDs equal those of scripts/seed_demo_staff.py."""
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
    if signed_role == Role.OFFICER and not code:
        raise AuthenticationError(
            "Select a department for officer context, or use supervisor for all departments.",
            code="department_required_for_officer",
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


def _staff_password_works(settings: Settings) -> bool:
    return bool(
        settings.environment != Environment.PRODUCTION
        and settings.auth_demo_accounts_enabled
        and settings.auth_demo_password is not None
        and settings.auth_demo_password.get_secret_value().strip()
    )


@router.get("/options", response_model=SignInOptionsResponse)
async def sign_in_options(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> SignInOptionsResponse:
    """Tell the sign-in page which ways in work on this server."""
    has_accounts = get_container(request).database_manager is not None
    return SignInOptionsResponse(
        google_client_id=settings.google_client_id if has_accounts else None,
        citizen_password=has_accounts,
        staff_password=_staff_password_works(settings),
        developer=settings.auth_dev_login_enabled,
    )


@router.get("/departments", response_model=list[SignInDepartment])
async def sign_in_departments(
    master_data_repo: Annotated[MasterDataRepository, Depends(get_master_data_repository)],
) -> list[SignInDepartment]:
    """Department names for the staff form. They are public, so no sign-in is needed."""
    found = await master_data_repo.list_departments(active_only=True, limit=200, offset=0)
    return [
        SignInDepartment(department_code=d.department_code, department_name=d.department_name)
        for d in found
    ]


def get_google_verifier(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> GoogleIdentityVerifier:
    """Keep one verifier per app, so Google's public keys are fetched once and reused."""
    if settings.google_client_id is None:
        raise NotFoundError(
            "Google sign-in is not set up on this server.", code="google_sign_in_off"
        )
    verifier = getattr(request.app.state, "google_verifier", None)
    if not isinstance(verifier, GoogleIdentityVerifier):
        verifier = GoogleIdentityVerifier(settings.google_client_id)
        request.app.state.google_verifier = verifier
    return verifier


@router.post("/google", response_model=AuthTokenResponse)
async def google_login(
    payload: GoogleLoginRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    verifier: Annotated[GoogleIdentityVerifier, Depends(get_google_verifier)],
    repo: Annotated[PostgresCommunityRepository, Depends(get_community_repository)],
    master_data_repo: Annotated[MasterDataRepository, Depends(get_master_data_repository)],
    audit_sink: Annotated[AuditSink, Depends(get_audit_sink)],
) -> AuthTokenResponse:
    """Sign in with Google. Listed staff get their role; everyone else is a citizen.

    The staff form names a role. It must be the listed one, and an address that is not listed is
    refused there instead of becoming a citizen account by mistake.
    """
    signing_secret = _require_signing_secret(settings)
    now = clock.now_utc()
    identity = await verifier.verify(payload.credential, now=now)
    staff = (
        settings.google_staff_accounts.get(identity.email)
        if identity.email is not None and identity.email_trusted
        else None
    )
    if staff is None and payload.role is not None:
        raise AuthorizationError(
            "This Google account is not a staff account. Citizens sign in under Citizen.",
            code="not_staff",
        )
    if staff is not None:
        if staff.role == "all":
            account = await _staff_post(
                payload.role or "admin", payload.department_code, master_data_repo
            )
        elif payload.role not in {None, staff.role}:
            raise AuthorizationError(
                "Your account does not have this role. Choose the role you were given.",
                code="role_not_allowed",
            )
        else:
            _, role, _, scopes = _DEV_STAFF_DIRECTORY[staff.role]
            account = (staff.actor_id, role, staff.department_code, scopes)
        await audit_sink.record(
            AuditEntry(
                actor_type=ActorType.USER,
                actor_id=staff.actor_id,
                action="staff_signed_in_with_google",
                reason="A listed staff member signed in with Google.",
                request_id=request_id_var.get(),
                metadata={
                    "role": account[1].value,
                    "department_code": account[2] or "all",
                    "acts_as": account[0],
                },
                timestamp=now,
            )
        )
        return _staff_session(
            account,
            signing_secret=signing_secret,
            settings=settings,
            clock=clock,
        )
    account_id = await repo.google_account(identity.sub)
    if account_id is None:
        raise AuthenticationError("This account is disabled.", code="account_disabled")
    return _app_session(account_id, settings=settings, clock=clock)


@router.post("/login", response_model=AuthTokenResponse)
async def staff_login(
    payload: StaffLoginRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    master_data_repo: Annotated[MasterDataRepository, Depends(get_master_data_repository)],
) -> AuthTokenResponse:
    """Authenticate configured development staff accounts cleanly (strictly disabled in prod)."""
    _ = request
    signing_secret = _require_signing_secret(settings)
    if settings.environment == Environment.PRODUCTION or not settings.auth_demo_accounts_enabled:
        raise AuthenticationError(
            "Interactive credential login is disabled in this environment; "
            "supply an SSO bearer token.",
            code="interactive_login_disabled",
        )
    if (
        settings.auth_demo_password is None
        or not settings.auth_demo_password.get_secret_value().strip()
    ):
        raise ServiceUnavailableError(
            "Development login password is not configured.",
            code="auth_demo_password_missing",
        )

    expected_pw = settings.auth_demo_password.get_secret_value()
    username_key = payload.username.strip().lower()
    account = _DEV_STAFF_DIRECTORY.get(username_key)
    pw_ok = hmac.compare_digest(payload.password, expected_pw)
    if account is None or not pw_ok:
        raise AuthenticationError("Invalid credentials.", code="invalid_credentials")
    if payload.department_code and username_key in {"officer", "supervisor"}:
        account = await _staff_post(username_key, payload.department_code, master_data_repo)

    return _staff_session(account, signing_secret=signing_secret, settings=settings, clock=clock)


@router.post("/dev-login", response_model=AuthTokenResponse)
async def dev_login(
    payload: DevLoginRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> AuthTokenResponse:
    """Sign a developer in as a role without a password. Settings allow it only in development."""
    if not settings.auth_dev_login_enabled:
        raise NotFoundError(
            "Developer sign-in is off. Set AUTH_DEV_LOGIN_ENABLED=true in backend/.env.",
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

# Checked when the number is unknown or locked, so the answer takes as long as a wrong password.
_UNKNOWN_ACCOUNT_HASH = hash_password(secrets.token_hex(16))


def _app_session(account_id: UUID, *, settings: Settings, clock: Clock) -> AuthTokenResponse:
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
        ),
        expires_in=settings.citizen_session_ttl_seconds,
        actor_id=actor_id,
        role=Role.STUDENT,
        scopes=list(_APP_SCOPES),
    )


@router.post(
    "/citizen/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED
)
async def register_citizen(
    payload: CitizenRegisterRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    repo: Annotated[PostgresCommunityRepository, Depends(get_community_repository)],
) -> AuthTokenResponse:
    """Create a citizen account. Neither a phone number nor an email address is verified yet."""
    _require_signing_secret(settings)
    password_hash = await asyncio.to_thread(hash_password, payload.password)
    account_id = await repo.create_account(
        phone=payload.phone, email=payload.email, password_hash=password_hash
    )
    if account_id is None and payload.email is not None:
        raise ConflictError("This email address already has an account.", code="email_taken")
    if account_id is None:
        raise ConflictError("This phone number already has an account.", code="phone_taken")
    return _app_session(account_id, settings=settings, clock=clock)


@router.post("/citizen/login", response_model=AuthTokenResponse)
async def login_citizen(
    payload: CitizenLoginRequest,
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
    repo: Annotated[PostgresCommunityRepository, Depends(get_community_repository)],
) -> AuthTokenResponse:
    """Sign in to a citizen account. Five wrong tries lock it for 15 minutes."""
    _require_signing_secret(settings)
    account = await repo.begin_login(phone=payload.phone, email=payload.email, now=clock.now_utc())
    account_id, password_hash = account or (None, _UNKNOWN_ACCOUNT_HASH)
    matches = await asyncio.to_thread(verify_password, payload.password, password_hash)
    if account_id is None or not matches:
        raise AuthenticationError(
            f"Wrong {'email address' if payload.email else 'phone number'} or password. "
            "After 5 wrong tries, wait 15 minutes.",
            code="invalid_credentials",
        )
    await repo.finish_login(account_id)
    return _app_session(account_id, settings=settings, clock=clock)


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
