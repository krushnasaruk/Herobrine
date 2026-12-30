"""Google ID tokens: only a fresh, correctly signed token for this website is accepted."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AuthenticationError, ServiceUnavailableError
from app.services.google_identity import GoogleIdentityVerifier

CLIENT_ID = "test-client.apps.googleusercontent.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class LocalKeys:
    """Stands in for Google's public key list."""

    def get_signing_key_from_jwt(self, _token: str) -> Any:
        return SimpleNamespace(key=KEY.public_key())


class NoNetwork:
    def get_signing_key_from_jwt(self, _token: str) -> Any:
        raise jwt.PyJWKClientConnectionError("offline")


def token(key: Any = KEY, *, age: timedelta = timedelta(0), **changes: Any) -> str:
    issued = datetime.now(UTC) - age
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": "1234567890",
        "email": "Asha@gmail.com",
        "email_verified": True,
        "iat": issued,
        "exp": issued + timedelta(hours=1),
        **changes,
    }
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256")


async def _verify(credential: str, keys: Any = None) -> Any:
    verifier = GoogleIdentityVerifier(CLIENT_ID, keys or LocalKeys())
    return await verifier.verify(credential, now=datetime.now(UTC))


async def test_valid_token() -> None:
    identity = await _verify(token())
    assert (identity.sub, identity.email, identity.email_trusted) == (
        "1234567890",
        "asha@gmail.com",
        True,
    )


@pytest.mark.parametrize(
    "credential",
    [
        token(OTHER_KEY),
        token(aud="another-site.apps.googleusercontent.com"),
        token(iss="https://accounts.example.com"),
        token(age=timedelta(minutes=30)),
        token(age=timedelta(hours=3)),
        token(sub=None),
        jwt.encode({"sub": "1", "aud": CLIENT_ID}, "x" * 32, algorithm="HS256"),
        "not-a-token-at-all-000",
    ],
    ids=["signature", "audience", "issuer", "old", "expired", "no-sub", "algorithm", "garbage"],
)
async def test_refused_tokens(credential: str) -> None:
    with pytest.raises(AuthenticationError):
        await _verify(credential)


async def test_only_addresses_google_vouches_for_can_be_staff() -> None:
    unverified = await _verify(token(email_verified=False))
    assert unverified.email is None and not unverified.email_trusted
    outside = await _verify(token(email="officer@example.org"))
    assert outside.email == "officer@example.org" and not outside.email_trusted
    hosted = await _verify(token(email="officer@example.org", hd="example.org"))
    assert hosted.email_trusted


async def test_google_unreachable_is_not_a_wrong_password() -> None:
    with pytest.raises(ServiceUnavailableError):
        await _verify(token(), NoNetwork())


def test_settings_check_the_client_id_and_staff_list() -> None:
    officer = {"actor_id": "OFF-1", "role": "officer"}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_client_id="GOCSPX-this-is-a-secret")
    with pytest.raises(ValidationError, match="department_code"):
        Settings.model_validate({"google_staff_accounts": {"a@example.org": officer}})
    settings = Settings.model_validate(
        {"google_staff_accounts": {" A@Example.org ": {**officer, "department_code": "d001"}}}
    )
    assert settings.google_staff_accounts["a@example.org"].role == "officer"
    assert Settings(_env_file=None, google_client_id=" ").google_client_id is None
