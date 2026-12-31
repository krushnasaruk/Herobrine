"""Signed staff sessions for tests that do not check the sign-in itself."""

from __future__ import annotations

from app.core.config import Settings
from app.core.security import create_signed_token
from app.models.enums import Role

_STAFF = {
    Role.OFFICER: ("OFF", ("complaints:read", "complaints:triage", "complaints:manage")),
    Role.SUPERVISOR: (
        "SUP",
        ("complaints:read", "complaints:manage", "supervisor:review", "analytics:read", "ops:read"),
    ),
}


def staff_token(settings: Settings, role: Role, department: str | None = None) -> str:
    """Sign in an officer or supervisor of one department, or of all of them."""
    prefix, scopes = _STAFF[role]
    assert settings.auth_signing_secret is not None
    return create_signed_token(
        actor_id=f"{prefix}-{department.upper()}-01" if department else f"{prefix}-001",
        role=role,
        signing_secret=settings.auth_signing_secret.get_secret_value(),
        issuer=settings.auth_issuer,
        department_code=department,
        scopes=scopes,
    )
