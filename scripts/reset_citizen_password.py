"""Set a new password for an app account whose owner forgot it, and unlock the account.

Check who is asking first: phone numbers are not verified when an account is created.

Run from the backend directory so that backend/.env is loaded:
    python ../scripts/reset_citizen_password.py 9876543210
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))

from pydantic import ValidationError  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database.engine import DatabaseManager  # noqa: E402
from app.infrastructure.postgres_community_repository import (  # noqa: E402
    PostgresCommunityRepository,
)
from app.schemas.community import CitizenRegisterRequest  # noqa: E402


async def reset(account: CitizenRegisterRequest) -> bool:
    """Save the new password. Returns False when the number has no account."""
    db = DatabaseManager(Settings())
    db.initialize()
    try:
        return await PostgresCommunityRepository(db).set_password(
            phone=account.phone, password_hash=hash_password(account.password)
        )
    finally:
        await db.dispose()


def main() -> int:
    """Ask for the password without showing it, then save it."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phone")
    phone = parser.parse_args().phone
    try:
        account = CitizenRegisterRequest(phone=phone, password=getpass.getpass("New password: "))
    except ValidationError as exc:
        print("; ".join(str(error["msg"]) for error in exc.errors()), file=sys.stderr)
        return 1
    if not asyncio.run(reset(account)):
        print("No account has this phone number.", file=sys.stderr)
        return 1
    print("Password changed. The account is unlocked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
