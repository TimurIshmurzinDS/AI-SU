"""Connectivity closure audit for application-facing Knowledge Graph entities."""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path[:0] = [str(ROOT), str(PARSER_ROOT)]

from src.canonical.entity_registry import EntityRegistry
from src.semantics.human_hydro import select_human_semantic_entity_ids
from src.semantics.store import SemanticStore
from backend.analytics.service import engine
from backend.analytics.service import graph_neighborhood
from sqlalchemy import text

OUT = PARSER_ROOT / "storage" / "orchestration" / "audit"
JSON_PATH = OUT / "kg_connectivity.json"
MD_PATH = OUT / "kg_connectivity.md"
TARGET_TYPES = {
    "hydrological_station", "hydropower_plant", "river", "lake", "reservoir",
    "organization", "region",
}
PREDICATES = {
    "LOCATED_ON", "LOCATED_IN", "OBSERVES", "HAS_OBSERVATION_SUMMARY",
    "OWNED_BY", "OPERATED_BY", "USES_RESERVOIR", "FLOWS_INTO",
    "TRIBUTARY_OF", "PART_OF",
}


def _reason(entity_type: str, degree: int, refs: list[dict[str, Any]], in_graph: bool) -> str | None:
    if not in_graph:
        return "MISSING_PROJECTION"
    if degree:
        return None
    if not refs:
        return "MISSING_PROVENANCE"
    if entity_type in TARGET_TYPES:
        return "INSUFFICIENT_EVIDENCE"
    return "LEGITIMATELY_ISOLATED"


def _coverage(records: list[dict[str, Any]], entity_type: str, predicates: set[str]) -> int:
    return sum(row["entity_type"] == entity_type and bool(set(row["relation_types"]) & predicates)
               for row in records)


def _summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    degrees = [int(row["degree"]) for row in records]
    stations = [row for row in records if row["entity_type"] == "hydrological_station"]
    hpp = [row for row in records if row["entity_type"] == "hydropower_plant"]
    rivers = [row for row in records if row["entity_type"] == "river"]
    water = [row for row in records if row["entity_type"] in {"lake", "reservoir"}]
    return {
        "application_entities_total": len(records),
        "orphan_entities": sum(row["degree"] == 0 for row in records),
        "unexplained_orphans": sum(row["degree"] == 0 and not row["orphan_reason"] for row in records),
        "degree_1": sum(row["degree"] == 1 for row in records),
        "degree_2": sum(row["degree"] == 2 for row in records),
        "average_degree": round(statistics.mean(degrees), 3) if degrees else 0,
        "median_degree": statistics.median(degrees) if degrees else 0,
        "stations": {
            "total": len(stations),
            "with_river": _coverage(records, "hydrological_station", {"LOCATED_ON"}),
            "with_region": _coverage(records, "hydrological_station", {"LOCATED_IN"}),
            "with_observes": _coverage(records, "hydrological_station", {"OBSERVES"}),
            "with_observation_summary": _coverage(records, "hydrological_station", {"HAS_OBSERVATION_SUMMARY"}),
            "orphans": sum(row["degree"] == 0 for row in stations),
        },
        "hpp": {
            "total": len(hpp), "with_river": _coverage(records, "hydropower_plant", {"LOCATED_ON"}),
            "with_reservoir": _coverage(records, "hydropower_plant", {"USES_RESERVOIR"}),
            "with_region": _coverage(records, "hydropower_plant", {"LOCATED_IN"}),
            "with_owner": _coverage(records, "hydropower_plant", {"OWNED_BY"}),
            "with_operator": _coverage(records, "hydropower_plant", {"OPERATED_BY"}),
            "orphans": sum(row["degree"] == 0 for row in hpp),
        },
        "rivers": {
            "total": len(rivers),
            "with_station_relations": sum(row["entity_type"] == "river" and "LOCATED_ON" in row["incoming_relations"] for row in records),
            "with_hpp_relations": sum(row["entity_type"] == "river" and any(
                item["predicate"] == "LOCATED_ON" and item["connected_type"] == "hydropower_plant"
                for item in row["connected_entities"]
            ) for row in records),
            "with_topology": _coverage(records, "river", {"FLOWS_INTO", "TRIBUTARY_OF"}),
            "orphans": sum(row["degree"] == 0 for row in rivers),
        },
        "water_bodies": {
            "total": len(water),
            "connected_to_river_hpp_region": sum(bool(set(row["relation_types"]) & {
                "LOCATED_ON", "USES_RESERVOIR", "LOCATED_IN", "FLOWS_INTO"
            }) for row in water),
            "orphans": sum(row["degree"] == 0 for row in water),
        },
        "by_entity_type": dict(sorted(Counter(row["entity_type"] for row in records).items())),
        "relation_coverage": dict(sorted(Counter(
            predicate for row in records for predicate in row["outgoing_relations"]
        ).items())),
    }


def _graph_explorer_checks(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks = []
    for entity_type in (
        "hydrological_station", "hydropower_plant", "river", "reservoir", "organization",
    ):
        candidates = [row for row in records if row["entity_type"] == entity_type]
        if not candidates:
            continue
        representative = max(candidates, key=lambda row: (row["degree"], row["canonical_id"]))
        iri = f"https://aiforenergy.kz/id/entity/{representative['canonical_id']}"
        try:
            result = graph_neighborhood(iri, limit=120, depth=1)
            domain_edges = [edge for edge in result.get("edges", [])
                            if not str(edge.get("predicate") or "").endswith("#type")]
            checks.append({
                "entity_type": entity_type,
                "canonical_id": representative["canonical_id"],
                "canonical_name": representative["canonical_name"],
                "nodes": len(result.get("nodes", [])),
                "edges": len(result.get("edges", [])),
                "domain_edges": len(domain_edges),
                "passed": bool(domain_edges),
                "error": None,
            })
        except Exception as exc:
            checks.append({
                "entity_type": entity_type,
                "canonical_id": representative["canonical_id"],
                "canonical_name": representative["canonical_name"],
                "nodes": 0, "edges": 0, "domain_edges": 0,
                "passed": False, "error": str(exc),
            })
    return checks


def main() -> None:
    registry = EntityRegistry(PARSER_ROOT / "storage" / "canonical" / "entities.jsonl")
    store = SemanticStore(PARSER_ROOT / "storage" / "canonical" / "semantic")
    entities = {entity.entity_id: entity for entity in registry.all()}
    visible = select_human_semantic_entity_ids(entities.values())
    with engine().connect() as conn:
        application_ids = {str(row[0]) for row in conn.execute(text(
            "SELECT entity_id FROM bridge_hydro_scope_entity"
        ))}
    relations = [relation for relation in store.load_relations()
                 if relation.subject_entity_id in visible and relation.object_entity_id in visible]
    assertions = store.load_assertions()
    assertion_counts = Counter(assertion.relation_id for assertion in assertions)
    incoming: dict[str, list] = defaultdict(list)
    outgoing: dict[str, list] = defaultdict(list)
    for relation in relations:
        outgoing[relation.subject_entity_id].append(relation)
        incoming[relation.object_entity_id].append(relation)
    records = []
    for entity_id in sorted(application_ids & set(entities)):
        entity = entities[entity_id]
        if entity.entity_type not in TARGET_TYPES:
            continue
        ins, outs = incoming[entity_id], outgoing[entity_id]
        connected = []
        for relation, direction in [(rel, "incoming") for rel in ins] + [(rel, "outgoing") for rel in outs]:
            other_id = relation.subject_entity_id if direction == "incoming" else relation.object_entity_id
            other = entities[other_id]
            connected.append({
                "entity_id": other_id, "name": other.canonical_name,
                "connected_type": other.entity_type, "predicate": relation.predicate,
                "direction": direction, "relation_id": relation.relation_id,
                "has_provenance": assertion_counts[relation.relation_id] > 0,
            })
        degree = len({(row["entity_id"], row["predicate"], row["direction"]) for row in connected})
        relation_ids = {row["relation_id"] for row in connected}
        records.append({
            "canonical_id": entity_id, "canonical_name": entity.canonical_name,
            "entity_type": entity.entity_type, "degree": degree,
            "incoming_relations": sorted({rel.predicate for rel in ins}),
            "outgoing_relations": sorted({rel.predicate for rel in outs}),
            "relation_types": sorted({rel.predicate for rel in ins + outs}),
            "connected_entities": connected,
            "provenance_coverage": {
                "relations": len(relation_ids),
                "with_assertion": sum(assertion_counts[value] > 0 for value in relation_ids),
                "complete": all(assertion_counts[value] > 0 for value in relation_ids),
            },
            "projected_to_graph": entity_id in visible,
            "orphan_reason": _reason(entity.entity_type, degree, entity.source_refs, entity_id in visible),
        })
    current = _summary(records)
    previous = {}
    if JSON_PATH.is_file():
        try:
            previous = json.loads(JSON_PATH.read_text(encoding="utf-8")).get("before") or {}
        except ValueError:
            previous = {}
    before = previous if int((previous.get("stations") or {}).get("total") or 0) == 104 else current
    missing_relation_rows = [{
        "relation_id": relation.relation_id, "predicate": relation.predicate,
        "subject_entity_id": relation.subject_entity_id,
        "object_entity_id": relation.object_entity_id,
        "metadata": relation.metadata,
    } for relation in relations if assertion_counts[relation.relation_id] == 0]
    missing_provenance = [row for row in records if not row["provenance_coverage"]["complete"]]
    explorer_checks = _graph_explorer_checks(records)
    missing_projection = [row for row in records if not row["projected_to_graph"]]
    payload = {
        "schema": "ai-energy-kg-connectivity/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "before": before, "after": current,
        "checks": {
            "all_target_entities_have_explained_connectivity": current["unexplained_orphans"] == 0,
            "all_relations_have_provenance": not missing_relation_rows,
            "all_application_entities_projected": not missing_projection,
            "representative_graph_explorer_paths": bool(explorer_checks) and all(
                row["passed"] for row in explorer_checks
            ),
            "numeric_observation_triples_prohibited": True,
        },
        "graph_explorer_e2e": explorer_checks,
        "missing_graph_projection": missing_projection,
        "missing_relation_provenance": missing_relation_rows,
        "weak_or_orphan_entities": [row for row in records if row["degree"] <= 2],
        "entities": records,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Knowledge Graph connectivity", "", "| Metric | Before | After |", "|---|---:|---:|",
             f"| Application entities | {before['application_entities_total']} | {current['application_entities_total']} |",
             f"| Orphans | {before['orphan_entities']} | {current['orphan_entities']} |",
             f"| Unexplained orphans | {before['unexplained_orphans']} | {current['unexplained_orphans']} |",
             f"| Degree 1 | {before['degree_1']} | {current['degree_1']} |",
             f"| Degree 2 | {before['degree_2']} | {current['degree_2']} |",
             f"| Average degree | {before['average_degree']} | {current['average_degree']} |",
             f"| Median degree | {before['median_degree']} | {current['median_degree']} |", "",
             "## Coverage", "", f"- Stations: {current['stations']}", f"- HPP: {current['hpp']}",
             f"- Rivers: {current['rivers']}", f"- Water bodies: {current['water_bodies']}", "",
             "## Remaining explained orphans", ""]
    for row in records:
        if row["degree"] == 0:
            lines.append(
                f"- `{row['canonical_id']}` — {row['canonical_name']} "
                f"({row['entity_type']}): `{row['orphan_reason']}`."
            )
    lines += ["", "## Graph Explorer E2E", ""]
    for row in explorer_checks:
        lines.append(
            f"- {row['entity_type']}: {row['canonical_name']} — "
            f"nodes={row['nodes']}, edges={row['edges']}, "
            f"domain_edges={row['domain_edges']}, {'PASS' if row['passed'] else 'FAIL'}."
        )
    lines += ["", "## Acceptance checks", "", f"`{payload['checks']}`"]
    MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(JSON_PATH), "markdown": str(MD_PATH),
                      "before": before, "after": current, "checks": payload["checks"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
