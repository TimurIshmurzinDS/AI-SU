from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import text
from shapely.geometry import shape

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
        "source": "GraphDB + validated spatial registry",
        "dataset": f"{GRAPH_SEMANTIC} + spatial_representations",
        "dataset_label": "Semantic Knowledge Graph + validated physical geometry",
        "properties": properties,
        "linked_graph_iri": graph_feature.get("iri"),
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
        "source": "PostgreSQL DWH + GraphDB",
        "dataset": f"{dwh_feature.get('dataset')} + {GRAPH_SEMANTIC}",
        "dataset_label": "DWH record + canonical Semantic Knowledge Graph entity",
        "properties": properties,
        # The basin DWH carries the reviewed application coordinate and
        # dataset category; GraphDB contributes identity and semantics.
        "lat": dwh_feature.get("lat"),
        "lon": dwh_feature.get("lon"),
        "category": dwh_feature.get("category"),
        "category_label": dwh_feature.get("category_label"),
        "canonical_entity_id": dwh_feature.get("canonical_entity_id") or graph_feature.get("canonical_entity_id"),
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


def graph_network_links(limit: int = 2000) -> list[dict[str, Any]]:
    """Return asserted HPP/grid links with coordinates at both endpoints."""
    rows = service_sparql(
        f"""
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX geo: <http://www.w3.org/2003/01/geo/wgs84_pos#>
        PREFIX ae: <https://aiforenergy.kz/ontology/>

        SELECT ?source ?target ?predicate
               (SAMPLE(?sourceLabelValue) AS ?sourceLabel)
               (SAMPLE(?targetLabelValue) AS ?targetLabel)
               ?sourceLat ?sourceLon ?targetLat ?targetLon
        WHERE {{
          GRAPH <{GRAPH_SEMANTIC}> {{
            VALUES ?predicate {{ ae:feeds ae:connectedTo ae:locatedOn ae:usesReservoir }}
            ?source ?predicate ?target ;
                    geo:lat ?sourceLat ;
                    geo:long ?sourceLon .
            ?target geo:lat ?targetLat ;
                    geo:long ?targetLon .
            FILTER(
              ?predicate IN (ae:feeds, ae:connectedTo) ||
              EXISTS {{ ?source rdf:type ae:HydropowerPlant }}
            )
            OPTIONAL {{ ?source rdfs:label ?sourceLabelValue . }}
            OPTIONAL {{ ?target rdfs:label ?targetLabelValue . }}
          }}
        }}
        GROUP BY ?source ?target ?predicate
                 ?sourceLat ?sourceLon ?targetLat ?targetLon
        LIMIT {max(1, min(limit, 5000))}
        """
    )
    links: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        try:
            source_lat = float(row.get("sourceLat"))
            source_lon = float(row.get("sourceLon"))
            target_lat = float(row.get("targetLat"))
            target_lon = float(row.get("targetLon"))
        except (TypeError, ValueError):
            continue
        if not (
            -90 <= source_lat <= 90 and -180 <= source_lon <= 180
            and -90 <= target_lat <= 90 and -180 <= target_lon <= 180
        ):
            continue
        source = row.get("source") or ""
        target = row.get("target") or ""
        predicate = row.get("predicate") or ""
        links.append({
            "id": f"network:{index}:{source}:{target}",
            "source_iri": source,
            "target_iri": target,
            "source_label": row.get("sourceLabel") or service_short_iri(source),
            "target_label": row.get("targetLabel") or service_short_iri(target),
            "predicate": service_short_iri(predicate),
            "source_lat": source_lat,
            "source_lon": source_lon,
            "target_lat": target_lat,
            "target_lon": target_lon,
            "provenance": "GraphDB asserted semantic relation",
            "geometry_semantics": "SEMANTIC_RELATION",
            "not_physical_infrastructure": True,
        })
    return links


def map_features(limit: int = 7000) -> dict[str, Any]:
    limit = max(1, min(limit, 10000))

    dwh_features = dwh_map_features(limit)
    remaining = max(0, limit - len(dwh_features))

    graph_features: list[dict[str, Any]] = []
    spatial_features = spatial_map_features(limit)
    network_links: list[dict[str, Any]] = []
    graph_error = None

    try:
        if remaining:
            graph_features = graph_map_features(remaining)
        network_links = graph_network_links()
    except Exception as exc:
        graph_error = str(exc)

    merged = list(dwh_features)

    for item in graph_features:
        signature = (
            item["label"].casefold(),
            round(item["lat"] * 100000),
            round(item["lon"] * 100000),
        )
        duplicate_index = next((
            index
            for index, candidate in enumerate(merged)
            if candidate.get("source_kind") == "dwh"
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

    counts: dict[str, int] = {}
    for item in merged:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    return {
        "features": merged,
        "count": len(merged),
        "categories": counts,
        "dwh_count": len(dwh_features),
        "graph_count": len(graph_features),
        "spatial_count": len(spatial_features),
        "network_links": network_links,
        "network_link_count": len(network_links),
        "graph_error": graph_error,
    }
