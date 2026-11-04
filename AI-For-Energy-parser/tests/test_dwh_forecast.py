from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.forecast.models import ForecastArtifact, ForecastRunManifest


class RecordingCursor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=None) -> None:
        self.calls.append((sql, params))


class RecordingConnection:
    def __init__(self) -> None:
        self.cursor_instance = RecordingCursor()
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self.cursor_instance

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def _manifest(status: str = "partial") -> ForecastRunManifest:
    run_time = datetime(2026, 10, 20, tzinfo=UTC)
    return ForecastRunManifest(
        run_id="gfs-20261020T00Z",
        model_id="gfs",
        run_time=run_time,
        discovered_at=run_time + timedelta(hours=4),
        status=status,  # type: ignore[arg-type]
        lead_hours=(0, 1, 3),
        variable_ids=("air_temperature_2m", "wind_10m"),
        gaps=(2,),
        source_url="https://nomads.ncep.noaa.gov/pub/data/nccf/com/gfs/prod/",
    )


def test_forecast_schema_is_additive_and_retains_latest_complete_run() -> None:
    root = Path(__file__).resolve().parents[1]
    schema = (root / "src" / "dwh" / "schema.py").read_text(encoding="utf-8")

    for table in (
        "dim_forecast_model",
        "dim_forecast_variable",
        "fact_forecast_run",
        "fact_forecast_artifact",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in schema
    assert "vw_forecast_run_capabilities" in schema
    assert "vw_latest_forecast_runs" in schema
    assert "status = 'complete'" in schema
    assert "lead_hours INTEGER[]" in schema
    assert "UNIQUE(run_id, variable_id, level, valid_time, processing_profile)" in schema


def test_manifest_upsert_is_idempotent_and_preserves_exact_leads(monkeypatch) -> None:
    from src.dwh.forecast import upsert_forecast_manifest

    connections: list[RecordingConnection] = []

    @contextmanager
    def fake_connect(_config):
        connection = RecordingConnection()
        connections.append(connection)
        yield connection

    monkeypatch.setattr("src.dwh.forecast.connect", fake_connect)

    first = upsert_forecast_manifest(_manifest(), config=object())
    second = upsert_forecast_manifest(_manifest(), config=object())

    assert first == second == {"models": 1, "variables": 2, "runs": 1, "lead_hours": 3}
    assert [connection.commits for connection in connections] == [1, 1]
    sql = "\n".join(call[0] for call in connections[0].cursor_instance.calls)
    assert "ON CONFLICT" in sql
    model_call = next(call for call in connections[0].cursor_instance.calls if "dim_forecast_model" in call[0])
    assert model_call[1][4] == [0, 6, 12, 18]
    variable_calls = [call for call in connections[0].cursor_instance.calls if "dim_forecast_variable" in call[0]]
    assert variable_calls
    assert all(isinstance(call[1][5], list) for call in variable_calls)
    run_call = next(call for call in connections[0].cursor_instance.calls if "fact_forecast_run" in call[0])
    assert [0, 1, 3] in run_call[1]
    assert ["air_temperature_2m", "wind_10m"] in run_call[1]
    assert [2] in run_call[1]
    assert "partial" in run_call[1]


def test_manifest_rejects_duplicate_or_unsorted_leads(monkeypatch) -> None:
    from src.dwh.forecast import upsert_forecast_manifest

    manifest = _manifest()
    invalid = replace(manifest, lead_hours=(0, 3, 3))
    with pytest.raises(ValueError, match="strictly increasing"):
        upsert_forecast_manifest(invalid, config=object())


def test_artifact_publication_enforces_store_root_and_provenance(tmp_path, monkeypatch) -> None:
    from src.dwh.forecast import publish_forecast_artifact

    store = tmp_path / "forecast"
    artifact_path = store / "gfs" / "temperature.tif"
    artifact_path.parent.mkdir(parents=True)
    artifact_path.write_bytes(b"forecast")
    artifact = ForecastArtifact(
        artifact_id="artifact-gfs-temperature",
        asset_id="asset-gfs-temperature",
        run_id="gfs-20261020T00Z",
        model_id="gfs",
        variable_id="air_temperature_2m",
        valid_time=datetime(2026, 10, 20, tzinfo=UTC),
        uri=str(artifact_path),
        sha256="1" * 64,
        format="cog",
        processing_profile="scalar-cog-v1",
        units="degC",
        level="2_m_above_ground",
        source_url="https://nomads.ncep.noaa.gov/gfs.grib2",
        source_units="K",
        extent=(44.0, 40.0, 88.0, 56.0),
        statistics=(("minimum", -21.5), ("maximum", 18.25)),
        metadata=(("provider", "NOAA NOMADS"),),
    )
    connection = RecordingConnection()

    @contextmanager
    def fake_connect(_config):
        yield connection

    monkeypatch.setattr("src.dwh.forecast.connect", fake_connect)
    config = SimpleNamespace(forecast_store_root=store)

    assert publish_forecast_artifact(artifact, config=config) == artifact.artifact_id
    assert connection.commits == 1
    params = connection.cursor_instance.calls[-1][1]
    assert artifact.sha256 in params
    assert artifact.source_units in params
    assert artifact.source_url in params
    assert json.loads(params[-3]) == [44.0, 40.0, 88.0, 56.0]
    assert json.loads(params[-2]) == {"minimum": -21.5, "maximum": 18.25}
    assert json.loads(params[-1]) == {"provider": "NOAA NOMADS"}

    outside = replace(artifact, uri=str(tmp_path / "outside.tif"))
    with pytest.raises(ValueError, match="forecast store"):
        publish_forecast_artifact(outside, config=config)
