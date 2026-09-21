"""Point membership for the local Ile-Balkhash basin boundary.

The boundary is geometry-only, so this module deliberately makes no claims
about administrative attributes.  It is used to screen source-backed point
objects before they enter application-facing canonical/KG/GIS layers.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BOUNDARY = (
    WORKSPACE_ROOT / "qgis" / "data" / "generated" / "basin_boundary.geojson"
)


def _on_segment(
    longitude: float,
    latitude: float,
    start: list[float],
    end: list[float],
) -> bool:
    x1, y1 = start[:2]
    x2, y2 = end[:2]
    cross = (longitude - x1) * (y2 - y1) - (latitude - y1) * (x2 - x1)
    if abs(cross) > 1e-10:
        return False
    return (
        min(x1, x2) - 1e-10 <= longitude <= max(x1, x2) + 1e-10
        and min(y1, y2) - 1e-10 <= latitude <= max(y1, y2) + 1e-10
    )


def _ring_contains(ring: list[list[float]], longitude: float, latitude: float) -> bool:
    inside = False
    previous = ring[-1]
    for current in ring:
        if _on_segment(longitude, latitude, previous, current):
            return True
        x1, y1 = previous[:2]
        x2, y2 = current[:2]
        if (y1 > latitude) != (y2 > latitude):
            crossing_x = x1 + (latitude - y1) * (x2 - x1) / (y2 - y1)
            if longitude < crossing_x:
                inside = not inside
        previous = current
    return inside


@lru_cache(maxsize=4)
def _load_polygons(path_text: str, mtime_ns: int) -> tuple:
    del mtime_ns
    document = json.loads(Path(path_text).read_text(encoding="utf-8"))
    feature = document["features"][0]
    geometry = feature["geometry"]
    if geometry["type"] == "Polygon":
        polygons = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        polygons = geometry["coordinates"]
    else:
        raise ValueError("Basin boundary must be Polygon or MultiPolygon")
    return tuple(
        tuple(tuple(tuple(point[:2]) for point in ring) for ring in polygon)
        for polygon in polygons
    )


def point_in_ile_balkhash_basin(
    latitude: float,
    longitude: float,
    *,
    boundary_path: str | Path = DEFAULT_BOUNDARY,
) -> bool:
    """Return true when a WGS84 point is covered by the local basin polygon."""

    path = Path(boundary_path)
    polygons = _load_polygons(str(path.resolve()), path.stat().st_mtime_ns)
    for polygon in polygons:
        outer, *holes = polygon
        if not _ring_contains(outer, longitude, latitude):
            continue
        if any(_ring_contains(hole, longitude, latitude) for hole in holes):
            continue
        return True
    return False
