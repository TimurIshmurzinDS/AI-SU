"""Idempotent application-database schema bootstrap.

Run this explicitly before starting the API.  Keeping DDL out of ``backend.api``
means importing the ASGI application is fast and never mutates the database.
"""
from __future__ import annotations

import argparse
import time

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

# Import every application model so its table is present in Base.metadata.
from backend.auth import models as _auth_models  # noqa: F401
from backend.credentials import models as _credential_models  # noqa: F401
from backend.integrations import models as _integration_models  # noqa: F401
from backend.llm import models as _llm_models  # noqa: F401
from backend.profile import models as _profile_models  # noqa: F401
from backend.settings import models as _settings_models  # noqa: F401
from backend.database.db import Base, apply_safe_migrations, engine


def migrate() -> None:
    """Create missing tables and apply additive, data-preserving migrations."""

    # Serialize schema bootstrap when several service instances start together.
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(41022117)"))
            Base.metadata.create_all(bind=connection)
    else:
        Base.metadata.create_all(bind=engine)
    apply_safe_migrations()


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the AI-Su application database")
    parser.add_argument(
        "--wait-seconds",
        type=int,
        default=60,
        help="How long to wait for PostgreSQL before failing (default: 60)",
    )
    args = parser.parse_args()
    deadline = time.monotonic() + max(args.wait_seconds, 0)
    while True:
        try:
            migrate()
            print("Application database schema is ready.")
            return
        except OperationalError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)


if __name__ == "__main__":
    main()
