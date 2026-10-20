"""Bounded national hydrography queries and river selection contracts."""

from __future__ import annotations

import math
import threading
import time
from datetime import date, datetime
from typing import Any, Iterable

from pyproj import CRS, Transformer
from shapely.geometry import Point, box, mapping, shape
from shapely.ops import transform
from shapely.strtree import STRtree
from sqlalchemy import text

from .service import engine as service_engine


KAZAKHSTAN_BOUNDS = (46.0, 40.0, 88.0, 56.0)
MAX_MAP_FEATURES = 5_000
MAX_INDEX_FEATURES = 50_000
INDEX_TTL_SECONDS = 120.0
_ALLOWED_CATEGORIES = {
    "river_reach",
    "lake_polygon",
    "reservoir_polygon",
    "catchment",
}
_REFERENCE_CACHE: dict[str, Any] = {"loaded_at": 0.0, "rows": ()}
_SPATIAL_INDEX_CACHE: dict[str, Any] = {
    "rows_identity": None,
    "row_count": -1,
    "tree": None,
    "rows": (),
}
_REFERENCE_LOCK = threading.Lock()


def _json_value(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, tuple):
        return list(value)
    return value


def _query_all(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    database = service_engine()
    try:
        with database.connect() as connection:
            return [
                {key: _json_value(value) for key, value in dict(row).items()}
                for row in connection.execute(text(sql), params).mappings().all()
            ]
    finally:
        database.dispose()


def _load_reference_feature_rows() -> tuple[dict[str, Any], ...]:
    rows = _query_all(
        """
        SELECT reference_feature_id, source_feature_id, feature_type,
               feature_name, geometry_json, geometry_crs, publication_id,
               source_asset_id, source_checksum, source_version,
               valid_from, valid_to, identity_status,
               basin_ids, canonical_entity_ids
        FROM vw_kz_reference_hydrography
        ORDER BY reference_feature_id
        LIMIT :limit
        """,
        {"limit": MAX_INDEX_FEATURES},
    )
    normalized: list[dict[str, Any]] = []
    for row in rows:
        geometry = row.get("geometry_json")
        if not isinstance(geometry, dict):
            continue
        try:
            parsed = shape(geometry)
        except (TypeError, ValueError):
            continue
        if parsed.is_empty or not parsed.is_valid:
            continue
        normalized.append({**row, "geometry_json": geometry, "_geometry": parsed})
    return tuple(normalized)


def _reference_feature_rows() -> tuple[dict[str, Any], ...]:
    now = time.monotonic()
    if now - float(_REFERENCE_CACHE["loaded_at"]) < INDEX_TTL_SECONDS:
        return _REFERENCE_CACHE["rows"]
    with _REFERENCE_LOCK:
        now = time.monotonic()
        if now - float(_REFERENCE_CACHE["loaded_at"]) >= INDEX_TTL_SECONDS:
            _REFERENCE_CACHE["rows"] = _load_reference_feature_rows()
            _REFERENCE_CACHE["loaded_at"] = now
    return _REFERENCE_CACHE["rows"]


def clear_reference_cache() -> None:
    with _REFERENCE_LOCK:
        _REFERENCE_CACHE.update({"loaded_at": 0.0, "rows": ()})
        _SPATIAL_INDEX_CACHE.update(
            {"rows_identity": None, "row_count": -1, "tree": None, "rows": ()}
        )


def _spatial_candidates(query_geometry) -> list[dict[str, Any]]:
    rows = _reference_feature_rows()
    identity = id(rows)
    with _REFERENCE_LOCK:
        if (
            _SPATIAL_INDEX_CACHE["rows_identity"] != identity
            or _SPATIAL_INDEX_CACHE["row_count"] != len(rows)
        ):
            indexed_rows = tuple(rows)
            geometries = [_geometry(row) for row in indexed_rows]
            _SPATIAL_INDEX_CACHE.update(
                {
                    "rows_identity": identity,
                    "row_count": len(indexed_rows),
                    "tree": STRtree(geometries) if geometries else None,
                    "rows": indexed_rows,
                }
            )
        tree = _SPATIAL_INDEX_CACHE["tree"]
        indexed_rows = _SPATIAL_INDEX_CACHE["rows"]
    if tree is None:
        return []
    return [indexed_rows[int(index)] for index in tree.query(query_geometry)]


def map_catalog() -> dict[str, Any]:
    return {
        "country_code": "KZ",
        "bounds": list(KAZAKHSTAN_BOUNDS),
        "max_feature_limit": MAX_MAP_FEATURES,
        "layers": [
            {
                "id": "river_reaches",
                "title": "River reaches",
                "geometry_types": ["LineString", "MultiLineString"],
                "geometry_semantics": "REFERENCE_FEATURE",
                "selectable": True,
                "min_zoom": 5,
            },
            {
                "id": "water_basins",
                "title": "Water-management basins",
                "geometry_types": ["Polygon", "MultiPolygon"],
                "geometry_semantics": "OFFICIAL_BOUNDARY_PUBLICATION",
                "selectable": True,
                "min_zoom": 4,
            },
            {
                "id": "hydro_entities",
                "title": "Canonical water objects",
                "geometry_types": ["Point", "LineString", "Polygon"],
                "geometry_semantics": "CANONICAL_ENTITY_WITH_SPATIAL_REPRESENTATION",
                "selectable": True,
                "min_zoom": 5,
            },
            {
                "id": "observations",
                "title": "Hydrological observations",
                "geometry_types": ["Point"],
                "geometry_semantics": "MONITORING_STATION",
                "selectable": True,
                "min_zoom": 6,
            },
        ],
    }


def _validate_bbox(bbox_value: Iterable[float]) -> tuple[float, float, float, float]:
    try:
        values = tuple(float(value) for value in bbox_value)
    except (TypeError, ValueError) as exc:
        raise ValueError("bbox must contain four numeric WGS84 values") from exc
    if len(values) != 4:
        raise ValueError("bbox must contain min_lon,min_lat,max_lon,max_lat")
    min_lon, min_lat, max_lon, max_lat = values
    if not all(math.isfinite(value) for value in values):
        raise ValueError("bbox values must be finite")
    if min_lon >= max_lon or min_lat >= max_lat:
        raise ValueError("bbox minimums must be smaller than maximums")
    if not box(*KAZAKHSTAN_BOUNDS).intersects(box(*values)):
        raise ValueError("bbox does not intersect Kazakhstan")
    return min_lon, min_lat, max_lon, max_lat


def _feature_type(row: dict[str, Any]) -> str:
    return str(row.get("feature_type") or "").strip().casefold()


def _geometry(row: dict[str, Any]):
    parsed = row.get("_geometry")
    if parsed is not None:
        return parsed
    return shape(row["geometry_json"])


def _map_feature(row: dict[str, Any]) -> dict[str, Any]:
    canonical_ids = list(row.get("canonical_entity_ids") or [])
    return {
        "type": "Feature",
        "id": str(row["reference_feature_id"]),
        "geometry": mapping(_geometry(row)),
        "properties": {
            "reference_feature_id": str(row["reference_feature_id"]),
            "source_feature_id": str(row.get("source_feature_id") or ""),
            "feature_type": _feature_type(row),
            "feature_name": row.get("feature_name"),
            "basin_ids": list(row.get("basin_ids") or []),
            "canonical_entity_ids": canonical_ids,
            "identity_status": row.get("identity_status") or (
                "RESOLVED" if canonical_ids else "UNRESOLVED"
            ),
            "geometry_semantics": "REFERENCE_FEATURE",
            "source_asset_id": row.get("source_asset_id"),
            "source_checksum": row.get("source_checksum"),
            "source_version": row.get("source_version"),
        },
    }


def map_features(
    *,
    bbox: tuple[float, float, float, float],
    zoom: int,
    categories: set[str] | None,
    basin_id: str | None,
    region_id: str | None,
    limit: int,
) -> dict[str, Any]:
    bounds = _validate_bbox(bbox)
    if not 4 <= int(zoom) <= 18:
        raise ValueError("zoom is outside 4..18")
    if not 1 <= int(limit) <= MAX_MAP_FEATURES:
        raise ValueError(f"limit is outside 1..{MAX_MAP_FEATURES}")
    normalized_categories = {
        str(value).strip().casefold() for value in (categories or _ALLOWED_CATEGORIES)
    }
    unknown = normalized_categories - _ALLOWED_CATEGORIES
    if unknown:
        raise ValueError(f"Unsupported map categories: {', '.join(sorted(unknown))}")
    normalized_basin = str(basin_id or "").strip().upper() or None
    normalized_region = str(region_id or "").strip() or None
    viewport = box(*bounds)

    matches: list[dict[str, Any]] = []
    for row in _spatial_candidates(viewport):
        if _feature_type(row) not in normalized_categories:
            continue
        if normalized_basin and normalized_basin not in set(row.get("basin_ids") or []):
            continue
        if normalized_region and normalized_region not in set(row.get("region_ids") or []):
            continue
        if not _geometry(row).intersects(viewport):
            continue
        matches.append(row)

    matches.sort(key=lambda row: str(row["reference_feature_id"]))
    selected = matches[: int(limit)]
    return {
        "type": "FeatureCollection",
        "features": [_map_feature(row) for row in selected],
        "count": len(selected),
        "matched_count": len(matches),
        "truncated": len(matches) > len(selected),
        "metadata": {
            "query": {
                "bbox": list(bounds),
                "zoom": int(zoom),
                "categories": sorted(normalized_categories),
                "basin_id": normalized_basin,
                "region_id": normalized_region,
                "limit": int(limit),
            },
            "geometry_semantics": "INDIVIDUAL_REFERENCE_FEATURES",
            "source_geometry_unchanged": True,
        },
    }


def _coordinate_in_kazakhstan(lat: float, lon: float) -> bool:
    min_lon, min_lat, max_lon, max_lat = KAZAKHSTAN_BOUNDS
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def _metric_distance(geometry, *, lat: float, lon: float) -> float:
    local_crs = CRS.from_proj4(
        f"+proj=aeqd +lat_0={lat:.10f} +lon_0={lon:.10f} +datum=WGS84 +units=m +no_defs"
    )
    projector = Transformer.from_crs("EPSG:4326", local_crs, always_xy=True)
    # Reprojection of only the segment endpoints turns a long latitude-aligned
    # source segment into a chord. Densifying first keeps click distance stable
    # along the full published course instead of only near its vertices.
    densified = geometry.segmentize(0.01)
    projected = transform(projector.transform, densified)
    return float(projected.distance(Point(0, 0)))


def river_at_point(
    lat: float,
    lon: float,
    max_distance_m: float = 1_500,
) -> dict[str, Any]:
    lat = float(lat)
    lon = float(lon)
    max_distance_m = float(max_distance_m)
    if not all(math.isfinite(value) for value in (lat, lon, max_distance_m)):
        raise ValueError("Coordinates and distance must be finite")
    if not _coordinate_in_kazakhstan(lat, lon):
        raise ValueError("Coordinates are outside Kazakhstan")
    if not 1 <= max_distance_m <= 50_000:
        raise ValueError("max_distance_m is outside 1..50000")

    latitude_scale = max(0.1, math.cos(math.radians(lat)))
    lon_delta = max_distance_m / (111_320 * latitude_scale)
    lat_delta = max_distance_m / 110_574
    search_bounds = box(lon - lon_delta, lat - lat_delta, lon + lon_delta, lat + lat_delta)
    candidates: list[tuple[float, str, dict[str, Any]]] = []
    for row in _spatial_candidates(search_bounds):
        if _feature_type(row) != "river_reach":
            continue
        geometry = _geometry(row)
        if not geometry.intersects(search_bounds):
            continue
        distance = _metric_distance(geometry, lat=lat, lon=lon)
        if distance <= max_distance_m:
            candidates.append((distance, str(row["reference_feature_id"]), row))

    if not candidates:
        return {
            "status": "NOT_FOUND",
            "reference_feature_id": None,
            "canonical_entity_id": None,
            "distance_m": None,
            "blockers": ["NO_RIVER_REACH_WITHIN_DISTANCE"],
            "max_distance_m": max_distance_m,
        }
    candidates.sort(key=lambda item: (round(item[0]), item[1]))
    distance, reference_id, row = candidates[0]
    canonical_ids = sorted(str(value) for value in (row.get("canonical_entity_ids") or []))
    canonical_entity_id = canonical_ids[0] if len(canonical_ids) == 1 else None
    blockers: list[str] = []
    if not canonical_ids:
        blockers.append("CANONICAL_RIVER_IDENTITY_UNRESOLVED")
    elif len(canonical_ids) > 1:
        blockers.append("CANONICAL_RIVER_IDENTITY_AMBIGUOUS")
    return {
        "status": "OK" if not blockers else "PARTIAL",
        "reference_feature_id": reference_id,
        "source_feature_id": str(row.get("source_feature_id") or ""),
        "feature_name": row.get("feature_name"),
        "basin_ids": list(row.get("basin_ids") or []),
        "canonical_entity_id": canonical_entity_id,
        "canonical_entity_candidates": canonical_ids,
        "distance_m": round(distance, 3),
        "blockers": blockers,
        "tie_break": {
            "rule": "DISTANCE_THEN_STABLE_REFERENCE_ID",
            "distance_precision_m": 1.0,
            "candidate_count": len(candidates),
        },
        "source": {
            "asset_id": row.get("source_asset_id"),
            "checksum": row.get("source_checksum"),
            "version": row.get("source_version"),
        },
    }


def _validate_entity_id(entity_id: str) -> str:
    value = str(entity_id or "").strip()
    if not value or len(value) > 256 or any(char.isspace() for char in value):
        raise ValueError("Invalid hydro entity ID")
    return value


def hydro_entity_profile(entity_id: str) -> dict[str, Any]:
    entity_id = _validate_entity_id(entity_id)
    try:
        rows = _query_all(
            """
            SELECT e.entity_id, e.canonical_name, e.entity_type, e.status,
                   c.reference_feature_count, c.basin_ids, c.observation_count
            FROM dim_entity e
            LEFT JOIN vw_kz_hydro_entity_coverage c ON c.entity_id = e.entity_id
            WHERE e.entity_id = :entity_id
            LIMIT 1
            """,
            {"entity_id": entity_id},
        )
    except Exception:
        return {
            "status": "DEGRADED",
            "entity_id": entity_id,
            "profile": None,
            "blockers": ["DWH_UNAVAILABLE"],
        }
    if not rows:
        return {
            "status": "NOT_FOUND",
            "entity_id": entity_id,
            "profile": None,
            "blockers": ["CANONICAL_ENTITY_NOT_FOUND"],
        }
    return {"status": "OK", "entity_id": entity_id, "profile": rows[0], "blockers": []}


def hydro_entity_network(entity_id: str) -> dict[str, Any]:
    entity_id = _validate_entity_id(entity_id)
    try:
        rows = _query_all(
            """
            SELECT link.entity_id, link.reference_feature_id, link.relation,
                   link.evidence_type, link.evidence_method,
                   edge.edge_id, edge.upstream_reference_feature_id,
                   edge.downstream_reference_feature_id,
                   edge.relation AS topology_relation,
                   edge.evidence_type AS topology_evidence_type,
                   edge.evidence_method AS topology_evidence_method
            FROM bridge_hydro_feature_entity link
            LEFT JOIN fact_hydro_reach_edge edge
              ON edge.upstream_reference_feature_id = link.reference_feature_id
              OR edge.downstream_reference_feature_id = link.reference_feature_id
            WHERE link.entity_id = :entity_id
            ORDER BY link.reference_feature_id, edge.edge_id
            LIMIT :limit
            """,
            {"entity_id": entity_id, "limit": 2_000},
        )
    except Exception:
        return {
            "status": "DEGRADED",
            "entity_id": entity_id,
            "relations": [],
            "blockers": ["DWH_UNAVAILABLE"],
        }
    return {
        "status": "OK" if rows else "PARTIAL",
        "entity_id": entity_id,
        "relations": rows,
        "blockers": [] if rows else ["NO_TOPOLOGY_RELATIONS"],
        "metadata": {"limit": 2_000, "evidence_required": True},
    }


def hydro_entity_observations(
    entity_id: str,
    parameter: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    entity_id = _validate_entity_id(entity_id)
    try:
        rows = _query_all(
            """
            SELECT observation.canonical_fact_id,
                   station.entity_id AS station_entity_id,
                   station.canonical_name AS station_name,
                   parameter.parameter_name, observation.observation_date,
                   observation.value_numeric, observation.value_text, observation.unit,
                   relation.relation, relation.evidence_type AS relation_evidence_type
            FROM bridge_hydro_feature_entity river_link
            JOIN bridge_hydro_feature_entity station_link
              ON station_link.reference_feature_id = river_link.reference_feature_id
            JOIN dim_entity station ON station.entity_id = station_link.entity_id
            JOIN fact_observation observation ON observation.entity_id = station.entity_id
            JOIN dim_parameter parameter ON parameter.parameter_id = observation.parameter_id
            LEFT JOIN bridge_hydro_feature_entity relation
              ON relation.reference_feature_id = station_link.reference_feature_id
             AND relation.entity_id = station.entity_id
            WHERE river_link.entity_id = :entity_id
              AND (:parameter IS NULL OR parameter.parameter_name = :parameter)
              AND (:start IS NULL OR observation.observation_date >= CAST(:start AS DATE))
              AND (:end IS NULL OR observation.observation_date <= CAST(:end AS DATE))
            ORDER BY observation.observation_date DESC, observation.canonical_fact_id
            LIMIT :limit
            """,
            {
                "entity_id": entity_id,
                "parameter": parameter,
                "start": start,
                "end": end,
                "limit": 5_000,
            },
        )
    except Exception:
        return {
            "status": "DEGRADED",
            "entity_id": entity_id,
            "observations": [],
            "blockers": ["DWH_UNAVAILABLE"],
            "metadata": {
                "association": "INDIRECT_GAUGE_RELATION",
                "river_wide_claim": False,
            },
        }
    observations = [
        {
            **row,
            "station_relation": row.pop("relation", None) or "RELATED_GAUGE",
            "measurement_scope": "STATION_OBSERVATION",
            "applies_to_entire_river": False,
        }
        for row in (dict(item) for item in rows)
    ]
    return {
        "status": "OK" if observations else "PARTIAL",
        "entity_id": entity_id,
        "observations": observations,
        "blockers": [] if observations else ["NO_LINKED_STATION_OBSERVATIONS"],
        "metadata": {
            "association": "INDIRECT_GAUGE_RELATION",
            "limit": 5_000,
            "river_wide_claim": False,
        },
    }
