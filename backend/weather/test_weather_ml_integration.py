"""Integration tests for AI-SU Hybrid Weather Fusion v4.0 ULTIMATE inside AI-SU backend,
forecast raster store, DWH schema, and Decision Agent."""
from __future__ import annotations

import io
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from backend.auth.dependencies import get_current_user
from backend.weather import ai_su_ml, service
from backend.weather.routes import router


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: object()
    return TestClient(app)


def test_ml_summary_stations_point_and_alerts_routes():
    client = _client()

    summary = client.get("/api/weather/ml/summary")
    assert summary.status_code == 200
    body = summary.json()
    assert body["model_id"] == "ai_su_fusion_v4"
    assert body["station_count"] >= 115
    assert body["forecast_components"] == 24
    assert body["latest_run"]["run_id"].startswith("ai_su_fusion_v4-")
    assert len(body["benchmarks_test_2025_2026"]["temperature_fusion"]) >= 5

    # Strict synchronous snapshot check: ZERO zombie / stale stations mixed across dates
    all_st = client.get("/api/weather/ml/stations?limit=200").json()["items"]
    base_dates = {item["base_date"] for item in all_st}
    assert len(base_dates) == 1, f"Mixed base_dates (zombie stations detected!): {base_dates}"

    stations = client.get("/api/weather/ml/stations?q=Almaty&limit=10")
    assert stations.status_code == 200
    st_body = stations.json()
    assert st_body["total"] >= 1
    first = st_body["items"][0]
    assert first["tavg_24h_c"] is not None
    assert first["precip_phase_24h"] in ai_su_ml.PHASE_LABELS_RU
    assert first["sky_state_24h"] in ai_su_ml.SKY_LABELS_RU

    detail = client.get(f"/api/weather/ml/forecast/{first['station_id']}")
    assert detail.status_code == 200
    assert detail.json()["station_id"] == first["station_id"]

    pt = client.get("/api/weather/ml/point?lat=43.238&lon=76.945")
    assert pt.status_code == 200
    assert pt.json()["nearest_station_distance_km"] < 40.0

    alerts = client.get("/api/weather/ml/alerts?min_prob=0.20&limit=20")
    assert alerts.status_code == 200
    assert "items" in alerts.json()


def test_ml_published_cog_tile_and_wind_vectors_render():
    manifest = ai_su_ml._cached_manifest()
    assert manifest and manifest.get("run_id")
    run_id = manifest["run_id"]
    temp_art = next(a for a in manifest["artifacts"] if a["variable_id"] == "air_temperature_2m" and a["lead_hours"] == 24)
    wind_art = next(a for a in manifest["artifacts"] if a["variable_id"] == "wind_10m")

    service.clear_tile_cache()
    png = service.render_forecast_tile(run_id, "air_temperature_2m", temp_art["valid_time"], 4, 11, 5)
    img = Image.open(io.BytesIO(png)).convert("RGBA")
    assert img.size == (256, 256)
    assert img.getbbox() is not None

    vecs = service.wind_vectors(run_id, "wind_10m", wind_art["valid_time"], (65.0, 42.0, 80.0, 52.0), density=15)
    assert len(vecs["vectors"]) > 0
    assert vecs["etag"] == f'"{wind_art["sha256"]}"'


def test_decision_agent_forecast_executor_enriches_with_ai_su_ml(monkeypatch):
    from backend.agent_hub.semantic_query_engine import Subtask, _forecast, parse_query

    monkeypatch.setattr(service, "_query_all", lambda *_a, **_kw: [])
    task = Subtask(
        task_id="t1",
        semantic_type="FORECAST_CAPABILITIES",
        operation="FORECAST",
        domain="FORECAST",
    )
    frame = parse_query("Какой прогноз погоды и заморозков по Алматы и Астане?")
    res = _forecast(task, frame)
    assert "AI-SU Hybrid Weather Fusion v4.0 ULTIMATE" in res.source_refs
    assert res.coverage["ai_su_ml_stations"] >= 115
    assert any(r.get("model_id") == "ai_su_fusion_v4" for r in res.rows)


def test_idw_grid_applies_reverse_terrain_elevation_lapse():
    import numpy as np

    # Two stations at identical sea-level-adjusted temperature (T_ref = 10°C):
    # Plains (350m) -> 10.0°C; Mountain (2350m) -> -3.0°C (10.0 - 0.0065*2000).
    # Reverse lapse MUST preserve the cooler mountain pixel (~ -3°C) instead of leaving it at +10°C!
    lats = np.array([50.0, 43.0], dtype=float)
    lons = np.array([71.0, 77.0], dtype=float)
    vals = np.array([10.0, -3.0], dtype=float)
    elevs = np.array([350.0, 2350.0], dtype=float)
    grid = ai_su_ml._idw_grid(lats, lons, vals, elevs=elevs, lapse_rate=0.0065)
    west, south, east, north = ai_su_ml.KZ_BOUNDS
    col_p = int((71.0 - west) / (east - west) * ai_su_ml.GRID_WIDTH)
    row_p = int((north - 50.0) / (north - south) * ai_su_ml.GRID_HEIGHT)
    col_m = int((77.0 - west) / (east - west) * ai_su_ml.GRID_WIDTH)
    row_m = int((north - 43.0) / (north - south) * ai_su_ml.GRID_HEIGHT)
    assert grid[row_p, col_p] > 8.5
    assert grid[row_m, col_m] < -1.5, f"Reverse elevation lapse missing! Mountain pixel={grid[row_m, col_m]}"


def test_dwh_schema_contains_weather_ml_tables_and_views():
    schema_file = Path(__file__).resolve().parents[2] / "AI-For-Energy-parser" / "src" / "dwh" / "schema.py"
    text = schema_file.read_text(encoding="utf-8")
    for obj in (
        "dim_weather_ml_station",
        "fact_weather_ml_daily_observation",
        "fact_weather_ml_forecast_daily",
        "fact_weather_ml_benchmark_metric",
        "vw_latest_weather_ml_forecasts",
        "vw_weather_ml_active_alerts",
    ):
        assert obj in text
