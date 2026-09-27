"""Project evidence-backed DWH observation groups into canonical KG relations."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path[:0] = [str(PARSER_ROOT), str(ROOT)]

from backend.analytics.service import engine
from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import CanonicalAssertion, CanonicalRelation
from src.semantics.ids import assertion_id, relation_id
from src.semantics.store import SemanticStore


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    registry = EntityRegistry(PARSER_ROOT / "storage/canonical/entities.jsonl")
    store = SemanticStore(PARSER_ROOT / "storage/canonical/semantic")
    entities = {entity.entity_id: entity for entity in registry.all()}
    relations = {relation.relation_id: relation for relation in store.load_relations()}
    assertions = {assertion.assertion_id: assertion for assertion in store.load_assertions()}

    observes_popularity = Counter(
        relation.object_entity_id for relation in relations.values()
        if relation.status == "ACTIVE" and relation.predicate == "OBSERVES"
    )
    parameters: dict[str, list] = {}
    summaries: dict[tuple[str, str], object] = {}
    for entity in entities.values():
        metadata = entity.metadata or {}
        if entity.entity_type == "parameter" and metadata.get("parameter_code"):
            parameters.setdefault(str(metadata["parameter_code"]), []).append(entity)
        if entity.entity_type == "observation_summary":
            key = (str(metadata.get("summary_for_entity_id") or ""),
                   str(metadata.get("parameter_code") or ""))
            if all(key):
                summaries[key] = entity

    with engine().connect() as connection:
        groups = list(connection.execute(text("""
            SELECT f.entity_id, e.canonical_name, f.parameter_id, p.parameter_name,
                   COALESCE(NULLIF(f.domain,''), p.domain) AS domain,
                   COUNT(*) AS fact_count, MIN(f.observation_date) AS first_date,
                   MAX(f.observation_date) AS last_date, MIN(NULLIF(f.unit,'')) AS unit,
                   MIN(fp.asset_id) AS asset_id, MIN(s.source_name) AS source_name
            FROM fact_observation f
            JOIN bridge_hydro_scope_entity b ON b.entity_id=f.entity_id
            JOIN dim_entity e ON e.entity_id=f.entity_id
            JOIN dim_parameter p ON p.parameter_id=f.parameter_id
            LEFT JOIN fact_provenance fp ON fp.canonical_fact_id=f.canonical_fact_id
            LEFT JOIN dim_document d ON d.asset_id=fp.asset_id
            LEFT JOIN dim_source s ON s.source_id=d.source_id
            WHERE e.entity_type='hydrological_station'
            GROUP BY f.entity_id,e.canonical_name,f.parameter_id,p.parameter_name,
                     COALESCE(NULLIF(f.domain,''), p.domain)
            ORDER BY f.entity_id,p.parameter_name
        """)))

    created_entities = 0
    created_relations = Counter()
    created_assertions = 0
    for row in groups:
        code = str(row.parameter_name)
        candidates = parameters.get(code, [])
        parameter = max(candidates, key=lambda item: (
            observes_popularity[item.entity_id], item.entity_id
        )) if candidates else None
        asset_id = str(row.asset_id or f"dwh-observation-group:{row.entity_id}:{row.parameter_id}")
        source_name = str(row.source_name or "postgres-dwh")
        if parameter is None:
            parameter, created = registry.get_or_create(
                raw_name=code.replace("_", " "), identity_name=code.replace("_", " "),
                entity_type="parameter", region=None, asset_id=asset_id,
                source_name=source_name, evidence_ids=[f"dwh-parameter:{row.parameter_id}"],
                metadata_updates={"semantic_origin": "dwh_observation_evidence",
                                  "parameter_code": code, "domain": str(row.domain)},
            )
            entities[parameter.entity_id] = parameter
            parameters.setdefault(code, []).append(parameter)
            created_entities += int(created)

        summary_key = (str(row.entity_id), code)
        summary = summaries.get(summary_key)
        if summary is None:
            summary_name = f"{parameter.canonical_name} — {row.canonical_name}"
            summary, created = registry.get_or_create(
                raw_name=summary_name, identity_name=summary_name,
                entity_type="observation_summary", region=None, asset_id=asset_id,
                source_name=source_name,
                evidence_ids=[f"dwh-observation-group:{row.entity_id}:{row.parameter_id}"],
                metadata_updates={
                    "semantic_origin": "dwh_observation_evidence",
                    "summary_for_entity_id": str(row.entity_id), "domain": str(row.domain),
                    "parameter_code": code, "unit": str(row.unit or ""),
                    "observation_count": int(row.fact_count),
                    "first_observation_date": str(row.first_date or "") or None,
                    "last_observation_date": str(row.last_date or "") or None,
                },
            )
            entities[summary.entity_id] = summary
            summaries[summary_key] = summary
            created_entities += int(created)

        triples = (
            (str(row.entity_id), "OBSERVES", parameter.entity_id),
            (str(row.entity_id), "HAS_OBSERVATION_SUMMARY", summary.entity_id),
            (summary.entity_id, "FOR_PARAMETER", parameter.entity_id),
        )
        for subject, predicate, target in triples:
            rid = relation_id(subject_entity_id=subject, predicate=predicate,
                              object_entity_id=target)
            if rid not in relations:
                relations[rid] = CanonicalRelation(
                    relation_id=rid, subject_entity_id=subject, predicate=predicate,
                    object_entity_id=target, status="ACTIVE", metadata={
                        "source_backed": True, "semantic_origin": "dwh_observation_evidence",
                        "parameter_id": str(row.parameter_id),
                        "observation_count": int(row.fact_count),
                        "first_observation_date": str(row.first_date or "") or None,
                        "last_observation_date": str(row.last_date or "") or None,
                    },
                )
                created_relations[predicate] += 1
            aid = assertion_id(relation_id_value=rid, asset_id=asset_id,
                               source_name=source_name)
            if aid not in assertions:
                assertions[aid] = CanonicalAssertion(
                    assertion_id=aid, relation_id=rid, asset_id=asset_id,
                    source_name=source_name,
                    evidence_ids=[f"dwh-observation-group:{row.entity_id}:{row.parameter_id}"],
                    confidence=1.0,
                    extraction_method="deterministic_dwh_observation_group_projection",
                    source_text=(f"{row.canonical_name} {predicate} "
                                 f"{entities[target].canonical_name}"),
                    metadata={"fact_count": int(row.fact_count),
                              "parameter_id": str(row.parameter_id)},
                )
                created_assertions += 1

    if args.apply:
        registry.save()
        store.save(relations=list(relations.values()), assertions=list(assertions.values()), stats={
            "operation": "dwh_observation_evidence_projection",
            "groups": len(groups), "created_entities": created_entities,
            "created_relations": dict(created_relations),
            "created_assertions": created_assertions,
        })
    print(json.dumps({
        "apply": args.apply, "observation_groups": len(groups),
        "created_entities": created_entities,
        "created_relations": dict(created_relations),
        "created_assertions": created_assertions,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
