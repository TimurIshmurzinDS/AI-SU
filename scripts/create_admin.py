"""Create or promote a local platform administrator without exposing a password."""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select

from backend.auth.models import User
from backend.auth.security import hash_password
from backend.database.db import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="Platform Administrator")
    args = parser.parse_args()

    email = args.email.strip().lower()
    if not email or "@" not in email:
        raise SystemExit("A valid administrator email is required.")

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            password = getpass.getpass("New administrator password: ")
            confirmation = getpass.getpass("Repeat password: ")
            if password != confirmation:
                raise SystemExit("Passwords do not match.")
            if len(password) < 12:
                raise SystemExit("Use at least 12 characters.")
            user = User(
                email=email,
                full_name=args.name.strip() or "Platform Administrator",
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
            db.add(user)
            action = "created"
        else:
            user.role = "admin"
            user.is_active = True
            db.add(user)
            action = "promoted"
        db.commit()

    print(f"Administrator {action}: {email}")


if __name__ == "__main__":
    main()
