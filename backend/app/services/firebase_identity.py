"""Sign-in through Firebase: who a token belongs to, and the passwords of staff.

The website and the app send a password or a Google sign-in to Firebase themselves, and give us the
ID token they get back. Anyone can register an email address at Firebase, but only this service can
choose a user ID, so the user ID and never the address decides who is staff.
"""

from __future__ import annotations

import asyncio
import json
from uuid import uuid4

import firebase_admin
from firebase_admin import auth, credentials
from firebase_admin.exceptions import FirebaseError, InvalidArgumentError

from app.core.errors import AuthenticationError, ServiceUnavailableError, ValidationAppError

# The website and the app add the same ending to a username. No mail can reach ".invalid".
STAFF_EMAIL_DOMAIN = "staff.takrarsetu.invalid"
_STAFF_PREFIX = "staff:"
_CLOCK_SKEW_SECONDS = 10


def staff_username(uid: str) -> str | None:
    """The username behind a Firebase user ID, or None for a citizen."""
    return uid.removeprefix(_STAFF_PREFIX) if uid.startswith(_STAFF_PREFIX) else None


class FirebaseIdentity:
    """Checks ID tokens and sets staff passwords with the service account of the project."""

    def __init__(self, service_account: str) -> None:
        self._app = firebase_admin.initialize_app(
            credentials.Certificate(json.loads(service_account)),
            {"httpTimeout": 10},
            name=uuid4().hex,
        )

    async def user_id(self, id_token: str) -> str:
        """Return the Firebase user ID, or raise. A password change makes older tokens invalid."""
        try:
            claims = await asyncio.to_thread(
                auth.verify_id_token,
                id_token,
                self._app,
                check_revoked=True,
                clock_skew_seconds=_CLOCK_SKEW_SECONDS,
            )
        except (
            ValueError,
            auth.InvalidIdTokenError,
            auth.UserDisabledError,
            auth.UserNotFoundError,
        ) as exc:
            raise AuthenticationError(
                "This sign-in was not accepted. Please sign in again.", code="invalid_sign_in"
            ) from exc
        except FirebaseError as exc:
            raise _unreachable() from exc
        return str(claims["uid"])

    async def set_staff_password(self, username: str, password: str) -> None:
        """Set the password, and make the Firebase user when it is missing."""
        try:
            await asyncio.to_thread(self._save_staff, username, password)
        except InvalidArgumentError as exc:
            raise ValidationAppError(
                "This password was not accepted. Choose another.", code="password_not_accepted"
            ) from exc
        except FirebaseError as exc:
            raise _unreachable() from exc

    def _save_staff(self, username: str, password: str) -> None:
        uid, email = _STAFF_PREFIX + username, f"{username}@{STAFF_EMAIL_DOMAIN}"
        try:
            self._save(uid, email, password)
        except auth.EmailAlreadyExistsError:
            # Somebody registered this address with the public key of the website.
            holder = auth.get_user_by_email(email, app=self._app)
            auth.delete_user(holder.uid, app=self._app)
            self._save(uid, email, password)

    def _save(self, uid: str, email: str, password: str) -> None:
        try:
            auth.update_user(uid, app=self._app, email=email, password=password)
        except auth.UserNotFoundError:
            auth.create_user(uid=uid, app=self._app, email=email, password=password)


def _unreachable() -> ServiceUnavailableError:
    return ServiceUnavailableError(
        "The sign-in service cannot be reached. Please try again.", code="sign_in_unreachable"
    )
