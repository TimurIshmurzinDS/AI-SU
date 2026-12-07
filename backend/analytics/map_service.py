from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import uuid
from functools import lru_cache
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import text
from shapely.geometry import mapping, shape

from .evidence_map import project_evidence_relations
from .meteorology_map import meteorology_map_features
from . import hydro_service as national_hydro_service

from .service import (
    GRAPH_SEMANTIC,
    catalog as service_catalog,
    engine as service_engine,
    humanize as service_humanize,
    q as quote_identifier,
    short_iri as service_short_iri,
    sparql as service_sparql,
)

LAT_NAMES = ("latitude", "lat")
LON_NAMES = ("longitude", "lon", "lng", "long")
WKT_NAMES = ("location_wkt", "wkt", "geometry_wkt")
LABEL_NAMES = (
    "facility_name",
    "station_name",
    "entity_name",
    "canonical_name",
    "project_name",
    "name",
    "label",
    "title",
    "river_name",
    "reservoir_name",
    "lake_name",
)
TYPE_NAMES = (
    "entity_type",
    "facility_type",
    "station_type",
    "object_type",
    "feature_type",
    "type",
    "category",
    "technology_name",
    "technology_type",
    "hydropower_type",
)
ID_NAMES = (
    "facility_id",
    "station_id",
    "entity_id",
    "object_id",
    "id",
    "gem_location_id",
)

POINT_RE = re.compile(
    r"POINT\s*(?:Z\s*)?\(\s*"
    r"(-?\d+(?:\.\d+)?)\s+"
    r"(-?\d+(?:\.\d+)?)"
    r"(?:\s+-?\d+(?:\.\d+)?)?\s*\)",
    re.I,
)
CANONICAL_ENTITY_IRI = re.compile(r"https://aiforenergy\.kz/id/entity/([A-Za-z0-9_-]+)\Z")

DWH_MAP_DATASETS = {
    "vw_hydro_scope_map_points",
    "vw_hydro_scope_station_map",
}
ROOT = Path(__file__).resolve().parents[2]
SPATIAL_STORE = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "spatial_representations"
ENTITY_REGISTRY = ROOT / "AI-For-Energy-parser" / "storage" / "canonical" / "entities.jsonl"
NATIONAL_HYDROPOWER_PUBLICATION = (
    ROOT / "backend" / "resources" / "kazakhstan-national-hydropower.geojson"
)
NATIONAL_HYDROPOST_PUBLICATION = (
    ROOT / "backend" / "resources" / "kazakhstan-national-hydroposts.geojson"
)
KAZHYDROMET_STATION_ENTITY_NAMESPACE = uuid.UUID(
    "2700d49b-2e8d-4c85-b7a6-57c08059a31a"
)


def _national_hydropower_publication_path() -> Path:
    configured = os.getenv("KZ_HYDROPOWER_PUBLICATION_PATH", "").strip()
    return Path(configured) if configured else NATIONAL_HYDROPOWER_PUBLICATION


def _national_hydropost_publication_path() -> Path:
    configured = os.getenv("KZ_HYDROPOST_PUBLICATION_PATH", "").strip()
    return Path(configured) if configured else NATIONAL_HYDROPOST_PUBLICATION


@lru_cache(maxsize=8)
def _read_hydropower_publication(
    path_value: str, _mtime_ns: int, _size: int,
) -> dict[str, Any]:
    payload = json.loads(Path(path_value).read_text(encoding="utf-8"))
    metadata = payload.get("metadata") or {}
    if (
        payload.get("type") != "FeatureCollection"
        or metadata.get("country_code") != "KZ"
        or metadata.get("review_status") != "SOURCE_PUBLISHED"
    ):
        raise ValueError("National hydropower publication is not publishable")
    return payload


def publication_map_features(limit: int = 5000) -> list[dict[str, Any]]:
    """Read source-backed Kazakhstan HPP and dam-complex points without DWH/KG."""
    path = _national_hydropower_publication_path()
    try:
        stat = path.stat()
        payload = _read_hydropower_publication(
            str(path.resolve()), stat.st_mtime_ns, stat.st_size,
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return []

    features: list[dict[str, Any]] = []
    for index, item in enumerate(payload.get("features") or []):
        geometry = item.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []
        properties = dict(item.get("properties") or {})
        if geometry.get("type") != "Point" or len(coordinates) < 2:
            continue
        try:
            lon, lat = float(coordinates[0]), float(coordinates[1])
        except (TypeError, ValueError):
            continue
        if not (39 <= lat <= 56.5 and 45 <= lon <= 88.5):
            continue
        raw_id = str(item.get("id") or properties.get("source_record_id") or index)
        label = str(properties.get("name") or properties.get("facility_name") or raw_id)
        source_name = str(properties.get("source_name") or "National hydropower publication")
        aliases = [
            str(value).strip()
            for value in (properties.get("aliases") or [])
            if str(value).strip()
        ]
        hpp_feature = {
            "id": f"publication:{raw_id}",
            "label": label,
            "aliases": aliases,
            "type": "hydropower_plant",
            "category": "hpp",
            "category_label": "ГЭС",
            "lat": lat,
            "lon": lon,
            "source": source_name,
            "source_kind": "publication",
            "canonical_entity_id": properties.get("canonical_entity_id"),
            "geometry_type": "Point",
            "geometry_role": "SOURCE_REPORTED_LOCATION",
            "dataset": "kazakhstan_national_hydropower",
            "dataset_label": "ГЭС Казахстана — национальная публикация",
            "properties": _properties(properties),
        }
        features.append(hpp_feature)
        if len(features) >= max(1, min(limit, 10_000)):
            break

        if _is_dam_backed_hydropower(properties):
            # The source locates the hydropower facility, not a surveyed dam
            # footprint. Publish the confirmed structure semantics while
            # keeping that spatial limitation explicit in the contract.
            features.append({
                **hpp_feature,
                "id": f"publication-structure:{raw_id}",
                "label": f"Плотинный гидроузел — {label}",
                "type": "dam_hydraulic_structure",
                "category": "other",
                "category_label": "Плотинный гидроузел",
                "geometry_role": "SOURCE_REPORTED_FACILITY_LOCATION",
                "linked_hpp_feature_id": f"publication:{raw_id}",
                "dataset_label": "Плотинные гидроузлы при ГЭС — национальная публикация",
                "properties": _properties({
                    **properties,
                    "linked_hpp_feature_id": f"publication:{raw_id}",
                    "location_scope": "facility_location_not_structure_footprint",
                }),
            })
            if len(features) >= max(1, min(limit, 10_000)):
                break
    return features


def _is_dam_backed_hydropower(properties: dict[str, Any]) -> bool:
    hydropower_type = str(properties.get("hydropower_type") or "").casefold()
    return any(marker in hydropower_type for marker in (
        "плотин", "conventional storage", "reservoir storage", "dam",
    ))


def publication_structure_features(limit: int = 5000) -> list[dict[str, Any]]:
    """Return the separately controllable, source-confirmed structure subset."""
    expanded_limit = max(1, min(limit * 4, 10_000))
    structures = [
        feature for feature in publication_map_features(expanded_limit)
        if feature.get("category") == "other"
        and feature.get("type") == "dam_hydraulic_structure"
    ]
    return structures[:max(1, min(limit, 10_000))]


@lru_cache(maxsize=8)
def _read_hydropost_publication(
    path_value: str, _mtime_ns: int, _size: int,
) -> dict[str, Any]:
    payload = json.loads(Path(path_value).read_text(encoding="utf-8"))
    metadata = payload.get("metadata") or {}
    if (
        payload.get("type") != "FeatureCollection"
        or metadata.get("country_code") != "KZ"
        or metadata.get("review_status") != "SOURCE_PUBLISHED"
    ):
        raise ValueError("National hydropost publication is not publishable")
    return payload


def publication_station_features(limit: int = 5000) -> list[dict[str, Any]]:
    """Read the source-published national Kazhydromet monitoring network."""
    path = _national_hydropost_publication_path()
    try:
        stat = path.stat()
        payload = _read_hydropost_publication(
            str(path.resolve()), stat.st_mtime_ns, stat.st_size,
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return []

    features: list[dict[str, Any]] = []
    for index, item in enumerate(payload.get("features") or []):
        geometry = item.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []
        properties = dict(item.get("properties") or {})
        if geometry.get("type") != "Point" or len(coordinates) < 2:
            continue
        try:
            lon, lat = float(coordinates[0]), float(coordinates[1])
        except (TypeError, ValueError):
            continue
        if not (39 <= lat <= 56.5 and 45 <= lon <= 88.5):
            continue
        raw_id = str(item.get("id") or index)
        label = str(properties.get("name") or raw_id)
        canonical_entity_id = properties.get("canonical_entity_id") or (
            "ent_" + uuid.uuid5(KAZHYDROMET_STATION_ENTITY_NAMESPACE, raw_id).hex
        )
        features.append({
            "id": f"publication-station:{raw_id}",
            "label": label,
            "type": str(properties.get("station_type") or "hydrological_station"),
            "category": "station",
            "category_label": "Гидропост",
            "lat": lat,
            "lon": lon,
            "source": str(properties.get("source_name") or payload["metadata"].get("source_name")),
            "source_kind": "publication",
            "canonical_entity_id": canonical_entity_id,
            "geometry_type": "Point",
            "geometry_role": "OBSERVATION_LOCATION",
            "dataset": "kazhydromet_national_hydroposts",
            "dataset_label": "Казгидромет — национальная сеть гидропостов",
            "properties": _properties(properties),
        })
        if len(features) >= max(1, min(limit, 10_000)):
            break
    return features


@lru_cache(maxsize=8)
def reference_hydrography(
    limit: int = 20_000,
    tolerance: float = 0.0015,
) -> dict[str, Any]:
    """Return a display-only exact-basin hydrographic reference layer.

    These source features remain explicitly separate from canonical entities.
    Simplification is display-only and never changes the DWH source geometry.
    """
    if not 1 <= limit <= 20_000:
        raise ValueError("reference hydrography limit is outside 1..20000")
    if not 0 <= tolerance <= 0.01:
        raise ValueError("reference hydrography tolerance is outside 0..0.01")
    database = service_engine()
    try:
        with database.connect() as connection:
            rows = connection.execute(text("""
              SELECT reference_feature_id,source_name,source_feature_id,
                     feature_type,feature_name,geometry,source_asset_id,
                     source_checksum,scope_name,scope_method
              FROM vw_basin_reference_hydrography
              WHERE feature_type IN ('river_reach','lake_polygon','reservoir_polygon')
              ORDER BY feature_type,reference_feature_id
              LIMIT :limit
            """), {"limit": limit}).mappings().all()
    finally:
        database.dispose()

    grouped_geometries: dict[str, list[dict[str, Any]]] = {}
    counts: dict[str, int] = {}
    sources: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in rows:
        geometry = row["geometry"]
        if isinstance(geometry, str):
            geometry = json.loads(geometry)
        parsed = shape(geometry)
        if parsed.is_empty or not parsed.is_valid:
            continue
        if tolerance:
            parsed = parsed.simplify(tolerance, preserve_topology=True)
        if parsed.is_empty:
            continue
        feature_type = str(row["feature_type"])
        counts[feature_type] = counts.get(feature_type, 0) + 1
        grouped_geometries.setdefault(feature_type, []).append(mapping(parsed))
        source_key = (
            str(row["source_name"]),
            str(row["source_asset_id"]),
            str(row["source_checksum"]),
        )
        sources[source_key] = {
            "source_name": source_key[0],
            "source_asset_id": source_key[1],
            "source_checksum": source_key[2],
        }

    # The browser layer is non-interactive and therefore groups source
    # geometries by kind. Individual stable feature IDs remain queryable in
    # DWH/KG; avoiding 15k repeated property objects keeps map transfer bounded.
    def grouped_geometry(feature_type: str, geometries: list[dict[str, Any]]) -> dict[str, Any]:
        if feature_type == "river_reach":
            coordinates: list[Any] = []
            for geometry in geometries:
                if geometry["type"] == "LineString":
                    coordinates.append(geometry["coordinates"])
                elif geometry["type"] == "MultiLineString":
                    coordinates.extend(geometry["coordinates"])
            return {"type": "MultiLineString", "coordinates": coordinates}
        coordinates = []
        for geometry in geometries:
            if geometry["type"] == "Polygon":
                coordinates.append(geometry["coordinates"])
            elif geometry["type"] == "MultiPolygon":
                coordinates.extend(geometry["coordinates"])
        return {"type": "MultiPolygon", "coordinates": coordinates}

    features = [{
            "type": "Feature",
            "id": f"reference-hydrography-{feature_type}",
            "geometry": grouped_geometry(feature_type, geometries),
            "properties": {
                "feature_type": feature_type,
                "source_feature_count": counts[feature_type],
                "layer_semantics": "REFERENCE_HYDROGRAPHY_NOT_CANONICAL",
            },
        } for feature_type, geometries in sorted(grouped_geometries.items())]
    return {
        "type": "FeatureCollection",
        "features": features,
        "metadata": {
            "display_feature_count": len(features),
            "source_feature_count": sum(counts.values()),
            "counts": counts,
            "sources": sorted(sources.values(), key=lambda item: item["source_name"]),
            "display_simplification_tolerance_degrees": tolerance,
            "source_geometry_unchanged": True,
            "layer_semantics": "REFERENCE_HYDROGRAPHY_NOT_CANONICAL",
        },
    }


def _canonical_entities() -> dict[str, dict[str, Any]]:
    if not ENTITY_REGISTRY.is_file():
        return {}
    entities: dict[str, dict[str, Any]] = {}
    for line in ENTITY_REGISTRY.read_text(encoding="utf-8").splitlines():
        try:
            entity = json.loads(line)
        except ValueError:
            continue
        entity_id = entity.get("entity_id")
        if entity_id:
            entities[entity_id] = entity
    return entities


def _identity_names(
    feature: dict[str, Any],
    entities: dict[str, dict[str, Any]],
) -> set[str]:
    entity = entities.get(feature.get("canonical_entity_id"), {})
    names = [
        feature.get("label"),
        entity.get("canonical_name"),
        *(feature.get("aliases") or []),
        *(entity.get("aliases") or []),
    ]
    return {
        re.sub(r"[^\w]+", " ", str(name).casefold()).strip()
        for name in names
        if name
    }


def _same_canonical_object(
    graph_feature: dict[str, Any],
    spatial_feature: dict[str, Any],
    entities: dict[str, dict[str, Any]],
) -> bool:
    """Match duplicate registry/KG identities conservatively for map display."""
    if graph_feature.get("source_kind") != "graphdb":
        return False
    if graph_feature.get("category") != spatial_feature.get("category"):
        return False
    shared_names = _identity_names(graph_feature, entities) & _identity_names(
        spatial_feature, entities
    )
    if not any(len(name) >= 5 for name in shared_names):
        return False
    # Alias equality alone is unsafe for common river/lake names.  The 0.5°
    # guard still allows a KG label point and a polygon representative point
    # for the same large reservoir to be reconciled.
    return math.hypot(
        float(graph_feature["lat"]) - float(spatial_feature["lat"]),
        float(graph_feature["lon"]) - float(spatial_feature["lon"]),
    ) <= 0.5


def _merge_graph_and_spatial_feature(
    graph_feature: dict[str, Any],
    spatial_feature: dict[str, Any],
) -> dict[str, Any]:
    """Keep the selectable physical identity while retaining KG provenance."""
    merged = dict(spatial_feature)
    properties: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for prop in [
        *(spatial_feature.get("properties") or []),
        *(graph_feature.get("properties") or []),
        {
            "key": "linked_graph_iri",
            "label": "GraphDB IRI",
            "value": graph_feature.get("iri"),
        },
    ]:
        signature = (str(prop.get("key")), str(prop.get("value")))
        if signature not in seen:
            properties.append(prop)
            seen.add(signature)
    merged.update({
        "source": " + ".join(dict.fromkeys(filter(None, [
            graph_feature.get("source"), spatial_feature.get("source"),
        ]))),
        "dataset": f"{GRAPH_SEMANTIC} + spatial_representations",
        "dataset_label": "Semantic Knowledge Graph + validated physical geometry",
        "publication_dataset": graph_feature.get("publication_dataset"),
        "properties": properties,
        "linked_graph_iri": graph_feature.get("iri"),
        "aliases": list(dict.fromkeys(filter(None, [
            *(spatial_feature.get("aliases") or []),
            *(graph_feature.get("aliases") or []),
        ]))),
    })
    return merged


def _merge_dwh_and_graph_feature(
    dwh_feature: dict[str, Any],
    graph_feature: dict[str, Any],
) -> dict[str, Any]:
    """Represent one DWH/KG object by its canonical graph identity."""
    merged = dict(graph_feature)
    properties: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for prop in [
        *(graph_feature.get("properties") or []),
        *(dwh_feature.get("properties") or []),
    ]:
        signature = (str(prop.get("key")), str(prop.get("value")))
        if signature not in seen:
            properties.append(prop)
            seen.add(signature)
    merged.update({
        "source": " + ".join(dict.fromkeys(filter(None, [
            dwh_feature.get("source"), graph_feature.get("source"),
        ]))),
        "dataset": f"{dwh_feature.get('dataset')} + {GRAPH_SEMANTIC}",
        "dataset_label": "DWH record + canonical Semantic Knowledge Graph entity",
        "publication_dataset": dwh_feature.get("publication_dataset"),
        "properties": properties,
        "aliases": list(dict.fromkeys(filter(None, [
            *(graph_feature.get("aliases") or []),
            *(dwh_feature.get("aliases") or []),
        ]))),
        # The basin DWH carries the reviewed application coordinate and
        # dataset category; GraphDB contributes identity and semantics.
        "lat": dwh_feature.get("lat"),
        "lon": dwh_feature.get("lon"),
        "category": dwh_feature.get("category"),
        "category_label": dwh_feature.get("category_label"),
        "type": dwh_feature.get("type") or graph_feature.get("type"),
        "canonical_entity_id": dwh_feature.get("canonical_entity_id") or graph_feature.get("canonical_entity_id"),
    })
    return merged


def _property_value(feature: dict[str, Any], key: str) -> str:
    return next((
        str(item.get("value") or "").strip()
        for item in feature.get("properties") or []
        if item.get("key") == key and str(item.get("value") or "").strip()
    ), "")


def _normalized_identity_values(feature: dict[str, Any]) -> set[str]:
    values = [feature.get("label"), *(feature.get("aliases") or [])]
    values.extend(
        _property_value(feature, key)
        for key in ("name", "facility_name", "organization", "gem_location_id")
    )
    return {
        re.sub(r"[^\w]+", " ", str(value).casefold()).strip()
        for value in values
        if value and len(re.sub(r"[^\w]+", "", str(value))) >= 5
    }


def _normalized_station_identity(feature: dict[str, Any]) -> str:
    value = str(feature.get("label") or "").casefold()
    value = value.replace("ё", "е").replace("–", "-").replace("—", "-")
    value = re.sub(r"^\s*(?:р|оз|вдхр)\.?\s*", "", value)
    return re.sub(r"[^a-zа-яәіңғүұқөһ0-9]+", "", value)


def _feature_basin_ids(feature: dict[str, Any]) -> set[str]:
    basin_ids: set[str] = set()
    for key in ("basin", "basin_id", "basin_ids", "basin_code"):
        raw = _property_value(feature, key)
        for item in raw.split(","):
            normalized = re.sub(r"[\s-]+", "_", item.strip().upper())
            if normalized == "BALHASH_ALAKOL":
                normalized = "BALKHASH_ALAKOL"
            if normalized:
                basin_ids.add(normalized)
    return basin_ids


def _same_published_facility(
    application_feature: dict[str, Any],
    publication_feature: dict[str, Any],
) -> bool:
    if (
        application_feature.get("category") == "station"
        and publication_feature.get("category") == "station"
    ):
        canonical_id = publication_feature.get("canonical_entity_id")
        if canonical_id and canonical_id == application_feature.get("canonical_entity_id"):
            return True
        if (application_feature.get("type") == "meteorological_station") != (publication_feature.get("type") == "meteorological_station"):
            return False
        application_basins = _feature_basin_ids(application_feature)
        publication_basins = _feature_basin_ids(publication_feature)
        if (
            application_basins
            and publication_basins
            and application_basins.isdisjoint(publication_basins)
        ):
            return False
        application_identity = _normalized_station_identity(application_feature)
        publication_identity = _normalized_station_identity(publication_feature)
        return bool(application_identity) and application_identity == publication_identity

    if (
        application_feature.get("category") != "hpp"
        or publication_feature.get("category") != "hpp"
    ):
        return False
    canonical_id = publication_feature.get("canonical_entity_id")
    if canonical_id and canonical_id == application_feature.get("canonical_entity_id"):
        return True
    application_gem_id = _property_value(application_feature, "gem_location_id")
    publication_gem_id = _property_value(publication_feature, "gem_location_id")
    if application_gem_id and application_gem_id == publication_gem_id:
        return True
    distance = math.hypot(
        float(application_feature["lat"]) - float(publication_feature["lat"]),
        float(application_feature["lon"]) - float(publication_feature["lon"]),
    )
    # An identical source coordinate is stronger than a translated label.
    if distance <= 0.00001:
        return True
    shared_identity = (
        _normalized_identity_values(application_feature)
        & _normalized_identity_values(publication_feature)
    )
    return bool(shared_identity) and distance <= 0.25


def _merge_application_and_publication_feature(
    application_feature: dict[str, Any],
    publication_feature: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(application_feature)
    properties: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for prop in [
        *(application_feature.get("properties") or []),
        *(publication_feature.get("properties") or []),
    ]:
        signature = (str(prop.get("key")), str(prop.get("value")))
        if signature not in seen:
            properties.append(prop)
            seen.add(signature)
    sources = list(dict.fromkeys(filter(None, [
        application_feature.get("source"), publication_feature.get("source"),
    ])))
    aliases = list(dict.fromkeys([
        *(application_feature.get("aliases") or []),
        publication_feature.get("label"),
        *(publication_feature.get("aliases") or []),
    ]))
    merged.update({
        "source": " + ".join(sources),
        "dataset_label": "DWH/KG + national source publication",
        "publication_dataset": publication_feature.get("dataset"),
        "properties": properties,
        "aliases": [value for value in aliases if value and value != merged.get("label")],
    })
    return merged


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _find_column(
    columns: set[str],
    candidates: tuple[str, ...],
) -> str | None:
    lower_map = {column.lower(): column for column in columns}
    for candidate in candidates:
        if candidate in lower_map:
            return lower_map[candidate]
    return None


def _category(
    label: str,
    type_value: str,
    dataset: str,
) -> tuple[str, str]:
    explicit_type = str(type_value or "").casefold().replace("_", "").replace(" ", "")
    explicit_categories = {
        "hydrologicalstation": ("station", "Гидропост"),
        "station": ("station", "Гидропост"),
        "hydropowerplant": ("hpp", "ГЭС"),
        "hpp": ("hpp", "ГЭС"),
        "reservoir": ("reservoir", "Водохранилище"),
        "river": ("river", "Река"),
        "lake": ("lake", "Озеро"),
    }
    if explicit_type in explicit_categories:
        return explicit_categories[explicit_type]

    value = " ".join(
        [label or "", type_value or "", dataset or ""]
    ).lower()

    # Dataset semantics are stronger than words in a station label.  Some
    # hydropost names mention a nearby HPP and must remain hydropost markers.
    if dataset.lower() == "vw_hydro_scope_station_map":
        return "station", "Гидропост"

    if any(
        token in value
        for token in (
            "hydrologicalstation",
            "hydrological station",
            "hydropost",
            "hydro post",
            "гидропост",
            "gauge",
            "gauging",
        )
    ):
        return "station", "Гидропост"

    if any(
        token in value
        for token in ("hydropower", "hydroelectric", "гэс", "hpp")
    ):
        return "hpp", "ГЭС"

    if "reservoir" in value or "водохранили" in value:
        return "reservoir", "Водохранилище"

    if "river" in value or "река" in value:
        return "river", "Река"

    if "lake" in value or "озеро" in value:
        return "lake", "Озеро"

    if any(
        token in value
        for token in ("station", "sensor", "monitoring point")
    ):
        return "station", "Станция наблюдений"

    return "other", "Другой объект"


def _properties(row: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "label": service_humanize(key),
            "value": _json_value(value),
        }
        for key, value in row.items()
    ]


def _coordinate_from_row(
    row: dict[str, Any],
    lat_field: str | None,
    lon_field: str | None,
    wkt_field: str | None,
) -> tuple[float, float] | None:
    if lat_field and lon_field:
        try:
            lat = float(row.get(lat_field))
            lon = float(row.get(lon_field))
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon
        except (TypeError, ValueError):
            pass

    if wkt_field:
        raw = row.get(wkt_field)
        if raw:
            match = POINT_RE.search(str(raw))
            if match:
                lon = float(match.group(1))
                lat = float(match.group(2))
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    return lat, lon

    return None


def dwh_map_features(limit: int = 5000) -> list[dict[str, Any]]:
    eng = service_engine()
    try:
        metadata = service_catalog(include_counts=False)
        datasets = sorted(
            (
                item
                for item in metadata["datasets"]
                if item["name"] in DWH_MAP_DATASETS
            ),
            key=lambda item: (
                0 if item["name"] == "vw_hydro_scope_map_points" else 1,
                item["name"],
            ),
        )

        remaining = max(1, min(limit, 10000))
        features: list[dict[str, Any]] = []
        seen: set[tuple[str, int, int]] = set()

        with eng.connect() as conn:
            for dataset in datasets:
                if remaining <= 0:
                    break

                columns = {item["name"] for item in dataset["columns"]}
                lat_field = _find_column(columns, LAT_NAMES)
                lon_field = _find_column(columns, LON_NAMES)
                wkt_field = _find_column(columns, WKT_NAMES)

                if not ((lat_field and lon_field) or wkt_field):
                    continue

                q_table = quote_identifier(eng, dataset["name"])
                per_dataset = min(remaining, 2500)

                try:
                    rows = [
                        dict(row._mapping)
                        for row in conn.execute(
                            text(
                                f"SELECT * FROM {q_table} "
                                f"LIMIT :limit"
                            ),
                            {"limit": per_dataset},
                        )
                    ]
                except Exception:
                    continue

                label_field = _find_column(columns, LABEL_NAMES)
                type_field = _find_column(columns, TYPE_NAMES)
                id_field = _find_column(columns, ID_NAMES)

                for index, row in enumerate(rows):
                    coordinate = _coordinate_from_row(
                        row,
                        lat_field,
                        lon_field,
                        wkt_field,
                    )
                    if not coordinate:
                        continue

                    lat, lon = coordinate
                    label = (
                        str(row.get(label_field))
                        if label_field and row.get(label_field) not in (None, "")
                        else dataset["label"]
                    )
                    type_value = (
                        str(row.get(type_field))
                        if type_field and row.get(type_field) not in (None, "")
                        else dataset["label"]
                    )

                    category, category_label = _category(
                        label,
                        type_value,
                        dataset["name"],
                    )

                    raw_id = row.get(id_field) if id_field else None
                    signature = (
                        str(raw_id) if raw_id is not None else label.casefold(),
                        round(lat * 100000),
                        round(lon * 100000),
                    )
                    if signature in seen:
                        continue
                    seen.add(signature)

                    feature_id = (
                        f"dwh:{dataset['name']}:"
                        f"{raw_id if raw_id is not None else index}"
                    )

                    features.append(
                        {
                            "id": feature_id,
                            "label": label,
                            "type": type_value,
                            "category": category,
                            "category_label": category_label,
                            "lat": lat,
                            "lon": lon,
                            "source": "PostgreSQL DWH",
                            "source_kind": "dwh",
                            "canonical_entity_id": next((
                                str(row.get(field))
                                for field in (
                                    "canonical_entity_id",
                                    "station_entity_id",
                                    "entity_id",
                                )
                                if row.get(field)
                                and CANONICAL_ENTITY_IRI.fullmatch(
                                    f"https://aiforenergy.kz/id/entity/{row.get(field)}"
                                )
                            ), None),
                            "geometry_type": "Point",
                            "dataset": dataset["name"],
                            "dataset_label": dataset["label"],
                            "properties": _properties(row),
                        }
                    )

                    remaining -= 1
                    if remaining <= 0:
                        break

        return features
    finally:
        eng.dispose()


def graph_map_features(limit: int = 3000) -> list[dict[str, Any]]:
    rows = service_sparql(
        f"""
        PREFIX rdf:
          <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX rdfs:
          <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX geo:
          <http://www.w3.org/2003/01/geo/wgs84_pos#>

        SELECT
          ?s
          (SAMPLE(?labelValue) AS ?label)
          (SAMPLE(?typeValue) AS ?type)
          ?lat
          ?lon
        WHERE {{
          GRAPH <{GRAPH_SEMANTIC}> {{
            ?s geo:lat ?lat ;
               geo:long ?lon .

            OPTIONAL {{ ?s rdfs:label ?labelValue . }}
            OPTIONAL {{ ?s rdf:type ?typeValue . }}
          }}
        }}
        GROUP BY ?s ?lat ?lon
        LIMIT {max(1, min(limit, 10000))}
        """
    )

    features: list[dict[str, Any]] = []

    for index, row in enumerate(rows):
        try:
            lat = float(row.get("lat"))
            lon = float(row.get("lon"))
        except (TypeError, ValueError):
            continue

        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue

        iri = row.get("s") or ""
        canonical_match = CANONICAL_ENTITY_IRI.fullmatch(iri)
        label = row.get("label") or service_short_iri(iri) or f"Entity {index + 1}"
        type_iri = row.get("type") or ""
        type_value = service_short_iri(type_iri) or "Entity"
        category, category_label = _category(
            label,
            type_value,
            "graphdb",
        )

        features.append(
            {
                "id": f"kg:{iri}",
                "iri": iri,
                "label": label,
                "type": type_value,
                "category": category,
                "category_label": category_label,
                "lat": lat,
                "lon": lon,
                "source": "GraphDB",
                "source_kind": "graphdb",
                "canonical_entity_id": canonical_match.group(1) if canonical_match else None,
                "geometry_type": "Point",
                "geometry_role": (
                    "REPRESENTATIVE_POINT"
                    if category in {"river", "lake", "reservoir"}
                    else "OBSERVATION_LOCATION"
                ),
                "dataset": GRAPH_SEMANTIC,
                "dataset_label": "Semantic Knowledge Graph",
                "properties": [
                    {"key": "iri", "label": "IRI", "value": iri},
                    {"key": "type", "label": "Тип", "value": type_value},
                    {"key": "latitude", "label": "Широта", "value": lat},
                    {"key": "longitude", "label": "Долгота", "value": lon},
                ],
            }
        )

    return features


def spatial_map_features(limit: int = 1000) -> list[dict[str, Any]]:
    """Expose reviewed physical geometries even before their KG projection."""
    if not SPATIAL_STORE.is_dir() or not ENTITY_REGISTRY.is_file():
        return []
    entities = _canonical_entities()
    features = []
    seen = set()
    for path in sorted(SPATIAL_STORE.glob("spatial-*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            if (document.get("geometry_role") != "PHYSICAL_GEOMETRY"
                    or document.get("validation_status") != "VALIDATED"):
                continue
            iri = document["canonical_entity_iri"]
            entity_id = CANONICAL_ENTITY_IRI.fullmatch(iri).group(1)
            if entity_id in seen or entity_id not in entities:
                continue
            geometry = shape(document["geometry"])
            point = geometry.representative_point()
            entity = entities[entity_id]
            metadata = entity.get("metadata") or {}
            # Reference-only and explicitly out-of-scope identities remain
            # available to research/GIS audits, but are not application-map
            # objects. Publishing them here inflated basin map counters.
            if (metadata.get("reference_layer_only")
                    or metadata.get("human_graph_hidden")
                    or metadata.get("scope_status") == "OUT_OF_SCOPE"):
                continue
            kind = str(document["entity_type"]).casefold()
            category, category_label = _category(entity["canonical_name"], kind, "spatial_registry")
        except (KeyError, TypeError, ValueError):
            continue
        seen.add(entity_id)
        features.append({
            "id": f"spatial:{entity_id}", "iri": iri,
            "label": entity["canonical_name"], "aliases": entity.get("aliases", []),
            "type": kind.capitalize(), "category": category, "category_label": category_label,
            "lat": point.y, "lon": point.x,
            "source": document.get("source_dataset") or "Validated spatial registry",
            "source_kind": "spatial_registry", "canonical_entity_id": entity_id,
            "geometry_type": document.get("geometry_type"),
            "geometry_role": "PHYSICAL_GEOMETRY",
            "geometry": document.get("geometry"),
            "dataset": "spatial_representations", "dataset_label": "Validated physical geometries",
            "properties": [
                {"key": "spatial_id", "label": "Spatial ID", "value": document.get("spatial_id")},
                {"key": "source_feature_id", "label": "Source feature", "value": document.get("source_feature_id")},
                {"key": "geometry_role", "label": "Geometry role", "value": "PHYSICAL_GEOMETRY"},
            ],
        })
        if len(features) >= limit:
            break
    return features


def graph_network_links(
    application_features: list[dict[str, Any]], limit: int = 2000,
) -> dict[str, Any]:
    """Project asserted evidence relations onto existing application geometry."""
    return project_evidence_relations(
        application_features,
        sparql=service_sparql,
        semantic_graph=GRAPH_SEMANTIC,
        engine_factory=service_engine,
        limit=limit,
    )


_MAP_FEATURES_LOCK = threading.Lock()
_MAP_FEATURES_CACHE: dict[tuple[int, bool], tuple[float, dict[str, Any]]] = {}
_MAP_FEATURES_TTL_SECONDS = 300.0


def map_features(limit: int = 7000, *, include_relations: bool = True) -> dict[str, Any]:
    limit = max(1, min(limit, 10000))
    cache_key = (limit, bool(include_relations))
    now = time.monotonic()
    with _MAP_FEATURES_LOCK:
        hit = _MAP_FEATURES_CACHE.get(cache_key)
        if hit and (now - hit[0]) < _MAP_FEATURES_TTL_SECONDS:
            return hit[1]

    source_errors: dict[str, str] = {}
    try:
        dwh_features = dwh_map_features(limit)
    except Exception as exc:
        dwh_features = []
        source_errors["dwh"] = str(exc)
    try:
        dwh_features.extend(meteorology_map_features(service_engine, limit))
    except Exception:
        source_errors["meteorology_dwh"] = "METEOROLOGICAL_STATIONS_UNAVAILABLE"
    try:
        publication_features = publication_map_features(limit)
    except Exception as exc:
        publication_features = []
        source_errors["hydropower_publication"] = str(exc)
    try:
        station_publication_features = publication_station_features(limit)
    except Exception as exc:
        station_publication_features = []
        source_errors["hydropost_publication"] = str(exc)
    publication_features = [*publication_features, *station_publication_features]

    merged = list(dwh_features)
    for item in publication_features:
        duplicate_index = next((
            index for index, candidate in enumerate(merged)
            if _same_published_facility(candidate, item)
        ), None)
        if duplicate_index is None:
            merged.append(item)
        else:
            merged[duplicate_index] = _merge_application_and_publication_feature(
                merged[duplicate_index], item,
            )

    remaining = max(0, limit - len(merged))

    graph_features: list[dict[str, Any]] = []
    spatial_features = spatial_map_features(limit)
    relation_projection: dict[str, Any] = {
        "links": [], "inventory": [], "coverage": {}, "blockers": {},
    }
    graph_error = None

    try:
        if remaining:
            graph_features = graph_map_features(remaining)
    except Exception as exc:
        graph_error = str(exc)

    for item in graph_features:
        signature = (
            item["label"].casefold(),
            round(item["lat"] * 100000),
            round(item["lon"] * 100000),
        )
        duplicate_index = next((
            index
            for index, candidate in enumerate(merged)
            if candidate.get("source_kind") in {"dwh", "publication"}
            and (
                (
                    item.get("canonical_entity_id")
                    and candidate.get("canonical_entity_id") == item.get("canonical_entity_id")
                )
                or (
                    candidate["label"].casefold(),
                    round(candidate["lat"] * 100000),
                    round(candidate["lon"] * 100000),
                ) == signature
            )
        ), None)
        if duplicate_index is not None:
            merged[duplicate_index] = _merge_dwh_and_graph_feature(
                merged[duplicate_index], item
            )
            continue
        merged.append(item)

    represented_iris = {item.get("iri") for item in merged if item.get("iri")}
    entities = _canonical_entities()
    for item in spatial_features:
        if item["iri"] in represented_iris:
            exact_index = next(
                (
                    index for index, candidate in enumerate(merged)
                    if candidate.get("iri") == item["iri"]
                    and candidate.get("source_kind") == "graphdb"
                ),
                None,
            )
            if exact_index is not None:
                merged[exact_index] = _merge_graph_and_spatial_feature(
                    merged[exact_index], item
                )
            continue
        duplicate_index = next(
            (
                index
                for index, candidate in enumerate(merged)
                if _same_canonical_object(candidate, item, entities)
            ),
            None,
        )
        if duplicate_index is not None:
            graph_iri = merged[duplicate_index].get("iri")
            merged[duplicate_index] = _merge_graph_and_spatial_feature(
                merged[duplicate_index], item
            )
            represented_iris.add(item["iri"])
            if graph_iri:
                represented_iris.add(graph_iri)
            continue
        merged.append(item)
        represented_iris.add(item["iri"])

    # Hide unnamed water objects only in this presentation; retain source/graph rows.
    merged = [item for item in merged if item.get("category") not in
        {"river", "river_point", "lake", "reservoir", "waterbody"}
        or national_hydro_service.has_source_water_name(item.get("label"),
            (item.get("id"), item.get("iri"), item.get("canonical_entity_id")))]

    # A KG latitude/longitude for a river is a label/identity anchor, not its
    # physical course. Keep it visible, but never count or style it as a line.
    for item in merged:
        if item.get("category") == "river" and not (
            item.get("geometry_role") == "PHYSICAL_GEOMETRY"
            and item.get("geometry_type") in {"LineString", "MultiLineString"}
        ):
            item["category"] = "river_point"
            item["category_label"] = "River representative point"
            item["geometry_role"] = "REPRESENTATIVE_POINT"

    if include_relations:
        try:
            relation_projection = graph_network_links(merged)
        except Exception as exc:
            graph_error = "; ".join(filter(None, [graph_error, str(exc)]))

    counts: dict[str, int] = {}
    for item in merged:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    result = {
        "features": merged,
        "count": len(merged),
        "categories": counts,
        "dwh_count": len(dwh_features),
        "publication_count": len(publication_features),
        "graph_count": len(graph_features),
        "spatial_count": len(spatial_features),
        "network_links": relation_projection["links"],
        "network_link_count": len(relation_projection["links"]),
        "evidence_relation_inventory": relation_projection["inventory"],
        "evidence_relation_coverage": relation_projection["coverage"],
        "evidence_relation_blockers": relation_projection["blockers"],
        "graph_error": graph_error,
        "source_errors": source_errors,
    }
    if merged:
        with _MAP_FEATURES_LOCK:
            _MAP_FEATURES_CACHE[cache_key] = (time.monotonic(), result)
    return result


# V2 contracts retain individual source reaches for hit-testing. The legacy
# map response above remains available while the frontend migrates layer by
# layer instead of silently changing its established shape.
map_catalog = national_hydro_service.map_catalog
viewport_hydro_features = national_hydro_service.map_features
river_at_point = national_hydro_service.river_at_point
