"""Deterministic surface-water extent, never reservoir volume."""
from __future__ import annotations

import hashlib

import numpy as np
from pyproj import Geod, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform as shape_transform, unary_union
from shapely.prepared import prep

from backend.agent_hub.adaptive_evidence import ComputationRecord, TimeRange
from .models import RasterWindow, WaterComparison, WaterExtentResult

MAX_FALLBACK_PIXELS = 40_000
INVALID_SCL = {0, 1, 3, 8, 9, 10, 11}  # no data, saturated, shadow, clouds, cirrus, snow


def _pixel_polygon(t, row: int, col: int):
    a, b, c, d, e, f = t
    corners = [(a*(col+dx)+b*(row+dy)+c, d*(col+dx)+e*(row+dy)+f)
               for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))]
    from shapely.geometry import Polygon
    return Polygon(corners)


def _aoi_mask(aoi, t, crs, height, width):
    try:
        from rasterio.features import geometry_mask
        from rasterio.transform import Affine
        return geometry_mask([mapping(aoi)], out_shape=(height, width),
                             transform=Affine(*t), invert=True, all_touched=False)
    except ImportError:
        if height * width > MAX_FALLBACK_PIXELS:
            raise RuntimeError("RASTERIO_REQUIRED_FOR_LARGE_AOI")
        prepared = prep(aoi)
        return np.fromiter((prepared.covers(_pixel_polygon(t, row, col).centroid)
                            for row in range(height) for col in range(width)),
                           dtype=bool).reshape(height, width)


def _water_geometry(mask, t, aoi):
    try:
        from rasterio.features import shapes
        from rasterio.transform import Affine
        pieces = [shape(geom) for geom, value in shapes(mask.astype("uint8"), mask=mask,
                                                        transform=Affine(*t)) if value == 1]
    except ImportError:
        if mask.size > MAX_FALLBACK_PIXELS:
            raise RuntimeError("RASTERIO_REQUIRED_FOR_POLYGONIZATION")
        pieces = [_pixel_polygon(t, int(r), int(c)) for r, c in zip(*np.where(mask))]
    return (unary_union(pieces) if pieces else shape({"type": "GeometryCollection", "geometries": []})).intersection(aoi)


def compute_water_extent(window: RasterWindow, aoi_geojson: dict, *, threshold: float = 0.0) -> WaterExtentResult:
    if not -1.0 <= threshold <= 1.0:
        raise ValueError("NDWI_THRESHOLD_OUT_OF_RANGE")
    green = np.asarray(window.green, dtype="float64")
    nir = np.asarray(window.nir, dtype="float64")
    if green.ndim != 2 or green.shape != nir.shape or green.size > 4_000_000:
        raise ValueError("INVALID_RASTER_WINDOW")
    if window.scl is not None and np.asarray(window.scl).shape != green.shape:
        raise ValueError("SCL_GRID_MISMATCH")
    aoi_ll = shape(aoi_geojson)
    if not aoi_ll.is_valid or aoi_ll.is_empty or aoi_ll.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError("INVALID_AOI")
    to_local = Transformer.from_crs("EPSG:4326", window.crs, always_xy=True).transform
    aoi = shape_transform(to_local, aoi_ll)
    inside = _aoi_mask(aoi, window.transform, window.crs, *green.shape)
    denominator = green + nir
    valid = inside & np.isfinite(green) & np.isfinite(nir) & (denominator != 0)
    if window.green_nodata is not None:
        valid &= green != window.green_nodata
    if window.nir_nodata is not None:
        valid &= nir != window.nir_nodata
    if window.scl is not None:
        valid &= ~np.isin(np.asarray(window.scl), list(INVALID_SCL))
    ndwi = np.full(green.shape, np.nan, dtype="float64")
    np.divide(green - nir, denominator, out=ndwi, where=valid)
    water = valid & (ndwi > threshold)
    local_geom = _water_geometry(water, window.transform, aoi)
    to_ll = Transformer.from_crs(window.crs, "EPSG:4326", always_xy=True).transform
    water_ll = shape_transform(to_ll, local_geom)
    geod = Geod(ellps="WGS84")
    area = abs(geod.geometry_area_perimeter(water_ll)[0]) if not water_ll.is_empty else 0.0
    aoi_count = int(inside.sum())
    cloud_ratio = None
    if window.scl is not None and aoi_count:
        cloud_ratio = float((inside & np.isin(np.asarray(window.scl), [3, 8, 9, 10])).sum() / aoi_count)
    center = aoi.centroid
    lon0, lat0 = to_ll(center.x, center.y)
    a, b, _, d, e, _ = window.transform
    lon_x, lat_x = to_ll(center.x + a, center.y + d)
    lon_y, lat_y = to_ll(center.x + b, center.y + e)
    width_m = geod.inv(lon0, lat0, lon_x, lat_x)[2]
    height_m = geod.inv(lon0, lat0, lon_y, lat_y)[2]
    resolution_m = float((width_m * height_m) ** .5)
    valid_count = int(valid.sum())
    water_count = int(water.sum())
    valid_ratio = float(valid_count / aoi_count) if aoi_count else 0.0
    ndwi_mean = float(np.mean(ndwi[valid])) if valid_count else None
    water_fraction = float(water_count / valid_count) if valid_count else None
    # Coverage is kept separate from usability.  The current bounded reader
    # clips the window to the scene, so this ratio describes the AOI pixels
    # present in the returned scene window; validity is reported independently.
    scene_coverage = 1.0 if aoi_count else 0.0
    quality_status = "USABLE" if valid_count else "UNUSABLE"
    blocker = None if valid_count else "NO_VALID_PIXELS_AFTER_QUALITY_MASK"
    measured_area = area if valid_count else None
    return WaterExtentResult(measured_area, measured_area / 1_000_000 if measured_area is not None else None, valid_count,
                             aoi_count - int(valid.sum()), aoi_count, threshold,
                             "WGS84 geodesic", ndwi, water, valid, mapping(water_ll),
                             valid_ratio, valid_ratio, 1 - valid_ratio if aoi_count else 0.0,
                             cloud_ratio, resolution_m, processing_backend=window.backend,
                             ndwi_mean=ndwi_mean, water_fraction_valid=water_fraction,
                             scene_coverage_fraction=scene_coverage,
                             quality_status=quality_status, blocker_code=blocker)


def area_record(result: WaterExtentResult, *, scene_id: str, aoi_id: str,
                acquired_at: str, scl_used: bool) -> ComputationRecord:
    identity = f"{scene_id}|{aoi_id}|{acquired_at}|{result.threshold}|ndwi-b03-b08-v1"
    return ComputationRecord(
        computation_id="eo-" + hashlib.sha256(identity.encode()).hexdigest()[:20],
        operation="WATER_EXTENT_AREA", input_evidence_ids=(scene_id, aoi_id),
        parameters={"algorithm": "NDWI=(B03-B08)/(B03+B08)", "version": "1",
                    "threshold": result.threshold, "valid_pixels": result.valid_pixels,
                    "excluded_pixels": result.excluded_pixels, "coverage_fraction": result.coverage_fraction,
                    "valid_pixel_ratio": result.valid_pixel_ratio,
                    "excluded_pixel_ratio": result.excluded_pixel_ratio,
                    "cloud_or_shadow_ratio": result.cloud_or_shadow_ratio,
                    "spatial_resolution_m": result.spatial_resolution_m,
                    "reference_validation_status": result.reference_validation_status,
                    "processing_backend": result.processing_backend,
                    "SCL_used": scl_used, "invalid_SCL_classes": sorted(INVALID_SCL) if scl_used else [],
                    "area_method": "WGS84 geodesic", "quantity": "surface_water_area_not_volume"},
        output_value=result.area_m2, unit="m2",
        time_scope=TimeRange(acquired_at, acquired_at),
        implementation="backend.eo.processing.compute_water_extent/v2")


def compare_water_extent(a: WaterExtentResult, b: WaterExtentResult) -> WaterComparison:
    if a.threshold != b.threshold or a.area_crs != b.area_crs:
        raise ValueError("INCOMPARABLE_METHODS")
    delta = b.area_m2 - a.area_m2
    return WaterComparison(a.area_m2, b.area_m2, delta,
                           delta / a.area_m2 if a.area_m2 else None, True)


def volume_from_area(*_args, **_kwargs):
    raise ValueError("VOLUME_REQUIRES_VALIDATED_STAGE_AREA_VOLUME_OR_BATHYMETRY")
