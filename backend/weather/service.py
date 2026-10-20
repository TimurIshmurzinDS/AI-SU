from __future__ import annotations

import io
import json
import math
import os
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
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


def forecast_capabilities() -> dict[str, Any]:
    catalogue_error = None
    try:
        rows = _query_all(
            """
            SELECT * FROM vw_latest_forecast_runs
            ORDER BY model_id, run_time DESC
            """
        )
    except Exception:
        rows = []
        catalogue_error = "FORECAST_CATALOG_UNAVAILABLE"
    now = _utcnow()
    models: dict[str, dict[str, Any]] = {
        model["model_id"]: {**model, "runs": [], "unavailable_reasons": list(model["unavailable_reasons"])}
        for model in _registered_forecast_models()
    }
    for row in rows:
        model_id = str(row["model_id"])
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
        leads = [int(value) for value in row.get("lead_hours") or []]
        gaps = [int(value) for value in row.get("gaps") or []]
        status = str(row.get("status") or "partial")
        reasons: list[str] = []
        if status != "complete":
            reasons.append(f"RUN_{status.upper()}")
        if gaps:
            reasons.append("MISSING_LEAD_TIMES")
        age_hours = max(0.0, (now - run_time.astimezone(UTC)).total_seconds() / 3600)
        model["runs"].append(
            {
                "run_id": row["run_id"],
                "run_time": _iso(run_time),
                "status": status,
                "available_from": _iso(row["available_from"]),
                "available_to": _iso(row["available_to"]),
                "lead_hours": leads,
                "valid_times": [_iso(run_time + timedelta(hours=lead)) for lead in leads],
                "variables": list(row.get("variable_ids") or []),
                "gaps": gaps,
                "artifact_count": int(row.get("artifact_count") or 0),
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
    return {
        "schema_version": 1,
        "generated_at": _iso(now),
        "models": list(models.values()),
        "timeline_contract": "EXACT_DISCOVERED_VALID_TIMES",
    }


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
    return _query_one(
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


def _artifact_path(uri: str) -> Path:
    root = Path(os.getenv("FORECAST_STORE_ROOT", PROJECT_ROOT / "storage" / "forecast")).resolve()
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


def _rgba(values: np.ndarray) -> np.ndarray:
    result = np.zeros((values.shape[0], values.shape[1], 4), dtype=np.uint8)
    valid = np.isfinite(values)
    if not valid.any():
        return result
    low, high = np.nanpercentile(values, [2, 98])
    if not math.isfinite(float(low)) or not math.isfinite(float(high)) or high <= low:
        normalized = np.full(values.shape, 0.5)
    else:
        normalized = np.clip((values - low) / (high - low), 0, 1)
    result[..., 0] = (30 + normalized * 205).astype(np.uint8)
    result[..., 1] = (88 + normalized * 130).astype(np.uint8)
    result[..., 2] = (145 - normalized * 90).astype(np.uint8)
    result[..., 3] = np.where(valid, 205, 0).astype(np.uint8)
    return result


@lru_cache(maxsize=512)
def _render_tile_cached(path: str, sha256: str, z: int, x: int, y: int) -> bytes:
    bounds = _tile_bounds(z, x, y)
    with rasterio.open(path) as source:
        window = from_bounds(*bounds, transform=source.transform)
        values = source.read(
            1,
            window=window,
            out_shape=(256, 256),
            boundless=True,
            fill_value=np.nan,
            resampling=Resampling.bilinear,
        )
    image = Image.fromarray(_rgba(values), mode="RGBA")
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def clear_tile_cache() -> None:
    _render_tile_cached.cache_clear()


def tile_cache_info():
    return _render_tile_cached.cache_info()


def render_forecast_tile(
    run_id: str,
    variable_id: str,
    valid_time: str,
    z: int,
    x: int,
    y: int,
) -> bytes:
    row = _artifact_row(run_id, variable_id, valid_time, "cog")
    if row is None:
        raise FileNotFoundError("forecast artifact is unavailable")
    path = _artifact_path(str(row["artifact_uri"]))
    return _render_tile_cached(str(path), str(row["sha256"]), z, x, y)


def artifact_etag(run_id: str, variable_id: str, valid_time: str, artifact_format="cog") -> str:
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
