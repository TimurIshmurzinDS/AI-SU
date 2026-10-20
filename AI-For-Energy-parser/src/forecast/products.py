from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
import xarray as xr
from rasterio.transform import from_origin

from src.forecast.models import ForecastArtifact

from .processing import canonical_scalar_values


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_id(prefix: str, *parts: object) -> str:
    material = "|".join(str(part) for part in parts)
    return f"{prefix}_" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


def _context(dataset: xr.Dataset) -> tuple[str, str, str, str, str]:
    required = ("model_id", "run_id", "asset_id", "source_url", "source_units")
    values = tuple(str(dataset.attrs.get(key, "")).strip() for key in required)
    if not all(values[:3]):
        raise ValueError("forecast dataset is missing model/run/asset provenance")
    return values  # type: ignore[return-value]


def _select_2d(data: xr.DataArray, valid_time: datetime) -> xr.DataArray:
    selected = data
    for coord in ("valid_time", "time"):
        if coord in selected.dims:
            target = np.datetime64(valid_time.replace(tzinfo=None))
            if target not in selected[coord].values:
                raise ValueError(f"valid time {valid_time.isoformat()} is unavailable")
            selected = selected.sel({coord: target})
    selected = selected.squeeze(drop=True)
    if set(selected.dims) != {"lat", "lon"}:
        raise ValueError(f"map product requires a 2-D lat/lon grid, got {selected.dims}")
    return selected.transpose("lat", "lon")


def _output_path(
    output_root: str | Path,
    model_id: str,
    run_id: str,
    product_id: str,
    valid_time: datetime,
    suffix: str,
) -> Path:
    target = (
        Path(output_root)
        / model_id
        / run_id
        / product_id
        / f"{valid_time:%Y%m%dT%H%M%SZ}.{suffix}"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _artifact(
    *,
    dataset: xr.Dataset,
    variable_id: str,
    valid_time: datetime,
    path: Path,
    artifact_format: str,
    profile: str,
    units: str,
    level: str = "surface",
    metadata: tuple[tuple[str, Any], ...] = (),
) -> ForecastArtifact:
    model_id, run_id, asset_id, source_url, source_units = _context(dataset)
    return ForecastArtifact(
        artifact_id=_stable_id("forecastartifact", run_id, variable_id, valid_time, profile),
        asset_id=asset_id,
        run_id=run_id,
        model_id=model_id,
        variable_id=variable_id,
        valid_time=valid_time,
        uri=str(path.resolve()),
        sha256=_sha256(path),
        format=artifact_format,  # type: ignore[arg-type]
        processing_profile=profile,
        units=units,
        level=level,
        extent=(
            float(dataset.lon.min()),
            float(dataset.lat.min()),
            float(dataset.lon.max()),
            float(dataset.lat.max()),
        ),
        metadata=metadata,
        source_url=source_url,
        source_units=source_units,
    )


def build_scalar_product(
    dataset: xr.Dataset,
    variable: str,
    valid_time: datetime,
    output_root: str | Path,
) -> ForecastArtifact:
    if variable not in dataset:
        raise KeyError(variable)
    data = _select_2d(dataset[variable], valid_time)
    converted, units = canonical_scalar_values(data)
    lons = np.asarray(converted.lon.values, dtype=float)
    lats = np.asarray(converted.lat.values, dtype=float)
    if len(lons) < 2 or len(lats) < 2:
        raise ValueError("COG output requires at least two latitude and longitude cells")
    xres = float(np.median(np.diff(lons)))
    yres = float(np.median(np.diff(lats)))
    values = np.asarray(converted.values, dtype="float32")
    if lats[0] < lats[-1]:
        values = np.flipud(values)
        north = float(lats[-1] + yres / 2)
    else:
        north = float(lats[0] + abs(yres) / 2)
    west = float(lons[0] - xres / 2)
    transform = from_origin(west, north, abs(xres), abs(yres))
    model_id, run_id, *_ = _context(dataset)
    path = _output_path(output_root, model_id, run_id, variable, valid_time, "tif")
    temporary = path.with_name(f"{path.name}.tmp")
    with rasterio.open(
        temporary,
        "w",
        driver="COG",
        height=values.shape[0],
        width=values.shape[1],
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
        nodata=np.nan,
        compress="DEFLATE",
        overview_resampling="average",
    ) as target:
        target.write(values, 1)
        target.update_tags(
            variable_id=variable,
            units=units,
            valid_time=valid_time.isoformat(),
            processing_profile="scalar-cog-v1",
        )
    temporary.replace(path)
    extra: list[tuple[str, Any]] = []
    if "soil_depth_cm" in data.attrs:
        extra.append(("soil_depth_cm", data.attrs["soil_depth_cm"]))
    return _artifact(
        dataset=dataset,
        variable_id=variable,
        valid_time=valid_time,
        path=path,
        artifact_format="cog",
        profile="scalar-cog-v1",
        units=units,
        level=str(data.attrs.get("level", "surface")),
        metadata=tuple(extra),
    )


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        encoding="utf-8",
    )
    temporary.replace(path)


def build_wind_product(
    dataset: xr.Dataset,
    u_variable: str,
    v_variable: str,
    valid_time: datetime,
    output_root: str | Path,
) -> ForecastArtifact:
    u = _select_2d(dataset[u_variable], valid_time)
    v = _select_2d(dataset[v_variable], valid_time)
    if u.shape != v.shape:
        raise ValueError("wind U/V grids must have identical dimensions")
    stride = max(1, math.ceil(math.sqrt(u.size / 2500)))
    vectors: list[dict[str, float]] = []
    for lat_index in range(0, u.sizes["lat"], stride):
        for lon_index in range(0, u.sizes["lon"], stride):
            u_value = float(u.values[lat_index, lon_index])
            v_value = float(v.values[lat_index, lon_index])
            if not (math.isfinite(u_value) and math.isfinite(v_value)):
                continue
            vectors.append(
                {
                    "lat": float(u.lat.values[lat_index]),
                    "lon": float(u.lon.values[lon_index]),
                    "u": round(u_value, 5),
                    "v": round(v_value, 5),
                    "speed": round(math.hypot(u_value, v_value), 5),
                    "direction_degrees": round(
                        (270.0 - math.degrees(math.atan2(v_value, u_value))) % 360.0,
                        5,
                    ),
                }
            )
    model_id, run_id, *_ = _context(dataset)
    path = _output_path(output_root, model_id, run_id, "wind", valid_time, "json")
    _atomic_json(
        path,
        {
            "schema_version": 1,
            "valid_time": valid_time.isoformat(),
            "units": "m s-1",
            "stride": stride,
            "vectors": vectors,
        },
    )
    return _artifact(
        dataset=dataset,
        variable_id="wind_10m",
        valid_time=valid_time,
        path=path,
        artifact_format="json",
        profile="wind-vector-v1",
        units="m s-1",
        level="10_m_above_ground",
        metadata=(("vector_count", len(vectors)), ("stride", stride)),
    )


def build_cyclone_candidates(
    dataset: xr.Dataset,
    valid_time: datetime,
    output_root: str | Path,
) -> ForecastArtifact:
    pressure = _select_2d(dataset["mean_sea_level_pressure"], valid_time)
    u = _select_2d(dataset["u10"], valid_time)
    v = _select_2d(dataset["v10"], valid_time)
    values = np.asarray(pressure.values, dtype=float)
    vorticity = np.gradient(np.asarray(v.values, dtype=float), axis=1) - np.gradient(
        np.asarray(u.values, dtype=float), axis=0
    )
    candidates: list[dict[str, float]] = []
    for row in range(1, values.shape[0] - 1):
        for column in range(1, values.shape[1] - 1):
            window = values[row - 1 : row + 2, column - 1 : column + 2]
            center = values[row, column]
            depression = float(np.nanmean(window) - center)
            curl = float(abs(vorticity[row, column]))
            if center <= np.nanmin(window) and depression >= 150.0 and curl >= 0.5:
                candidates.append(
                    {
                        "lat": float(pressure.lat.values[row]),
                        "lon": float(pressure.lon.values[column]),
                        "pressure_pa": center,
                        "pressure_depression_pa": round(depression, 3),
                        "grid_vorticity": round(curl, 6),
                    }
                )
    model_id, run_id, *_ = _context(dataset)
    path = _output_path(
        output_root, model_id, run_id, "cyclone_candidates", valid_time, "json"
    )
    payload = {
        "schema_version": 1,
        "algorithm_version": "cyclone-candidate-v1",
        "label": "Derived model diagnostic — not an observed cyclone",
        "valid_time": valid_time.isoformat(),
        "thresholds": {"pressure_depression_pa": 150.0, "grid_vorticity": 0.5},
        "candidates": candidates,
    }
    _atomic_json(path, payload)
    return _artifact(
        dataset=dataset,
        variable_id="cyclone_candidates",
        valid_time=valid_time,
        path=path,
        artifact_format="json",
        profile="cyclone-candidate-v1",
        units="1",
        level="mean_sea_level",
        metadata=(("candidate_count", len(candidates)), ("derived", True)),
    )
