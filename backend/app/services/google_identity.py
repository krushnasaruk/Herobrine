"""Check a Google sign-in and return who it is.

The browser gets a signed ID token from Google and sends it here. Only Google's public keys are
fetched, so no client secret exists.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

import jwt

from app.core.errors import AuthenticationError, ServiceUnavailableError

_KEYS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
# The token is sent right after the click, so an older one was copied from somewhere.
_MAX_AGE = timedelta(minutes=10)
_LEEWAY_SECONDS = 60


class SigningKeys(Protocol):
    """Finds the public key that signed a token."""

    def get_signing_key_from_jwt(self, token: str) -> Any: ...


@dataclass(frozen=True, slots=True)
class GoogleIdentity:
    """The parts of the token this service uses."""

    sub: str
    email: str | None
    # Google vouches for the address: a Gmail account, or an organisation's own domain.
    email_trusted: bool


class GoogleIdentityVerifier:
    """Verifies signature, audience, issuer and age of Google ID tokens."""

    def __init__(self, client_id: str, keys: SigningKeys | None = None) -> None:
        self._client_id = client_id
        self._keys: SigningKeys = keys or jwt.PyJWKClient(_KEYS_URL, timeout=10)

    async def verify(self, credential: str, *, now: datetime) -> GoogleIdentity:
        """Return the identity, or raise when any check fails."""
        try:
            key = await asyncio.to_thread(self._keys.get_signing_key_from_jwt, credential)
        except jwt.PyJWKClientConnectionError as exc:
            raise ServiceUnavailableError(
                "Google sign-in could not be checked. Please try again.",
                code="google_unreachable",
            ) from exc
        except jwt.PyJWTError as exc:
            raise _refused() from exc
        try:
            claims = jwt.decode(
                credential,
                key.key,
                algorithms=["RS256"],
                audience=self._client_id,
                issuer=_ISSUERS,
                leeway=_LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise _refused() from exc
        if now.timestamp() - float(claims["iat"]) > _MAX_AGE.total_seconds():
            raise _refused()
        email = str(claims.get("email") or "").strip().lower() or None
        verified = claims.get("email_verified") is True
        return GoogleIdentity(
            sub=str(claims["sub"]),
            email=email if verified else None,
            email_trusted=verified
            and email is not None
            and (email.endswith("@gmail.com") or bool(claims.get("hd"))),
        )


def _refused() -> AuthenticationError:
    return AuthenticationError(
        "Google sign-in was not accepted. Please try again.", code="invalid_google_credential"
    )
