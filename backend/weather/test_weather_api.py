from __future__ import annotations

import io
import json
import math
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
    artifact_rows = [
        {
            "run_id": rows[0]["run_id"],
            "variable_id": "air_temperature_2m",
            "valid_times": [rows[0]["run_time"], rows[0]["run_time"] + timedelta(hours=3)],
        },
        {
            "run_id": rows[0]["run_id"],
            "variable_id": "wind_10m",
            "valid_times": [rows[0]["run_time"] + timedelta(hours=1)],
        },
        {
            "run_id": rows[1]["run_id"],
            "variable_id": "air_temperature_2m",
            "valid_times": [rows[1]["run_time"]],
        },
    ]

    def fake_query(sql, *_args, **_kwargs):
        return artifact_rows if "fact_forecast_artifact" in sql else rows

    monkeypatch.setattr(service, "_query_all", fake_query)
    monkeypatch.setattr(service, "_utcnow", lambda: NOW)

    result = service.forecast_capabilities()

    runs = result["models"][0]["runs"]
    assert runs[0]["lead_hours"] == [0, 1, 3]
    assert runs[0]["valid_times"] == [
        "2026-10-20T00:00:00Z",
        "2026-10-20T01:00:00Z",
        "2026-10-20T03:00:00Z",
    ]
    assert runs[0]["variable_valid_times"] == {
        "air_temperature_2m": [
            "2026-10-20T00:00:00Z", "2026-10-20T03:00:00Z",
        ],
        "wind_10m": ["2026-10-20T01:00:00Z"],
    }
    assert runs[0]["status"] == "partial"
    assert runs[0]["gaps"] == [2]
    assert runs[0]["unavailable_reasons"] == [
        "RUN_PARTIAL", "MISSING_LEAD_TIMES", "PUBLISHED_ARTIFACTS_INCOMPLETE",
    ]
    assert runs[1]["status"] == "partial"
    assert runs[1]["unavailable_reasons"] == [
        "MISSING_LEAD_TIMES", "PUBLISHED_ARTIFACTS_INCOMPLETE",
    ]
    assert runs[1]["freshness"]["stale"] is True


def test_capabilities_do_not_offer_manifest_without_published_artifacts(monkeypatch):
    row = _run_row("complete")

    def fake_query(sql, *_args, **_kwargs):
        return [] if "fact_forecast_artifact" in sql else [row]

    monkeypatch.setattr(service, "_query_all", fake_query)
    monkeypatch.setattr(service, "_utcnow", lambda: NOW)

    result = service.forecast_capabilities()
    gfs = next(model for model in result["models"] if model["model_id"] == "gfs")

    assert gfs["runs"] == []
    assert gfs["unavailable_reasons"] == ["NO_PUBLISHED_RUNS"]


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


def test_weather_palette_distinguishes_dry_precipitation_from_missing_data() -> None:
    rgba = service._rgba(
        np.array([[0.0, 0.05, 2.0, np.nan]], dtype="float32"),
        "precipitation_accumulation",
        "mm",
    )

    assert rgba[0, 0, 3] > 0
    assert rgba[0, 1, 3] > 0
    assert rgba[0, 2, 3] > 0
    assert tuple(rgba[0, 0, :3]) != tuple(rgba[0, 2, :3])
    assert rgba[0, 3, 3] == 0


def test_temperature_palette_is_stable_across_adjacent_tiles() -> None:
    left = service._rgba(
        np.array([[-10.0, 0.0]], dtype="float32"),
        "air_temperature_2m",
        "degC",
    )
    right = service._rgba(
        np.array([[-10.0, 30.0]], dtype="float32"),
        "air_temperature_2m",
        "degC",
    )

    assert tuple(left[0, 0]) == tuple(right[0, 0])


def test_wind_tiles_colour_the_published_vector_speed_without_requiring_a_cog(tmp_path, monkeypatch):
    store = tmp_path / "forecast"
    artifact = store / "gfs" / "wind.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(json.dumps({"vectors": [
        {"lat": lat, "lon": lon, "u": 3, "v": 4, "speed": 5}
        for lat in (45, 50) for lon in (70, 80)
    ]}), encoding="utf-8")
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(store))

    def published_row(_run, variable, _valid, artifact_format):
        assert variable == "wind_10m"
        return ({"artifact_uri": "gfs/wind.json", "sha256": "d" * 64, "canonical_units": "m s-1"}
                if artifact_format == "json" else None)

    monkeypatch.setattr(service, "_artifact_row", published_row)
    service.clear_tile_cache()
    image = Image.open(io.BytesIO(service.render_forecast_tile(
        "gfs-20261020T00Z", "wind_10m", "2026-10-20T00:00:00Z", 6, 45, 22,
    ))).convert("RGBA")
    # 5 m/s is one-third of the way from the 0 to 15 m/s colour stop.
    assert image.getpixel((128, 128)) == (148, 216, 240, 184)
    outside = Image.open(io.BytesIO(service.render_forecast_tile(
        "gfs-20261020T00Z", "wind_10m", "2026-10-20T00:00:00Z", 6, 20, 20,
    ))).convert("RGBA")
    assert outside.getbbox() is None
    assert service.artifact_etag("gfs-20261020T00Z", "wind_10m", "2026-10-20T00:00:00Z") == '"' + "d" * 64 + '"'


def test_scalar_tiles_align_to_mercator_latitudes_instead_of_stretching_geographic_rows(tmp_path, monkeypatch):
    store = tmp_path / "forecast"
    artifact = store / "temperature.tif"
    latitudes = 56 - (np.arange(160) + .5) * .1
    _write_cog(artifact, np.repeat((latitudes - 40)[:, None], 420, axis=1))
    monkeypatch.setenv("FORECAST_STORE_ROOT", str(store))
    monkeypatch.setattr(service, "_query_one", lambda *_a, **_kw: {
        "artifact_uri": "temperature.tif", "sha256": "e" * 64, "canonical_units": "degC",
    })
    service.clear_tile_cache()
    image = Image.open(io.BytesIO(service.render_forecast_tile(
        "gfs-20261020T00Z", "air_temperature_2m", "2026-10-20T00:00:00Z", 4, 11, 5,
    ))).convert("RGBA")
    latitude = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (5 + 128.5 / 256) / 16))))
    expected = service._rgba(np.array([[latitude - 40]], dtype="float32"), "air_temperature_2m", "degC")[0, 0]
    np.testing.assert_allclose(image.getpixel((64, 128)), expected, atol=1)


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


def test_local_default_store_matches_the_parser_forecast_store(tmp_path, monkeypatch):
    parser_store = tmp_path / "AI-For-Energy-parser" / "storage" / "forecast"
    artifact = parser_store / "gfs" / "temperature.tif"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"published")
    monkeypatch.delenv("FORECAST_STORE_ROOT", raising=False)
    monkeypatch.setattr(service, "PROJECT_ROOT", tmp_path)

    assert service._artifact_path("gfs/temperature.tif") == artifact.resolve()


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
