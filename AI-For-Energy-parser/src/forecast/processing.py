from __future__ import annotations

from pathlib import Path

import numpy as np
import xarray as xr

from src.forecast.models import ForecastAsset


KAZAKHSTAN_BBOX = (46.0, 40.0, 88.0, 56.0)


def _open_dataset(path: Path, asset: ForecastAsset) -> xr.Dataset:
    suffix = path.suffix.lower()
    if suffix in {".nc", ".netcdf"}:
        return xr.open_dataset(path)
    selectors = tuple(dict(asset.metadata).get("grib_short_names") or ())
    try:
        if selectors:
            selected: list[xr.Dataset] = []
            for short_name in selectors:
                source = xr.open_dataset(
                    path,
                    engine="cfgrib",
                    backend_kwargs={
                        "filter_by_keys": {"shortName": short_name},
                        "indexpath": "",
                    },
                )
                selected.append(source.load())
                source.close()
            if not selected:
                raise ValueError("GRIB selector set is empty")
            return xr.merge(selected, compat="override", join="exact")
        return xr.open_dataset(path, engine="cfgrib")
    except (ImportError, ValueError) as exc:
        raise RuntimeError(
            "GRIB input requires the optional cfgrib/eccodes runtime"
        ) from exc


def open_normalized_grid(path: str | Path, asset: ForecastAsset) -> xr.Dataset:
    """Open a provider grid, normalise coordinates, and clip to Kazakhstan."""

    source = _open_dataset(Path(path), asset)
    rename: dict[str, str] = {}
    for candidate in ("longitude", "x"):
        if candidate in source.coords and "lon" not in source.coords:
            rename[candidate] = "lon"
            break
    for candidate in ("latitude", "y"):
        if candidate in source.coords and "lat" not in source.coords:
            rename[candidate] = "lat"
            break
    dataset = source.rename(rename).load()
    source.close()
    if "lon" not in dataset.coords or "lat" not in dataset.coords:
        raise ValueError("forecast grid requires latitude/longitude coordinates")

    normalized_lon = ((dataset.lon.astype(float) + 180.0) % 360.0) - 180.0
    dataset = dataset.assign_coords(lon=normalized_lon).sortby("lon").sortby("lat")
    west, south, east, north = KAZAKHSTAN_BBOX
    dataset = dataset.sel(lon=slice(west, east), lat=slice(south, north))
    if dataset.sizes.get("lon", 0) == 0 or dataset.sizes.get("lat", 0) == 0:
        raise ValueError("forecast grid does not intersect Kazakhstan")
    dataset.attrs.update(
        {
            "model_id": asset.model_id,
            "run_id": asset.run_id,
            "asset_id": asset.asset_id,
            "source_url": asset.source_url,
            "source_units": asset.source_units,
            "source_checksum": asset.checksum or "",
            "valid_time": asset.valid_time.isoformat(),
            "clip_bbox": list(KAZAKHSTAN_BBOX),
            "normalization_profile": "kz-grid-normalization-v1",
        }
    )
    return dataset


def derive_accumulation_interval(
    dataset: xr.Dataset, variable: str, step: int | float
) -> xr.DataArray:
    """Derive an interval field without subtracting across provider resets."""

    if variable not in dataset:
        raise KeyError(variable)
    data = dataset[variable]
    if "step" not in data.dims:
        raise ValueError("accumulated forecast variable requires a step dimension")
    steps = [float(value) for value in dataset.step.values]
    target = float(step)
    if target not in steps:
        raise ValueError(f"forecast step {step} is unavailable")
    index = steps.index(target)
    current = data.isel(step=index).astype(float)
    if index == 0:
        interval = current.clip(min=0)
    else:
        previous = data.isel(step=index - 1).astype(float)
        difference = current - previous
        interval = xr.where(difference < 0, current, difference).clip(min=0)
    interval.attrs = dict(data.attrs)
    interval.attrs["accumulation_semantics"] = "interval_with_reset_detection"
    interval.attrs["source_step"] = target
    return interval


def canonical_scalar_values(data: xr.DataArray) -> tuple[xr.DataArray, str]:
    units = str(data.attrs.get("units", "")).strip()
    if units in {"K", "kelvin"}:
        converted = data.astype(float) - 273.15
        converted.attrs = dict(data.attrs)
        converted.attrs["source_units"] = units
        converted.attrs["units"] = "degC"
        return converted, "degC"
    if units == "Pa" and "pressure" in (data.name or ""):
        converted = data.astype(float) / 100.0
        converted.attrs = dict(data.attrs)
        converted.attrs["source_units"] = units
        converted.attrs["units"] = "hPa"
        return converted, "hPa"
    if units == "kg m-2":
        converted = data.astype(float)
        converted.attrs = dict(data.attrs)
        converted.attrs["units"] = "mm"
        return converted, "mm"
    return data.astype(float), units or "1"
