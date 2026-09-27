"""Connected-component and GraphDB→backend→frontend consistency audit."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.analytics.service import GRAPH_SEMANTIC, engine, graph_explorer, sparql

IRI_PREFIX = "https://aiforenergy.kz/id/entity/"
STRUCTURAL = {
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#type",
    "http://www.w3.org/2000/01/rdf-schema#subClassOf",
    "http://www.w3.org/2000/01/rdf-schema#label",
    "http://www.w3.org/2000/01/rdf-schema#domain",
    "http://www.w3.org/2000/01/rdf-schema#range",
}
PREDICATE_NAMES = {
    "locatedOn": "LOCATED_ON", "locatedIn": "LOCATED_IN", "observes": "OBSERVES",
    "hasObservationSummary": "HAS_OBSERVATION_SUMMARY", "ownedBy": "OWNED_BY",
    "operatedBy": "OPERATED_BY", "usesReservoir": "USES_RESERVOIR",
    "tributaryOf": "TRIBUTARY_OF", "flowsInto": "FLOWS_INTO",
    "partOf": "PART_OF", "registeredTo": "REGISTERED_TO", "locatedAt": "LOCATED_AT",
    "forParameter": "FOR_PARAMETER",
    "drainsTo": "DRAINS_TO",
}
PREDICATE_IRIS = {name: f"https://aiforenergy.kz/ontology/{local}"
                  for local, name in PREDICATE_NAMES.items()}
EXPECTED = {
    "hydrological_station": {
        "located_on_river": {"LOCATED_ON"}, "located_in_region": {"LOCATED_IN"},
        "observes_parameter": {"OBSERVES"},
        "has_observation_summary": {"HAS_OBSERVATION_SUMMARY"},
        "basin_relation": {"PART_OF"},
    },
    "hydropower_plant": {
        "located_on_river": {"LOCATED_ON"}, "uses_reservoir": {"USES_RESERVOIR"},
        "located_in_region": {"LOCATED_IN"}, "owned_by": {"OWNED_BY"},
        "operated_by": {"OPERATED_BY"},
    },
    "river": {
        "station_on_river": {"LOCATED_ON"}, "hpp_on_river": {"LOCATED_ON"},
        "tributary_of": {"TRIBUTARY_OF"}, "flows_into": {"FLOWS_INTO"},
        "region_or_basin": {"LOCATED_IN", "PART_OF"},
    },
    "lake": {
        "river_relation": {"FLOWS_INTO", "TRIBUTARY_OF"},
        "hpp_relation": {"USES_RESERVOIR", "LOCATED_ON"},
        "region_relation": {"LOCATED_IN"}, "spatial_or_eo_relation": {"HAS_SPATIAL", "HAS_EO"},
    },
    "reservoir": {
        "river_relation": {"FLOWS_INTO", "TRIBUTARY_OF"},
        "hpp_relation": {"USES_RESERVOIR", "LOCATED_ON"},
        "region_relation": {"LOCATED_IN"}, "spatial_or_eo_relation": {"HAS_SPATIAL", "HAS_EO"},
    },
}

EXPECTED_NEIGHBOR_TYPES = {
    "hydrological_station": {
        "located_on_river": {"river"}, "located_in_region": {"region"},
        "observes_parameter": {"parameter"}, "has_observation_summary": {"observation_summary"},
        "basin_relation": {"basin"},
    },
    "hydropower_plant": {
        "located_on_river": {"river"}, "uses_reservoir": {"reservoir"},
        "located_in_region": {"region"}, "owned_by": {"organization"},
        "operated_by": {"organization"},
    },
    "river": {
        "station_on_river": {"hydrological_station"}, "hpp_on_river": {"hydropower_plant"},
        "tributary_of": {"river"}, "flows_into": {"river", "lake", "reservoir"},
        "region_or_basin": {"region", "basin"},
    },
    "lake": {
        "river_relation": {"river"}, "hpp_relation": {"hydropower_plant"},
        "region_relation": {"region"}, "spatial_or_eo_relation": {"spatial_representation", "earth_observation"},
    },
    "reservoir": {
        "river_relation": {"river"}, "hpp_relation": {"hydropower_plant"},
        "region_relation": {"region"}, "spatial_or_eo_relation": {"spatial_representation", "earth_observation"},
    },
}

BLOCKERS = {
    "hydrological_station": {
        "located_on_river": "WATER_OBJECT_CODE_WITHOUT_CANONICAL_RIVER_ENTITY",
        "located_in_region": "SOURCE_REGISTRY_HAS_NO_ADMIN_REGION",
        "observes_parameter": "NO_VALIDATED_DWH_OBSERVATION_PARAMETER",
        "has_observation_summary": "NO_VALIDATED_OBSERVATION_SUMMARY",
        "basin_relation": "BASIN_ENTITY_CLASS_NOT_MODELED",
    },
    "hydropower_plant": {
        "located_on_river": "NO_SOURCE_BACKED_CANONICAL_RIVER_RELATION",
        "uses_reservoir": "NO_SOURCE_BACKED_CANONICAL_RESERVOIR_RELATION",
        "located_in_region": "NO_SOURCE_BACKED_CANONICAL_REGION_RELATION",
        "owned_by": "NO_SOURCE_BACKED_OWNER_EVIDENCE",
        "operated_by": "NO_SOURCE_BACKED_OPERATOR_EVIDENCE",
    },
    "river": {
        "station_on_river": "NO_SOURCE_BACKED_STATION_RELATION",
        "hpp_on_river": "NO_SOURCE_BACKED_HPP_RELATION",
        "tributary_of": "NO_SOURCE_BACKED_TRIBUTARY_RELATION",
        "flows_into": "NO_SOURCE_BACKED_FLOW_DESTINATION",
        "region_or_basin": "NO_SOURCE_BACKED_REGION_OR_MODELED_BASIN_RELATION",
    },
    "lake": {
        "river_relation": "NO_SOURCE_BACKED_CANONICAL_RIVER_RELATION",
        "hpp_relation": "NO_SOURCE_BACKED_HPP_RELATION",
        "region_relation": "NO_SOURCE_BACKED_CANONICAL_REGION_RELATION",
        "spatial_or_eo_relation": "SPATIAL_EO_REPRESENTATION_NOT_MODELED_AS_KG_RELATION",
    },
    "reservoir": {
        "river_relation": "NO_SOURCE_BACKED_CANONICAL_RIVER_RELATION",
        "hpp_relation": "NO_SOURCE_BACKED_HPP_RELATION",
        "region_relation": "NO_SOURCE_BACKED_CANONICAL_REGION_RELATION",
        "spatial_or_eo_relation": "SPATIAL_EO_REPRESENTATION_NOT_MODELED_AS_KG_RELATION",
    },
}


def _predicate_name(iri: str) -> str:
    return PREDICATE_NAMES.get(iri.rsplit("/", 1)[-1].rsplit("#", 1)[-1], iri)


def _graphdb_domain_edges() -> set[tuple[str, str, str]]:
    rows = sparql(f"""
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
SELECT DISTINCT ?s ?p ?o WHERE {{ GRAPH <{GRAPH_SEMANTIC}> {{
  ?s ?p ?o .
  ?s rdf:type ?sType . ?o rdf:type ?oType .
  ?sType rdf:type owl:Class . ?oType rdf:type owl:Class .
  FILTER(isIRI(?s) && isIRI(?o))
  FILTER(?p NOT IN (rdf:type, rdfs:subClassOf, rdfs:label, rdfs:domain, rdfs:range))
}} }}
""")
    return {(str(row["s"]), str(row["p"]), str(row["o"])) for row in rows
            if row.get("s") and row.get("p") and row.get("o")}


def _components(nodes: set[str], edges: set[tuple[str, str, str]]) -> tuple[dict[str, str], dict[str, int]]:
    adjacent: dict[str, set[str]] = defaultdict(set)
    for source, _, target in edges:
        adjacent[source].add(target)
        adjacent[target].add(source)
        nodes.update((source, target))
    component_by_node: dict[str, str] = {}
    sizes: dict[str, int] = {}
    for start in sorted(nodes):
        if start in component_by_node:
            continue
        queue = deque([start])
        members: set[str] = set()
        while queue:
            node = queue.popleft()
            if node in members:
                continue
            members.add(node)
            queue.extend(adjacent[node] - members)
        component_id = "component-" + hashlib.sha256("\n".join(sorted(members)).encode()).hexdigest()[:12]
        sizes[component_id] = len(members)
        component_by_node.update({node: component_id for node in members})
    return component_by_node, sizes


def _bucket_metrics(records: list[dict[str, Any]], sizes: dict[str, int]) -> dict[str, Any]:
    component_app_sizes = Counter(row["component_id"] for row in records)
    giant_id, giant_app_size = component_app_sizes.most_common(1)[0] if component_app_sizes else (None, 0)
    return {
        "total_application_entities": len(records),
        "connected_components": len(component_app_sizes),
        "giant_component_id": giant_id,
        "giant_component_application_entities": giant_app_size,
        "giant_component_total_nodes": sizes.get(giant_id, 0),
        "giant_component_application_percent": round(100 * giant_app_size / len(records), 3) if records else 0,
        "singleton_components": sum(size == 1 for size in component_app_sizes.values()),
        "components_size_2": sum(size == 2 for size in component_app_sizes.values()),
        "components_size_3_5": sum(3 <= size <= 5 for size in component_app_sizes.values()),
        "degree_0": sum(row["degree"] == 0 for row in records),
        "degree_1": sum(row["degree"] == 1 for row in records),
        "degree_2": sum(row["degree"] == 2 for row in records),
        "outside_giant_component": len(records) - giant_app_size,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frontend-limit", type=int, default=250)
    parser.add_argument("--label", default="before")
    args = parser.parse_args()

    with engine().connect() as connection:
        application = {IRI_PREFIX + str(row.entity_id): {
            "canonical_id": str(row.entity_id), "canonical_name": str(row.canonical_name),
            "entity_type": str(row.entity_type), "dwh_metadata": row.metadata or {},
        } for row in connection.execute(text("""
            SELECT e.entity_id,e.canonical_name,e.entity_type,e.metadata
            FROM bridge_hydro_scope_entity b JOIN dim_entity e USING(entity_id)
        """))}
        observation_evidence = {str(row.entity_id): {
            "facts": int(row.facts), "parameters": int(row.parameters),
        } for row in connection.execute(text("""
            SELECT f.entity_id, COUNT(*) AS facts,
                   COUNT(DISTINCT f.parameter_id) AS parameters
            FROM fact_observation f
            JOIN bridge_hydro_scope_entity b ON b.entity_id=f.entity_id
            GROUP BY f.entity_id
        """))}

    canonical_types: dict[str, str] = {}
    canonical_entities: dict[str, dict[str, Any]] = {}
    canonical_path = ROOT / "AI-For-Energy-parser" / "storage" / "canonical" / "entities.jsonl"
    for line in canonical_path.open(encoding="utf-8"):
        entity = json.loads(line)
        iri = IRI_PREFIX + str(entity["entity_id"])
        canonical_types[iri] = str(entity.get("entity_type") or "unknown")
        canonical_entities[iri] = entity

    graphdb_edges = _graphdb_domain_edges()
    graph_nodes = set(application) | {node for edge in graphdb_edges for node in (edge[0], edge[2])}
    component_by_node, component_sizes = _components(graph_nodes, graphdb_edges)
    outgoing: dict[str, list[tuple[str, str]]] = defaultdict(list)
    incoming: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for source, predicate, target in graphdb_edges:
        outgoing[source].append((predicate, target))
        incoming[target].append((predicate, source))

    records = []
    for iri, identity in sorted(application.items()):
        out = outgoing[iri]
        inc = incoming[iri]
        relation_types = {_predicate_name(predicate) for predicate, _ in out + inc}
        expected = {}
        for name, predicates in EXPECTED.get(identity["entity_type"], {}).items():
            neighbor_types = EXPECTED_NEIGHBOR_TYPES[identity["entity_type"]][name]
            matching = [
                {"direction": direction, "predicate": _predicate_name(predicate),
                 "neighbor": other, "neighbor_type": canonical_types.get(other, "unknown")}
                for direction, relations in (("outgoing", out), ("incoming", inc))
                for predicate, other in relations
                if _predicate_name(predicate) in predicates
                and canonical_types.get(other, "unknown") in neighbor_types
            ]
            present = bool(matching)
            blocker = None if present else BLOCKERS[identity["entity_type"]][name]
            expected[name] = {"present": present, "blocker": blocker, "matches": matching}
        degree = len({other for _, other in out + inc})
        evidence = observation_evidence.get(identity["canonical_id"], {"facts": 0, "parameters": 0})
        records.append({
            **identity, "iri": iri, "component_id": component_by_node[iri],
            "component_size": component_sizes[component_by_node[iri]],
            "degree": degree, "in_degree": len({other for _, other in inc}),
            "out_degree": len({other for _, other in out}),
            "incoming_relation_types": sorted({_predicate_name(p) for p, _ in inc}),
            "outgoing_relation_types": sorted({_predicate_name(p) for p, _ in out}),
            "relation_types": sorted(relation_types), "expected_relations": expected,
            "dwh_observation_facts": evidence["facts"],
            "dwh_observation_parameters": evidence["parameters"],
            "canonical_metadata": canonical_entities.get(iri, {}).get("metadata") or {},
        })
    metrics = _bucket_metrics(records, component_sizes)
    component_app_sizes = Counter(row["component_id"] for row in records)
    for row in records:
        row["in_giant_component"] = row["component_id"] == metrics["giant_component_id"]
        row["component_application_size"] = component_app_sizes[row["component_id"]]

    backend = graph_explorer(args.frontend_limit)
    backend_edges = {(str(row["source"]), str(row["predicate"]), str(row["target"]))
                     for row in backend.get("edges", []) if row.get("kind") == "DOMAIN"}
    rendered_nodes = {str(row["id"]) for row in backend.get("nodes", [])
                      if row.get("kind") != "ONTOLOGY_CLASS"}
    rendered_edges = {edge for edge in backend_edges if edge[0] in rendered_nodes and edge[2] in rendered_nodes}

    candidates = sorted(records, key=lambda row: hashlib.sha256(row["iri"].encode()).hexdigest())[:30]
    sample = []
    for row in candidates:
        graphdb_incident = {edge for edge in graphdb_edges if row["iri"] in (edge[0], edge[2])}
        backend_incident = {edge for edge in backend_edges if row["iri"] in (edge[0], edge[2])}
        rendered_incident = {edge for edge in rendered_edges if row["iri"] in (edge[0], edge[2])}
        sample.append({
            "canonical_id": row["canonical_id"], "canonical_name": row["canonical_name"],
            "entity_type": row["entity_type"], "graphdb_neighbors": len(graphdb_incident),
            "backend_whole_graph_edges": len(backend_incident),
            "rendered_frontend_edges": len(rendered_incident),
            "graphdb_to_backend_complete": graphdb_incident <= backend_incident,
            "backend_to_frontend_complete": backend_incident <= rendered_incident,
            "missing_in_backend": [list(edge) for edge in sorted(graphdb_incident - backend_incident)],
            "missing_in_frontend": [list(edge) for edge in sorted(backend_incident - rendered_incident)],
        })

    coverage: dict[str, Any] = {}
    for entity_type in EXPECTED:
        typed = [row for row in records if row["entity_type"] == entity_type]
        names = EXPECTED[entity_type]
        coverage[entity_type] = {
            "total": len(typed),
            **{name: sum(row["expected_relations"][name]["present"] for row in typed) for name in names},
        }

    canonical_expected_edges: set[tuple[str, str, str]] = set()
    relations_path = ROOT / "AI-For-Energy-parser" / "storage" / "canonical" / "semantic" / "relations.jsonl"
    for line in relations_path.open(encoding="utf-8"):
        relation = json.loads(line)
        predicate = PREDICATE_IRIS.get(str(relation.get("predicate")))
        source = IRI_PREFIX + str(relation.get("subject_entity_id"))
        target = IRI_PREFIX + str(relation.get("object_entity_id"))
        if (relation.get("status") == "ACTIVE" and predicate
                and (source in application or target in application)
                and source in graph_nodes and target in graph_nodes):
            canonical_expected_edges.add((source, predicate, target))
    missing_canonical_edges = canonical_expected_edges - graphdb_edges
    station_observes_gaps = [
        {"canonical_id": row["canonical_id"], "canonical_name": row["canonical_name"],
         "dwh_observation_facts": row["dwh_observation_facts"],
         "dwh_observation_parameters": row["dwh_observation_parameters"]}
        for row in records
        if row["entity_type"] == "hydrological_station"
        and row["dwh_observation_facts"] > 0
        and not row["expected_relations"]["observes_parameter"]["present"]
    ]

    payload = {
        "schema": "ai-energy-kg-components/v1", "label": args.label,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metrics": metrics, "relation_coverage": coverage,
        "evidence_projection_checks": {
            "canonical_application_edges_expected_in_graphdb": len(canonical_expected_edges),
            "canonical_application_edges_missing_in_graphdb": len(missing_canonical_edges),
            "missing_canonical_edges": [list(edge) for edge in sorted(missing_canonical_edges)],
            "stations_with_dwh_facts_missing_observes": station_observes_gaps,
        },
        "graphdb": {"domain_edges": len(graphdb_edges), "nodes_in_component_audit": len(graph_nodes)},
        "whole_graph_pipeline": {
            "requested_limit": args.frontend_limit, "backend_nodes": len(backend.get("nodes", [])),
            "backend_domain_edges": len(backend_edges), "rendered_nodes": len(rendered_nodes),
            "rendered_domain_edges": len(rendered_edges),
            "graphdb_edges_missing_in_backend": len(graphdb_edges - backend_edges),
            "backend_edges_missing_in_frontend": len(backend_edges - rendered_edges),
            "sample_size": len(sample),
            "sample_graphdb_to_backend_complete": sum(row["graphdb_to_backend_complete"] for row in sample),
            "sample_backend_to_frontend_complete": sum(row["backend_to_frontend_complete"] for row in sample),
        },
        "sample_30_nodes": sample,
        "remaining_disconnected_entities": [row for row in records if not row["in_giant_component"]],
        "entities": records,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(args.output), "metrics": metrics,
                      "whole_graph_pipeline": payload["whole_graph_pipeline"],
                      "relation_coverage": coverage}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
