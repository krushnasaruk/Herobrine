"""Unit tests for PR 1 canonical role taxonomy and legacy compatibility layer."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime

import pytest

from app.core.errors import AuthenticationError, AuthorizationError
from app.core.security import (
    ActorContext,
    create_signed_token,
    ensure_actor_authorized,
    verify_signed_token,
)
from app.models.enums import (
    CANONICAL_TO_LEGACY_ROLE,
    HUMAN_CANONICAL_ROLES,
    LEGACY_TO_CANONICAL_ROLE,
    CanonicalRole,
    Role,
    normalize_role,
    to_legacy_role_value,
)

_TEST_SECRET = "test-signing-secret-minimum-32-chars-ok"
_TEST_ISSUER = "hackfusion-api"


def _sign_hs256_jwt(claims: dict[str, object], *, secret: str = _TEST_SECRET) -> str:
    """Create a genuinely signed HS256 JWT without altering production code."""

    def _b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    header_seg = _b64(
        json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
    )
    payload_seg = _b64(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{header_seg}.{payload_seg}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_seg}.{payload_seg}.{_b64(sig)}"


def test_canonical_roles_contain_exact_six_human_roles() -> None:
    expected = {
        "citizen",
        "local_officer",
        "local_supervisor",
        "authority_head",
        "collector",
        "system_admin",
    }
    assert {r.value for r in CanonicalRole} == expected
    assert len(HUMAN_CANONICAL_ROLES) == 6
    assert frozenset(CanonicalRole) == HUMAN_CANONICAL_ROLES


@pytest.mark.parametrize(
    ("legacy", "canonical"),
    [
        (Role.STUDENT, CanonicalRole.CITIZEN),
        (Role.OFFICER, CanonicalRole.LOCAL_OFFICER),
        (Role.SUPERVISOR, CanonicalRole.LOCAL_SUPERVISOR),
        (Role.ADMIN, CanonicalRole.SYSTEM_ADMIN),
    ],
)
def test_legacy_to_canonical_mapping(legacy: Role, canonical: CanonicalRole) -> None:
    assert LEGACY_TO_CANONICAL_ROLE[legacy] is canonical
    assert CANONICAL_TO_LEGACY_ROLE[canonical] is legacy
    assert normalize_role(legacy) is canonical
    assert normalize_role(legacy.value) is canonical
    assert normalize_role(f"  {legacy.value.upper()} ") is canonical
    assert to_legacy_role_value(canonical) is legacy
    assert to_legacy_role_value(legacy) is legacy


@pytest.mark.parametrize("canonical", list(CanonicalRole))
def test_canonical_role_normalization_is_idempotent(canonical: CanonicalRole) -> None:
    assert normalize_role(canonical) is canonical
    assert normalize_role(canonical.value) is canonical
    assert normalize_role(f"  {canonical.value.upper()}  ") is canonical


@pytest.mark.parametrize("new_role", [CanonicalRole.AUTHORITY_HEAD, CanonicalRole.COLLECTOR])
def test_new_roles_do_not_map_to_legacy_permissions(new_role: CanonicalRole) -> None:
    assert to_legacy_role_value(new_role) is None
    assert to_legacy_role_value(new_role.value) is None


@pytest.mark.parametrize(
    "invalid",
    ["", "   ", "superadmin", "principal", "warden", "unknown", "ai_system", Role.AI_SYSTEM],
)
def test_normalize_role_rejects_unknown_and_non_human_roles(invalid: object) -> None:
    with pytest.raises(ValueError):
        normalize_role(invalid)  # type: ignore[arg-type]


def test_actor_context_canonical_role_and_optional_metadata() -> None:
    officer = ActorContext(actor_id="OFF-001", role=Role.OFFICER)
    assert officer.canonical_role is CanonicalRole.LOCAL_OFFICER
    assert officer.designation is None
    assert officer.office_code is None
    assert officer.jurisdiction_code is None

    ai_actor = ActorContext(actor_id="ai-triage", role=Role.AI_SYSTEM)
    assert ai_actor.canonical_role is None

    scoped = ActorContext(
        actor_id="OFF-GP-01",
        role=Role.OFFICER,
        designation="Gram Panchayat Officer",
        office_code="GP-NANDED-01",
        jurisdiction_code="TAL-NANDED",
    )
    assert scoped.canonical_role is CanonicalRole.LOCAL_OFFICER
    assert scoped.designation == "Gram Panchayat Officer"
    assert scoped.office_code == "GP-NANDED-01"
    assert scoped.jurisdiction_code == "TAL-NANDED"


@pytest.mark.parametrize("invalid_role", ["superadmin", "unknown_role", ""])
def test_signed_jwt_with_invalid_role_claim_fails_closed(invalid_role: str) -> None:
    now_ts = int(datetime.now(UTC).timestamp())
    token = _sign_hs256_jwt(
        {
            "jti": secrets.token_hex(12),
            "sub": "BAD-001",
            "role": invalid_role,
            "iss": _TEST_ISSUER,
            "iat": now_ts,
            "exp": now_ts + 3600,
            "is_confidential_masked": False,
            "scopes": [],
        }
    )
    assert (
        verify_signed_token(
            token,
            signing_secret=_TEST_SECRET,
            expected_issuer=_TEST_ISSUER,
        )
        is None
    )


@pytest.mark.parametrize("canonical", list(CanonicalRole))
def test_canonical_role_jwts_parse_distinctly_and_cannot_pass_legacy_auth(
    canonical: CanonicalRole,
) -> None:
    token = create_signed_token(
        actor_id=f"USR-{canonical.value}",
        role=canonical,
        signing_secret=_TEST_SECRET,
        issuer=_TEST_ISSUER,
    )
    verified = verify_signed_token(
        token,
        signing_secret=_TEST_SECRET,
        expected_issuer=_TEST_ISSUER,
    )
    assert verified is not None
    assert isinstance(verified.role, CanonicalRole)
    assert verified.role is canonical
    assert verified.canonical_role is canonical

    # Canonical roles must not pass any existing legacy Role allow-list.
    legacy_all = {Role.STUDENT, Role.OFFICER, Role.SUPERVISOR, Role.ADMIN}
    with pytest.raises(AuthorizationError):
        ensure_actor_authorized(verified, legacy_all)


def test_existing_legacy_jwt_and_role_authorization_remain_intact() -> None:
    with pytest.raises(AuthenticationError):
        ensure_actor_authorized(None, {Role.OFFICER, Role.SUPERVISOR})

    citizen = ActorContext(actor_id="demo-citizen-1", role=Role.STUDENT)
    with pytest.raises(AuthorizationError):
        ensure_actor_authorized(citizen, {Role.OFFICER, Role.SUPERVISOR, Role.ADMIN})

    valid_token = create_signed_token(
        actor_id="OFF-001",
        role=Role.OFFICER,
        signing_secret=_TEST_SECRET,
        issuer=_TEST_ISSUER,
    )
    verified = verify_signed_token(
        valid_token,
        signing_secret=_TEST_SECRET,
        expected_issuer=_TEST_ISSUER,
    )
    assert verified is not None
    assert isinstance(verified.role, Role)
    assert verified.role is Role.OFFICER
    assert verified.canonical_role is CanonicalRole.LOCAL_OFFICER
    assert ensure_actor_authorized(verified, {Role.OFFICER, Role.SUPERVISOR}) is verified


def test_dev_login_keeps_the_legacy_role_names() -> None:
    pytest.importorskip(
        "langgraph",
        reason="Login integration test requires the app's AI dependencies.",
    )
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app
    from app.models.enums import Environment

    settings = Settings(
        environment=Environment.DEVELOPMENT,
        persistence_backend="memory",
        auth_signing_secret=_TEST_SECRET,
        auth_dev_login_enabled=True,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        for role in ("officer", "supervisor", "admin"):
            resp = client.post(
                "/api/v1/auth/dev-login",
                json={"role": role},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["role"] == role
            assert normalize_role(body["role"]) in HUMAN_CANONICAL_ROLES

        citizen_resp = client.post("/api/v1/auth/dev-login", json={"role": "student"})
        assert citizen_resp.status_code == 200
        assert citizen_resp.json()["role"] == "student"
        assert normalize_role(citizen_resp.json()["role"]) is CanonicalRole.CITIZEN
