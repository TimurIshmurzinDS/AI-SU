from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src import cli_forecast
from src.forecast.models import ForecastArtifact, ForecastAsset, ForecastRunManifest


def _run(run_id: str, status: str, hours_ago: int) -> ForecastRunManifest:
    run_time = datetime(2026, 10, 20, 12, tzinfo=UTC) - timedelta(hours=hours_ago)
    return ForecastRunManifest(
        run_id=run_id,
        model_id="gfs",
        run_time=run_time,
        discovered_at=datetime(2026, 10, 20, 12, tzinfo=UTC),
        status=status,  # type: ignore[arg-type]
        lead_hours=(0,),
        variable_ids=("air_temperature_2m",),
        source_url="https://nomads.ncep.noaa.gov/",
    )


class FakeAdapter:
    def __init__(self, payload=b"grid") -> None:
        self.payload = payload
        self.acquired = 0
        self.runs = [
            _run("gfs-new-partial", "partial", 0),
            _run("gfs-previous-complete", "complete", 6),
        ]

    def discover_runs(self, _now):
        return self.runs

    def discover_assets(self, run, variables, bbox):
        assert run.run_id == "gfs-previous-complete"
        assert bbox == cli_forecast.KAZAKHSTAN_BBOX
        return [
            ForecastAsset(
                asset_id="asset-temperature",
                run_id=run.run_id,
                model_id="gfs",
                variable_id=variables[0],
                level="2_m_above_ground",
                lead_hour=0,
                valid_time=run.run_time,
                source_url="https://nomads.ncep.noaa.gov/bounded",
                source_units="K",
            )
        ]

    def acquire(self, _asset, destination):
        self.acquired += 1
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.payload)
        destination.with_name(destination.name + ".sha256").write_text("fixture", encoding="ascii")
        return destination


def _artifact(asset: ForecastAsset, output_root: Path) -> ForecastArtifact:
    path = output_root / "products" / "temperature.tif"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"cog")
    return ForecastArtifact(
        artifact_id="artifact-temperature",
        asset_id=asset.asset_id,
        run_id=asset.run_id,
        model_id=asset.model_id,
        variable_id=asset.variable_id,
        valid_time=asset.valid_time,
        uri=str(path),
        sha256="a" * 64,
        format="cog",
        processing_profile="test-v1",
        units="degC",
        source_url=asset.source_url,
        source_units=asset.source_units,
    )


def test_dry_run_selects_latest_complete_and_never_acquires(tmp_path, monkeypatch):
    adapter = FakeAdapter()
    monkeypatch.setattr(cli_forecast, "_adapter_for", lambda _model: adapter)
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(tmp_path))

    result = cli_forecast.sync_forecast_run("gfs", variables=("air_temperature_2m",))

    assert result["mode"] == "DRY_RUN"
    assert result["run_id"] == "gfs-previous-complete"
    assert result["newer_partial_run_ids"] == ["gfs-new-partial"]
    assert result["asset_count"] == 1
    assert adapter.acquired == 0
    assert list(tmp_path.rglob("*")) == []


def test_model_specific_max_lead_bounds_assets_and_advertised_times(tmp_path, monkeypatch):
    adapter = FakeAdapter()
    selected = adapter.runs[1]
    adapter.runs[1] = ForecastRunManifest(
        run_id=selected.run_id,
        model_id=selected.model_id,
        run_time=selected.run_time,
        discovered_at=selected.discovered_at,
        status=selected.status,
        lead_hours=(0, 6, 12),
        variable_ids=selected.variable_ids,
        source_url=selected.source_url,
    )

    def discover_assets(run, variables, bbox):
        return [
            ForecastAsset(
                asset_id=f"asset-{lead}", run_id=run.run_id, model_id="gfs",
                variable_id=variables[0], level="2_m_above_ground", lead_hour=lead,
                valid_time=run.run_time + timedelta(hours=lead),
                source_url=f"https://example.test/f{lead:03d}", source_units="K",
            )
            for lead in run.lead_hours
        ]

    adapter.discover_assets = discover_assets
    monkeypatch.setattr(cli_forecast, "_adapter_for", lambda _model: adapter)
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(tmp_path))

    result = cli_forecast.sync_forecast_run(
        "gfs", variables=("air_temperature_2m",), max_lead_hour=6,
    )

    assert result["lead_hours"] == [0, 6]
    assert result["asset_count"] == 2
    assert result["max_lead_hour"] == 6


def test_apply_is_restart_safe_and_publishes_manifest_product(tmp_path, monkeypatch):
    adapter = FakeAdapter()
    manifests = []
    artifacts = []
    monkeypatch.setattr(cli_forecast, "_adapter_for", lambda _model: adapter)
    monkeypatch.setattr(cli_forecast, "upsert_forecast_manifest", lambda value: manifests.append(value))
    monkeypatch.setattr(cli_forecast, "publish_forecast_artifact", lambda value: artifacts.append(value))
    monkeypatch.setattr(
        cli_forecast,
        "_process_asset",
        lambda asset, _raw, output_root: _artifact(asset, output_root),
    )
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(tmp_path))

    first = cli_forecast.sync_forecast_run("gfs", variables=("air_temperature_2m",), apply=True)
    second = cli_forecast.sync_forecast_run("gfs", variables=("air_temperature_2m",), apply=True)

    assert first["downloaded"] == 1
    assert second["downloaded"] == 0
    assert second["reused"] == 1
    assert adapter.acquired == 1
    assert len(manifests) == 2
    assert len(artifacts) == 2
    assert not list(tmp_path.rglob("*.part"))


def test_apply_processes_the_exact_deduplicated_provider_file(tmp_path, monkeypatch):
    adapter = FakeAdapter()
    processed_paths = []
    monkeypatch.setattr(cli_forecast, "_adapter_for", lambda _model: adapter)
    monkeypatch.setattr(cli_forecast, "upsert_forecast_manifest", lambda _value: None)
    monkeypatch.setattr(cli_forecast, "publish_forecast_artifact", lambda _value: None)
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(tmp_path))

    def process(asset, raw_path, output_root):
        processed_paths.append(Path(raw_path))
        assert Path(raw_path).is_file()
        return _artifact(asset, output_root)

    monkeypatch.setattr(cli_forecast, "_process_asset", process)

    cli_forecast.sync_forecast_run(
        "gfs", variables=("air_temperature_2m",), apply=True,
    )

    assert processed_paths == [cli_forecast._raw_path(
        tmp_path,
        adapter.discover_assets(
            adapter.runs[1], ("air_temperature_2m",), cli_forecast.KAZAKHSTAN_BBOX,
        )[0],
    )]


def test_same_provider_grib_is_downloaded_once_for_multiple_aifs_fields(tmp_path, monkeypatch):
    adapter = FakeAdapter()
    selected = adapter.runs[1]
    adapter.runs = [ForecastRunManifest(
        run_id="aifs-previous-complete", model_id="aifs",
        run_time=selected.run_time, discovered_at=selected.discovered_at,
        status="complete", lead_hours=(0,),
        variable_ids=("air_temperature_2m", "mean_sea_level_pressure"),
        source_url="https://data.ecmwf.int/forecasts/",
    )]

    def discover_assets(run, variables, bbox):
        return [ForecastAsset(
            asset_id=f"asset-{variable}", run_id=run.run_id, model_id="aifs",
            variable_id=variable, level="surface", lead_hour=0,
            valid_time=run.run_time,
            source_url="https://data.ecmwf.int/forecasts/shared.grib2",
            source_units="1",
        ) for variable in variables]

    adapter.discover_assets = discover_assets
    monkeypatch.setattr(cli_forecast, "_adapter_for", lambda _model: adapter)
    monkeypatch.setattr(cli_forecast, "upsert_forecast_manifest", lambda _value: None)
    monkeypatch.setattr(cli_forecast, "publish_forecast_artifact", lambda _value: None)
    monkeypatch.setattr(
        cli_forecast,
        "_process_asset",
        lambda asset, _raw, output_root: _artifact(asset, output_root),
    )
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(tmp_path))

    result = cli_forecast.sync_forecast_run(
        "aifs",
        variables=("air_temperature_2m", "mean_sea_level_pressure"),
        apply=True,
    )

    assert result["downloaded"] == 1
    assert result["reused"] == 1
    assert adapter.acquired == 1


def test_lock_quota_and_partial_publication_are_explicit(tmp_path, monkeypatch):
    adapter = FakeAdapter(payload=b"123456")
    monkeypatch.setattr(cli_forecast, "_adapter_for", lambda _model: adapter)
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(tmp_path))
    monkeypatch.setenv("FORECAST_STORAGE_QUOTA_BYTES", "2")
    monkeypatch.setattr(cli_forecast, "upsert_forecast_manifest", lambda _value: None)

    with pytest.raises(RuntimeError, match="quota"):
        cli_forecast.sync_forecast_run("gfs", variables=("air_temperature_2m",), apply=True)

    monkeypatch.setenv("FORECAST_STORAGE_QUOTA_BYTES", "100000")
    lock = tmp_path / ".locks" / "gfs-previous-complete.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("occupied", encoding="utf-8")
    with pytest.raises(RuntimeError, match="already running"):
        cli_forecast.sync_forecast_run("gfs", variables=("air_temperature_2m",), apply=True)


def test_forecast_scheduler_is_disabled_by_default(monkeypatch):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from backend.agent_hub import scheduler

    class RecordingScheduler:
        def __init__(self):
            self.added = []
            self.removed = []

        def get_job(self, _job_id):
            return None

        def add_job(self, *args, **kwargs):
            self.added.append((args, kwargs))

        def remove_job(self, job_id):
            self.removed.append(job_id)

    fake = RecordingScheduler()
    monkeypatch.delenv("FORECAST_SYNC_ENABLED", raising=False)

    assert scheduler.configure_forecast_scheduler(fake) is False
    assert fake.added == []


def test_cli_registers_discover_sync_and_audit_commands() -> None:
    source = Path("src/cli_forecast.py").read_text(encoding="utf-8")
    cli = Path("src/cli.py").read_text(encoding="utf-8")

    assert '"forecast-discover"' in source
    assert '"forecast-sync"' in source
    assert '"forecast-audit"' in source
    assert "register_forecast_commands(app)" in cli
