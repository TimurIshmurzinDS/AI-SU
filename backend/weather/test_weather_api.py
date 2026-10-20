from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import rasterio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from rasterio.transform import from_bounds

from backend.auth.dependencies import get_current_user
from backend.weather import service
from backend.weather.routes import router


NOW = datetime(2026, 10, 20, 12, tzinfo=UTC)


def _run_row(status="partial", run_time=None):
    run_time = run_time or datetime(2026, 10, 20, tzinfo=UTC)
    return {
        "run_id": f"gfs-{run_time:%Y%m%dT%HZ}",
        "model_id": "gfs",
        "model_label": "NOAA GFS 0.25°",
        "provider": "NOAA",
        "run_time": run_time,
        "discovered_at": run_time + timedelta(hours=4),
        "status": status,
        "available_from": run_time,
        "available_to": run_time + timedelta(hours=3),
        "lead_hours": [0, 1, 3],
        "variable_ids": ["air_temperature_2m", "wind_10m"],
        "gaps": [2],
        "spatial_resolution_degrees": 0.25,
        "source_url": "https://nomads.ncep.noaa.gov/",
        "metadata": {},
        "artifact_count": 2,
    }


def test_capabilities_publish_exact_times_partial_gaps_and_staleness(monkeypatch):
    rows = [
        _run_row("partial"),
        _run_row("complete", datetime(2026, 10, 19, 18, tzinfo=UTC)),
    ]
    monkeypatch.setattr(service, "_query_all", lambda *_args, **_kwargs: rows)
    monkeypatch.setattr(service, "_utcnow", lambda: NOW)

    result = service.forecast_capabilities()

    runs = result["models"][0]["runs"]
    assert runs[0]["lead_hours"] == [0, 1, 3]
    assert runs[0]["valid_times"] == [
        "2026-10-20T00:00:00Z",
        "2026-10-20T01:00:00Z",
        "2026-10-20T03:00:00Z",
    ]
    assert runs[0]["status"] == "partial"
    assert runs[0]["gaps"] == [2]
    assert runs[0]["unavailable_reasons"] == ["RUN_PARTIAL", "MISSING_LEAD_TIMES"]
    assert runs[1]["status"] == "complete"
    assert runs[1]["freshness"]["stale"] is True


def test_capabilities_keep_registered_models_visible_before_first_sync(monkeypatch):
    monkeypatch.setattr(service, "_query_all", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(service, "_utcnow", lambda: NOW)

    result = service.forecast_capabilities()

    assert [model["model_id"] for model in result["models"]] == [
        "gfs", "ifs", "aifs", "icon",
    ]
    assert [model["configured_max_lead_hours"] for model in result["models"]] == [
        384, 360, 360, 180,
    ]
    assert all(model["runs"] == [] for model in result["models"])
    assert all(model["unavailable_reasons"] == ["NO_PUBLISHED_RUNS"] for model in result["models"])


def _write_cog(path: Path, values: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path,
        "w",
        driver="COG",
        height=values.shape[0],
        width=values.shape[1],
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_bounds(46, 40, 88, 56, values.shape[1], values.shape[0]),
        nodata=np.nan,
    ) as target:
        target.write(values.astype("float32"), 1)


def test_tile_is_store_bounded_cached_and_transparent_for_nodata(tmp_path, monkeypatch):
    store = tmp_path / "forecast"
    artifact = store / "gfs" / "temperature.tif"
    _write_cog(artifact, np.full((2, 2), np.nan))
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(store))
    monkeypatch.setattr(
        service,
        "_query_one",
        lambda *_args, **_kwargs: {
            "artifact_uri": "gfs/temperature.tif",
            "sha256": "a" * 64,
            "canonical_units": "degC",
        },
    )
    service.clear_tile_cache()

    first = service.render_forecast_tile(
        "gfs-20261020T00Z", "air_temperature_2m", "2026-10-20T00:00:00Z", 3, 5, 2
    )
    second = service.render_forecast_tile(
        "gfs-20261020T00Z", "air_temperature_2m", "2026-10-20T00:00:00Z", 3, 5, 2
    )

    assert first == second
    image = Image.open(io.BytesIO(first)).convert("RGBA")
    assert image.getbbox() is None
    assert service.tile_cache_info().hits == 1

    monkeypatch.setattr(
        service,
        "_query_one",
        lambda *_args, **_kwargs: {"artifact_uri": "../secret.tif", "sha256": "b" * 64},
    )
    service.clear_tile_cache()
    with pytest.raises(ValueError, match="forecast store"):
        service.render_forecast_tile(
            "gfs-20261020T00Z", "air_temperature_2m", "2026-10-20T00:00:00Z", 3, 5, 2
        )


def test_wind_vectors_are_bbox_and_density_bounded(tmp_path, monkeypatch):
    store = tmp_path / "forecast"
    path = store / "gfs" / "wind.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "vectors": [
                    {"lat": 50, "lon": lon, "u": 1, "v": 2, "speed": 2.23, "direction_degrees": 243.4}
                    for lon in range(60, 81)
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(store))
    monkeypatch.setattr(
        service,
        "_query_one",
        lambda *_args, **_kwargs: {"artifact_uri": "gfs/wind.json", "sha256": "c" * 64},
    )

    result = service.wind_vectors(
        "gfs-20261020T00Z",
        "wind_10m",
        "2026-10-20T00:00:00Z",
        (65, 49, 75, 51),
        density=5,
    )

    assert len(result["vectors"]) <= 25
    assert all(65 <= item["lon"] <= 75 for item in result["vectors"])
    assert result["etag"] == '"' + "c" * 64 + '"'
    with pytest.raises(ValueError, match="density"):
        service.wind_vectors(
            "gfs-20261020T00Z", "wind_10m", "2026-10-20T00:00:00Z", (65, 49, 75, 51), 101
        )


def test_invalid_ids_and_missing_artifacts_fail_without_path_access(monkeypatch):
    with pytest.raises(ValueError, match="run_id"):
        service.render_forecast_tile("../run", "temperature", "2026-10-20T00:00:00Z", 1, 1, 1)
    monkeypatch.setattr(service, "_query_one", lambda *_args, **_kwargs: None)
    with pytest.raises(FileNotFoundError, match="artifact"):
        service.render_forecast_tile(
            "gfs-20261020T00Z", "air_temperature_2m", "2026-10-20T00:00:00Z", 1, 1, 1
        )


def test_authenticated_routes_return_etag_and_cache_headers(monkeypatch):
    application = FastAPI()
    application.include_router(router)
    application.dependency_overrides[get_current_user] = lambda: object()
    monkeypatch.setattr(service, "render_forecast_tile", lambda *_args, **_kwargs: b"png")
    monkeypatch.setattr(service, "artifact_etag", lambda *_args, **_kwargs: '"tile-etag"')
    client = TestClient(application)

    response = client.get(
        "/api/weather/tiles/gfs-20261020T00Z/air_temperature_2m/2026-10-20T00:00:00Z/3/5/2.png"
    )

    assert response.status_code == 200
    assert response.headers["etag"] == '"tile-etag"'
    assert response.headers["cache-control"] == "private, max-age=900"
