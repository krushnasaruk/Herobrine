"""Set the password of the system administrator, at Firebase.

SYSTEM_ADMIN_USERNAME and FIREBASE_SERVICE_ACCOUNT must be set first. Run it again to change the
password; the old one stops working at once.

Run from the backend directory so that Backend/.env is loaded:
    python ../Other_Files/scripts/set_admin_password.py
"""

from __future__ import annotations

import asyncio
import getpass
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "Backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "Backend"))

from app.core.config import Settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.services.firebase_identity import FirebaseIdentity  # noqa: E402


def main() -> int:
    """Ask for the password without showing it, then save it."""
    settings = Settings()
    username = settings.system_admin_username
    if username is None or settings.firebase_service_account is None:
        print("Set SYSTEM_ADMIN_USERNAME and FIREBASE_SERVICE_ACCOUNT first.", file=sys.stderr)
        return 1
    password = getpass.getpass(f"New password for {username} (at least 12 characters): ")
    if len(password) < 12:
        print("Use at least 12 characters. Nothing was changed.", file=sys.stderr)
        return 1
    if password != getpass.getpass("The same password again: "):
        print("The two passwords are not the same. Nothing was changed.", file=sys.stderr)
        return 1
    firebase = FirebaseIdentity(settings.firebase_service_account.get_secret_value())
    try:
        asyncio.run(firebase.set_staff_password(username, password))
    except AppError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    print(f"Saved. Sign in on the website, under Staff, as {username}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
