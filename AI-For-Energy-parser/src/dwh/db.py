from __future__ import annotations

from contextlib import contextmanager

from src.dwh.config import DWHConfig


def require_psycopg():
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL driver is not installed. Run: "
            "pip install -r requirements-dwh.txt"
        ) from exc

    return psycopg


@contextmanager
def connect(
    config: DWHConfig | None = None,
):
    config = config or DWHConfig.from_env()

    psycopg = require_psycopg()

    connection = psycopg.connect(
        config.database_url,
        autocommit=False,
        application_name=config.application_name,
        connect_timeout=config.connect_timeout,
    )

    try:
        yield connection
    finally:
        connection.close()
