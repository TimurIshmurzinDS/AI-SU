"""Backfill deterministic provenance for already source-backed KG relations.

No relations are created here.  Only four known projection families are
eligible, and each assertion points either to the canonical DWH summary asset
or to the explicit source locator already attached to the canonical relation.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path[:0] = [str(PARSER_ROOT), str(ROOT)]

from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import CanonicalAssertion
from src.semantics.ids import assertion_id
from src.semantics.store import SemanticStore
from src.semantics.human_hydro import select_human_semantic_entity_ids


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    registry = EntityRegistry(PARSER_ROOT / "storage" / "canonical" / "entities.jsonl")
    store = SemanticStore(PARSER_ROOT / "storage" / "canonical" / "semantic")
    entities = {entity.entity_id: entity for entity in registry.all()}
    visible = select_human_semantic_entity_ids(entities.values())
    relations = store.load_relations()
    assertions = store.load_assertions()
    asserted = {assertion.relation_id for assertion in assertions}
    created: list[CanonicalAssertion] = []
    rejected: Counter[str] = Counter()
    for relation in relations:
        if relation.relation_id in asserted:
            continue
        if relation.subject_entity_id not in visible or relation.object_entity_id not in visible:
            continue
        metadata = relation.metadata or {}
        subject = entities.get(relation.subject_entity_id)
        object_entity = entities.get(relation.object_entity_id)
        if subject is None or object_entity is None:
            rejected["MISSING_ENTITY"] += 1
            continue
        asset_id = ""
        source_name = ""
        method = ""
        source_text = ""
        if relation.predicate in {"HAS_OBSERVATION_SUMMARY", "FOR_PARAMETER"}:
            summary = subject if subject.entity_type == "observation_summary" else object_entity
            if summary.entity_type != "observation_summary" or not summary.source_refs:
                rejected["SUMMARY_SOURCE_REF_MISSING"] += 1
                continue
            ref = summary.source_refs[0]
            asset_id = ref.asset_id
            source_name = ref.source_name or "canonical-facts"
            method = "deterministic_dwh_observation_summary_projection"
            source_text = f"{subject.canonical_name} {relation.predicate} {object_entity.canonical_name}"
        elif relation.predicate in {"LOCATED_IN", "OPERATED_BY"} and metadata.get("source_backed"):
            source_name = str(metadata.get("source_name") or "")
            source_sheet = str(metadata.get("source_sheet") or "")
            source_row = str(metadata.get("source_row") or "")
            if source_name:
                asset_id = f"source-locator:{source_name}:{source_sheet or 'document'}"
                method = "explicit_registry_relation_projection"
            elif subject.source_refs:
                ref = subject.source_refs[0]
                asset_id = ref.asset_id
                source_name = ref.source_name or "canonical-entity"
                method = "canonical_entity_explicit_region_projection"
            else:
                rejected["RELATION_SOURCE_LOCATOR_MISSING"] += 1
                continue
            source_text = " | ".join(value for value in (
                subject.canonical_name, relation.predicate, object_entity.canonical_name,
                str(metadata.get("source_region") or ""), source_sheet, source_row,
            ) if value)
        else:
            rejected[f"UNSUPPORTED:{relation.predicate}"] += 1
            continue
        aid = assertion_id(
            relation_id_value=relation.relation_id, asset_id=asset_id, source_name=source_name,
        )
        created.append(CanonicalAssertion(
            assertion_id=aid, relation_id=relation.relation_id, asset_id=asset_id,
            source_name=source_name, evidence_ids=[f"relation:{relation.relation_id}"],
            confidence=float(metadata.get("confidence") or 1.0), extraction_method=method,
            source_text=source_text, metadata={"provenance_backfill": True,
                                               "semantic_origin": metadata.get("semantic_origin")},
        ))
    if args.apply and created:
        store.save(relations=relations, assertions=assertions + created, stats={
            "operation": "source_backed_relation_provenance_backfill",
            "created_assertions": len(created), "rejected": dict(rejected),
        })
    print(json.dumps({
        "apply": args.apply, "existing_assertions": len(assertions),
        "eligible_created_assertions": len(created),
        "created_by_predicate": dict(Counter(
            next(rel.predicate for rel in relations if rel.relation_id == item.relation_id)
            for item in created
        )), "rejected": dict(rejected),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
