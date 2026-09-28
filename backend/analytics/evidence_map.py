"""Evidence-preserving semantic relation projection for the application map.

Relations are selected from asserted KG edges or the analytical DWH bridge.
Spatial operations only choose a rendering path after identity is established;
they never infer a relation from proximity.
"""
from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any, Callable, Iterable, Mapping

from shapely.geometry import LineString, MultiLineString, Point, mapping, shape
from shapely.ops import nearest_points, substring
from sqlalchemy import text


ENTITY_IRI = "https://aiforenergy.kz/id/entity/{}"
RELATION_TYPES = (
    "HPP_STATION",
    "HPP_RIVER",
    "HPP_RESERVOIR",
    "STATION_RIVER",
    "RIVER_TRIBUTARY",
    "RIVER_FLOWS_INTO",
)


def _entity_id(iri: str | None) -> str | None:
    prefix = ENTITY_IRI.format("")
    return iri[len(prefix):] if iri and iri.startswith(prefix) else None


def _point(feature: Mapping[str, Any] | None) -> Point | None:
    if not feature:
        return None
    try:
        point = Point(float(feature["lon"]), float(feature["lat"]))
    except (KeyError, TypeError, ValueError):
        return None
    return point if -180 <= point.x <= 180 and -90 <= point.y <= 90 else None


def _physical(feature: Mapping[str, Any] | None, allowed: set[str]):
    if not feature or feature.get("geometry_role") != "PHYSICAL_GEOMETRY":
        return None
    raw = feature.get("geometry")
    try:
        geometry = shape(raw)
    except (TypeError, ValueError):
        return None
    return geometry if geometry.geom_type in allowed and not geometry.is_empty else None


def _line_parts(geometry) -> list[LineString]:
    if isinstance(geometry, LineString):
        return [geometry]
    if isinstance(geometry, MultiLineString):
        return list(geometry.geoms)
    return []


def _best_line(geometry, points: Iterable[Point]) -> LineString | None:
    candidates = _line_parts(geometry)
    points = list(points)
    return min(candidates, key=lambda line: sum(line.distance(p) for p in points)) if candidates else None


def _connector(point: Point, target_geometry) -> tuple[dict[str, Any], Point]:
    anchor = nearest_points(point, target_geometry)[1]
    return mapping(LineString([point, anchor])), anchor


def _river_path(source: Point, target: Point, river_geometry) -> dict[str, Any] | None:
    line = _best_line(river_geometry, (source, target))
    if line is None:
        return None
    start_distance = line.project(source)
    end_distance = line.project(target)
    river_segment = substring(line, min(start_distance, end_distance), max(start_distance, end_distance))
    if river_segment.is_empty:
        return None
    if river_segment.geom_type == "Point":
        river_coordinates = [river_segment.coords[0]]
    else:
        river_coordinates = list(river_segment.coords)
    if start_distance > end_distance:
        river_coordinates.reverse()
    start_anchor = line.interpolate(start_distance)
    end_anchor = line.interpolate(end_distance)
    coordinates = [(source.x, source.y), (start_anchor.x, start_anchor.y)]
    coordinates.extend(river_coordinates)
    coordinates.extend([(end_anchor.x, end_anchor.y), (target.x, target.y)])
    compact = [coordinates[0]]
    for coordinate in coordinates[1:]:
        if coordinate != compact[-1]:
            compact.append(coordinate)
    return mapping(LineString(compact)) if len(compact) >= 2 else None


def _feature_index(features: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    result: dict[str, Mapping[str, Any]] = {}
    for feature in features:
        keys = [feature.get("canonical_entity_id"), _entity_id(feature.get("iri"))]
        for key in filter(None, keys):
            previous = result.get(str(key))
            if previous is None or (
                feature.get("geometry_role") == "PHYSICAL_GEOMETRY"
                and previous.get("geometry_role") != "PHYSICAL_GEOMETRY"
            ):
                result[str(key)] = feature
    return result


def _relation_id(relation_type: str, source_id: str, target_id: str) -> str:
    digest = hashlib.sha256(f"{relation_type}|{source_id}|{target_id}".encode()).hexdigest()[:20]
    return f"map-relation-{digest}"


def _kg_evidence(sparql: Callable[[str], list[dict[str, Any]]], semantic_graph: str) -> list[dict[str, Any]]:
    rows = sparql(f"""
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX ae: <https://aiforenergy.kz/ontology/>
        SELECT ?source ?target ?predicate
               (SAMPLE(?sourceTypeValue) AS ?sourceType)
               (SAMPLE(?targetTypeValue) AS ?targetType)
               (SAMPLE(?sourceLabelValue) AS ?sourceLabel)
               (SAMPLE(?targetLabelValue) AS ?targetLabel)
        WHERE {{
          GRAPH <{semantic_graph}> {{
            VALUES ?predicate {{ ae:locatedOn ae:usesReservoir ae:tributaryOf ae:flowsInto }}
            ?source ?predicate ?target ; rdf:type ?sourceTypeValue .
            ?target rdf:type ?targetTypeValue .
            OPTIONAL {{ ?source rdfs:label ?sourceLabelValue . }}
            OPTIONAL {{ ?target rdfs:label ?targetLabelValue . }}
          }}
        }}
        GROUP BY ?source ?target ?predicate
    """)
    evidence = []
    for row in rows:
        source_type = str(row.get("sourceType", "")).rsplit("/", 1)[-1]
        target_type = str(row.get("targetType", "")).rsplit("/", 1)[-1]
        predicate = str(row.get("predicate", "")).rsplit("/", 1)[-1]
        relation_type = None
        if predicate == "locatedOn" and source_type == "HydropowerPlant" and target_type == "River":
            relation_type = "HPP_RIVER"
        elif predicate == "locatedOn" and source_type == "HydrologicalStation" and target_type == "River":
            relation_type = "STATION_RIVER"
        elif predicate == "usesReservoir" and source_type == "HydropowerPlant" and target_type == "Reservoir":
            relation_type = "HPP_RESERVOIR"
        elif predicate == "tributaryOf" and source_type == "River" and target_type == "River":
            relation_type = "RIVER_TRIBUTARY"
        elif predicate == "flowsInto" and source_type == "River" and target_type in {"River", "Lake", "Reservoir"}:
            relation_type = "RIVER_FLOWS_INTO"
        source_id, target_id = _entity_id(row.get("source")), _entity_id(row.get("target"))
        if not relation_type or not source_id or not target_id:
            continue
        evidence.append({
            "relation_type": relation_type,
            "source_id": source_id,
            "target_id": target_id,
            "source_iri": row["source"],
            "target_iri": row["target"],
            "source_label": row.get("sourceLabel") or source_id,
            "target_label": row.get("targetLabel") or target_id,
            "predicate": predicate,
            "evidence_type": "DIRECT",
            "provenance": "GraphDB asserted canonical relation",
        })
    return evidence


def _hpp_station_evidence(engine_factory: Callable[[], Any]) -> list[dict[str, Any]]:
    statement = text("""
        SELECT b.link_id, b.hpp_entity_id, he.canonical_name AS hpp_name,
               b.station_entity_id, se.canonical_name AS station_name,
               b.river_entity_id, re.canonical_name AS river_name,
               b.station_role, b.derivation_method, b.evidence,
               MIN(o.observation_date) FILTER (WHERE o.observation_date >= DATE '2024-01-01') AS period_start,
               MAX(o.observation_date) AS period_end,
               ARRAY_REMOVE(ARRAY_AGG(DISTINCT p.parameter_name), NULL) AS parameters
        FROM bridge_hpp_hydrology_station b
        JOIN dim_entity he ON he.entity_id=b.hpp_entity_id
        JOIN dim_entity se ON se.entity_id=b.station_entity_id
        JOIN dim_entity re ON re.entity_id=b.river_entity_id
        LEFT JOIN fact_observation o ON o.entity_id=b.station_entity_id
        LEFT JOIN dim_parameter p ON p.parameter_id=o.parameter_id
        GROUP BY b.link_id, b.hpp_entity_id, he.canonical_name,
                 b.station_entity_id, se.canonical_name, b.river_entity_id,
                 re.canonical_name, b.station_role, b.derivation_method, b.evidence
        ORDER BY he.canonical_name, se.canonical_name
    """)
    engine = engine_factory()
    try:
        with engine.connect() as connection:
            rows = [dict(row) for row in connection.execute(statement).mappings()]
    finally:
        engine.dispose()
    result = []
    for row in rows:
        hpp_id, station_id = row["hpp_entity_id"], row["station_entity_id"]
        result.append({
            "relation_type": "HPP_STATION",
            "relation_id": row["link_id"],
            "source_id": hpp_id,
            "target_id": station_id,
            "source_iri": ENTITY_IRI.format(hpp_id),
            "target_iri": ENTITY_IRI.format(station_id),
            "source_label": row["hpp_name"],
            "target_label": row["station_name"],
            "predicate": "analyticalHydrologyLink",
            "evidence_type": "COMPUTED",
            "provenance": row["evidence"],
            "shared_river_id": row["river_entity_id"],
            "shared_river_iri": ENTITY_IRI.format(row["river_entity_id"]),
            "shared_river": row["river_name"],
            "station_role": row["station_role"],
            "available_parameters": row["parameters"] or [],
            "temporal_start": row["period_start"].isoformat() if row["period_start"] else None,
            "temporal_end": row["period_end"].isoformat() if row["period_end"] else None,
            "derivation_method": row["derivation_method"],
        })
    return result


def _enrich_direct_provenance(
    evidence: list[dict[str, Any]], engine_factory: Callable[[], Any],
) -> None:
    """Attach immutable canonical relation IDs and source metadata to KG edges."""
    statement = text("""
        SELECT relation_id, subject_entity_id, predicate, object_entity_id, metadata
        FROM bridge_energy_relation
        WHERE relation_status='ACTIVE'
          AND predicate IN ('LOCATED_ON', 'USES_RESERVOIR', 'TRIBUTARY_OF', 'FLOWS_INTO')
    """)
    engine = engine_factory()
    try:
        with engine.connect() as connection:
            rows = [dict(row) for row in connection.execute(statement).mappings()]
    finally:
        engine.dispose()
    lookup = {
        (row["subject_entity_id"], row["predicate"], row["object_entity_id"]): row
        for row in rows
    }
    predicate_names = {
        "locatedOn": "LOCATED_ON", "usesReservoir": "USES_RESERVOIR",
        "tributaryOf": "TRIBUTARY_OF", "flowsInto": "FLOWS_INTO",
    }
    for relation in evidence:
        if relation.get("evidence_type") != "DIRECT":
            continue
        row = lookup.get((
            relation["source_id"], predicate_names.get(relation["predicate"]),
            relation["target_id"],
        ))
        if row:
            relation["relation_id"] = row["relation_id"]
            relation["provenance"] = {
                "canonical_relation_id": row["relation_id"],
                "source_metadata": row["metadata"],
                "projection": "GraphDB asserted canonical relation",
            }


def project_evidence_relations(
    features: list[dict[str, Any]], *, sparql: Callable[[str], list[dict[str, Any]]],
    semantic_graph: str, engine_factory: Callable[[], Any], limit: int = 2000,
) -> dict[str, Any]:
    """Return rendered links plus a complete eligible/blocked relation inventory."""
    index = _feature_index(features)
    evidence = _kg_evidence(sparql, semantic_graph)
    _enrich_direct_provenance(evidence, engine_factory)
    evidence += _hpp_station_evidence(engine_factory)
    inventory: list[dict[str, Any]] = []
    rendered: list[dict[str, Any]] = []
    for relation in evidence[:max(1, min(limit, 5000))]:
        source_feature = index.get(relation["source_id"])
        target_feature = index.get(relation["target_id"])
        source_point, target_point = _point(source_feature), _point(target_feature)
        relation_type = relation["relation_type"]
        geometry = None
        rendering_mode = None
        blocker = None

        if source_point is None or target_point is None:
            blocker = "SPATIAL_ENDPOINT_MISSING"
        elif relation_type in {"HPP_RIVER", "STATION_RIVER"}:
            river = _physical(target_feature, {"LineString", "MultiLineString"})
            if river is None:
                blocker = "VALIDATED_RIVER_PHYSICAL_GEOMETRY_MISSING"
            else:
                geometry, _ = _connector(source_point, river)
                rendering_mode = "NEAREST_POINT_ON_VALIDATED_RIVER_GEOMETRY"
        elif relation_type == "HPP_RESERVOIR":
            reservoir = _physical(target_feature, {"Polygon", "MultiPolygon"})
            if reservoir is None:
                blocker = "VALIDATED_RESERVOIR_POLYGON_MISSING"
            else:
                geometry, _ = _connector(source_point, reservoir.boundary)
                rendering_mode = "NEAREST_POINT_ON_VALIDATED_RESERVOIR_BOUNDARY"
        elif relation_type == "HPP_STATION":
            river_feature = index.get(relation.get("shared_river_id"))
            river = _physical(river_feature, {"LineString", "MultiLineString"})
            if river is not None:
                geometry = _river_path(source_point, target_point, river)
                rendering_mode = "ALIGNED_ALONG_VALIDATED_RIVER_GEOMETRY" if geometry else None
            if geometry is None:
                geometry = mapping(LineString([source_point, target_point]))
                rendering_mode = "DIRECT_SEMANTIC_CONNECTOR"
        elif relation_type in {"RIVER_TRIBUTARY", "RIVER_FLOWS_INTO"}:
            source_line = _physical(source_feature, {"LineString", "MultiLineString"})
            target_line = _physical(target_feature, {"LineString", "MultiLineString"})
            if source_line is None or target_line is None:
                blocker = "VALIDATED_RIVER_PHYSICAL_GEOMETRY_MISSING"
            else:
                parts = _line_parts(source_line) + _line_parts(target_line)
                geometry = mapping(MultiLineString([list(part.coords) for part in parts]))
                rendering_mode = "HIGHLIGHT_CONFIRMED_RIVER_GEOMETRIES"

        item = {
            **relation,
            "id": relation.get("relation_id") or _relation_id(
                relation_type, relation["source_id"], relation["target_id"]
            ),
            "source_lat": source_point.y if source_point else None,
            "source_lon": source_point.x if source_point else None,
            "target_lat": target_point.y if target_point else None,
            "target_lon": target_point.x if target_point else None,
            "geometry": geometry,
            "geometry_semantics": (
                "ANALYTICAL_RELATION_PATH" if relation_type == "HPP_STATION"
                else "SEMANTIC_RELATION"
            ),
            "rendering_mode": rendering_mode,
            "not_physical_infrastructure": True,
            "map_status": "RENDERED" if geometry else "RELATION_EXISTS_SPATIAL_RENDER_BLOCKED",
            "blocker": blocker,
        }
        inventory.append(item)
        if geometry:
            rendered.append(item)

    coverage: dict[str, dict[str, int]] = {}
    for relation_type in RELATION_TYPES:
        typed = [item for item in inventory if item["relation_type"] == relation_type]
        coverage[relation_type] = {
            "TOTAL_EVIDENCE_RELATIONS": len(typed),
            "BOTH_SPATIAL_ENDPOINTS": sum(
                item["source_lat"] is not None and item["target_lat"] is not None
                for item in typed
            ),
            "SPATIALLY_RENDERABLE": sum(item["map_status"] == "RENDERED" for item in typed),
            "RENDERED": sum(item["map_status"] == "RENDERED" for item in typed),
            "BLOCKED": sum(item["map_status"] != "RENDERED" for item in typed),
        }
    return {
        "links": rendered,
        "inventory": inventory,
        "coverage": coverage,
        "blockers": dict(Counter(item["blocker"] for item in inventory if item["blocker"])),
    }
