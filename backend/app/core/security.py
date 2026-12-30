"""Security, PII masking, redaction, and role-based authorization helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.core.errors import AuthenticationError, AuthorizationError
from app.models.enums import CanonicalRole, Role, normalize_role

REDACTED_VALUE = "[REDACTED]"
# Held only by app accounts; unlike other citizen sessions they have a row in citizen_accounts.
COMMUNITY_SCOPE = "community:member"

DEFAULT_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "set_cookie",
        "set-cookie",
        "database_url",
        "dsn",
        "phone",
        "phone_number",
        "mobile",
        "email",
        "user_email",
        "citizen_phone",
        "student_name",
        "full_name",
        "national_id",
        "aadhaar",
        "telegram_bot_token",
        "telegram_webhook_secret",
        "auth_signing_secret",
        "auth_demo_password",
        "whatsapp_access_token",
        "whatsapp_app_secret",
        "whatsapp_verify_token",
        "x-telegram-bot-api-secret-token",
        "x-hub-signature-256",
        "verification_code",
        "challenge_code",
        "otp",
        "code_hash",
        "otp_hash",
        "challenge_hash",
    }
)

_SENSITIVE_KEY_SUFFIXES: tuple[str, ...] = (
    "_secret",
    "_password",
    "_passwd",
    "_api_key",
    "_apikey",
    "_token",
    "_dsn",
    "_email",
    "_phone",
)


def _is_sensitive_key(normalized_key: str) -> bool:
    if normalized_key in DEFAULT_SENSITIVE_KEYS:
        return True
    return normalized_key.endswith(_SENSITIVE_KEY_SUFFIXES)


class ActorContext(BaseModel):
    """Authenticated caller identity and RBAC role context."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    actor_id: str
    role: Role | CanonicalRole
    is_confidential_masked: bool = False
    scopes: tuple[str, ...] = ()
    department_code: str | None = None
    channel: str | None = None
    channel_user_ref: str | None = None
    scoped_complaint_id: str | None = None
    designation: str | None = None
    office_code: str | None = None
    jurisdiction_code: str | None = None

    @property
    def canonical_role(self) -> CanonicalRole | None:
        """Return the normalized canonical human role, or None for non-human actors."""
        try:
            return normalize_role(self.role)
        except ValueError:
            return None


def ensure_actor_authorized(
    actor: ActorContext | None,
    allowed_roles: Collection[Role | CanonicalRole],
) -> ActorContext:
    """Enforce fail-closed authentication and role-based authorization."""
    if actor is None:
        raise AuthenticationError()
    if actor.role not in allowed_roles:
        raise AuthorizationError()
    return actor


_EMAIL_IN_TEXT = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+")
_LONG_NUMBER_IN_TEXT = re.compile(r"(?<!\w)\+?\d(?:[\s-]?\d){7,}(?!\w)")


def mask_email(email: str) -> str:
    """Mask the local part of an email address while preserving domain context."""
    stripped = email.strip()
    if "@" not in stripped:
        return mask_identifier(stripped, visible_tail=2)
    local, domain = stripped.split("@", 1)
    if not local:
        return f"*@{domain}"
    if len(local) == 1:
        return f"*@{domain}"
    return f"{local[0]}***@{domain}"


def mask_phone(phone: str) -> str:
    """Mask phone digits while keeping at most the trailing 4 digits."""
    stripped = phone.strip()
    if not stripped:
        return ""
    digits_only = [ch for ch in stripped if ch.isdigit()]
    if len(digits_only) <= 4:
        return "*" * len(stripped)
    visible_digits = "".join(digits_only[-4:])
    prefix = "+" if stripped.startswith("+") else ""
    masked_len = max(len(digits_only) - 4, 4)
    return f"{prefix}{'*' * masked_len}{visible_digits}"


# Ten or more digits in any script, also when split by spaces, dots, dashes or joiners.
_LONG_NUMBER = re.compile(r"\+?\d(?:[\s().,/_\-\u2010-\u2015\u200b-\u200d]{0,4}\d){9,}")
_EMAIL_OR_UPI = re.compile(r"[^\s@]+@[^\s@]+")


def mask_public_text(value: str) -> str:
    """Hide phone, Aadhaar and account numbers, emails and UPI IDs in text neighbours will read."""
    return _LONG_NUMBER.sub("[number hidden]", _EMAIL_OR_UPI.sub("[contact hidden]", value))


def redact_contact_details(text: str) -> str:
    """Remove e-mail addresses and phone or ID numbers from free text, in any script."""
    without_email = _EMAIL_IN_TEXT.sub("[contact removed]", text)
    return _LONG_NUMBER_IN_TEXT.sub("[number removed]", without_email)


def mask_identifier(value: str, *, visible_tail: int = 4) -> str:
    """Mask arbitrary identifiers (student IDs, external IDs, tokens)."""
    stripped = value.strip()
    if not stripped:
        return ""
    if visible_tail <= 0 or len(stripped) <= visible_tail:
        return "*" * len(stripped)
    masked_prefix = "*" * (len(stripped) - visible_tail)
    return f"{masked_prefix}{stripped[-visible_tail:]}"


def _redact_item(value: Any, sensitive_keys: frozenset[str]) -> Any:
    if isinstance(value, Mapping):
        return redact_sensitive_fields(value, sensitive_keys=sensitive_keys)
    if isinstance(value, list):
        return [_redact_item(item, sensitive_keys) for item in value]
    if isinstance(value, tuple):
        return [_redact_item(item, sensitive_keys) for item in value]
    return value


def redact_sensitive_fields(
    payload: Mapping[str, Any],
    *,
    sensitive_keys: frozenset[str] = DEFAULT_SENSITIVE_KEYS,
) -> dict[str, Any]:
    """Return a deep-copied dict with sensitive keys recursively redacted."""
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        normalized = str(key).strip().lower()
        if (sensitive_keys is DEFAULT_SENSITIVE_KEYS and _is_sensitive_key(normalized)) or (
            normalized in sensitive_keys
        ):
            redacted[str(key)] = REDACTED_VALUE
        else:
            redacted[str(key)] = _redact_item(value, sensitive_keys)
    return redacted


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode(f"{segment}{padding}".encode("ascii"))


def create_signed_token(
    *,
    actor_id: str,
    role: Role | CanonicalRole,
    signing_secret: str,
    issuer: str = "hackfusion-api",
    ttl_seconds: int = 3600,
    now: datetime | None = None,
    is_confidential_masked: bool = False,
    scopes: tuple[str, ...] = (),
    department_code: str | None = None,
    channel: str | None = None,
    channel_user_ref: str | None = None,
    scoped_complaint_id: str | None = None,
) -> str:
    """Mint an HS256 JWT bearing minimal RBAC claims without sensitive PII."""
    issued_at = (now or datetime.now(UTC)).astimezone(UTC)
    iat_ts = int(issued_at.timestamp())
    exp_ts = iat_ts + max(int(ttl_seconds), 60)
    header = {"alg": "HS256", "typ": "JWT"}
    claims: dict[str, Any] = {
        "jti": secrets.token_hex(12),
        "sub": actor_id.strip(),
        "role": role.value,
        "iss": issuer,
        "iat": iat_ts,
        "exp": exp_ts,
        "is_confidential_masked": bool(is_confidential_masked),
        "scopes": list(scopes),
    }
    if department_code:
        claims["department_code"] = department_code.strip().lower()
    if channel:
        claims["channel"] = channel.strip().lower()
    if channel_user_ref:
        claims["channel_user_ref"] = channel_user_ref.strip()
    if scoped_complaint_id:
        claims["complaint_id"] = scoped_complaint_id.strip().upper()

    header_seg = _b64url_encode(
        json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    payload_seg = _b64url_encode(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{header_seg}.{payload_seg}".encode("ascii")
    sig = hmac.new(signing_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_seg}.{payload_seg}.{_b64url_encode(sig)}"


def _reject_json_constant(val: str) -> Any:
    raise ValueError(f"Invalid JSON numeric constant '{val}' in JWT.")


def verify_signed_token(
    token: str,
    *,
    signing_secret: str,
    expected_issuer: str | None = None,
    now: datetime | None = None,
) -> ActorContext | None:
    """Validate an HS256 JWT token and extract ActorContext, returning None on failure."""
    if not signing_secret or not signing_secret.strip():
        return None
    stripped = token.strip()
    parts = stripped.split(".")
    if len(parts) != 3 or not all(parts):
        return None
    header_seg, payload_seg, sig_seg = parts
    try:
        header = json.loads(
            _b64url_decode(header_seg).decode("utf-8"),
            parse_constant=_reject_json_constant,
        )
        if (
            not isinstance(header, dict)
            or header.get("alg") != "HS256"
            or header.get("typ") not in (None, "JWT")
        ):
            return None
        signing_input = f"{header_seg}.{payload_seg}".encode("ascii")
        expected_sig = _b64url_encode(
            hmac.new(signing_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig_seg, expected_sig):
            return None

        claims = json.loads(
            _b64url_decode(payload_seg).decode("utf-8"),
            parse_constant=_reject_json_constant,
        )
        if not isinstance(claims, dict):
            return None
        if expected_issuer is not None and claims.get("iss") != expected_issuer:
            return None

        exp_raw = claims.get("exp")
        if isinstance(exp_raw, bool) or not isinstance(exp_raw, int | float):
            return None
        iat_raw = claims.get("iat")
        if iat_raw is not None and (
            isinstance(iat_raw, bool) or not isinstance(iat_raw, int | float)
        ):
            return None
        current_ts = int((now or datetime.now(UTC)).astimezone(UTC).timestamp())
        if current_ts >= int(exp_raw):
            return None

        sub_raw = claims.get("sub")
        role_raw = claims.get("role")
        if not isinstance(sub_raw, str) or not sub_raw.strip():
            return None
        if not isinstance(role_raw, str):
            return None
        normalized_role = role_raw.strip().lower()
        role: Role | CanonicalRole
        try:
            role = Role(normalized_role)
        except ValueError:
            role = CanonicalRole(normalized_role)

        raw_scopes = claims.get("scopes", [])
        scopes = (
            tuple(str(item) for item in raw_scopes if isinstance(item, str) and item.strip())
            if isinstance(raw_scopes, list)
            else ()
        )
        dept_raw = claims.get("department_code")
        dept = (
            str(dept_raw).strip().lower()
            if isinstance(dept_raw, str) and dept_raw.strip()
            else None
        )
        chan_raw = claims.get("channel")
        chan = (
            str(chan_raw).strip().lower()
            if isinstance(chan_raw, str) and chan_raw.strip()
            else None
        )
        cref_raw = claims.get("channel_user_ref")
        cref = str(cref_raw).strip() if isinstance(cref_raw, str) and cref_raw.strip() else None
        comp_raw = claims.get("complaint_id")
        scoped_cid = (
            str(comp_raw).strip().upper()
            if isinstance(comp_raw, str) and comp_raw.strip()
            else None
        )

        return ActorContext(
            actor_id=sub_raw.strip(),
            role=role,
            is_confidential_masked=bool(claims.get("is_confidential_masked", False)),
            scopes=scopes,
            department_code=dept,
            channel=chan,
            channel_user_ref=cref,
            scoped_complaint_id=scoped_cid,
        )
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, OverflowError):
        return None


def hash_verification_challenge(*, code: str, challenge_id: str, secret: str) -> str:
    """Compute a non-reversible salted HMAC-SHA256 digest of a citizen OTP challenge."""
    msg = f"{challenge_id.strip()}:{code.strip()}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify_challenge_hash(
    *,
    code: str,
    challenge_id: str,
    expected_hash: str,
    secret: str,
) -> bool:
    """Constant-time comparison of a citizen OTP challenge against its stored digest."""
    computed = hash_verification_challenge(code=code, challenge_id=challenge_id, secret=secret)
    return hmac.compare_digest(computed, expected_hash.strip().lower())


def has_csv_formula_prefix(value: str) -> bool:
    """Return True when a CSV cell begins with an unsafe spreadsheet formula prefix."""
    if not value:
        return False
    return value.startswith(("=", "+", "@", "\t", "\r")) or (
        value.startswith("-") and not value[1:].isdigit()
    )


def verify_whatsapp_signature(
    *,
    raw_body: bytes,
    signature_header: str | None,
    app_secret: str,
) -> bool:
    """Verify Meta X-Hub-Signature-256 HMAC-SHA256 webhook signature in constant time."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    provided_hex = signature_header.removeprefix("sha256=").strip().lower()
    if len(provided_hex) != 64:
        return False
    expected_hex = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(provided_hex, expected_hex)


def verify_twilio_signature(
    *,
    url: str,
    fields: Sequence[tuple[str, str]],
    signature_header: str | None,
    auth_token: str,
) -> bool:
    """Verify Twilio X-Twilio-Signature: base64 HMAC-SHA1 of the URL plus sorted form fields."""
    if not signature_header:
        return False
    signed = url + "".join(f"{name}{value}" for name, value in sorted(set(fields)))
    digest = hmac.new(auth_token.encode("utf-8"), signed.encode("utf-8"), hashlib.sha1).digest()
    expected = base64.b64encode(digest)
    return hmac.compare_digest(expected, signature_header.strip().encode("utf-8"))


PASSWORD_HASH_ITERATIONS = 600_000


def hash_password(password: str, *, salt_hex: str | None = None) -> str:
    """Derive a salted PBKDF2-HMAC-SHA256 credential hash string."""
    salt = bytes.fromhex(salt_hex) if salt_hex is not None else secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
    )
    return f"pbkdf2_sha256${PASSWORD_HASH_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    parts = encoded_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = parts[3]
    except ValueError:
        return False
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()
    return hmac.compare_digest(derived, expected)
