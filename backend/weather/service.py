from __future__ import annotations

import io
import json
import math
import os
import re
import threading
import time
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_bounds as grid_transform
from rasterio.warp import reproject, transform_bounds
from sqlalchemy import text

from backend.analytics.service import engine


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FORECAST_REGISTRY_PATH = (
    PROJECT_ROOT / "AI-For-Energy-parser" / "config" / "forecast_models.json"
)
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _query_all(sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    warehouse = engine()
    try:
        with warehouse.connect() as connection:
            return [dict(row._mapping) for row in connection.execute(text(sql), params or {})]
    finally:
        warehouse.dispose()


def _query_one(sql: str, params: dict[str, Any]) -> dict[str, Any] | None:
    rows = _query_all(sql, params)
    return rows[0] if rows else None


@lru_cache(maxsize=1)
def _registered_forecast_models() -> tuple[dict[str, Any], ...]:
    payload = json.loads(FORECAST_REGISTRY_PATH.read_text(encoding="utf-8"))
    registered: list[dict[str, Any]] = []
    for item in payload.get("models") or []:
        lead_rules = item.get("lead_rules") or {}
        maximum = max(
            (
                int(rule.get("end") or 0)
                for rules in lead_rules.values()
                for rule in rules
            ),
            default=0,
        )
        registered.append({
            "model_id": str(item["model_id"]),
            "label": item.get("label") or item["model_id"],
            "provider": item.get("provider"),
            "spatial_resolution_degrees": item.get("spatial_resolution_degrees"),
            "configured_max_lead_hours": maximum,
            "registered_variables": list(item.get("variables") or []),
            "runs": [],
            "unavailable_reasons": ["NO_PUBLISHED_RUNS"],
        })
    return tuple(registered)


_CAPABILITIES_LOCK = threading.Lock()
_CAPABILITIES_CACHE: tuple[float, tuple[int, int], dict[str, Any]] | None = None
_CAPABILITIES_TTL_SECONDS = 60.0


def forecast_capabilities() -> dict[str, Any]:
    global _CAPABILITIES_CACHE
    cache_sig = (id(_query_all), id(_utcnow))
    now_mono = time.monotonic()
    with _CAPABILITIES_LOCK:
        hit = _CAPABILITIES_CACHE
        if hit and hit[1] == cache_sig and (now_mono - hit[0]) < _CAPABILITIES_TTL_SECONDS:
            return hit[2]
    catalogue_error = None
    try:
        rows = _query_all(
            """
            SELECT * FROM vw_latest_forecast_runs
            ORDER BY model_id, run_time DESC
            """
        )
        artifact_rows = _query_all(
            """
            SELECT run_id, variable_id,
                   ARRAY_AGG(DISTINCT valid_time ORDER BY valid_time) AS valid_times
            FROM fact_forecast_artifact
            GROUP BY run_id, variable_id
            ORDER BY run_id, variable_id
            """
        )
    except Exception:
        rows = []
        artifact_rows = []
        catalogue_error = "FORECAST_CATALOG_UNAVAILABLE"
    published_by_run: dict[str, dict[str, list[datetime]]] = {}
    for artifact_row in artifact_rows:
        run_id = str(artifact_row.get("run_id") or "")
        variable_id = str(artifact_row.get("variable_id") or "")
        if not run_id or not variable_id:
            continue
        times: list[datetime] = []
        for value in artifact_row.get("valid_times") or []:
            parsed = value
            if isinstance(parsed, str):
                parsed = datetime.fromisoformat(parsed.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            times.append(parsed.astimezone(UTC))
        if times:
            published_by_run.setdefault(run_id, {})[variable_id] = sorted(set(times))
    now = _utcnow()
    models: dict[str, dict[str, Any]] = {
        model["model_id"]: {**model, "runs": [], "unavailable_reasons": list(model["unavailable_reasons"])}
        for model in _registered_forecast_models()
    }
    for row in rows:
        model_id = str(row["model_id"])
        published = published_by_run.get(str(row["run_id"]), {})
        # A discovered provider manifest is not a usable map layer. Only expose
        # runs once at least one immutable artifact has been published.
        if not published:
            continue
        model = models.setdefault(
            model_id,
            {
                "model_id": model_id,
                "label": row.get("model_label") or model_id,
                "provider": row.get("provider"),
                "spatial_resolution_degrees": row.get("spatial_resolution_degrees"),
                "configured_max_lead_hours": max([int(value) for value in row.get("lead_hours") or []], default=0),
                "registered_variables": list(row.get("variable_ids") or []),
                "runs": [],
                "unavailable_reasons": [],
            },
        )
        run_time = row["run_time"]
        if isinstance(run_time, str):
            run_time = datetime.fromisoformat(run_time.replace("Z", "+00:00"))
        if run_time.tzinfo is None:
            run_time = run_time.replace(tzinfo=UTC)
        published_times = sorted({
            valid_time
            for times in published.values()
            for valid_time in times
        })
        leads = sorted({
            max(0, round((valid_time - run_time.astimezone(UTC)).total_seconds() / 3600))
            for valid_time in published_times
        })
        gaps = [int(value) for value in row.get("gaps") or []]
        source_status = str(row.get("status") or "partial")
        expected_variables = [str(value) for value in row.get("variable_ids") or []]
        expected_max_lead = max([int(value) for value in row.get("lead_hours") or []], default=0)
        published_max_leads = {
            variable_id: max(
                round((valid_time - run_time.astimezone(UTC)).total_seconds() / 3600)
                for valid_time in times
            )
            for variable_id, times in published.items()
            if times
        }
        artifacts_incomplete = any(
            published_max_leads.get(variable_id, -1) < expected_max_lead
            for variable_id in expected_variables
        )
        status = "partial" if artifacts_incomplete else source_status
        reasons: list[str] = []
        if source_status != "complete":
            reasons.append(f"RUN_{source_status.upper()}")
        if gaps:
            reasons.append("MISSING_LEAD_TIMES")
        if artifacts_incomplete:
            reasons.append("PUBLISHED_ARTIFACTS_INCOMPLETE")
        age_hours = max(0.0, (now - run_time.astimezone(UTC)).total_seconds() / 3600)
        variable_ids = [
            str(variable_id)
            for variable_id in row.get("variable_ids") or []
            if str(variable_id) in published
        ]
        variable_ids.extend(sorted(set(published) - set(variable_ids)))
        variable_valid_times = {
            variable_id: [_iso(value) for value in published[variable_id]]
            for variable_id in variable_ids
        }
        model["runs"].append(
            {
                "run_id": row["run_id"],
                "run_time": _iso(run_time),
                "status": status,
                "available_from": _iso(published_times[0]),
                "available_to": _iso(published_times[-1]),
                "lead_hours": leads,
                "valid_times": [_iso(value) for value in published_times],
                "variable_valid_times": variable_valid_times,
                "variables": variable_ids,
                "gaps": gaps,
                "artifact_count": sum(len(times) for times in published.values()),
                "unavailable_reasons": reasons,
                "freshness": {
                    "age_hours": round(age_hours, 2),
                    "stale": age_hours > 12,
                    "discovered_at": _iso(row["discovered_at"]),
                },
            }
        )
        model["unavailable_reasons"] = []
    if catalogue_error:
        for model in models.values():
            if catalogue_error not in model["unavailable_reasons"]:
                model["unavailable_reasons"].append(catalogue_error)
    payload = {
        "schema_version": 1,
        "generated_at": _iso(now),
        "models": list(models.values()),
        "timeline_contract": "EXACT_DISCOVERED_VALID_TIMES",
    }
    if not catalogue_error:
        with _CAPABILITIES_LOCK:
            _CAPABILITIES_CACHE = (time.monotonic(), cache_sig, payload)
    return payload


def _validate_id(name: str, value: str) -> str:
    if not _SAFE_ID.fullmatch(value):
        raise ValueError(f"invalid {name}")
    return value


def _valid_time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid valid_time") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _artifact_row(run_id: str, variable_id: str, valid_time: str, artifact_format: str):
    _validate_id("run_id", run_id)
    _validate_id("variable_id", variable_id)
    timestamp = _valid_time(valid_time)
    try:
        row = _query_one(
            """
            SELECT artifact_uri, sha256, canonical_units, processing_profile
            FROM fact_forecast_artifact
            WHERE run_id = :run_id AND variable_id = :variable_id
              AND valid_time = :valid_time AND artifact_format = :artifact_format
            ORDER BY updated_at DESC LIMIT 1
            """,
            {
                "run_id": run_id,
                "variable_id": variable_id,
                "valid_time": timestamp,
                "artifact_format": artifact_format,
            },
        )
    except Exception:
        row = None
    if row is None and run_id.startswith("ai_su_fusion_v4-"):
        from . import ai_su_ml

        return ai_su_ml.resolve_local_artifact(run_id, variable_id, _iso(timestamp), artifact_format)
    return row


def _artifact_path(uri: str) -> Path:
    root = Path(
        os.getenv(
            "FORECAST_STORE_ROOT",
            PROJECT_ROOT / "AI-For-Energy-parser" / "storage" / "forecast",
        )
    ).resolve()
    candidate = Path(uri)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("forecast artifact resolves outside forecast store") from exc
    if not resolved.is_file():
        raise FileNotFoundError("forecast artifact file is unavailable")
    return resolved


def _tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    if not (0 <= z <= 18 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise ValueError("invalid tile coordinates")
    n = 2.0**z
    west = x / n * 360.0 - 180.0
    east = (x + 1) / n * 360.0 - 180.0
    north = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return west, south, east, north


_WEATHER_PALETTES: dict[str, tuple[float, float, tuple[tuple[int, int, int], ...], float | None]] = {
    "wind_10m": (0.0, 30.0, ((219, 234, 254), (6, 182, 212), (15, 23, 42)), None),
    "air_temperature_2m": (-40.0, 45.0, ((37, 99, 235), (224, 242, 254), (254, 243, 199), (245, 158, 11), (185, 28, 28)), None),
    "soil_temperature": (-20.0, 40.0, ((30, 64, 175), (167, 243, 208), (101, 163, 13), (146, 64, 14)), None),
    "precipitation_rate": (0.0, 20.0, ((224, 242, 254), (56, 189, 248), (2, 132, 199), (30, 64, 175), (23, 37, 84)), 0.05),
    "precipitation_accumulation": (0.0, 50.0, ((236, 254, 255), (103, 232, 249), (8, 145, 178), (3, 105, 161), (22, 78, 99)), 0.1),
    "mean_sea_level_pressure": (960.0, 1040.0, ((14, 116, 144), (125, 211, 252), (248, 250, 252), (251, 191, 36), (180, 83, 9)), None),
    "relative_humidity": (0.0, 100.0, ((254, 249, 195), (134, 239, 172), (13, 148, 136), (19, 78, 74)), None),
    "cloud_total": (0.0, 100.0, ((241, 245, 249), (203, 213, 225), (100, 116, 139), (30, 41, 59)), 1.0),
    "cape": (0.0, 4000.0, ((254, 240, 138), (251, 146, 60), (220, 38, 38), (88, 28, 135)), 25.0),
    "snow_depth": (0.0, 1.0, ((239, 246, 255), (147, 197, 253), (59, 130, 246), (30, 58, 138)), 0.001),
}


def _rgba(values: np.ndarray, variable_id: str, canonical_units: str) -> np.ndarray:
    result = np.zeros((values.shape[0], values.shape[1], 4), dtype=np.uint8)
    valid = np.isfinite(values)
    if not valid.any():
        return result
    low, high, palette, transparent_below = _WEATHER_PALETTES.get(
        variable_id,
        (0.0, 1.0, ((219, 234, 254), (14, 116, 144)), None),
    )
    styled_values = values.astype("float64", copy=False)
    if variable_id == "mean_sea_level_pressure" and canonical_units.casefold() in {"pa", "pascal", "pascals"}:
        styled_values = styled_values / 100.0
    normalized = np.clip((styled_values - low) / (high - low), 0, 1)
    normalized = np.nan_to_num(normalized, nan=0.0, posinf=1.0, neginf=0.0)
    scaled = normalized * (len(palette) - 1)
    lower = np.floor(scaled).astype(int)
    upper = np.minimum(lower + 1, len(palette) - 1)
    fraction = scaled - lower
    palette_array = np.asarray(palette, dtype="float64")
    colours = (
        palette_array[lower] * (1.0 - fraction[..., None])
        + palette_array[upper] * fraction[..., None]
    )
    result[..., :3] = np.clip(colours, 0, 255).astype(np.uint8)
    alpha = np.where(valid, 184, 0)
    if transparent_below is not None:
        alpha = np.where(valid & (styled_values > transparent_below), 80 + normalized * 120, 0)
        if variable_id in {"precipitation_rate", "precipitation_accumulation"}:
            dry = valid & (styled_values <= transparent_below)
            result[dry, :3] = (193, 215, 225)
            alpha = np.where(dry, 112, alpha)
    result[..., 3] = np.clip(alpha, 0, 205).astype(np.uint8)
    return result


@lru_cache(maxsize=512)
def _render_tile_cached(
    path: str,
    sha256: str,
    variable_id: str,
    canonical_units: str,
    z: int,
    x: int,
    y: int,
) -> bytes:
    bounds = transform_bounds("EPSG:4326", "EPSG:3857", *_tile_bounds(z, x, y))
    values = np.full((256, 256), np.nan, dtype="float32")
    with rasterio.open(path) as source:
        reproject(
            rasterio.band(source, 1), values,
            src_transform=source.transform, src_crs=source.crs, src_nodata=source.nodata,
            dst_transform=grid_transform(*bounds, 256, 256), dst_crs="EPSG:3857", dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
    image = Image.fromarray(_rgba(values, variable_id, canonical_units), mode="RGBA")
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def clear_tile_cache() -> None:
    global _CAPABILITIES_CACHE
    with _CAPABILITIES_LOCK:
        _CAPABILITIES_CACHE = None
    _render_tile_cached.cache_clear()
    _render_wind_tile_cached.cache_clear()
    _wind_speed_grid.cache_clear()


def tile_cache_info():
    return _render_tile_cached.cache_info()


@lru_cache(maxsize=32)
def _wind_speed_grid(path: str, sha256: str):
    """Derive a scalar speed field from the actual published U/V grid."""
    vectors = json.loads(Path(path).read_text(encoding="utf-8")).get("vectors", [])
    latitudes = sorted({float(vector["lat"]) for vector in vectors})
    longitudes = sorted({float(vector["lon"]) for vector in vectors})
    if len(latitudes) < 2 or len(longitudes) < 2:
        raise FileNotFoundError("forecast wind grid is unavailable")
    lat_index = {value: len(latitudes) - 1 - index for index, value in enumerate(latitudes)}
    lon_index = {value: index for index, value in enumerate(longitudes)}
    values = np.full((len(latitudes), len(longitudes)), np.nan, dtype="float32")
    for vector in vectors:
        values[lat_index[float(vector["lat"])]][lon_index[float(vector["lon"])]] = math.hypot(
            float(vector["u"]), float(vector["v"]),
        )
    dx = float(np.median(np.diff(longitudes)))
    dy = float(np.median(np.diff(latitudes)))
    transform = grid_transform(
        longitudes[0] - dx / 2, latitudes[0] - dy / 2,
        longitudes[-1] + dx / 2, latitudes[-1] + dy / 2,
        len(longitudes), len(latitudes),
    )
    return values, transform


@lru_cache(maxsize=512)
def _render_wind_tile_cached(path: str, sha256: str, z: int, x: int, y: int) -> bytes:
    bounds = transform_bounds("EPSG:4326", "EPSG:3857", *_tile_bounds(z, x, y))
    source, transform = _wind_speed_grid(path, sha256)
    values = np.full((256, 256), np.nan, dtype="float32")
    reproject(
        source, values,
        src_transform=transform, src_crs="EPSG:4326", src_nodata=np.nan,
        dst_transform=grid_transform(*bounds, 256, 256), dst_crs="EPSG:3857", dst_nodata=np.nan,
        resampling=Resampling.bilinear,
    )
    output = io.BytesIO()
    Image.fromarray(_rgba(values, "wind_10m", "m s-1")).save(output, format="PNG", optimize=True)
    return output.getvalue()


def render_forecast_tile(
    run_id: str,
    variable_id: str,
    valid_time: str,
    z: int,
    x: int,
    y: int,
) -> bytes:
    row = _artifact_row(run_id, variable_id, valid_time, "json" if variable_id == "wind_10m" else "cog")
    if row is None:
        raise FileNotFoundError("forecast artifact is unavailable")
    path = _artifact_path(str(row["artifact_uri"]))
    if variable_id == "wind_10m":
        return _render_wind_tile_cached(str(path), str(row["sha256"]), z, x, y)
    return _render_tile_cached(
        str(path),
        str(row["sha256"]),
        variable_id,
        str(row.get("canonical_units") or ""),
        z,
        x,
        y,
    )


def artifact_etag(run_id: str, variable_id: str, valid_time: str, artifact_format="cog") -> str:
    if variable_id == "wind_10m" and artifact_format == "cog":
        artifact_format = "json"
    row = _artifact_row(run_id, variable_id, valid_time, artifact_format)
    if row is None:
        raise FileNotFoundError("forecast artifact is unavailable")
    return f'"{row["sha256"]}"'


def wind_vectors(
    run_id: str,
    variable_id: str,
    valid_time: str,
    bbox: tuple[float, float, float, float],
    density: int,
) -> dict[str, Any]:
    if not 1 <= density <= 100:
        raise ValueError("density must be between 1 and 100")
    west, south, east, north = bbox
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("invalid vector bounding box")
    row = _artifact_row(run_id, variable_id, valid_time, "json")
    if row is None:
        raise FileNotFoundError("forecast vector artifact is unavailable")
    path = _artifact_path(str(row["artifact_uri"]))
    payload = json.loads(path.read_text(encoding="utf-8"))
    vectors = [
        item
        for item in payload.get("vectors", [])
        if west <= float(item["lon"]) <= east and south <= float(item["lat"]) <= north
    ]
    maximum = density * density
    if len(vectors) > maximum:
        stride = math.ceil(len(vectors) / maximum)
        vectors = vectors[::stride][:maximum]
    return {
        "schema_version": 1,
        "run_id": run_id,
        "variable_id": variable_id,
        "valid_time": _iso(_valid_time(valid_time)),
        "bbox": list(bbox),
        "density": density,
        "vectors": vectors,
        "etag": f'"{row["sha256"]}"',
    }
