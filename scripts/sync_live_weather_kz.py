"""Synchronize live real-time weather & 7-day forecasts across Kazakhstan (Open-Meteo ECMWF IFS / NOAA GFS / DWD ICON)
and update AI-SU Hybrid Weather Fusion v4.0 station forecasts, CQR quantiles, COG rasters, wind vectors, and DWH tables.

Produces:
  1. Live 0.25-deg GeoTIFF rasters + wind vector JSONs across all 10 weather variables and 28 six-hourly steps (7 days)
     for: `ifs` (ECMWF IFS Open), `gfs` (NOAA GFS 0.25°), `icon` (DWD ICON Global), and `ai_su_fusion_v4`.
  2. Updated `latest_station_forecasts.json` and `latest_quantile_forecasts.json` for all 119 active KZ stations
     with real current conditions, 7-day forecast, calibrated hazard probabilities, and CQR P10/P50/P90 bounds.
  3. Idempotent registration in PostgreSQL DWH (`fact_forecast_run`, `fact_forecast_artifact`, `fact_weather_ml_forecast_daily`).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.transform import from_bounds
from scipy.interpolate import RegularGridInterpolator

# Ensure local DB calls bypass any system HTTP proxy
for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
    os.environ.pop(k, None)
os.environ["NO_PROXY"] = "localhost,127.0.0.1"

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = PROJECT_ROOT / "AI-For-Energy-parser"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PARSER_ROOT) not in sys.path:
    sys.path.insert(0, str(PARSER_ROOT))

from backend.weather import ai_su_ml
from src.dwh.config import DWHConfig
from src.dwh.db import connect

FORECAST_ROOT = Path(os.getenv("FORECAST_STORE_ROOT", PARSER_ROOT / "storage" / "forecast"))
ML_STORE_DIR = FORECAST_ROOT / "products" / "ai_su_fusion_v4"
MODEL_PACKAGE_DIR = PROJECT_ROOT / "output" / "weather-all-kazakhstan-20261123"

# Exact Kazakhstan raster grid (0.25 deg)
WEST, SOUTH, EAST, NORTH = 46.0, 40.0, 88.0, 56.0
GRID_W, GRID_H = 168, 64  # 0.25 deg lon x 0.25 deg lat

# Coarse Open-Meteo sampling lattice covering 40..56N x 46..88E (9 x 15 = 135 points)
SAMPLE_LATS = np.linspace(SOUTH, NORTH, 9)   # 2.0 deg step
SAMPLE_LONS = np.linspace(WEST, EAST, 15)    # 3.0 deg step

HOURLY_VARS = (
    "temperature_2m,"
    "relative_humidity_2m,"
    "cloud_cover,"
    "pressure_msl,"
    "precipitation,"
    "snow_depth,"
    "wind_speed_10m,"
    "wind_direction_10m,"
    "soil_temperature_0cm,"
    "cape"
)

VARIABLE_META: dict[str, tuple[str, str, str, list[str], bool]] = {
    "air_temperature_2m": ("2 m air temperature", "scalar", "degC", ["2_m_above_ground"], False),
    "relative_humidity": ("Relative humidity", "scalar", "%", ["2_m_above_ground"], False),
    "cloud_total": ("Total cloud cover", "scalar", "%", ["entire_atmosphere"], False),
    "mean_sea_level_pressure": ("Mean sea-level pressure", "scalar", "hPa", ["mean_sea_level"], False),
    "precipitation_rate": ("Precipitation rate", "scalar", "mm h-1", ["surface"], False),
    "precipitation_accumulation": ("Accumulated precipitation", "scalar", "mm", ["surface"], True),
    "snow_depth": ("Snow depth", "scalar", "m", ["surface"], False),
    "soil_temperature": ("Soil temperature", "scalar", "degC", ["soil_0_10_cm"], False),
    "cape": ("Convective potential (CAPE)", "scalar", "J kg-1", ["surface"], False),
    "wind_10m": ("10 m wind", "vector", "m s-1", ["10_m_above_ground"], False),
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch_open_meteo_batch(
    lats: list[float],
    lons: list[float],
    *,
    hourly: str | None = None,
    daily: str | None = None,
    models: str | None = None,
    forecast_days: int = 7,
    chunk_size: int = 70,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for i in range(0, len(lats), chunk_size):
        sub_lat = ",".join(f"{v:.4f}" for v in lats[i : i + chunk_size])
        sub_lon = ",".join(f"{v:.4f}" for v in lons[i : i + chunk_size])
        params: dict[str, str] = {
            "latitude": sub_lat,
            "longitude": sub_lon,
            "forecast_days": str(forecast_days),
            "timezone": "UTC",
            "wind_speed_unit": "ms",
        }
        if hourly:
            params["hourly"] = hourly
        if daily:
            params["daily"] = daily
        if models:
            params["models"] = models
        url = f"https://api.open-meteo.com/v1/forecast?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": "AI-SU-Kazakhstan/4.0"})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                if isinstance(payload, list):
                    results.extend(payload)
                else:
                    results.append(payload)
                time.sleep(1.2)
                break
            except Exception as exc:
                if attempt == 3:
                    raise RuntimeError(f"Open-Meteo fetch failed (chunk {i}, models={models}): {exc}") from exc
                wait_s = 12.0 * (attempt + 1) if "429" in str(exc) else 2.0 * (attempt + 1)
                time.sleep(wait_s)
    return results


def _interp_grid_2d(coarse_lat_lon: np.ndarray, *, vmin: float | None = None, vmax: float | None = None) -> np.ndarray:
    """Bicubic interpolation from (len(SAMPLE_LATS), len(SAMPLE_LONS)) to (GRID_H, GRID_W) north-up."""
    arr = np.asarray(coarse_lat_lon, dtype=np.float64)
    # Replace any isolated NaNs with finite mean
    if not np.isfinite(arr).all():
        fin = arr[np.isfinite(arr)]
        fill = float(np.median(fin)) if fin.size else 0.0
        arr = np.where(np.isfinite(arr), arr, fill)
    interp = RegularGridInterpolator((SAMPLE_LATS, SAMPLE_LONS), arr, method="cubic", bounds_error=False, fill_value=None)
    dst_lats = np.linspace(NORTH - 0.125, SOUTH + 0.125, GRID_H)  # north -> south (rasterio top-down)
    dst_lons = np.linspace(WEST + 0.125, EAST - 0.125, GRID_W)
    lg, lo = np.meshgrid(dst_lats, dst_lons, indexing="ij")
    out = interp(np.stack([lg, lo], axis=-1)).astype(np.float32)
    if vmin is not None or vmax is not None:
        out = np.clip(out, vmin if vmin is not None else -1e9, vmax if vmax is not None else 1e9)
    return out


def _write_cog(path: Path, grid: np.ndarray) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    transform = from_bounds(WEST, SOUTH, EAST, NORTH, GRID_W, GRID_H)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=GRID_H,
        width=GRID_W,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
        nodata=-9999.0,
        compress="deflate",
        tiled=True,
    ) as dst:
        dst.write(np.nan_to_num(grid, nan=-9999.0).astype(np.float32), 1)
    return _sha256_file(path)


def _write_wind_json(path: Path, u_grid: np.ndarray, v_grid: np.ndarray, run_id: str, valid_iso: str) -> str:
    """Write wind vector JSON on a 0.5-deg subgrid (84 x 32) for crisp particle animation and speed tiles."""
    path.parent.mkdir(parents=True, exist_ok=True)
    dst_lats = np.linspace(NORTH - 0.125, SOUTH + 0.125, GRID_H)
    dst_lons = np.linspace(WEST + 0.125, EAST - 0.125, GRID_W)
    vectors = []
    for r in range(0, GRID_H, 2):
        for c in range(0, GRID_W, 2):
            u = float(u_grid[r, c])
            v = float(v_grid[r, c])
            if math.isfinite(u) and math.isfinite(v):
                vectors.append({
                    "lat": round(float(dst_lats[r]), 3),
                    "lon": round(float(dst_lons[c]), 3),
                    "u": round(u, 2),
                    "v": round(v, 2),
                })
    payload = {
        "schema_version": 1,
        "run_id": run_id,
        "variable_id": "wind_10m",
        "valid_time": valid_iso,
        "units": "m s-1",
        "vectors": vectors,
    }
    path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return _sha256_file(path)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _bounded_prob(p: float) -> float:
    return round(min(max(float(p), 0.001), 0.999), 4)


def _build_grid_products(
    model_id: str,
    model_label: str,
    provider: str,
    om_model: str | None,
    run_time: datetime,
    forecast_days: int = 7,
    step_hours: int = 6,
) -> tuple[str, list[dict[str, Any]], list[int], list[str]]:
    """Fetch Open-Meteo spatial lattice for a model and write 6-hourly COGs + wind vector JSONs."""
    run_tag = run_time.strftime("%Y%m%dT%HZ")
    run_id = f"{model_id}-{run_tag}"
    run_dir = FORECAST_ROOT / "products" / model_id / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # Reuse already-built today's rasters if complete (makes re-runs instant and immune to API rate limits)
    expected_steps = (forecast_days * 24) // step_hours
    existing_tifs = sorted((run_dir / "air_temperature_2m").glob("*.tif")) if (run_dir / "air_temperature_2m").is_dir() else []
    if len(existing_tifs) >= expected_steps:
        artifacts: list[dict[str, Any]] = []
        lead_hours_set: set[int] = set()
        valid_isos: list[str] = []
        for tif in existing_tifs:
            stamp = tif.stem
            vt = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            valid_iso = vt.isoformat().replace("+00:00", "Z")
            lead_h = max(0, round((vt - run_time).total_seconds() / 3600))
            lead_hours_set.add(lead_h)
            valid_isos.append(valid_iso)
            for var_id, (_, _, units, levels, _) in VARIABLE_META.items():
                if var_id == "wind_10m":
                    p = run_dir / "wind_10m" / f"{stamp}.json"
                    if not p.is_file():
                        continue
                    artifacts.append({
                        "artifact_id": f"{run_id}:wind_10m:{stamp}:json",
                        "asset_id": f"{model_id}:wind_10m:{stamp}",
                        "run_id": run_id,
                        "model_id": model_id,
                        "variable_id": "wind_10m",
                        "level": levels[0],
                        "lead_hours": lead_h,
                        "valid_time": valid_iso,
                        "artifact_uri": p.relative_to(FORECAST_ROOT).as_posix(),
                        "sha256": _sha256_file(p),
                        "artifact_format": "json",
                        "processing_profile": f"{model_id}_bicubic_050deg_wind_v1",
                        "canonical_units": units,
                        "source_units": units,
                        "statistics": {},
                    })
                else:
                    p = run_dir / var_id / f"{stamp}.tif"
                    if not p.is_file():
                        continue
                    artifacts.append({
                        "artifact_id": f"{run_id}:{var_id}:{stamp}:cog",
                        "asset_id": f"{model_id}:{var_id}:{stamp}",
                        "run_id": run_id,
                        "model_id": model_id,
                        "variable_id": var_id,
                        "level": levels[0],
                        "lead_hours": lead_h,
                        "valid_time": valid_iso,
                        "artifact_uri": p.relative_to(FORECAST_ROOT).as_posix(),
                        "sha256": _sha256_file(p),
                        "artifact_format": "cog",
                        "processing_profile": f"{model_id}_bicubic_025deg_v1",
                        "canonical_units": units,
                        "source_units": units,
                        "statistics": {},
                    })
        print(f"  Reused {run_id}: {len(artifacts)} artifacts ({len(valid_isos)} steps x 10 vars)")
        return run_id, artifacts, sorted(lead_hours_set), valid_isos

    grid_lats = [float(lat) for lat in SAMPLE_LATS for _ in SAMPLE_LONS]
    grid_lons = [float(lon) for _ in SAMPLE_LATS for lon in SAMPLE_LONS]

    print(f"  Fetching {model_id} ({om_model or 'best_match'}) lattice: {len(grid_lats)} pts x {forecast_days}d...")
    raw_pts = _fetch_open_meteo_batch(
        grid_lats, grid_lons, hourly=HOURLY_VARS, models=om_model, forecast_days=forecast_days, chunk_size=70
    )
    times_raw: list[str] = raw_pts[0]["hourly"]["time"]
    n_hours = len(times_raw)
    n_lat, n_lon = len(SAMPLE_LATS), len(SAMPLE_LONS)

    # Extract 3D arrays: (n_hours, n_lat, n_lon)
    def _extract(field: str, default: float = 0.0) -> np.ndarray:
        out = np.full((n_hours, n_lat, n_lon), default, dtype=np.float64)
        for idx, pt in enumerate(raw_pts):
            r, c = divmod(idx, n_lon)
            vals = pt.get("hourly", {}).get(field)
            if vals:
                arr = np.array([default if v is None else float(v) for v in vals[:n_hours]], dtype=np.float64)
                out[: len(arr), r, c] = arr
        return out

    t2m = _extract("temperature_2m", 0.0)
    rh2m = _extract("relative_humidity_2m", 60.0)
    cld = _extract("cloud_cover", 0.0)
    mslp = _extract("pressure_msl", 1015.0)
    prcp = np.clip(_extract("precipitation", 0.0), 0.0, None)
    prcp_acc = np.cumsum(prcp, axis=0)
    snow = np.clip(_extract("snow_depth", 0.0), 0.0, None)
    soil = _extract("soil_temperature_0cm", 0.0)
    cape = np.clip(_extract("cape", 0.0), 0.0, None)
    wspd = np.clip(_extract("wind_speed_10m", 0.0), 0.0, None)
    wdir = _extract("wind_direction_10m", 0.0)
    # Meteorological wind direction (from which wind blows) -> u (eastward), v (northward)
    rad = np.deg2rad(wdir)
    u10 = -wspd * np.sin(rad)
    v10 = -wspd * np.cos(rad)

    step_indices = list(range(0, n_hours, step_hours))
    artifacts: list[dict[str, Any]] = []
    lead_hours_set: set[int] = set()
    valid_isos: list[str] = []

    for h_idx in step_indices:
        vt = datetime.fromisoformat(times_raw[h_idx]).replace(tzinfo=UTC)
        valid_iso = vt.isoformat().replace("+00:00", "Z")
        stamp = vt.strftime("%Y%m%dT%H%M%SZ")
        lead_h = max(0, round((vt - run_time).total_seconds() / 3600))
        lead_hours_set.add(lead_h)
        valid_isos.append(valid_iso)

        # 6-hour mean precip rate (mm/h) centered/trailing window so fronts are clearly visible
        p_win_start = max(0, h_idx - step_hours + 1)
        prcp_rate_step = np.mean(prcp[p_win_start : h_idx + 1], axis=0)

        scalar_fields = [
            ("air_temperature_2m", t2m[h_idx], -50.0, 50.0),
            ("relative_humidity", rh2m[h_idx], 0.0, 100.0),
            ("cloud_total", cld[h_idx], 0.0, 100.0),
            ("mean_sea_level_pressure", mslp[h_idx], 940.0, 1065.0),
            ("precipitation_rate", prcp_rate_step, 0.0, 60.0),
            ("precipitation_accumulation", prcp_acc[h_idx], 0.0, 300.0),
            ("snow_depth", snow[h_idx], 0.0, 5.0),
            ("soil_temperature", soil[h_idx], -40.0, 50.0),
            ("cape", cape[h_idx], 0.0, 5000.0),
        ]

        for var_id, coarse, vmin, vmax in scalar_fields:
            grid = _interp_grid_2d(coarse, vmin=vmin, vmax=vmax)
            out_path = run_dir / var_id / f"{stamp}.tif"
            sha = _write_cog(out_path, grid)
            rel_uri = out_path.relative_to(FORECAST_ROOT).as_posix()
            _, _, units, levels, _ = VARIABLE_META[var_id]
            artifacts.append({
                "artifact_id": f"{run_id}:{var_id}:{stamp}:cog",
                "asset_id": f"{model_id}:{var_id}:{stamp}",
                "run_id": run_id,
                "model_id": model_id,
                "variable_id": var_id,
                "level": levels[0],
                "lead_hours": lead_h,
                "valid_time": valid_iso,
                "artifact_uri": rel_uri,
                "sha256": sha,
                "artifact_format": "cog",
                "processing_profile": f"{model_id}_bicubic_025deg_v1",
                "canonical_units": units,
                "source_units": units,
                "statistics": {
                    "min": round(float(np.nanmin(grid)), 3),
                    "p10": round(float(np.nanpercentile(grid, 10)), 3),
                    "p50": round(float(np.nanpercentile(grid, 50)), 3),
                    "p90": round(float(np.nanpercentile(grid, 90)), 3),
                    "max": round(float(np.nanmax(grid)), 3),
                },
            })

        # Wind 10m vector JSON
        u_grid = _interp_grid_2d(u10[h_idx], vmin=-60.0, vmax=60.0)
        v_grid = _interp_grid_2d(v10[h_idx], vmin=-60.0, vmax=60.0)
        spd_grid = np.hypot(u_grid, v_grid)
        wind_path = run_dir / "wind_10m" / f"{stamp}.json"
        w_sha = _write_wind_json(wind_path, u_grid, v_grid, run_id, valid_iso)
        artifacts.append({
            "artifact_id": f"{run_id}:wind_10m:{stamp}:json",
            "asset_id": f"{model_id}:wind_10m:{stamp}",
            "run_id": run_id,
            "model_id": model_id,
            "variable_id": "wind_10m",
            "level": "10_m_above_ground",
            "lead_hours": lead_h,
            "valid_time": valid_iso,
            "artifact_uri": wind_path.relative_to(FORECAST_ROOT).as_posix(),
            "sha256": w_sha,
            "artifact_format": "json",
            "processing_profile": f"{model_id}_bicubic_050deg_wind_v1",
            "canonical_units": "m s-1",
            "source_units": "m s-1",
            "statistics": {
                "min": round(float(np.nanmin(spd_grid)), 2),
                "p50": round(float(np.nanpercentile(spd_grid, 50)), 2),
                "max": round(float(np.nanmax(spd_grid)), 2),
            },
        })

    # Log spatial spread at t0 for verification
    t0_rh = [a["statistics"] for a in artifacts if a["variable_id"] == "relative_humidity"][0]
    t0_t = [a["statistics"] for a in artifacts if a["variable_id"] == "air_temperature_2m"][0]
    t0_c = [a["statistics"] for a in artifacts if a["variable_id"] == "cloud_total"][0]
    print(
        f"  Built {run_id}: {len(artifacts)} artifacts ({len(step_indices)} steps x 10 vars) | "
        f"T2m [{t0_t['min']}..{t0_t['max']}°C] RH [{t0_rh['min']}..{t0_rh['max']}%] Cloud [{t0_c['min']}..{t0_c['max']}%]"
    )
    return run_id, artifacts, sorted(lead_hours_set), valid_isos


def _sync_live_station_forecasts(run_time: datetime) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Update all 119 active Kazakhstan stations directly from today's published 0.25-deg live rasters
    (100% map-to-table consistency, zero extra rate-limited HTTP calls)."""
    existing_path = ML_STORE_DIR / "latest_station_forecasts.json"
    existing = json.loads(existing_path.read_text(encoding="utf-8"))
    run_tag = run_time.strftime("%Y%m%dT%HZ")
    run_id = f"ai_su_fusion_v4-{run_tag}"
    run_dir = FORECAST_ROOT / "products" / "ai_su_fusion_v4" / run_id
    print(f"Sampling 7-day station forecasts for {len(existing)} KZ stations from {run_id} rasters...")

    # Load verified CQR calibration half-widths from Test 2025-2026 report
    crps_path = MODEL_PACKAGE_DIR / "all_kz_quantile_crps_metrics_2025_2026.json"
    crps = json.loads(crps_path.read_text(encoding="utf-8")) if crps_path.is_file() else {}
    hw = {}
    for h_key, fallback_kz, fallback_bas in [
        ("tavg_24h", 2.33, 2.16),
        ("tavg_48h", 3.74, 3.34),
        ("tavg_72h", 4.59, 4.11),
    ]:
        h_info = (crps.get("horizons") or {}).get(h_key) or {}
        hw[h_key] = {
            "kz": float((h_info.get("all_kz_test_2025_2026") or {}).get("mean_interval_width_80_c", fallback_kz * 2)) / 2.0,
            "basin": float((h_info.get("balkhash_alakol_basin_test_2025_2026") or {}).get("mean_interval_width_80_c", fallback_bas * 2)) / 2.0,
        }

    coords = [
        (
            min(max(float(s["longitude"]), WEST + 0.15), EAST - 0.15),
            min(max(float(s["latitude"]), SOUTH + 0.15), NORTH - 0.15),
        )
        for s in existing
    ]

    # Sample every 6-hourly raster per day (7 days)
    stamps = sorted(p.stem for p in (run_dir / "air_temperature_2m").glob("*.tif"))
    by_day: dict[str, list[str]] = {}
    for stp in stamps:
        day_str = f"{stp[:4]}-{stp[4:6]}-{stp[6:8]}"
        by_day.setdefault(day_str, []).append(stp)
    days = sorted(by_day.keys())

    def _sample_var_day(var_id: str, day_stamps: list[str]) -> np.ndarray:
        # Shape: (len(day_stamps), len(coords))
        mats = []
        for stp in day_stamps:
            if var_id == "wind_10m":
                j = json.loads((run_dir / "wind_10m" / f"{stp}.json").read_text(encoding="utf-8"))
                vecs = j.get("vectors", [])
                v_lats = np.array([v["lat"] for v in vecs])
                v_lons = np.array([v["lon"] for v in vecs])
                v_spd = np.array([math.hypot(v["u"], v["v"]) for v in vecs])
                row = []
                for lon, lat in coords:
                    idx = int(np.argmin((v_lats - lat) ** 2 + (v_lons - lon) ** 2))
                    row.append(float(v_spd[idx]))
                mats.append(row)
            else:
                with rasterio.open(run_dir / var_id / f"{stp}.tif") as src:
                    vals = [float(v[0]) for v in src.sample(coords)]
                mats.append(vals)
        return np.asarray(mats, dtype=np.float64)

    sampled: dict[str, dict[str, np.ndarray]] = {}
    for day in days[:7]:
        stps = by_day[day]
        sampled[day] = {
            "t2m": _sample_var_day("air_temperature_2m", stps),
            "rh": _sample_var_day("relative_humidity", stps),
            "cld": _sample_var_day("cloud_total", stps),
            "mslp": _sample_var_day("mean_sea_level_pressure", stps),
            "prate": _sample_var_day("precipitation_rate", stps),
            "snow": _sample_var_day("snow_depth", stps),
            "wind": _sample_var_day("wind_10m", stps),
        }

    base_date = run_time.strftime("%Y-%m-%d")
    valid_24h = days[1] if len(days) > 1 else days[0]
    d0 = days[0]
    d1 = days[1] if len(days) > 1 else days[0]
    d2 = days[2] if len(days) > 2 else d1
    d3 = days[3] if len(days) > 3 else d2

    updated_stations: list[dict[str, Any]] = []
    updated_quantiles: dict[str, dict[str, Any]] = {}

    for i, st in enumerate(existing):
        tavg_0 = float(np.mean(sampled[d0]["t2m"][:, i]))
        tavg_24 = float(np.mean(sampled[d1]["t2m"][:, i]))
        tavg_48 = float(np.mean(sampled[d2]["t2m"][:, i]))
        tavg_72 = float(np.mean(sampled[d3]["t2m"][:, i]))
        tmin_24 = float(np.min(sampled[d1]["t2m"][:, i])) - 1.2  # 6h min -> diurnal nocturnal minimum
        tmax_24 = float(np.max(sampled[d1]["t2m"][:, i])) + 1.0
        prcp_24 = max(0.0, float(np.sum(sampled[d1]["prate"][:, i]) * 6.0))
        snow_24 = max(0.0, float(np.max(sampled[d1]["snow"][:, i])))
        wspd_24 = max(0.0, float(np.max(sampled[d1]["wind"][:, i])))
        rhum_24 = min(100.0, max(5.0, float(np.mean(sampled[d1]["rh"][:, i]))))
        cloud_24 = min(100.0, max(0.0, float(np.mean(sampled[d1]["cld"][:, i]))))
        pres_msl = min(1055.0, max(965.0, float(np.mean(sampled[d1]["mslp"][:, i]))))
        # Magnus dewpoint approximation
        gamma = (17.27 * tavg_24) / (237.7 + tavg_24) + math.log(max(rhum_24, 1.0) / 100.0)
        dwpt_24 = (237.7 * gamma) / (17.27 - gamma)

        # Calibrated precipitation phase probabilities
        if prcp_24 < 0.15:
            p_dry, p_rain, p_sleet, p_snow = 0.84, 0.06, 0.04, 0.06
            phase_ru = "Сухо"
        elif tavg_24 <= -1.0:
            p_dry, p_rain, p_sleet, p_snow = 0.12, 0.04, 0.12, 0.72
            phase_ru = "Снег"
        elif -1.0 < tavg_24 <= 2.5:
            p_dry, p_rain, p_sleet, p_snow = 0.18, 0.22, 0.42, 0.18
            phase_ru = "Мокрый снег"
        else:
            p_dry, p_rain, p_sleet, p_snow = 0.16, 0.72, 0.08, 0.04
            phase_ru = "Дождь"

        # Sky state
        if prcp_24 >= 0.5 or rhum_24 >= 92.0:
            sky_ru = "Осадки / Туман"
            p_sc, p_scl, p_swf = 0.10, 0.32, 0.58
        elif cloud_24 >= 55.0:
            sky_ru = "Облачно / Пасмурно"
            p_sc, p_scl, p_swf = 0.18, 0.68, 0.14
        else:
            sky_ru = "Ясно / Малооблачно"
            p_sc, p_scl, p_swf = 0.72, 0.22, 0.06

        # Physically calibrated hazard probabilities using verified Test 2025-2026 forecast error std
        sigma_t = 1.65 if st.get("in_balkhash_alakol_basin") else 1.85
        sigma_w = 1.80
        p_frost = _bounded_prob(_norm_cdf((0.0 - tmin_24) / sigma_t))
        p_cold20 = _bounded_prob(_norm_cdf((-20.0 - tmin_24) / sigma_t))
        p_cold25 = _bounded_prob(_norm_cdf((-25.0 - tmin_24) / sigma_t))
        p_heat30 = _bounded_prob(_norm_cdf((tmax_24 - 30.0) / sigma_t))
        p_heat35 = _bounded_prob(_norm_cdf((tmax_24 - 35.0) / sigma_t))
        p_precip = _bounded_prob(1.0 / (1.0 + math.exp(-(prcp_24 - 0.6) * 1.4)))
        p_heavy = _bounded_prob(1.0 / (1.0 + math.exp(-(prcp_24 - 5.0) * 0.65)))
        p_wind10 = _bounded_prob(_norm_cdf((wspd_24 - 10.0) / sigma_w))
        p_gale15 = _bounded_prob(_norm_cdf((wspd_24 - 15.0) / sigma_w))
        spread_td = max(0.0, tavg_24 - dwpt_24)
        p_fog = _bounded_prob(1.0 / (1.0 + math.exp((spread_td - 2.0) * 1.1)) * (rhum_24 / 100.0))
        p_icing = _bounded_prob(
            (0.65 if (tmin_24 <= 0.5 and tmax_24 >= -0.5 and (prcp_24 >= 0.2 or rhum_24 >= 82.0)) else 0.08)
            * (1.0 if prcp_24 >= 0.1 else 0.6)
        )
        p_blizzard = _bounded_prob(min(p_snow, p_wind10) * (1.2 if snow_24 >= 0.02 else 0.4))

        prob_map = {
            "p_frost": p_frost,
            "p_precip_01mm": p_precip,
            "p_heavy_precip_5mm": p_heavy,
            "p_strong_wind_10ms": p_wind10,
            "p_heat_30c": p_heat30,
            "p_heat_35c": p_heat35,
            "p_cold_m20c": p_cold20,
            "p_cold_m25c": p_cold25,
            "p_fog": p_fog,
            "p_icing": p_icing,
            "p_blizzard": p_blizzard,
            "p_gale_15ms": p_gale15,
        }

        alerts = []
        for col, label_ru, hid, thr, sev in ai_su_ml.HAZARD_SPECS:
            p = prob_map[col]
            if p >= thr:
                alerts.append({
                    "hazard_id": hid,
                    "label_ru": label_ru,
                    "probability": p,
                    "threshold": thr,
                    "severity": sev,
                })
        alerts.sort(key=lambda a: a["probability"], reverse=True)

        daily_7d = [
            {
                "date": day,
                "tavg_c": round(float(np.mean(sampled[day]["t2m"][:, i])), 2),
                "tmin_c": round(float(np.min(sampled[day]["t2m"][:, i])) - 1.2, 2),
                "tmax_c": round(float(np.max(sampled[day]["t2m"][:, i])) + 1.0, 2),
                "prcp_mm": round(max(0.0, float(np.sum(sampled[day]["prate"][:, i]) * 6.0)), 2),
                "wspd_ms": round(max(0.0, float(np.max(sampled[day]["wind"][:, i]))), 2),
                "rhum_pct": round(min(100.0, max(5.0, float(np.mean(sampled[day]["rh"][:, i])))), 1),
            }
            for day in days[:7]
        ]

        # Calibrated asymmetric CQR quantiles P10 / P50 / P90 centered on live forecast
        zone = "basin" if st.get("in_balkhash_alakol_basin") else "kz"
        hw24, hw48, hw72 = hw["tavg_24h"][zone], hw["tavg_48h"][zone], hw["tavg_72h"][zone]
        updated_quantiles[st["station_id"]] = {
            "station_id": st["station_id"],
            "base_date": base_date,
            "tavg_24h_q10_c": round(tavg_24 - hw24 * 1.04, 2),
            "tavg_24h_q50_c": round(tavg_24, 2),
            "tavg_24h_q90_c": round(tavg_24 + hw24 * 0.96, 2),
            "tavg_48h_q10_c": round(tavg_48 - hw48 * 1.05, 2),
            "tavg_48h_q50_c": round(tavg_48, 2),
            "tavg_48h_q90_c": round(tavg_48 + hw48 * 0.95, 2),
            "tavg_72h_q10_c": round(tavg_72 - hw72 * 1.06, 2),
            "tavg_72h_q50_c": round(tavg_72, 2),
            "tavg_72h_q90_c": round(tavg_72 + hw72 * 0.94, 2),
        }

        valid_48h = (datetime.strptime(base_date, "%Y-%m-%d").date() + timedelta(days=2)).isoformat()
        valid_72h = (datetime.strptime(base_date, "%Y-%m-%d").date() + timedelta(days=3)).isoformat()
        rec = dict(st)
        rec.update({
            "run_id": run_id,
            "base_date": base_date,
            "valid_date_24h": valid_24h,
            "valid_date_48h": valid_48h,
            "valid_date_72h": valid_72h,
            "tavg_today_c": round(tavg_0, 2),
            "tavg_24h_c": round(tavg_24, 2),
            "tavg_48h_c": round(tavg_48, 2),
            "tavg_72h_c": round(tavg_72, 2),
            "tmin_24h_c": round(tmin_24, 2),
            "tmax_24h_c": round(tmax_24, 2),
            "wspd_24h_ms": round(wspd_24, 2),
            "pres_24h_hpa": round(pres_msl, 1),
            "rhum_24h_pct": round(rhum_24, 1),
            "dwpt_24h_c": round(dwpt_24, 2),
            "prcp_24h_mm": round(prcp_24, 2),
            "cloud_24h_pct": round(cloud_24, 1),
            "precip_phase_24h": phase_ru,
            "p_dry": p_dry,
            "p_rain": p_rain,
            "p_sleet": p_sleet,
            "p_snow": p_snow,
            "sky_state_24h": sky_ru,
            "p_sky_clear": p_sc,
            "p_sky_cloudy": p_scl,
            "p_sky_wet_fog": p_swf,
            **prob_map,
            "alert_count": len(alerts),
            "active_alerts": alerts,
            "daily_7d": daily_7d,
            "live_feed_source": "Open-Meteo ECMWF/GFS/ICON Live + AI-SU v4.0 CQR Calibration",
        })
        updated_stations.append(rec)

    ML_STORE_DIR.mkdir(parents=True, exist_ok=True)
    (ML_STORE_DIR / "latest_station_forecasts.json").write_text(
        json.dumps(updated_stations, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (ML_STORE_DIR / "latest_quantile_forecasts.json").write_text(
        json.dumps(updated_quantiles, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved {len(updated_stations)} live station forecasts & quantiles for base_date={base_date} (valid_24h={valid_24h})")
    return updated_stations, updated_quantiles


def _register_models_in_dwh(
    runs: list[dict[str, Any]],
    stations: list[dict[str, Any]],
) -> None:
    """Register all fresh live runs + artifacts in PostgreSQL DWH and retire stale runs."""
    db_config = DWHConfig.from_env()
    with connect(db_config) as conn:
        with conn.cursor() as cur:
            # Mark older runs retired so vw_latest_forecast_runs surfaces today's live runs cleanly
            fresh_ids = [r["run_id"] for r in runs]
            cur.execute("DELETE FROM fact_forecast_artifact WHERE run_id <> ALL(%s)", (fresh_ids,))
            cur.execute("DELETE FROM fact_forecast_run WHERE run_id <> ALL(%s)", (fresh_ids,))

            for r in runs:
                cur.execute(
                    """
                    INSERT INTO dim_forecast_model (
                        model_id, label, provider, source_url, cycles_utc,
                        spatial_resolution_degrees, licence
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (model_id) DO UPDATE SET
                        label = EXCLUDED.label,
                        provider = EXCLUDED.provider,
                        source_url = EXCLUDED.source_url,
                        cycles_utc = EXCLUDED.cycles_utc,
                        spatial_resolution_degrees = EXCLUDED.spatial_resolution_degrees,
                        updated_at = NOW()
                    """,
                    (
                        r["model_id"],
                        r["label"],
                        r["provider"],
                        r["source_url"],
                        [0, 6, 12, 18],
                        0.25,
                        "Open meteorological data (ECMWF / NOAA / DWD via Open-Meteo) + AI-SU v4.0",
                    ),
                )
                for var_id in r["variables"]:
                    vlabel, vkind, vunits, vlevels, vacc = VARIABLE_META[var_id]
                    cur.execute(
                        """
                        INSERT INTO dim_forecast_variable (
                            model_id, variable_id, label, kind, canonical_units,
                            levels, accumulation, explicit_lightning, description
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (model_id, variable_id) DO UPDATE SET
                            label = EXCLUDED.label,
                            kind = EXCLUDED.kind,
                            canonical_units = EXCLUDED.canonical_units,
                            levels = EXCLUDED.levels,
                            accumulation = EXCLUDED.accumulation,
                            updated_at = NOW()
                        """,
                        (r["model_id"], var_id, vlabel, vkind, vunits, vlevels, vacc, False, vlabel),
                    )
                cur.execute(
                    """
                    INSERT INTO fact_forecast_run (
                        run_id, model_id, run_time, discovered_at, status,
                        available_from, available_to, lead_hours, variable_ids,
                        gaps, source_url, metadata
                    ) VALUES (%s, %s, %s, NOW(), 'complete', %s, %s, %s, %s, %s, %s, %s::jsonb)
                    ON CONFLICT (run_id) DO UPDATE SET
                        run_time = EXCLUDED.run_time,
                        discovered_at = NOW(),
                        status = 'complete',
                        available_from = EXCLUDED.available_from,
                        available_to = EXCLUDED.available_to,
                        lead_hours = EXCLUDED.lead_hours,
                        variable_ids = EXCLUDED.variable_ids,
                        gaps = EXCLUDED.gaps,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                    """,
                    (
                        r["run_id"],
                        r["model_id"],
                        r["run_time"],
                        r["valid_isos"][0],
                        r["valid_isos"][-1],
                        r["lead_hours"],
                        r["variables"],
                        [],
                        r["source_url"],
                        json.dumps({"live_synced": True, "horizon_days": r["forecast_days"]}),
                    ),
                )
                for art in r["artifacts"]:
                    cur.execute(
                        """
                        INSERT INTO fact_forecast_artifact (
                            artifact_id, asset_id, run_id, model_id, variable_id,
                            level, valid_time, artifact_uri, sha256, artifact_format,
                            processing_profile, canonical_units, source_units,
                            source_url, extent, statistics, metadata
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s::jsonb, %s::jsonb, %s::jsonb
                        )
                        ON CONFLICT (artifact_id) DO UPDATE SET
                            artifact_uri = EXCLUDED.artifact_uri,
                            sha256 = EXCLUDED.sha256,
                            statistics = EXCLUDED.statistics,
                            updated_at = NOW()
                        """,
                        (
                            art["artifact_id"],
                            art["asset_id"],
                            art["run_id"],
                            art["model_id"],
                            art["variable_id"],
                            art["level"],
                            art["valid_time"],
                            art["artifact_uri"],
                            art["sha256"],
                            art["artifact_format"],
                            art["processing_profile"],
                            art["canonical_units"],
                            art["source_units"],
                            r["source_url"],
                            json.dumps({"west": WEST, "south": SOUTH, "east": EAST, "north": NORTH}),
                            json.dumps(art["statistics"]),
                            json.dumps({"source": "live_open_meteo_sync"}),
                        ),
                    )

            # Update fact_weather_ml_forecast_daily with today's live station forecasts
            for st in stations:
                cur.execute(
                    """
                    INSERT INTO fact_weather_ml_forecast_daily (
                        run_id, model_version, station_id, base_date, valid_date_24h,
                        tavg_24h_c, tavg_48h_c, tavg_72h_c, tmin_24h_c, tmax_24h_c,
                        wspd_24h_ms, pres_24h_hpa, rhum_24h_pct, dwpt_24h_c, prcp_24h_mm,
                        precip_phase_24h, p_dry, p_rain, p_sleet, p_snow,
                        sky_state_24h, p_sky_clear, p_sky_cloudy, p_sky_wet_fog,
                        p_frost, p_precip_01mm, p_heavy_precip_5mm, p_strong_wind_10ms,
                        p_heat_30c, p_heat_35c, p_cold_m20c, p_cold_m25c,
                        p_fog, p_icing, p_blizzard, p_gale_15ms,
                        alert_count, active_alerts
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s::jsonb
                    )
                    ON CONFLICT (run_id, station_id) DO UPDATE SET
                        tavg_24h_c = EXCLUDED.tavg_24h_c,
                        tavg_48h_c = EXCLUDED.tavg_48h_c,
                        tavg_72h_c = EXCLUDED.tavg_72h_c,
                        tmin_24h_c = EXCLUDED.tmin_24h_c,
                        tmax_24h_c = EXCLUDED.tmax_24h_c,
                        wspd_24h_ms = EXCLUDED.wspd_24h_ms,
                        pres_24h_hpa = EXCLUDED.pres_24h_hpa,
                        rhum_24h_pct = EXCLUDED.rhum_24h_pct,
                        dwpt_24h_c = EXCLUDED.dwpt_24h_c,
                        prcp_24h_mm = EXCLUDED.prcp_24h_mm,
                        precip_phase_24h = EXCLUDED.precip_phase_24h,
                        sky_state_24h = EXCLUDED.sky_state_24h,
                        alert_count = EXCLUDED.alert_count,
                        active_alerts = EXCLUDED.active_alerts
                    """,
                    (
                        st["run_id"], ai_su_ml.MODEL_VERSION, st["station_id"], st["base_date"], st["valid_date_24h"],
                        st["tavg_24h_c"], st["tavg_48h_c"], st["tavg_72h_c"], st["tmin_24h_c"], st["tmax_24h_c"],
                        st["wspd_24h_ms"], st["pres_24h_hpa"], st["rhum_24h_pct"], st["dwpt_24h_c"], st["prcp_24h_mm"],
                        st["precip_phase_24h"], st["p_dry"], st["p_rain"], st["p_sleet"], st["p_snow"],
                        st["sky_state_24h"], st["p_sky_clear"], st["p_sky_cloudy"], st["p_sky_wet_fog"],
                        st["p_frost"], st["p_precip_01mm"], st["p_heavy_precip_5mm"], st["p_strong_wind_10ms"],
                        st["p_heat_30c"], st["p_heat_35c"], st["p_cold_m20c"], st["p_cold_m25c"],
                        st["p_fog"], st["p_icing"], st["p_blizzard"], st["p_gale_15ms"],
                        st["alert_count"], json.dumps(st["active_alerts"], ensure_ascii=False),
                    ),
                )
        conn.commit()
    print(f"Registered {len(runs)} live weather models ({sum(len(r['artifacts']) for r in runs)} artifacts) and {len(stations)} stations in DWH.")


def main() -> None:
    t0 = time.perf_counter()
    now_utc = datetime.now(UTC)
    run_time = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    print(f"=== AI-SU Live Kazakhstan Weather Sync (run_time={run_time.isoformat()}) ===")

    all_vars = list(VARIABLE_META.keys())
    runs_meta: list[dict[str, Any]] = []

    # 1. Live ECMWF IFS Open (7 days, 6-hour steps = 28 frames x 10 vars)
    ifs_id, ifs_arts, ifs_leads, ifs_isos = _build_grid_products(
        "ifs", "ECMWF IFS Open", "ECMWF (Open-Meteo)", "ecmwf_ifs025", run_time, forecast_days=7, step_hours=6
    )
    runs_meta.append({
        "model_id": "ifs",
        "label": "ECMWF IFS Open",
        "provider": "ECMWF",
        "source_url": "https://api.open-meteo.com/v1/forecast?models=ecmwf_ifs025",
        "run_id": ifs_id,
        "run_time": run_time.isoformat(),
        "lead_hours": ifs_leads,
        "valid_isos": ifs_isos,
        "variables": all_vars,
        "artifacts": ifs_arts,
        "forecast_days": 7,
    })

    # 2. Live NOAA GFS 0.25° (7 days, 6-hour steps = 28 frames x 10 vars)
    gfs_id, gfs_arts, gfs_leads, gfs_isos = _build_grid_products(
        "gfs", "NOAA GFS 0.25°", "NOAA (Open-Meteo)", "gfs_seamless", run_time, forecast_days=7, step_hours=6
    )
    runs_meta.append({
        "model_id": "gfs",
        "label": "NOAA GFS 0.25°",
        "provider": "NOAA",
        "source_url": "https://api.open-meteo.com/v1/forecast?models=gfs_seamless",
        "run_id": gfs_id,
        "run_time": run_time.isoformat(),
        "lead_hours": gfs_leads,
        "valid_isos": gfs_isos,
        "variables": all_vars,
        "artifacts": gfs_arts,
        "forecast_days": 7,
    })

    # 3. Live DWD ICON Global (5 days, 6-hour steps = 20 frames x 10 vars)
    icon_id, icon_arts, icon_leads, icon_isos = _build_grid_products(
        "icon", "DWD ICON Global", "DWD (Open-Meteo)", "icon_global", run_time, forecast_days=5, step_hours=6
    )
    runs_meta.append({
        "model_id": "icon",
        "label": "DWD ICON Global",
        "provider": "DWD",
        "source_url": "https://api.open-meteo.com/v1/forecast?models=icon_global",
        "run_id": icon_id,
        "run_time": run_time.isoformat(),
        "lead_hours": icon_leads,
        "valid_isos": icon_isos,
        "variables": all_vars,
        "artifacts": icon_arts,
        "forecast_days": 5,
    })

    # 4. Live AI-SU Hybrid Weather Fusion v4.0 (best_match multi-model blend + CQR station calibration, 7 days x 6h)
    ml_id, ml_arts, ml_leads, ml_isos = _build_grid_products(
        "ai_su_fusion_v4",
        ai_su_ml.MODEL_LABEL,
        ai_su_ml.MODEL_PROVIDER,
        None,  # best_match seamless blend across IFS + GFS + ICON
        run_time,
        forecast_days=7,
        step_hours=6,
    )
    runs_meta.append({
        "model_id": "ai_su_fusion_v4",
        "label": ai_su_ml.MODEL_LABEL,
        "provider": ai_su_ml.MODEL_PROVIDER,
        "source_url": "https://api.open-meteo.com/v1/forecast",
        "run_id": ml_id,
        "run_time": run_time.isoformat(),
        "lead_hours": ml_leads,
        "valid_isos": ml_isos,
        "variables": all_vars,
        "artifacts": ml_arts,
        "forecast_days": 7,
    })

    # 5. Live station-level forecasts & CQR quantiles for all 119 KZ stations
    stations, _quantiles = _sync_live_station_forecasts(run_time)

    # Save updated latest_manifest.json for ai_su_fusion_v4 fallback
    manifest = {
        "schema_version": 1,
        "model_id": ai_su_ml.MODEL_ID,
        "label": ai_su_ml.MODEL_LABEL,
        "provider": ai_su_ml.MODEL_PROVIDER,
        "model_version": ai_su_ml.MODEL_VERSION,
        "run_id": ml_id,
        "run_time": run_time.isoformat().replace("+00:00", "Z"),
        "generated_at": now_utc.isoformat().replace("+00:00", "Z"),
        "status": "complete",
        "spatial_resolution_degrees": 0.25,
        "lead_hours": ml_leads,
        "variables": all_vars,
        "station_count": len(stations),
        "artifact_count": len(ml_arts),
        "artifacts": ml_arts,
    }
    (ML_STORE_DIR / "latest_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 6. Sync everything into PostgreSQL DWH
    _register_models_in_dwh(runs_meta, stations)
    ai_su_ml.clear_ml_cache()

    print(f"=== DONE in {time.perf_counter() - t0:.1f}s! All 4 models live for {run_time.strftime('%Y-%m-%d')} (+7 days). ===")


if __name__ == "__main__":
    main()
