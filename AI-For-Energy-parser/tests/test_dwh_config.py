from __future__ import annotations

from src.dwh.config import DWHConfig


def test_sqlalchemy_psycopg_url_is_normalized_for_direct_psycopg(monkeypatch):
    monkeypatch.setenv(
        "DWH_DATABASE_URL",
        "postgresql+psycopg://hydro:secret@example.test:5433/hydro_dwh",
    )

    config = DWHConfig.from_env()

    assert config.database_url == (
        "postgresql://hydro:secret@example.test:5433/hydro_dwh"
    )
