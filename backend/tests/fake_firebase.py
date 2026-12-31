"""A stand-in for Firebase: the same rules, without the network."""

from __future__ import annotations

from uuid import uuid4

from app.core.errors import AuthenticationError
from app.services.firebase_identity import STAFF_EMAIL_DOMAIN


class FakeFirebase:
    """Keeps users in memory. A password change ends older tokens, like the real service."""

    def __init__(self) -> None:
        self._users: dict[str, tuple[str, str, int]] = {}

    def register(self, email: str, password: str) -> None:
        """What anybody can do with the public key of the website."""
        assert email not in self._users
        self._users[email] = (uuid4().hex, password, 1)

    def token(self, email: str, password: str) -> str:
        """The ID token of a sign-in, or one that no server accepts."""
        uid, known, version = self._users.get(email, ("", "", 0))
        return f"id-token-for-tests|{uid}|{version if password == known else 0}"

    def staff_token(self, username: str, password: str) -> str:
        return self.token(f"{username}@{STAFF_EMAIL_DOMAIN}", password)

    async def user_id(self, id_token: str) -> str:
        _, uid, version = id_token.split("|")
        if (uid, version) not in {(u, str(v)) for u, _, v in self._users.values()}:
            raise AuthenticationError("Not accepted.", code="invalid_sign_in")
        return uid

    async def set_staff_password(self, username: str, password: str) -> None:
        email = f"{username}@{STAFF_EMAIL_DOMAIN}"
        _, _, version = self._users.get(email, ("", "", 0))
        self._users[email] = (f"staff:{username}", password, version + 1)
