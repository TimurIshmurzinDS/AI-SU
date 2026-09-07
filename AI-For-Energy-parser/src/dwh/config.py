from __future__ import annotations

import os
from dataclasses import dataclass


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

        return cls(
            database_url=os.getenv(
                "DWH_DATABASE_URL",
                DEFAULT_DATABASE_URL,
            ),
            application_name=os.getenv(
                "DWH_APPLICATION_NAME",
                "hydro-data-platform",
            ),
            connect_timeout=timeout,
        )
