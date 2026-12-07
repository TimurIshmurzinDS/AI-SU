"""Bounded national hydrography queries and river selection contracts."""

from __future__ import annotations

import json
import math
import numbers
import os
import re
import threading
import time
from collections import Counter, defaultdict, deque
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from pyproj import CRS, Transformer
from shapely.geometry import Point, box, mapping, shape
from shapely.ops import transform
from shapely.strtree import STRtree
from sqlalchemy import text

from backend.gis import basin_boundaries
from .service import engine as service_engine


KAZAKHSTAN_BOUNDS = (46.0, 40.0, 88.0, 56.0)
MAX_MAP_FEATURES = 5_000
MAX_INDEX_FEATURES = 100_000
# Reference geometry and source-backed names are immutable within a deployed
# release. Rebuilding 74k Shapely geometries every two minutes caused visible
# request stalls; a one-hour refresh still permits controlled live reloads
# while keeping normal map interaction hot. ``clear_reference_cache`` remains
# available to ingestion/admin workflows that publish a new release in-place.
INDEX_TTL_SECONDS = float(os.getenv("HYDRO_REFERENCE_CACHE_TTL_SECONDS", "3600"))
ZOOM_RENDER_LIMITS = {4: 600, 5: 1_000, 6: 1_800, 7: 2_500, 8: 3_500, 9: 4_500}
ZOOM_SIMPLIFICATION = {4: 0.015, 5: 0.008, 6: 0.004, 7: 0.002, 8: 0.001, 9: 0.0005, 10: 0.0002}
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
_SEARCH_INDEX_CACHE: dict[str, Any] = {
    "rows_identity": None,
    "row_count": -1,
    "entries": (),
}
_REFERENCE_LOCK = threading.Lock()
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_NATIONAL_HYDROGRAPHY_ROOT = (
    PROJECT_ROOT
    / "AI-For-Energy-parser"
    / "storage"
    / "bronze"
    / "derived"
    / "hydro_kazakhstan"
)
NATIONAL_HYDROPOST_PUBLICATION = (
    PROJECT_ROOT / "backend" / "resources" / "kazakhstan-national-hydroposts.geojson"
)
OSM_NAMED_HYDROGRAPHY_PUBLICATION = (
    PROJECT_ROOT / "backend" / "resources" / "kazakhstan-osm-named-hydrography.geojson"
)
OSM_HYDRORIVERS_NAME_LINKS_PUBLICATION = (
    PROJECT_ROOT / "backend" / "resources" / "kazakhstan-osm-hydrorivers-name-links.json"
)
OSM_HYDROLAKES_NAME_LINKS_PUBLICATION = (
    PROJECT_ROOT / "backend" / "resources" / "kazakhstan-osm-hydrolakes-name-links.json"
)


def _official_basin_features() -> tuple[dict[str, Any], ...]:
    publication = basin_boundaries.basin_boundaries_feature_collection()
    return tuple(publication.get("features") or ())


def _national_hydrography_root() -> Path:
    configured = os.getenv("KZ_REFERENCE_HYDROGRAPHY_ROOT", "").strip()
    return Path(configured) if configured else DEFAULT_NATIONAL_HYDROGRAPHY_ROOT


def _national_signature(root: Path) -> tuple[tuple[str, int, int], ...]:
    signature = []
    for path in sorted(root.glob("*_kazakhstan_subset.geojson")):
        manifest = path.with_suffix(".json")
        if not manifest.is_file():
            continue
        path_stat = path.stat()
        manifest_stat = manifest.stat()
        signature.extend((
            (path.name, path_stat.st_mtime_ns, path_stat.st_size),
            (manifest.name, manifest_stat.st_mtime_ns, manifest_stat.st_size),
        ))
    return tuple(signature)


def _source_feature_id(properties: dict[str, Any]) -> str:
    for key in ("HYRIV_ID", "Hylak_id", "HYLAK_ID", "HYBAS_ID", "source_feature_id"):
        value = properties.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def _feature_kind(source_name: str, properties: dict[str, Any]) -> str | None:
    if source_name == "HydroRIVERS":
        return "river_reach"
    if source_name == "HydroLAKES":
        return "reservoir_polygon" if int(properties.get("Lake_type") or 1) == 2 else "lake_polygon"
    return None


def _feature_name(source_name: str, properties: dict[str, Any]) -> str | None:
    if source_name == "HydroLAKES":
        value = str(properties.get("Lake_name") or "").strip()
        return value if value and value != "-999" else None
    return None


@lru_cache(maxsize=4)
def _read_national_reference_rows(
    root_value: str,
    _signature: tuple[tuple[str, int, int], ...],
) -> tuple[dict[str, Any], ...]:
    root = Path(root_value)
    basin_features = _official_basin_features()
    basin_geometries = [
        (
            str((feature.get("properties") or {}).get("basin_id") or "").upper(),
            shape(feature.get("geometry")),
        )
        for feature in basin_features
    ]
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*_kazakhstan_subset.geojson")):
        manifest_path = path.with_suffix(".json")
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            source_name = str(manifest.get("source_name") or "")
            if source_name not in {"HydroRIVERS", "HydroLAKES"}:
                continue
            collection = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for feature in collection.get("features") or ():
            properties = dict(feature.get("properties") or {})
            source_id = _source_feature_id(properties)
            feature_type = _feature_kind(source_name, properties)
            if not source_id or not feature_type:
                continue
            try:
                geometry = shape(feature.get("geometry"))
            except (TypeError, ValueError):
                continue
            if geometry.is_empty or not geometry.is_valid:
                continue
            basin_ids = sorted(
                basin_id
                for basin_id, basin_geometry in basin_geometries
                if basin_id and geometry.intersects(basin_geometry)
            )
            rows.append({
                "reference_feature_id": f"national:{source_name.casefold()}:{source_id}",
                "source_feature_id": source_id,
                "feature_type": feature_type,
                "feature_name": _feature_name(source_name, properties),
                "geometry_json": feature.get("geometry"),
                "geometry_crs": "EPSG:4326",
                "publication_id": "kazakhstan-national-reference-hydrography",
                "source_asset_id": str(manifest.get("source_asset_id") or ""),
                "source_checksum": str(manifest.get("source_sha256") or ""),
                "source_version": str(manifest.get("dataset_version") or ""),
                "valid_from": None,
                "valid_to": None,
                "identity_status": "UNRESOLVED",
                "basin_ids": basin_ids,
                "canonical_entity_ids": [],
                "source_properties": properties,
            })
    return tuple(rows)


def _load_national_reference_rows() -> tuple[dict[str, Any], ...]:
    root = _national_hydrography_root()
    if not root.is_dir():
        return ()
    return _read_national_reference_rows(str(root.resolve()), _national_signature(root))


@lru_cache(maxsize=2)
def _published_monitoring_name_rows(
    path_value: str,
    _mtime_ns: int,
    _size: int,
) -> tuple[dict[str, Any], ...]:
    payload = json.loads(Path(path_value).read_text(encoding="utf-8"))
    rows = []
    for feature in payload.get("features") or []:
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []
        properties = feature.get("properties") or {}
        if geometry.get("type") != "Point" or len(coordinates) < 2:
            continue
        rows.append({
            "name": properties.get("name"),
            "lat": coordinates[1],
            "lon": coordinates[0],
            "basin_id": properties.get("basin_id"),
        })
    return tuple(rows)


def _monitoring_name_rows() -> tuple[dict[str, Any], ...]:
    try:
        stat = NATIONAL_HYDROPOST_PUBLICATION.stat()
        return _published_monitoring_name_rows(
            str(NATIONAL_HYDROPOST_PUBLICATION.resolve()),
            stat.st_mtime_ns,
            stat.st_size,
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return ()


def _station_river_name(value: Any) -> str | None:
    label = " ".join(str(value or "").strip().split())
    match = re.match(r"^(?:р(?:ека)?\.?)\s*(.+)$", label, flags=re.IGNORECASE)
    if not match:
        return None
    remainder = match.group(1).strip()
    name = re.split(
        r"\s*[—–-]\s*(?=(?:г|с|п|пос|аул|ст|рзд|ниже|выше)\.?(?:\s|$))",
        remainder,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip(" ,.;–—-")
    return name or None


def _normalized_river_name(value: str) -> str:
    return " ".join(value.casefold().replace("ё", "е").split())


def _river_name_source(evidence: Any) -> str:
    return {
        "OPENSTREETMAP_GEOMETRY_MATCH": "OpenStreetMap + HydroRIVERS",
        "KAZHYDROMET_STATION_SPATIAL_MATCH": "Kazhydromet + HydroRIVERS",
        "HYDRORIVERS_MAIN_RIVER_SYSTEM_PROPAGATION": (
            "HydroRIVERS network propagation from a source-linked name"
        ),
    }.get(str(evidence or ""), "HydroRIVERS")


@lru_cache(maxsize=2)
def _named_osm_features(
    path_value: str,
    _mtime_ns: int,
    _size: int,
) -> tuple[dict[str, Any], ...]:
    payload = json.loads(Path(path_value).read_text(encoding="utf-8"))
    metadata = payload.get("metadata") or {}
    if (
        payload.get("type") != "FeatureCollection"
        or metadata.get("country_code") != "KZ"
        or metadata.get("review_status") != "SOURCE_PUBLISHED"
    ):
        return ()
    return tuple(payload.get("features") or ())


def _load_named_osm_features() -> tuple[dict[str, Any], ...]:
    try:
        stat = OSM_NAMED_HYDROGRAPHY_PUBLICATION.stat()
        return _named_osm_features(
            str(OSM_NAMED_HYDROGRAPHY_PUBLICATION.resolve()),
            stat.st_mtime_ns,
            stat.st_size,
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return ()


@lru_cache(maxsize=2)
def _published_osm_name_links(
    path_value: str,
    _mtime_ns: int,
    _size: int,
) -> dict[str, dict[str, str]]:
    payload = json.loads(Path(path_value).read_text(encoding="utf-8"))
    metadata = payload.get("metadata") or {}
    links = payload.get("links") or {}
    if (
        payload.get("schema") != "ai-su-osm-hydrorivers-name-links/v1"
        or metadata.get("review_status") != "SOURCE_PUBLISHED"
        or not isinstance(links, dict)
    ):
        return {}
    return {
        str(source_id): {
            "feature_name": str(link.get("feature_name") or "").strip(),
            "name_source_feature_id": str(
                link.get("name_source_feature_id") or ""
            ).strip(),
        }
        for source_id, link in links.items()
        if isinstance(link, dict) and str(link.get("feature_name") or "").strip()
    }


def _load_published_osm_name_links() -> dict[str, dict[str, str]]:
    try:
        stat = OSM_HYDRORIVERS_NAME_LINKS_PUBLICATION.stat()
        return _published_osm_name_links(
            str(OSM_HYDRORIVERS_NAME_LINKS_PUBLICATION.resolve()),
            stat.st_mtime_ns,
            stat.st_size,
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return {}


def _apply_published_osm_name_links(
    rows: Iterable[dict[str, Any]],
    links: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    enriched = [dict(row) for row in rows]
    for row in enriched:
        if _feature_type(row) != "river_reach" or row.get("feature_name"):
            continue
        link = links.get(str(row.get("source_feature_id") or ""))
        if not link:
            continue
        row.update({
            "feature_name": link["feature_name"],
            "name_status": "SOURCE_LINKED",
            "name_evidence": "OPENSTREETMAP_GEOMETRY_MATCH",
            "name_source_feature_id": link.get("name_source_feature_id"),
        })
    return enriched


def _enrich_river_names_from_osm(
    rows: Iterable[dict[str, Any]],
    named_features: Iterable[dict[str, Any]],
    *,
    match_buffer_degrees: float = 0.004,
) -> list[dict[str, Any]]:
    """Attach OSM names only where source linework overlaps HydroRIVERS."""

    enriched = [dict(row) for row in rows]
    river_indexes = [
        index for index, row in enumerate(enriched)
        if _feature_type(row) == "river_reach"
    ]
    geometries = [_geometry(enriched[index]) for index in river_indexes]
    if not geometries:
        return enriched
    tree = STRtree(geometries)
    geometry_positions = {id(geometry): index for index, geometry in enumerate(geometries)}
    assignments: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for feature in named_features:
        properties = feature.get("properties") or {}
        name = str(properties.get("name") or "").strip()
        if not name:
            continue
        try:
            named_geometry = shape(feature.get("geometry"))
        except (TypeError, ValueError):
            continue
        if named_geometry.is_empty or named_geometry.geom_type not in {"LineString", "MultiLineString"}:
            continue
        match_geometry = named_geometry.buffer(match_buffer_degrees)
        search_geometry = named_geometry.buffer(match_buffer_degrees * 2)
        for result in tree.query(search_geometry):
            if isinstance(result, numbers.Integral):
                geometry_position = int(result)
            else:
                geometry_position = geometry_positions.get(id(result), -1)
            if geometry_position < 0:
                continue
            reach = geometries[geometry_position]
            if reach.is_empty or reach.length <= 0:
                continue
            overlap_fraction = reach.intersection(match_geometry).length / reach.length
            if overlap_fraction < 0.25:
                continue
            row_index = river_indexes[geometry_position]
            assignments[row_index].append((
                name,
                str(properties.get("osm_ref") or feature.get("id") or ""),
            ))
    for row_index, candidates in assignments.items():
        if enriched[row_index].get("feature_name"):
            continue
        grouped: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for name, osm_ref in candidates:
            grouped[_normalized_river_name(name)].append((name, osm_ref))
        if len(grouped) != 1:
            continue
        selected = sorted(next(iter(grouped.values())), key=lambda item: (len(item[0]), item))[0]
        enriched[row_index].update({
            "feature_name": selected[0],
            "name_status": "SOURCE_LINKED",
            "name_evidence": "OPENSTREETMAP_GEOMETRY_MATCH",
            "name_source_feature_id": selected[1],
        })
    return enriched


def _enrich_river_names_from_monitoring(
    rows: Iterable[dict[str, Any]],
    stations: Iterable[dict[str, Any]],
    *,
    max_distance_degrees: float = 0.06,
) -> list[dict[str, Any]]:
    """Link official station river names without pretending proximity is identity.

    A station first names only its nearest same-basin reach.  The name is then
    propagated solely across an unambiguous HydroRIVERS ``MAIN_RIV`` system.
    """

    enriched = [dict(row) for row in rows]
    river_indexes = [
        index for index, row in enumerate(enriched)
        if _feature_type(row) == "river_reach"
    ]
    geometries = [_geometry(enriched[index]) for index in river_indexes]
    if not geometries:
        return enriched
    tree = STRtree(geometries)
    geometry_positions = {id(geometry): index for index, geometry in enumerate(geometries)}
    assignments: dict[int, list[str]] = defaultdict(list)

    for station in stations:
        river_name = _station_river_name(station.get("name"))
        if not river_name:
            continue
        try:
            point = Point(float(station["lon"]), float(station["lat"]))
        except (KeyError, TypeError, ValueError):
            continue
        station_basin = str(station.get("basin_id") or "")
        candidates = []
        for result in tree.query(point.buffer(max_distance_degrees)):
            if isinstance(result, numbers.Integral):
                geometry_position = int(result)
            else:
                geometry_position = geometry_positions.get(id(result), -1)
            if geometry_position < 0:
                continue
            row_index = river_indexes[geometry_position]
            row = enriched[row_index]
            if station_basin and station_basin not in set(row.get("basin_ids") or []):
                continue
            distance = geometries[geometry_position].distance(point)
            if distance <= max_distance_degrees:
                candidates.append((distance, str(row.get("reference_feature_id") or ""), row_index))
        if not candidates:
            continue
        candidates.sort()
        assignments[candidates[0][2]].append(river_name)

    for row_index, names in assignments.items():
        grouped: dict[str, list[str]] = defaultdict(list)
        for name in names:
            grouped[_normalized_river_name(name)].append(name)
        if len(grouped) != 1:
            continue
        selected = sorted(next(iter(grouped.values())), key=lambda item: (len(item), item))[0]
        if not enriched[row_index].get("feature_name"):
            enriched[row_index].update({
                "feature_name": selected,
                "name_status": "SOURCE_LINKED",
                "name_evidence": "KAZHYDROMET_STATION_SPATIAL_MATCH",
            })

    system_names: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in enriched:
        system_id = str((row.get("source_properties") or {}).get("MAIN_RIV") or "").strip()
        name = str(row.get("feature_name") or "").strip()
        if system_id and name:
            system_names[system_id][_normalized_river_name(name)].append(name)
    unambiguous_system_names = {
        system_id: sorted(next(iter(names.values())), key=lambda item: (len(item), item))[0]
        for system_id, names in system_names.items()
        if len(names) == 1
    }
    for row in enriched:
        if row.get("feature_name"):
            continue
        system_id = str((row.get("source_properties") or {}).get("MAIN_RIV") or "").strip()
        name = unambiguous_system_names.get(system_id)
        if name:
            row.update({
                "feature_name": name,
                "name_status": "SOURCE_LINKED",
                "name_evidence": "HYDRORIVERS_MAIN_RIVER_SYSTEM_PROPAGATION",
            })
    return enriched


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


def _apply_published_waterbody_names(rows, links):
    enriched = []
    for row in rows:
        link = links.get(str(row.get("source_feature_id") or ""))
        if (link and _feature_type(row) in {"lake_polygon", "reservoir_polygon"}
                and link.get("feature_name") and float(link.get("intersection_over_union", 0)) >= .5):
            row = {**row, "feature_name": str(link["feature_name"]),
                   "name_status": "SOURCE_LINKED", "name_evidence": "OPENSTREETMAP_POLYGON_OVERLAP",
                   "name_source_feature_id": link.get("name_source_feature_id"),
                   "name_source_url": link.get("source_url")}
        enriched.append(row)
    return enriched


def _waterbody_name_links():
    try:
        publication = json.loads(OSM_HYDROLAKES_NAME_LINKS_PUBLICATION.read_text(encoding="utf-8"))
        if (publication.get("schema") == "ai-su-osm-hydrolakes-name-links/v1"
                and publication.get("metadata", {}).get("review_status") == "SOURCE_PUBLISHED"
                and isinstance(publication.get("links"), dict)):
            return publication["links"]
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _load_reference_feature_rows() -> tuple[dict[str, Any], ...]:
    try:
        database_rows = _query_all(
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
    except Exception:
        database_rows = []
    national_rows = list(_load_national_reference_rows())
    if national_rows:
        database_identity = {
            (str(row.get("source_asset_id") or ""), str(row.get("source_feature_id") or "")): row
            for row in database_rows
        }
        rows = []
        for row in national_rows:
            linked = database_identity.get((
                str(row.get("source_asset_id") or ""),
                str(row.get("source_feature_id") or ""),
            ))
            if linked:
                row = {
                    **row,
                    "feature_name": linked.get("feature_name") or row.get("feature_name"),
                    "canonical_entity_ids": list(linked.get("canonical_entity_ids") or []),
                    "identity_status": linked.get("identity_status") or row.get("identity_status"),
                }
            rows.append(row)
    else:
        rows = database_rows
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
    published_name_links = _load_published_osm_name_links()
    osm_enriched = (
        _apply_published_osm_name_links(normalized, published_name_links)
        if published_name_links
        else _enrich_river_names_from_osm(normalized, _load_named_osm_features())
    )
    return tuple(_apply_published_waterbody_names(
        _enrich_river_names_from_monitoring(osm_enriched, _monitoring_name_rows()),
        _waterbody_name_links(),
    ))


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
        _SEARCH_INDEX_CACHE.update(
            {"rows_identity": None, "row_count": -1, "entries": ()}
        )


def warm_reference_index() -> dict[str, int]:
    """Build immutable national geometry/search indexes before serving traffic."""
    rows = _reference_feature_rows()
    _spatial_candidates(box(*KAZAKHSTAN_BOUNDS))
    search_entries = _search_entries()
    return {"features": len(rows), "search_entries": len(search_entries)}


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
    rows = tuple(row for row in _reference_feature_rows() if _named_water_row(row))
    feature_counts = Counter(_feature_type(row) for row in rows)
    basin_counts = Counter(
        str(basin_id)
        for row in rows
        for basin_id in (row.get("basin_ids") or [])
    )
    return {
        "country_code": "KZ",
        "bounds": list(KAZAKHSTAN_BOUNDS),
        "max_feature_limit": MAX_MAP_FEATURES,
        "total_features": len(rows),
        "feature_counts": dict(sorted(feature_counts.items())),
        "basin_counts": dict(sorted(basin_counts.items())),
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


def has_source_water_name(value, identifiers=()) -> bool:
    """Presentation gate only: source names/linked aliases, never generated IDs."""
    if not isinstance(value, str):
        return False
    normalized = " ".join(value.split()).casefold()
    placeholders = {"", "-999", "none", "null", "unknown", "unnamed", "unnamed watercourse",
        "unnamed river", "unnamed lake", "unnamed reservoir", "n/a", "no name",
        "\u043d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u0432 \u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a\u0430\u0445 \u043d\u0435 \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043b\u0435\u043d\u043e", "\u0431\u0435\u0437 \u043d\u0430\u0437\u0432\u0430\u043d\u0438\u044f", "\u043d\u0430\u0437\u0432\u0430\u043d\u0438\u0435 \u043d\u0435 \u0443\u0441\u0442\u0430\u043d\u043e\u0432\u043b\u0435\u043d\u043e"}
    if normalized in placeholders or normalized.isdecimal():
        return False
    if normalized in {str(item).strip().casefold() for item in identifiers if item is not None}:
        return False
    return not normalized.startswith(("hydrorivers:", "hydrolakes:", "national:hydro", "osm:node/", "osm:way/", "osm:relation/"))


def _named_water_row(row):
    return has_source_water_name(row.get("feature_name"),
        (row.get("source_feature_id"), row.get("reference_feature_id")))


def _map_feature(row: dict[str, Any], display_tolerance: float = 0.0) -> dict[str, Any]:
    canonical_ids = list(row.get("canonical_entity_ids") or [])
    geometry = _geometry(row)
    if display_tolerance > 0:
        simplified = geometry.simplify(display_tolerance, preserve_topology=True)
        if not simplified.is_empty and simplified.is_valid:
            geometry = simplified
    return {
        "type": "Feature",
        "id": str(row["reference_feature_id"]),
        "geometry": mapping(geometry),
        "properties": {
            "reference_feature_id": str(row["reference_feature_id"]),
            "source_feature_id": str(row.get("source_feature_id") or ""),
            "feature_type": _feature_type(row),
            "feature_name": row.get("feature_name"),
            "name_status": row.get("name_status") or (
                "SOURCE_NAMED" if row.get("feature_name") else "UNRESOLVED"
            ),
            "name_evidence": row.get("name_evidence"),
            "name_source_feature_id": row.get("name_source_feature_id"),
            "name_source_url": row.get("name_source_url"),
            "basin_ids": list(row.get("basin_ids") or []),
            "canonical_entity_ids": canonical_ids,
            "identity_status": row.get("identity_status") or (
                "RESOLVED" if canonical_ids else "UNRESOLVED"
            ),
            "geometry_semantics": "REFERENCE_FEATURE",
            "source_asset_id": row.get("source_asset_id"),
            "source_checksum": row.get("source_checksum"),
            "source_version": row.get("source_version"),
            "hydrology": _hydrology_properties(row),
        },
    }


def _hydrology_properties(row: dict[str, Any]) -> dict[str, Any]:
    source = dict(row.get("source_properties") or {})
    fields = {
        "DIS_AV_CMS": "discharge_m3_s",
        "LENGTH_KM": "reach_length_km",
        "UPLAND_SKM": "upstream_area_km2",
        "CATCH_SKM": "local_catchment_area_km2",
        "ORD_STRA": "strahler_order",
        "ORD_FLOW": "flow_order",
        "NEXT_DOWN": "downstream_source_feature_id",
        "MAIN_RIV": "river_system_source_feature_id",
        "DIST_DN_KM": "distance_to_outlet_km",
        "DIST_UP_KM": "upstream_path_length_km",
        "ORD_CLAS": "network_class",
        "HYBAS_L12": "hydrobasins_level_12_id",
        "Lake_area": "surface_area_km2",
        "Vol_total": "volume_million_m3",
        "Depth_avg": "average_depth_m",
        "Dis_avg": "average_discharge_m3_s",
        "Elevation": "elevation_m",
        "Lake_type": "lake_type_code",
    }
    hydrology = {
        target: source[key]
        for key, target in fields.items()
        if source.get(key) not in (None, "", -999, -999.0)
    }
    if "discharge_m3_s" in hydrology:
        hydrology.update({
            "discharge_temporal_basis": "LONG_TERM_AVERAGE",
            "discharge_evidence_type": "MODEL_ESTIMATE",
            "discharge_source_attribute": "HydroRIVERS.DIS_AV_CMS",
            "discharge_is_turbine_flow": False,
        })
    if source.get("ENDORHEIC") not in (None, "", -999, -999.0):
        hydrology["endorheic"] = bool(int(source["ENDORHEIC"]))
    return hydrology


def _reach_topology_node(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "reference_feature_id": str(row.get("reference_feature_id") or ""),
        "source_feature_id": str(row.get("source_feature_id") or ""),
        "feature_name": row.get("feature_name"),
        "basin_ids": list(row.get("basin_ids") or []),
        "hydrology": _hydrology_properties(row),
    }


def _reach_topology(row: dict[str, Any]) -> dict[str, Any]:
    selected_source_id = str(row.get("source_feature_id") or "")
    hydrology = _hydrology_properties(row)
    downstream_source_id = str(hydrology.get("downstream_source_feature_id") or "")
    river_rows = [
        candidate for candidate in _reference_feature_rows()
        if _feature_type(candidate) == "river_reach"
    ]
    by_source_id = {
        str(candidate.get("source_feature_id") or ""): candidate
        for candidate in river_rows
    }
    downstream_row = (
        by_source_id.get(downstream_source_id)
        if downstream_source_id and downstream_source_id != "0"
        else None
    )
    upstream_rows = [
        candidate
        for candidate in river_rows
        if str(_hydrology_properties(candidate).get("downstream_source_feature_id") or "")
        == selected_source_id
    ]
    upstream_rows.sort(
        key=lambda candidate: (
            -float(_hydrology_properties(candidate).get("discharge_m3_s") or 0),
            str(candidate.get("source_feature_id") or ""),
        )
    )
    downstream_path: list[dict[str, Any]] = []
    visited = {selected_source_id}
    next_source_id = downstream_source_id
    coverage_end = "NETWORK_TERMINUS" if not next_source_id or next_source_id == "0" else ""
    next_outside_coverage: str | None = None
    covered_length_km = 0.0
    while next_source_id and next_source_id != "0" and len(downstream_path) < 500:
        if next_source_id in visited:
            coverage_end = "TOPOLOGY_LOOP"
            break
        next_row = by_source_id.get(next_source_id)
        if next_row is None:
            coverage_end = "SOURCE_CLIP_BOUNDARY"
            next_outside_coverage = next_source_id
            break
        visited.add(next_source_id)
        downstream_path.append(_reach_topology_node(next_row))
        next_hydrology = _hydrology_properties(next_row)
        covered_length_km += float(next_hydrology.get("reach_length_km") or 0.0)
        next_source_id = str(next_hydrology.get("downstream_source_feature_id") or "")
        if not next_source_id or next_source_id == "0":
            coverage_end = "NETWORK_TERMINUS"
            break
    if len(downstream_path) >= 500 and next_source_id not in {"", "0"}:
        coverage_end = "PATH_LIMIT"
    return {
        "river_system_source_feature_id": hydrology.get("river_system_source_feature_id"),
        "downstream": _reach_topology_node(downstream_row) if downstream_row else None,
        "downstream_path": downstream_path,
        "covered_downstream_reach_count": len(downstream_path),
        "covered_downstream_length_km": round(covered_length_km, 3),
        "coverage_end": coverage_end,
        "next_source_feature_id_outside_coverage": next_outside_coverage,
        "upstream": [_reach_topology_node(candidate) for candidate in upstream_rows[:20]],
        "upstream_count": len(upstream_rows),
        "is_terminal": not downstream_source_id or downstream_source_id == "0",
    }


def _importance(row: dict[str, Any]) -> float:
    source = dict(row.get("source_properties") or {})
    if _feature_type(row) == "river_reach":
        return float(source.get("DIS_AV_CMS") or 0.0)
    return float(source.get("Lake_area") or 0.0)


_MAJOR_WATERBODY_SEARCH_ALIASES: dict[str, tuple[str, ...]] = {
    "balkhash": ("Балхаш", "Балқаш"),
    "alakol": ("Алаколь", "Алакол", "Алакөл"),
    "zaysan": ("Зайсан",),
    "markakol": ("Маркаколь", "Маркакол", "Марқакөл"),
    "sasykkol": ("Сасыкколь", "Сасыккол", "Сасықкөл"),
    "caspian sea": ("Каспийское море", "Каспий теңізі", "Каспий"),
    "aral sea": ("Аральское море", "Арал теңізі", "Арал"),
}


def _search_name_aliases(value: Any) -> tuple[str, ...]:
    normalized = " ".join(str(value or "").casefold().replace("'", "").split())
    for canonical, aliases in _MAJOR_WATERBODY_SEARCH_ALIASES.items():
        if normalized == canonical.replace("'", ""):
            return aliases
    return ()


def _overview_candidates(rows: list[dict[str, Any]], zoom: int) -> list[dict[str, Any]]:
    if zoom >= 7:
        return rows
    # Keep the full source network searchable at every scale, but render only
    # operationally legible main channels in the national overview. Minor
    # tributaries progressively appear as the analyst zooms in.
    river_threshold = {4: 10.0, 5: 3.0, 6: 0.5}.get(zoom, 0.0)
    selected = [
        row
        for row in rows
        if (
            _feature_type(row) != "river_reach"
            or not row.get("source_properties")
            or _importance(row) >= river_threshold
        )
    ]
    selected_ids = {str(row["reference_feature_id"]) for row in selected}
    representatives: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        basin_ids = sorted(str(value) for value in (row.get("basin_ids") or []))
        basin_id = basin_ids[0] if basin_ids else "UNASSIGNED"
        key = (basin_id, _feature_type(row))
        current = representatives.get(key)
        if current is None or (
            _importance(row), str(row["reference_feature_id"])
        ) > (
            _importance(current), str(current["reference_feature_id"])
        ):
            representatives[key] = row
    for row in representatives.values():
        if str(row["reference_feature_id"]) not in selected_ids:
            selected.append(row)
    return selected or rows


def _basin_balanced_selection(
    rows: list[dict[str, Any]], limit: int,
) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        basin_ids = sorted(str(value) for value in (row.get("basin_ids") or []))
        basin_id = basin_ids[0] if basin_ids else "UNASSIGNED"
        buckets[(basin_id, _feature_type(row))].append(row)
    queues: dict[tuple[str, str], deque[dict[str, Any]]] = {}
    for key, bucket in buckets.items():
        bucket.sort(key=lambda row: (-_importance(row), str(row["reference_feature_id"])))
        queues[key] = deque(bucket)
    official_order = sorted(
        (key for key in queues if key[0] != "UNASSIGNED"),
        key=lambda key: (
            -_importance(queues[key][0]),
            key,
        ),
    )
    unassigned_order = sorted(
        (key for key in queues if key[0] == "UNASSIGNED"),
        key=lambda key: (-_importance(queues[key][0]), key),
    )
    selected: list[dict[str, Any]] = []
    for order in (official_order, unassigned_order):
        while len(selected) < limit:
            added = False
            for key in order:
                if queues[key] and len(selected) < limit:
                    selected.append(queues[key].popleft())
                    added = True
            if not added:
                break
    return selected


def _search_entries() -> tuple[tuple[str, dict[str, Any]], ...]:
    rows = _reference_feature_rows()
    identity = id(rows)
    with _REFERENCE_LOCK:
        if (
            _SEARCH_INDEX_CACHE["rows_identity"] != identity
            or _SEARCH_INDEX_CACHE["row_count"] != len(rows)
        ):
            entries = []
            for row in rows:
                searchable = " ".join(
                    str(value)
                    for value in (
                        row.get("feature_name"),
                        *_search_name_aliases(row.get("feature_name")),
                        row.get("source_feature_id"),
                        row.get("reference_feature_id"),
                        _feature_type(row),
                    )
                    if value not in (None, "")
                ).casefold()
                entries.append((searchable, row))
            entries.sort(key=lambda entry: str(entry[1].get("reference_feature_id") or ""))
            _SEARCH_INDEX_CACHE.update({
                "rows_identity": identity,
                "row_count": len(rows),
                "entries": tuple(entries),
            })
        return _SEARCH_INDEX_CACHE["entries"]


def _basin_filter_ids(value: str | None) -> set[str]:
    return {
        item.strip().upper()
        for item in str(value or "").split(",")
        if item.strip()
    }


def search_reference_features(
    *,
    query: str,
    categories: set[str] | None,
    basin_id: str | None,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    normalized_query = str(query or "").strip().casefold()
    if len(normalized_query) > 100:
        raise ValueError("query is longer than 100 characters")
    if not 0 <= int(offset) <= MAX_INDEX_FEATURES:
        raise ValueError(f"offset is outside 0..{MAX_INDEX_FEATURES}")
    if not 1 <= int(limit) <= 200:
        raise ValueError("limit is outside 1..200")
    normalized_categories = {
        str(value).strip().casefold() for value in (categories or _ALLOWED_CATEGORIES)
    }
    unknown = normalized_categories - _ALLOWED_CATEGORIES
    if unknown:
        raise ValueError(f"Unsupported map categories: {', '.join(sorted(unknown))}")
    normalized_basins = _basin_filter_ids(basin_id)

    matches = []
    for searchable, row in _search_entries():
        if not _named_water_row(row):
            continue
        if normalized_query and normalized_query not in searchable:
            continue
        if _feature_type(row) not in normalized_categories:
            continue
        if normalized_basins and not normalized_basins.intersection(row.get("basin_ids") or []):
            continue
        matches.append(row)

    start = int(offset)
    stop = start + int(limit)
    page = matches[start:stop]
    return {
        "type": "FeatureCollection",
        "features": [_map_feature(row) for row in page],
        "count": len(page),
        "total": len(matches),
        "offset": start,
        "limit": int(limit),
        "has_more": stop < len(matches),
        "metadata": {
            "query": normalized_query,
            "categories": sorted(normalized_categories),
            "basin_id": next(iter(normalized_basins)) if len(normalized_basins) == 1 else None,
            "basin_ids": sorted(normalized_basins),
            "index_scope": "FULL_NATIONAL_REFERENCE_HYDROGRAPHY",
            "stable_sort": "REFERENCE_FEATURE_ID_ASC",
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
    normalized_zoom = int(zoom)
    if not 4 <= normalized_zoom <= 18:
        raise ValueError("zoom is outside 4..18")
    if not 1 <= int(limit) <= MAX_MAP_FEATURES:
        raise ValueError(f"limit is outside 1..{MAX_MAP_FEATURES}")
    normalized_categories = {
        str(value).strip().casefold() for value in (categories or _ALLOWED_CATEGORIES)
    }
    unknown = normalized_categories - _ALLOWED_CATEGORIES
    if unknown:
        raise ValueError(f"Unsupported map categories: {', '.join(sorted(unknown))}")
    normalized_basins = _basin_filter_ids(basin_id)
    normalized_region = str(region_id or "").strip() or None
    viewport = box(*bounds)

    scope_matches: list[dict[str, Any]] = []
    for row in _spatial_candidates(viewport):
        if not _named_water_row(row):
            continue
        if normalized_basins and not normalized_basins.intersection(row.get("basin_ids") or []):
            continue
        if normalized_region and normalized_region not in set(row.get("region_ids") or []):
            continue
        if not _geometry(row).intersects(viewport):
            continue
        scope_matches.append(row)

    matches = [
        row for row in scope_matches
        if _feature_type(row) in normalized_categories
    ]

    renderable = _overview_candidates(matches, normalized_zoom)
    requested_limit = int(limit)
    effective_limit = min(requested_limit, ZOOM_RENDER_LIMITS.get(normalized_zoom, MAX_MAP_FEATURES))
    display_tolerance = ZOOM_SIMPLIFICATION.get(normalized_zoom, 0.0)
    national_overview = normalized_zoom < 7 and not normalized_basins and normalized_region is None
    if national_overview:
        selected = _basin_balanced_selection(renderable, effective_limit)
    else:
        renderable.sort(key=lambda row: (-_importance(row), str(row["reference_feature_id"])))
        selected = renderable[:effective_limit]
    scope_counts = Counter(_feature_type(row) for row in scope_matches)
    matched_counts = Counter(_feature_type(row) for row in matches)
    rendered_counts = Counter(_feature_type(row) for row in selected)
    return {
        "type": "FeatureCollection",
        "features": [_map_feature(row, display_tolerance) for row in selected],
        "count": len(selected),
        "matched_count": len(matches),
        "truncated": len(matches) > len(selected),
        "metadata": {
            "query": {
                "bbox": list(bounds),
                "zoom": normalized_zoom,
                "categories": sorted(normalized_categories),
                "basin_id": next(iter(normalized_basins)) if len(normalized_basins) == 1 else None,
                "basin_ids": sorted(normalized_basins),
                "region_id": normalized_region,
                "limit": effective_limit,
                "requested_limit": requested_limit,
                "effective_limit": effective_limit,
            },
            "geometry_semantics": "INDIVIDUAL_REFERENCE_FEATURES",
            "source_geometry_unchanged": True,
            "display_simplification_tolerance_degrees": display_tolerance,
            "selection_strategy": (
                "BASIN_BALANCED_HYDROLOGIC_IMPORTANCE"
                if national_overview else
                "HYDROLOGIC_IMPORTANCE" if int(zoom) < 7 else "VIEWPORT_STABLE_ID"
            ),
            "renderable_candidate_count": len(renderable),
            "scope_counts": dict(sorted(scope_counts.items())),
            "matched_counts": dict(sorted(matched_counts.items())),
            "rendered_counts": dict(sorted(rendered_counts.items())),
            "unassigned_count": sum(not (row.get("basin_ids") or []) for row in matches),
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


def _nearby_monitoring_stations(
    row: dict[str, Any], *, max_distance_m: float = 25_000, limit: int = 3,
) -> list[dict[str, Any]]:
    """Return source-published proximity candidates without claiming identity."""

    # Local import avoids a module cycle: map_service also uses this module for
    # national reference hydrography.
    from .map_service import publication_station_features

    basin_ids = {str(value) for value in (row.get("basin_ids") or [])}
    river_geometry = _geometry(row)
    candidates = []
    for station in publication_station_features(5_000):
        properties = {
            str(item.get("key")): item.get("value")
            for item in (station.get("properties") or [])
            if isinstance(item, dict)
        }
        station_basin = str(properties.get("basin_id") or "")
        if basin_ids and station_basin not in basin_ids:
            continue
        distance = _metric_distance(
            river_geometry,
            lat=float(station["lat"]),
            lon=float(station["lon"]),
        )
        if distance > max_distance_m:
            continue
        candidates.append({
            "entity_id": station.get("canonical_entity_id"),
            "name": station.get("label"),
            "lat": station.get("lat"),
            "lon": station.get("lon"),
            "basin_id": station_basin or None,
            "distance_to_reach_m": round(distance, 1),
            "relation": "NEAREST_MONITORING_STATION_CANDIDATE",
            "evidence_type": "SPATIAL_PROXIMITY_SAME_BASIN",
            "identity_confirmed": False,
            "observation_date": properties.get("observation_date"),
            "water_level_cm": properties.get("water_level_cm"),
            "discharge_m3_s": properties.get("discharge_m3_s"),
            "water_temperature_c": properties.get("water_temperature_c"),
            "water_state_code": properties.get("water_state_code"),
            "dangerous_level_cm": properties.get("dangerous_level_cm"),
            "adverse_level_cm": properties.get("adverse_level_cm"),
            "source_name": properties.get("source_name") or station.get("source"),
        })
    candidates.sort(key=lambda item: (item["distance_to_reach_m"], str(item["entity_id"])))
    return candidates[:max(1, min(int(limit), 10))]


def river_at_point(
    lat: float,
    lon: float,
    max_distance_m: float = 1_500,
    reference_feature_id: str | None = None,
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
        if reference_feature_id is not None and str(row["reference_feature_id"]) != reference_feature_id:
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
        blockers.append(
            "CANONICAL_RIVER_ENTITY_UNRESOLVED"
            if row.get("feature_name") and row.get("name_evidence")
            else "CANONICAL_RIVER_IDENTITY_UNRESOLVED"
        )
    elif len(canonical_ids) > 1:
        blockers.append("CANONICAL_RIVER_IDENTITY_AMBIGUOUS")
    feature_name = str(row.get("feature_name") or "").strip() or None
    nearby_stations = _nearby_monitoring_stations(row)
    return {
        "status": "OK" if not blockers else "PARTIAL",
        "reference_feature_id": reference_id,
        "source_feature_id": str(row.get("source_feature_id") or ""),
        "feature_name": feature_name,
        "basin_ids": list(row.get("basin_ids") or []),
        "hydrology": _hydrology_properties(row),
        "reference_identity": {
            "display_name": feature_name or "Unnamed watercourse",
            "name_status": row.get("name_status") or (
                "SOURCE_NAMED" if feature_name else "UNRESOLVED"
            ),
            **(
                {"name_evidence": row.get("name_evidence")}
                if row.get("name_evidence") else {}
            ),
            **(
                {"name_source_feature_id": row.get("name_source_feature_id")}
                if row.get("name_source_feature_id") else {}
            ),
            "source_name": _river_name_source(row.get("name_evidence")),
            "source_feature_id": str(row.get("source_feature_id") or ""),
        },
        "topology": _reach_topology(row),
        "nearby_monitoring_stations": nearby_stations,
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
            WITH target_entity AS (
                SELECT entity_id, entity_type
                FROM dim_entity
                WHERE entity_id = :entity_id
            ),
            target_stations AS (
                SELECT :entity_id AS station_entity_id,
                       'DIRECT_ENTITY' AS association_mode
                UNION ALL
                SELECT DISTINCT station_link.entity_id AS station_entity_id,
                       'LINKED_STATION' AS association_mode
                FROM target_entity target
                JOIN bridge_hydro_feature_entity river_link
                  ON river_link.entity_id = target.entity_id
                JOIN bridge_hydro_feature_entity station_link
                  ON station_link.reference_feature_id = river_link.reference_feature_id
                WHERE target.entity_type <> 'hydrological_station'
                  AND station_link.entity_id <> :entity_id
            )
            SELECT observation.canonical_fact_id,
                   observation.canonical_metadata ->> 'source_name' AS source_name,
                   observation.canonical_metadata ->> 'source_url' AS source_url,
                   observation.canonical_metadata ->> 'datum' AS datum,
                   observation.canonical_metadata ->> 'aggregation' AS aggregation,
                   observation.canonical_metadata ->> 'statistical_period' AS statistical_period,
                   observation.canonical_metadata ->> 'aggregation_period' AS aggregation_period,
                   parameter.domain,
                   (SELECT json_agg(json_build_object(
                       'asset_id', provenance.asset_id, 'source_id', provenance.source_id,
                       'evidence_id', provenance.evidence_id, 'source_url', document.source_url,
                       'sha256', document.sha256) ORDER BY provenance.asset_id, provenance.evidence_id)
                    FROM fact_provenance provenance
                    LEFT JOIN dim_document document ON document.asset_id = provenance.asset_id
                    WHERE provenance.canonical_fact_id = observation.canonical_fact_id) AS source_provenance,
                   station.entity_id AS station_entity_id,
                   station.canonical_name AS station_name,
                   parameter.parameter_name, observation.observation_date,
                   observation.value_numeric, observation.value_text, observation.unit,
                   CASE WHEN target.association_mode = 'DIRECT_ENTITY'
                        THEN 'DIRECT_ENTITY_OBSERVATION'
                        ELSE relation.relation END AS relation,
                   CASE WHEN target.association_mode = 'DIRECT_ENTITY'
                        THEN 'SOURCE_PUBLISHED'
                        ELSE relation.evidence_type END AS relation_evidence_type,
                   target.association_mode
            FROM target_stations target
            JOIN dim_entity station ON station.entity_id = target.station_entity_id
            JOIN fact_observation observation ON observation.entity_id = station.entity_id
            JOIN dim_parameter parameter ON parameter.parameter_id = observation.parameter_id
            LEFT JOIN bridge_hydro_feature_entity relation
              ON target.association_mode = 'LINKED_STATION'
             AND relation.entity_id = station.entity_id
            WHERE (CAST(:parameter AS TEXT) IS NULL OR parameter.parameter_name = :parameter)
              AND (CAST(:start AS DATE) IS NULL OR observation.observation_date >= CAST(:start AS DATE))
              AND (CAST(:end AS DATE) IS NULL OR observation.observation_date <= CAST(:end AS DATE))
              AND (
                  observation.observation_date IS NOT NULL
                  OR NOT EXISTS (
                      SELECT 1
                      FROM fact_observation dated
                      WHERE dated.entity_id = observation.entity_id
                        AND dated.parameter_id = observation.parameter_id
                        AND dated.observation_date IS NOT NULL
                        AND dated.canonical_metadata ->> 'source_feature_id'
                            IS NOT DISTINCT FROM observation.canonical_metadata ->> 'source_feature_id'
                  )
              )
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
    observations = []
    by_fact = {}
    association_modes = set()
    for item in rows:
        row = dict(item)
        association_modes.add(str(row.get("association_mode") or "LINKED_STATION"))
        relation = row.pop("relation", None)
        relation_details = {"relation": relation or "RELATED_GAUGE", "evidence_type": row.get("relation_evidence_type")}
        fact_id = row.get("canonical_fact_id")
        if fact_id and fact_id in by_fact:
            if relation_details not in by_fact[fact_id]["station_relations"]:
                by_fact[fact_id]["station_relations"].append(relation_details)
            continue
        observation = {
            **row,
            "parameter": row.get("parameter_name"),
            "value": row.get("value_numeric") if row.get("value_numeric") is not None else row.get("value_text"),
            "observed_at": row.get("observation_date"),
            "station_relation": relation or "RELATED_GAUGE",
            "station_relations": [relation_details],
            "overlap_policy": "DISTINCT_SOURCE_FACTS_NOT_AVERAGED",
            "measurement_scope": "HISTORICAL_CLIMATE_STATISTICS" if row.get("domain") == "meteorology_climatology" else "STATION_OBSERVATION",
            "applies_to_entire_river": False,
        }
        observations.append(observation)
        if fact_id:
            by_fact[fact_id] = observation
    association = (
        "DIRECT_ENTITY_OBSERVATION"
        if association_modes == {"DIRECT_ENTITY"}
        else "INDIRECT_GAUGE_RELATION"
        if association_modes <= {"LINKED_STATION"}
        else "DIRECT_AND_LINKED_STATION_OBSERVATIONS"
    )
    return {
        "status": "OK" if observations else "PARTIAL",
        "entity_id": entity_id,
        "observations": observations,
        "blockers": [] if observations else ["NO_LINKED_STATION_OBSERVATIONS"],
        "metadata": {
            "association": association,
            "limit": 5_000,
            "river_wide_claim": False,
        },
    }
