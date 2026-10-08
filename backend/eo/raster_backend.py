"""Rasterio-only AOI window reader. Local paths are for operator/test use, not API input."""
from __future__ import annotations

from typing import Any, Callable

import numpy as np
from shapely.geometry import shape

from .models import RasterWindow
from .raster_session import cdse_raster_env

MAX_PIXELS = 4_000_000


def _asset_spec(value: str | dict[str, Any]) -> tuple[str, int, float, float]:
    if isinstance(value, str):
        return value, 1, 1.0, 0.0
    path = str(value.get("href") or value.get("path") or "")
    band = int(value.get("band", 1))
    scale = float(value.get("scale", 1.0))
    offset = float(value.get("offset", 0.0))
    if not path or band < 1 or not np.isfinite(scale) or not np.isfinite(offset) or scale == 0:
        raise ValueError("INVALID_RASTER_ASSET_MAPPING")
    return path, band, scale, offset


def read_aoi_window(assets: dict[str, str | dict[str, Any]], aoi: dict, *,
                    env_options: dict[str, str] | None = None,
                    stage_callback: Callable[[str], None] | None = None) -> RasterWindow:
    try:
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.warp import reproject, transform_geom
        from rasterio.windows import Window, from_bounds
    except ImportError as exc:
        raise RuntimeError("RASTERIO_NOT_INSTALLED") from exc
    if not {"B03_10m", "B08_10m"} <= assets.keys():
        raise ValueError("MISSING_REQUIRED_BANDS")
    arrays: dict[str, np.ndarray] = {}
    nodata: dict[str, float | None] = {}
    green_transform = None
    green_crs = None
    for key in ("B03_10m", "B08_10m", "SCL_20m"):
        if key not in assets:
            continue
        band = key.split("_", 1)[0]
        if stage_callback:
            stage_callback(f"RASTERIO_OPEN_{band}")
        with (cdse_raster_env(env_options) if env_options else rasterio.Env(
              GDAL_HTTP_TIMEOUT="25", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR")):
            href, band_index, scale, offset = _asset_spec(assets[key])
            with rasterio.open(href) as src:
                if stage_callback:
                    stage_callback(f"WINDOW_READ_{band}")
                if src.crs is None or src.count < band_index:
                    raise ValueError("RASTER_CRS_OR_BAND_MISSING")
                local_aoi = shape(transform_geom("EPSG:4326", src.crs, aoi))
                window = from_bounds(*local_aoi.bounds, transform=src.transform).round_offsets().round_lengths()
                try:
                    window = window.intersection(Window(0, 0, src.width, src.height))
                except Exception as exc:
                    raise ValueError("AOI_OUTSIDE_SCENE") from exc
                if window.width < 1 or window.height < 1 or window.width * window.height > MAX_PIXELS:
                    raise ValueError("AOI_RASTER_WINDOW_LIMIT")
                values = src.read(band_index, window=window)
                if key != "SCL_20m":
                    values = values.astype("float64") * scale + offset
                nodata[key] = src.nodata
                if key == "B03_10m":
                    arrays[key] = values
                    green_transform = src.window_transform(window)
                    green_crs = src.crs
                else:
                    if green_transform is None:
                        raise ValueError("GREEN_BAND_REQUIRED_FIRST")
                    aligned = np.zeros(arrays["B03_10m"].shape, dtype=values.dtype)
                    reproject(values, aligned, src_transform=src.window_transform(window),
                              src_crs=src.crs, src_nodata=src.nodata,
                              dst_transform=green_transform, dst_crs=green_crs,
                              dst_nodata=src.nodata if src.nodata is not None else 0,
                              resampling=(Resampling.nearest if key == "SCL_20m" else Resampling.bilinear))
                    arrays[key] = aligned
    return RasterWindow(arrays["B03_10m"], arrays["B08_10m"],
                        tuple(green_transform)[:6], str(green_crs),
                        nodata["B03_10m"], nodata["B08_10m"], arrays.get("SCL_20m"),
                        backend="RASTERIO")
