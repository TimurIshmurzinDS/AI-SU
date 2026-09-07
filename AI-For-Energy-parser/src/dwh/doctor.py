from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlparse

from src.dwh.config import DWHConfig
from src.dwh.db import connect


@dataclass
class DWHDoctorResult:
    ready: bool
    database_url_safe: str
    server_version: str | None = None
    database_name: str | None = None
    warnings: list[str] = field(
        default_factory=list
    )


def safe_database_url(
    value: str,
) -> str:
    parsed = urlparse(value)

    if not parsed.scheme:
        return value

    host = parsed.hostname or ""
    port = (
        f":{parsed.port}"
        if parsed.port
        else ""
    )
    path = parsed.path or ""

    return (
        f"{parsed.scheme}://***:***@"
        f"{host}{port}{path}"
    )


class DWHDoctor:
    def run(
        self,
        config: DWHConfig | None = None,
    ) -> DWHDoctorResult:
        config = (
            config
            or DWHConfig.from_env()
        )

        warnings = []

        try:
            with connect(config) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT version(), current_database()"
                    )
                    row = cur.fetchone()

                return DWHDoctorResult(
                    ready=True,
                    database_url_safe=(
                        safe_database_url(
                            config.database_url
                        )
                    ),
                    server_version=(
                        row[0]
                        if row
                        else None
                    ),
                    database_name=(
                        row[1]
                        if row
                        else None
                    ),
                    warnings=warnings,
                )

        except Exception as exc:
            warnings.append(
                str(exc)
            )

            return DWHDoctorResult(
                ready=False,
                database_url_safe=(
                    safe_database_url(
                        config.database_url
                    )
                ),
                warnings=warnings,
            )
