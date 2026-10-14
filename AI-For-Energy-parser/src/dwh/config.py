from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[3]
# Parser CLI commands are commonly launched from AI-For-Energy-parser/. Load
# the shared deployment contract without overriding explicit process settings.
load_dotenv(PROJECT_ROOT / ".env", override=False)


DEFAULT_DATABASE_URL = (
    "postgresql://hydro:hydro@localhost:5433/hydro_dwh"
)


@dataclass(frozen=True)
class DWHConfig:
    database_url: str
    application_name: str = "hydro-data-platform"
    connect_timeout: int = 5

    @classmethod
    def from_env(cls):
        timeout_raw = os.getenv(
            "DWH_CONNECT_TIMEOUT",
            "5",
        )

        try:
            timeout = max(
                1,
                int(timeout_raw),
            )
        except ValueError:
            timeout = 5

        database_url = os.getenv(
                "DWH_DATABASE_URL",
                DEFAULT_DATABASE_URL,
            )
        # psycopg.connect consumes a PostgreSQL DSN, while the shared .env uses
        # SQLAlchemy's explicit driver scheme.
        database_url = database_url.replace(
            "postgresql+psycopg://", "postgresql://", 1
        )

        return cls(
            database_url=database_url,
            application_name=os.getenv(
                "DWH_APPLICATION_NAME",
                "hydro-data-platform",
            ),
            connect_timeout=timeout,
        )
