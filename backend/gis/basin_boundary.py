"""Read-only display geometry for the local Ile–Balkhash basin shapefile."""

from __future__ import annotations

import copy
import os
from functools import lru_cache

from shapely.geometry import Polygon, mapping
from shapely.ops import unary_union

from scripts.export_basin_boundary import SOURCE, read_polygons
from . import basin_boundaries as national_basin_boundaries


@lru_cache(maxsize=2)
def _feature_collection_for_source(_mtime_ns: int, _size: int) -> dict:
    """Expose geometry only; the shapefile has no trusted DBF attributes."""
    source_polygons = read_polygons(SOURCE)
    if not source_polygons:
        raise ValueError("Basin boundary geometry is empty")
    dissolved = unary_union([Polygon(rings[0], rings[1:]) for rings in source_polygons])
    if dissolved.is_empty or not dissolved.is_valid:
        raise ValueError("Basin boundary geometry is invalid")
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "id": "ile-balkhash-basin-boundary",
            "properties": {
                "label": "Иле–Балхашский бассейн",
                "source": "mapshape/basin_data.shp",
                "source_crs": "EPSG:3857",
            },
            "geometry": mapping(dissolved),
        }],
    }


def basin_boundary_feature_collection() -> dict:
    """Compatibility alias for Balkhash-Alakol, with legacy local fallback."""
    national_path = national_basin_boundaries.publication_path()
    if os.getenv("KZ_BASIN_BOUNDARIES_PATH", "").strip() or national_path.is_file():
        publication = national_basin_boundaries.basin_boundaries_feature_collection()
        feature = next(
            item
            for item in publication["features"]
            if item["properties"]["basin_id"] == "BALKHASH_ALAKOL"
        )
        return {
            "type": "FeatureCollection",
            "metadata": {
                **copy.deepcopy(publication["metadata"]),
                "compatibility_alias": True,
            },
            "features": [copy.deepcopy(feature)],
        }
    stat = SOURCE.stat()
    return _feature_collection_for_source(stat.st_mtime_ns, stat.st_size)
