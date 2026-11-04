"""Fixed equal-area grid, fractional AOI edges, and non-additive scene mosaics.

This is a separate full-territory path. The bounded import safety limits are
not relaxed. Output represents a time-window composite, not a single date.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
from collections import OrderedDict

import numpy as np
from affine import Affine
from pyproj import Transformer
from rasterio.features import rasterize
from shapely.geometry import box, mapping, shape
from shapely.ops import transform, unary_union

GRID_CRS = "EPSG:6933"  # Equal-area metres, suitable for whole Kazakhstan.
METHOD_VERSION = "open-s2-ndwi-fixed-grid-v2-radiometry"
INVALID_SCL = {0, 1, 3, 8, 9, 10, 11}
_SOURCE_CACHE_LOCAL = threading.local()
REMOTE_SOURCE_CACHE_ENTRIES = 3  # one green/NIR/SCL triplet per worker


def _cache() -> OrderedDict:
    value = getattr(_SOURCE_CACHE_LOCAL, "sources", None)
    if value is None:
        value = OrderedDict()
        _SOURCE_CACHE_LOCAL.sources = value
    return value


def _cached_source(key: str, opener, *, max_entries: int = 18):
    if not 1 <= max_entries <= 64:
        raise ValueError("FULL_EXTENT_SOURCE_CACHE_SIZE_INVALID")
    cache = _cache()
    source = cache.pop(key, None)
    if source is not None and not getattr(source, "closed", False):
        cache[key] = source
        return source
    if source is not None:
        try:
            source.close()
        except Exception:
            pass
    source = opener()
    cache[key] = source
    while len(cache) > max_entries:
        _, evicted = cache.popitem(last=False)
        try:
            evicted.close()
        except Exception:
            pass
    return source


def _discard_cached_source(key: str) -> None:
    source = _cache().pop(key, None)
    if source is not None:
        try:
            source.close()
        except Exception:
            pass


def _clear_source_cache() -> None:
    cache = _cache()
    while cache:
        _, source = cache.popitem(last=False)
        try:
            source.close()
        except Exception:
            pass


def pixel_weights(tile: dict) -> np.ndarray:
    polygon = shape(tile["geometry_projected"])
    affine = Affine(*tile["transform"])
    dimensions = (tile["height"], tile["width"])
    # Intersections can retain touching lines beside polygons. Collections have
    # no boundary in GEOS; only their polygonal members contribute pixel area.
    if polygon.geom_type == "GeometryCollection":
        pending, polygons = list(polygon.geoms), []
        while pending:
            part = pending.pop()
            if part.geom_type == "Polygon":
                polygons.append(part)
            elif part.geom_type in {"MultiPolygon", "GeometryCollection"}:
                pending.extend(part.geoms)
        if not polygons:
            return np.zeros(dimensions, dtype="float64")
        polygon = unary_union(polygons)
    weights = rasterize([(mapping(polygon), 1)], out_shape=dimensions, transform=affine,
                        fill=0, all_touched=True, dtype="uint8").astype("float64")
    boundary = rasterize([(mapping(polygon.boundary), 1)], out_shape=dimensions,
                         transform=affine, fill=0, all_touched=True, dtype="uint8")
    area = abs(affine.a * affine.e)
    for row, column in zip(*np.where(boundary)):
        left, top = affine @ (int(column), int(row))
        pixel = box(left, top + affine.e, left + affine.a, top)
        weights[row, column] = min(1.0, max(0.0, polygon.intersection(pixel).area / area))
    return weights


def plan_full_extent(geometry: dict, *, resolution_m: int = 30, tile_pixels: int = 600,
                     max_tiles: int = 1000) -> dict:
    if not 10 <= resolution_m <= 100 or not 1 <= tile_pixels <= 1200 or not 1 <= max_tiles <= 3000:
        raise ValueError("FULL_EXTENT_GRID_BUDGET_INVALID")
    polygon = shape(geometry)
    if polygon.geom_type not in {"Polygon", "MultiPolygon"} or polygon.is_empty or not polygon.is_valid:
        raise ValueError("FULL_EXTENT_VALID_POLYGON_REQUIRED")
    west, south, east, north = polygon.bounds
    if not (46 <= west <= east <= 88 and 40 <= south <= north <= 56):
        raise ValueError("FULL_EXTENT_OUTSIDE_KAZAKHSTAN_EXTENT")
    forward = Transformer.from_crs("EPSG:4326", GRID_CRS, always_xy=True).transform
    backward = Transformer.from_crs(GRID_CRS, "EPSG:4326", always_xy=True).transform
    projected = transform(forward, polygon)
    if projected.area > 250_000_000_000:
        raise ValueError("FULL_EXTENT_AREA_BUDGET_EXCEEDED")
    left, bottom, right, top = projected.bounds
    left = math.floor(left / resolution_m) * resolution_m
    top = math.ceil(top / resolution_m) * resolution_m
    width = int(math.ceil((right - left) / resolution_m))
    height = int(math.ceil((top - bottom) / resolution_m))
    # Reject unbounded plans before constructing the tile grid.
    if math.ceil(width / tile_pixels) * math.ceil(height / tile_pixels) > max_tiles * 10:
        raise ValueError("FULL_EXTENT_BBOX_TILE_BUDGET_EXCEEDED")
    tiles = []
    for row in range(0, height, tile_pixels):
        for column in range(0, width, tile_pixels):
            tile_width, tile_height = min(tile_pixels, width - column), min(tile_pixels, height - row)
            tile_left, tile_top = left + column * resolution_m, top - row * resolution_m
            bounds = (tile_left, tile_top - tile_height * resolution_m,
                      tile_left + tile_width * resolution_m, tile_top)
            clipped = projected.intersection(box(*bounds))
            if clipped.is_empty or clipped.area <= 1e-8:
                continue
            affine = Affine(resolution_m, 0, tile_left, 0, -resolution_m, tile_top)
            identity = f"{GRID_CRS}|{resolution_m}|{tile_left}|{tile_top}|{tile_width}|{tile_height}"
            tile = {"tile_id": "tile-" + hashlib.sha256(identity.encode()).hexdigest()[:20],
                    "crs": GRID_CRS, "width": tile_width, "height": tile_height,
                    "transform": list(affine)[:6], "bounds_projected": list(bounds),
                    "geometry": mapping(transform(backward, clipped)), "geometry_projected": mapping(clipped),
                    "pixel_area_m2": resolution_m ** 2}
            weights = pixel_weights(tile)
            tile["inside_pixel_count"] = int((weights > 1e-10).sum())
            tile["full_pixel_count"] = int((weights >= 1 - 1e-8).sum())
            tile["aoi_area_m2"] = float(weights.sum() * resolution_m ** 2)
            if tile["inside_pixel_count"]:
                tiles.append(tile)
            if len(tiles) > max_tiles:
                raise ValueError("FULL_EXTENT_TILE_BUDGET_EXCEEDED")
    checksum = hashlib.sha256(json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"scope": "FULL_REQUESTED_AOI", "geometry": geometry, "geometry_sha256": checksum,
            "crs": GRID_CRS, "resolution_m": resolution_m, "tile_pixels": tile_pixels,
            "tiles": tiles, "tile_count": len(tiles), "area_km2": projected.area / 1_000_000,
            "rasterized_aoi_area_km2": sum(item["aoi_area_m2"] for item in tiles) / 1_000_000,
            "method_version": METHOD_VERSION, "edge_policy": "fractional_polygon_intersection"}


def associate_target_water(tile_results: list[dict], reference_geometry: dict) -> dict:
    """Select 8-connected water touching a reference seed across tile edges.

    The reference is an association seed, not a classification mask: detected
    water may extend beyond it, while disconnected neighbouring water inside
    the broader search AOI is excluded.
    """
    from scipy.ndimage import label

    if not tile_results:
        raise ValueError("TARGET_ASSOCIATION_TILES_REQUIRED")
    reference = shape(reference_geometry)
    if reference.geom_type not in {"Polygon", "MultiPolygon"} or reference.is_empty or not reference.is_valid:
        raise ValueError("TARGET_ASSOCIATION_REFERENCE_INVALID")
    resolutions = {round(abs(float(item["tile"]["transform"][0])), 9) for item in tile_results}
    crs_values = {str(item["tile"]["crs"]) for item in tile_results}
    if len(resolutions) != 1 or len(crs_values) != 1:
        raise ValueError("TARGET_ASSOCIATION_GRID_MISMATCH")
    resolution = resolutions.pop()
    global_left = min(float(item["tile"]["transform"][2]) for item in tile_results)
    global_top = max(float(item["tile"]["transform"][5]) for item in tile_results)

    parent: dict[tuple[str, int], tuple[str, int]] = {}

    def find(key):
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def union(left_key, right_key):
        left_root, right_root = find(left_key), find(right_key)
        if left_root != right_root:
            parent[max(left_root, right_root)] = min(left_root, right_root)

    labelled: dict[str, np.ndarray] = {}
    seeds: set[tuple[str, int]] = set()
    edges: dict[tuple[int, int], list[tuple[str, int]]] = {}
    structure = np.ones((3, 3), dtype="uint8")
    for item in tile_results:
        tile, classification = item["tile"], np.asarray(item["classification"])
        expected = (int(tile["height"]), int(tile["width"]))
        if classification.shape != expected:
            raise ValueError("TARGET_ASSOCIATION_CLASSIFICATION_SHAPE_MISMATCH")
        tile_id = str(tile["tile_id"])
        water = classification == 2
        labels, count = label(water, structure=structure)
        labelled[tile_id] = labels
        for number in range(1, count + 1):
            find((tile_id, number))
        affine = Affine(*tile["transform"])
        projected_reference = transform(
            Transformer.from_crs("EPSG:4326", tile["crs"], always_xy=True).transform,
            reference,
        )
        seed = rasterize(
            [(mapping(projected_reference), 1)], out_shape=expected,
            transform=affine, fill=0, all_touched=True, dtype="uint8",
        ).astype(bool)
        for number in np.unique(labels[seed & water]):
            if number:
                seeds.add((tile_id, int(number)))
        row0 = int(round((global_top - float(tile["transform"][5])) / resolution))
        col0 = int(round((float(tile["transform"][2]) - global_left) / resolution))
        rows, columns = np.where(water)
        height, width = expected
        for row, column in zip(rows, columns):
            if row not in {0, height - 1} and column not in {0, width - 1}:
                continue
            key = (tile_id, int(labels[row, column]))
            edges.setdefault((row0 + int(row), col0 + int(column)), []).append(key)
    for (row, column), keys in edges.items():
        for delta_row in (-1, 0, 1):
            for delta_column in (-1, 0, 1):
                for left_key in keys:
                    for right_key in edges.get((row + delta_row, column + delta_column), []):
                        if left_key != right_key:
                            union(left_key, right_key)
    selected_roots = {find(key) for key in seeds}
    masks, target_area, candidate_area = {}, 0.0, 0.0
    selected_pixels = candidate_pixels = 0
    for item in tile_results:
        tile, classification = item["tile"], np.asarray(item["classification"])
        tile_id, labels = str(tile["tile_id"]), labelled[str(tile["tile_id"])]
        selected = np.zeros(labels.shape, dtype=bool)
        for number in np.unique(labels):
            if number and find((tile_id, int(number))) in selected_roots:
                selected |= labels == number
        water = classification == 2
        weights = pixel_weights(tile)
        pixel_area = float(tile["pixel_area_m2"])
        target_area += float(weights[selected].sum() * pixel_area)
        candidate_area += float(weights[water].sum() * pixel_area)
        selected_pixels += int(selected.sum())
        candidate_pixels += int(water.sum())
        masks[tile_id] = selected
    return {
        "state": "COMPLETE" if selected_roots else "NO_TARGET_WATER",
        "association_method": "EIGHT_CONNECTED_WATER_INTERSECTING_REFERENCE_SEED_V1",
        "target_water_area_km2": target_area / 1_000_000,
        "candidate_water_area_km2": candidate_area / 1_000_000,
        "excluded_disconnected_water_area_km2": max(0.0, candidate_area - target_area) / 1_000_000,
        "selected_pixel_count": selected_pixels,
        "candidate_water_pixel_count": candidate_pixels,
        "masks": masks,
    }


def read_scene_on_grid(scene: dict, tile: dict, *, allow_local: bool = False) -> dict:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    from .open_archive import safe_open_asset
    result, valid = {}, np.ones((tile["height"], tile["width"]), dtype=bool)
    # One environment and a small per-worker LRU avoid reopening the same
    # read-only COG headers for neighbouring tiles. Local fixtures stay
    # uncached so Windows can delete their temporary files deterministically.
    with rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                      GDAL_HTTP_CONNECTTIMEOUT="10", GDAL_HTTP_TIMEOUT="60",
                      GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="1"):
        for key in ("green", "nir", "scl"):
            band = scene["bands"][key]
            href = band["href"]
            if not allow_local and not safe_open_asset(href):
                raise ValueError("FULL_EXTENT_UNTRUSTED_ASSET")
            label = "B03" if key == "green" else "B08" if key == "nir" else "SCL"
            stage = f"RASTERIO_OPEN_{label}"

            def read(source):
                if source.crs is None or source.count != 1:
                    raise ValueError("FULL_EXTENT_INVALID_RASTER_BAND")
                if source.nodata is not None and source.nodata != band["nodata"]:
                    raise ValueError("FULL_EXTENT_NODATA_METADATA_MISMATCH")
                with WarpedVRT(source, crs=tile["crs"], transform=Affine(*tile["transform"]),
                               width=tile["width"], height=tile["height"], dtype="float32",
                               src_nodata=band["nodata"], nodata=band["nodata"],
                               resampling=Resampling.nearest if key == "scl" else Resampling.bilinear) as aligned:
                    return aligned.read(1, masked=True)

            try:
                if allow_local:
                    with rasterio.open(href) as source:
                        stage = f"WINDOW_READ_{label}"
                        values = read(source)
                else:
                    source = _cached_source(
                        href, lambda: rasterio.open(href),
                        max_entries=REMOTE_SOURCE_CACHE_ENTRIES,
                    )
                    stage = f"WINDOW_READ_{label}"
                    values = read(source)
            except Exception as exc:
                if not allow_local:
                    _discard_cached_source(href)
                    from .diagnostics import sanitize_remote_error
                    exc.eo_diagnostic = sanitize_remote_error(exc, stage)
                raise
            mask = ~np.ma.getmaskarray(values)
            raw = np.asarray(values.filled(band["nodata"]), dtype="float32")
            # Mask raw nodata before applying reflectance offset (0 becomes -0.1).
            valid &= mask & np.isfinite(raw) & (raw != band["nodata"])
            result[key] = raw * band["scale"] + band["offset"] if key != "scl" else raw.astype("uint8")
    result["valid"] = valid
    return result


def _reader_window_sha256(pixels: dict) -> str:
    """Fingerprint the exact resampled/radiometry-adjusted arrays consumed by classification."""
    digest = hashlib.sha256(b"ai-su-resampled-reader-window/v1\0")
    for name in ("green", "nir", "scl", "valid"):
        values = np.asarray(pixels[name])
        if values.dtype.hasobject or values.dtype.kind not in "biuf":
            raise ValueError("FULL_EXTENT_READER_WINDOW_DTYPE_INVALID")
        if values.dtype.byteorder == ">" or (values.dtype.byteorder == "=" and not np.little_endian):
            values = values.astype(values.dtype.newbyteorder("<"))
        values = np.ascontiguousarray(values)
        header = json.dumps({"name": name, "dtype": values.dtype.str,
                             "shape": list(values.shape)}, sort_keys=True,
                            separators=(",", ":")).encode("ascii")
        digest.update(len(header).to_bytes(4, "big"))
        digest.update(header)
        digest.update(values.tobytes(order="C"))
    return digest.hexdigest()


def composite_tile(tile: dict, scenes: list[dict], *, reader=read_scene_on_grid,
                   threshold: float = 0, minimum_coverage: float = .95) -> dict:
    if not -1 <= threshold <= 1 or not 0 < minimum_coverage <= 1 or len(scenes) > 10000:
        raise ValueError("FULL_EXTENT_COMPOSITE_PARAMETERS_INVALID")
    weights = pixel_weights(tile)
    inside = weights > 1e-10
    dimensions = inside.shape
    # Classification: 0 unknown, 1 dry, 2 water, 255 outside AOI.
    classification = np.full(dimensions, 255, dtype="uint8")
    classification[inside] = 0
    sources = np.zeros(dimensions, dtype="uint16")
    ice_seen, cloud_seen = np.zeros(dimensions, dtype=bool), np.zeros(dimensions, dtype=bool)
    selected_ndwi = np.full(dimensions, np.nan, dtype="float32")
    selected_negative = np.zeros(dimensions, dtype=bool)
    used, failed, recovered = [], [], []
    def rank(scene):
        cloud = scene.get("cloud_cover")
        return (float(cloud) if isinstance(cloud, (int, float)) and math.isfinite(cloud) else 101,
                str(scene["acquisition_datetime"]), str(scene["scene_id"]))
    ordered = sorted(scenes, key=rank)
    footprint = shape(tile["geometry"])
    for index, scene in enumerate(ordered, 1):
        if not np.any(inside & (classification == 0)):
            break
        if not shape(scene["geometry"]).intersects(footprint):
            continue
        pixels = None
        attempts = 0
        for attempt in range(1, 4):
            attempts = attempt
            try:
                pixels = reader(scene, tile)
                break
            except Exception as exc:
                try:
                    from rasterio.errors import RasterioIOError
                    transient_errors = (OSError, TimeoutError, RasterioIOError)
                except ImportError:
                    transient_errors = (OSError, TimeoutError)
                is_transient = isinstance(exc, transient_errors)
                if is_transient:
                    # A failed GDAL range read can leave the other bands from
                    # the same scene alive but unusable in this worker's LRU.
                    # Retrying against those handles causes an immediate
                    # second failure instead of reopening a clean triplet.
                    _clear_source_cache()
                if not is_transient or attempt == 3:
                    failure = {"scene_id": scene["scene_id"], "error_type": type(exc).__name__,
                               "attempts": attempts}
                    diagnostic = getattr(exc, "eo_diagnostic", None)
                    if isinstance(diagnostic, dict):
                        for key in ("stage", "error_code", "http_status"):
                            if key in diagnostic:
                                failure[key] = diagnostic[key]
                    failed.append(failure)
                    break
                time.sleep(0.25)
        if pixels is None:
            continue
        if attempts > 1:
            recovered.append({"scene_id": scene["scene_id"], "attempts": attempts})
        green, nir, scl, mask = (np.asarray(pixels[key]) for key in ("green", "nir", "scl", "valid"))
        if any(array.shape != dimensions for array in (green, nir, scl, mask)):
            raise ValueError("FULL_EXTENT_READER_GRID_MISMATCH")
        reader_window_sha256 = _reader_window_sha256(pixels)
        sensor_valid = inside & mask.astype(bool)
        ice_seen |= sensor_valid & (scl == 11)
        cloud_seen |= sensor_valid & np.isin(scl, [3, 8, 9, 10])
        # PB04+ explicitly preserves negative surface reflectance. Do not
        # confuse these valid raw DNs with nodata. Harmonize only the index
        # inputs (documented Sentinel Hub harmonizeValues behaviour), keeping
        # reader evidence intact; both nonpositive bands remain unknown.
        index_green, index_nir = np.maximum(green, 0), np.maximum(nir, 0)
        valid = (sensor_valid & np.isfinite(green) & np.isfinite(nir)
                 & (green <= 1.5) & (nir <= 1.5)
                 & ((index_green + index_nir) > 0) & ~np.isin(scl, list(INVALID_SCL)))
        fill = valid & (classification == 0)
        if not fill.any():
            continue
        ndwi = np.full(dimensions, np.nan, dtype="float32")
        np.divide(index_green - index_nir, index_green + index_nir, out=ndwi, where=valid)
        classification[fill] = np.where(ndwi[fill] > threshold, 2, 1)
        sources[fill] = index
        selected_ndwi[fill] = ndwi[fill]
        selected_negative[fill] = ((green < 0) | (nir < 0))[fill]
        used.append({"scene_id": scene["scene_id"], "source_index": index,
                     "acquisition_datetime": scene["acquisition_datetime"],
                     "metadata_sha256": scene.get("metadata_sha256"), "selected_pixels": int(fill.sum()),
                     "reader_window_schema": "ai-su-resampled-reader-window/v1",
                     "reader_window_sha256": reader_window_sha256})
    measured = inside & (classification != 0)
    unknown, water = inside & (classification == 0), classification == 2
    pixel_area = tile["pixel_area_m2"] / 1_000_000
    aoi_area = float(weights.sum() * pixel_area)
    water_area = float(weights[water].sum() * pixel_area)
    unknown_area = float(weights[unknown].sum() * pixel_area)
    cloud_unresolved_area = float(weights[unknown & cloud_seen].sum() * pixel_area)
    ice_unresolved_area = float(weights[unknown & ice_seen].sum() * pixel_area)
    coverage = float(weights[measured].sum() / weights.sum()) if weights.sum() else 0
    valid_count = int(measured.sum())
    quality_flags = []
    if cloud_unresolved_area > 0:
        quality_flags.append("CLOUD_LIMITED")
    if ice_unresolved_area > 0:
        quality_flags.append("ICE_LIMITED")
    if failed:
        quality_flags.append("SOURCE_READ_FAILURES")
    quality_state = ("ICE_LIMITED" if not valid_count and ice_unresolved_area > 0
                     else "NO_DATA" if not valid_count
                     else "COMPLETE" if coverage >= minimum_coverage else "PARTIAL")
    summary = {"tile_id": tile["tile_id"], "aoi_area_km2": aoi_area, "inside_pixels": int(inside.sum()),
               "valid_pixels": valid_count, "water_pixels": int(water.sum()), "unknown_pixels": int(unknown.sum()),
               "cloud_unresolved_pixels": int((unknown & cloud_seen).sum()), "ice_unresolved_pixels": int((unknown & ice_seen).sum()),
               "valid_pixel_fraction": coverage, "water_area_km2": water_area if valid_count else None,
               "water_area_lower_km2": water_area, "water_area_upper_km2": water_area + unknown_area,
               "unknown_area_km2": unknown_area, "cloud_unresolved_area_km2": cloud_unresolved_area,
               "ice_unresolved_area_km2": ice_unresolved_area,
               "quality_state": quality_state, "quality_flags": quality_flags,
               "sensitivity": {str(delta): float(weights[measured & (selected_ndwi > threshold + delta)].sum() * pixel_area)
                               for delta in (-.05, 0, .05)},
               "sources": used, "failed_scenes": failed, "recovered_scenes": recovered,
               "method_version": METHOD_VERSION,
               "threshold": threshold, "scientific_validation": "COMPUTED_UNVALIDATED",
               "negative_reflectance_selected_pixels": int(selected_negative.sum()),
               "index_reflectance_policy": "CLAMP_NEGATIVE_TO_ZERO_FOR_NDWI_ONLY",
               "temporal_semantics": "TIME_WINDOW_COMPOSITE_NOT_SINGLE_DATE",
               "bounds_semantics": "UNKNOWN_PIXEL_AREA_BOUNDS_NOT_STATISTICAL_CONFIDENCE_INTERVAL"}
    return {"classification": classification, "source_index": sources, "summary": summary}


def summarize_full_extent(plan: dict, summaries: dict[str, dict], *, minimum_coverage: float = .95) -> dict:
    known_ids = {tile["tile_id"] for tile in plan["tiles"]}
    if set(summaries) - known_ids:
        raise ValueError("FULL_EXTENT_UNKNOWN_TILE_SUMMARY")
    lower, upper, valid_area = 0., 0., 0.
    counts = {name: 0 for name in ("inside_pixels", "valid_pixels", "water_pixels", "unknown_pixels",
                                    "cloud_unresolved_pixels", "ice_unresolved_pixels")}
    uncertainty = {name: 0. for name in ("unknown_area_km2", "cloud_unresolved_area_km2", "ice_unresolved_area_km2")}
    sources, failed, recovered = {}, {}, {}
    for tile in plan["tiles"]:
        current = summaries.get(tile["tile_id"])
        if current:
            lower += current["water_area_lower_km2"]
            upper += current["water_area_upper_km2"]
            valid_area += current["aoi_area_km2"] * current["valid_pixel_fraction"]
            for name in counts:
                counts[name] += int(current.get(name, 0))
            for name in uncertainty:
                uncertainty[name] += float(current.get(name, 0.))
            for source in current.get("sources", []):
                scene_id = source["scene_id"]
                aggregate = sources.setdefault(scene_id, {key: source.get(key) for key in
                    ("scene_id", "acquisition_datetime", "metadata_sha256")})
                aggregate["selected_pixels"] = aggregate.get("selected_pixels", 0) + int(source.get("selected_pixels", 0))
                if source.get("reader_window_sha256"):
                    aggregate["reader_window_schema"] = source["reader_window_schema"]
                    aggregate.setdefault("reader_windows", []).append({
                        "tile_id": tile["tile_id"], "sha256": source["reader_window_sha256"],
                    })
            for name, target in (("failed_scenes", failed), ("recovered_scenes", recovered)):
                for item in current.get(name, []):
                    scene_id = item["scene_id"]
                    aggregate = target.setdefault(scene_id, {key: item[key] for key in item if key != "scene_id"})
                    aggregate["tile_count"] = aggregate.get("tile_count", 0) + 1
                    aggregate["attempts"] = max(aggregate.get("attempts", 0), int(item.get("attempts", 0)))
        else:
            missing_area = tile["aoi_area_m2"] / 1_000_000
            upper += missing_area
            uncertainty["unknown_area_km2"] += missing_area
            counts["inside_pixels"] += int(tile["inside_pixel_count"])
            counts["unknown_pixels"] += int(tile["inside_pixel_count"])
    total = plan["rasterized_aoi_area_km2"]
    coverage = valid_area / total if total else 0.
    missing = len(plan["tiles"]) - len(summaries)
    state = ("ICE_LIMITED" if not valid_area and uncertainty["ice_unresolved_area_km2"] > 0
             else "NO_DATA" if not valid_area
             else "PARTIAL" if missing or coverage < minimum_coverage else "COMPLETE")
    quality_flags = []
    if uncertainty["cloud_unresolved_area_km2"] > 0:
        quality_flags.append("CLOUD_LIMITED")
    if uncertainty["ice_unresolved_area_km2"] > 0:
        quality_flags.append("ICE_LIMITED")
    if failed:
        quality_flags.append("SOURCE_READ_FAILURES")
    return {"scope": "FULL_REQUESTED_AOI", "state": state, "quality_flags": quality_flags,
            "aoi_area_km2": total, "valid_pixel_fraction": coverage, **counts, **uncertainty,
            "water_area_km2": lower if valid_area else None, "water_area_lower_km2": lower,
            "water_area_upper_km2": upper, "completed_tiles": len(summaries), "missing_tiles": missing,
            "sources": sorted(sources.values(), key=lambda item: (item.get("acquisition_datetime") or "", item["scene_id"])),
            "failed_scenes": sorted(({"scene_id": key, **value} for key, value in failed.items()), key=lambda item: item["scene_id"]),
            "recovered_scenes": sorted(({"scene_id": key, **value} for key, value in recovered.items()), key=lambda item: item["scene_id"]),
            "scientific_validation": "COMPUTED_UNVALIDATED", "method_version": METHOD_VERSION}
