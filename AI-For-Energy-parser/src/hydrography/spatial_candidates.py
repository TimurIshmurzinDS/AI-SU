"""Reference polygon candidates are not canonical geometry assertions."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry


@dataclass(frozen=True)
class SpatialCandidate:
    source_asset_id: str
    source_dataset: str
    source_feature_id: str
    geometry_wkt: str
    geometry_type: str
    crs: str
    geometry_sha256: str
    validation_status: str
    rejection_reason: str | None
    point_inside: bool | None
    point_distance_deg: float | None
    canonical_entity_id: str | None = None


def evaluate_polygon_candidate(
    geometry: BaseGeometry,
    *, source_asset_id: str,
    source_dataset: str,
    source_feature_id: str,
    crs: str,
    canonical_entity_id: str | None = None,
    canonical_point: tuple[float, float] | None = None,
) -> SpatialCandidate:
    """Validate geometry and rank spatial evidence, never auto-accept identity.

    A point supplied here must itself be source-backed. The geometry is kept
    exactly as received; invalid polygons are not silently repaired.
    """
    original_wkt = geometry.wkt
    reason = None
    if geometry.geom_type not in {"Polygon", "MultiPolygon"}:
        reason = "NOT_POLYGON"
    elif geometry.is_empty:
        reason = "EMPTY_GEOMETRY"
    elif crs != "EPSG:4326":
        reason = "CRS_NOT_WGS84"
    elif not geometry.is_valid:
        reason = "INVALID_OGC_GEOMETRY"
    elif not (-180 <= geometry.bounds[0] <= geometry.bounds[2] <= 180
              and -90 <= geometry.bounds[1] <= geometry.bounds[3] <= 90):
        reason = "INVALID_COORDINATE_RANGE"

    inside = None
    distance = None
    if reason is None and canonical_point is not None:
        point = Point(*canonical_point)
        inside = geometry.covers(point)
        distance = geometry.distance(point)

    return SpatialCandidate(
        source_asset_id=source_asset_id,
        source_dataset=source_dataset,
        source_feature_id=str(source_feature_id),
        geometry_wkt=original_wkt,
        geometry_type=geometry.geom_type,
        crs=crs,
        geometry_sha256=sha256(original_wkt.encode("utf-8")).hexdigest(),
        validation_status="REJECTED" if reason else "CANDIDATE",
        rejection_reason=reason,
        point_inside=inside,
        point_distance_deg=distance,
        canonical_entity_id=canonical_entity_id,
    )
