"""Firebase answers become our errors, and a staff address that a stranger took is freed."""

from __future__ import annotations

import json
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from firebase_admin import auth
from firebase_admin.exceptions import InvalidArgumentError, UnavailableError

from app.core.errors import AppError
from app.services.firebase_identity import FirebaseIdentity, staff_username

ADDRESS = "asha.patil@staff.takrarsetu.invalid"


@pytest.fixture(scope="module")
def firebase() -> FirebaseIdentity:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return FirebaseIdentity(
        json.dumps(
            {
                "type": "service_account",
                "project_id": "made-up",
                "private_key": pem.decode(),
                "client_email": "made-up@made-up.iam.gserviceaccount.com",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        )
    )


def test_only_the_prefix_that_we_choose_makes_staff() -> None:
    assert staff_username("staff:asha.patil") == "asha.patil"
    assert staff_username("vVd0nT2PobcQgjUTXseDNlzg8iz2") is None


@pytest.mark.parametrize(
    ("raised", "status", "code"),
    [
        (ValueError("empty"), 401, "invalid_sign_in"),
        (auth.InvalidIdTokenError("bad"), 401, "invalid_sign_in"),
        (auth.RevokedIdTokenError("old password"), 401, "invalid_sign_in"),
        (auth.UserDisabledError("off"), 401, "invalid_sign_in"),
        (auth.UserNotFoundError("deleted"), 401, "invalid_sign_in"),
        (auth.CertificateFetchError("offline", None), 503, "sign_in_unreachable"),
        (UnavailableError("offline"), 503, "sign_in_unreachable"),
    ],
)
async def test_refused_tokens(
    firebase: FirebaseIdentity,
    monkeypatch: pytest.MonkeyPatch,
    raised: Exception,
    status: int,
    code: str,
) -> None:
    def verify(*_: Any, check_revoked: bool, **__: Any) -> Any:
        assert check_revoked
        raise raised

    monkeypatch.setattr(auth, "verify_id_token", verify)
    with pytest.raises(AppError) as caught:
        await firebase.user_id("x" * 30)
    assert (caught.value.status_code, caught.value.code) == (status, code)


async def test_a_token_that_is_not_signed_by_google(firebase: FirebaseIdentity) -> None:
    with pytest.raises(AppError) as caught:
        await firebase.user_id("not-a-token-at-all-000")
    assert caught.value.code == "invalid_sign_in"


async def test_staff_password_frees_a_taken_address(
    firebase: FirebaseIdentity, monkeypatch: pytest.MonkeyPatch
) -> None:
    users = {"stranger": ADDRESS}

    def update(uid: str, *, email: str, **_: Any) -> None:
        if uid not in users:
            raise auth.UserNotFoundError("none")

    def create(*, uid: str, email: str, **_: Any) -> None:
        if email in users.values():
            raise auth.EmailAlreadyExistsError("taken", None, None)
        users[uid] = email

    class Holder:
        uid = "stranger"

    monkeypatch.setattr(auth, "update_user", update)
    monkeypatch.setattr(auth, "create_user", create)
    monkeypatch.setattr(auth, "get_user_by_email", lambda email, app: Holder)
    monkeypatch.setattr(auth, "delete_user", lambda uid, app: users.pop(uid))
    await firebase.set_staff_password("asha.patil", "synthetic-pass")
    assert users == {"staff:asha.patil": ADDRESS}

    def weak(*_: Any, **__: Any) -> None:
        raise InvalidArgumentError("weak")

    monkeypatch.setattr(auth, "update_user", weak)
    with pytest.raises(AppError) as caught:
        await firebase.set_staff_password("asha.patil", "synthetic-pass")
    assert (caught.value.status_code, caught.value.code) == (422, "password_not_accepted")
