"""Merge a reviewed duplicate identity and rewrite current canonical references."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path.insert(0, str(PARSER_ROOT))

from src.canonical.entity_registry import EntityRegistry  # noqa: E402
from src.canonical.relations import CanonicalRelation  # noqa: E402
from src.semantics.ids import relation_id  # noqa: E402
from src.semantics.store import SemanticStore  # noqa: E402


def merge(*, survivor_id: str, duplicate_id: str) -> dict:
    registry_path = PARSER_ROOT / "storage" / "canonical" / "entities.jsonl"
    registry = EntityRegistry(registry_path)
    survivor = registry.entities[survivor_id]
    duplicate = registry.entities[duplicate_id]
    if survivor.entity_type != duplicate.entity_type:
        raise ValueError("Cannot merge canonical entities of different types")

    for value in [duplicate.canonical_name, *duplicate.aliases]:
        if value != survivor.canonical_name and value not in survivor.aliases:
            survivor.aliases.append(value)
    for ref in duplicate.source_refs:
        existing = next((
            item for item in survivor.source_refs
            if item.asset_id == ref.asset_id and item.raw_name == ref.raw_name
        ), None)
        if existing:
            existing.evidence_ids = sorted(set(existing.evidence_ids + ref.evidence_ids))
        else:
            survivor.source_refs.append(ref)
    for key, value in duplicate.metadata.items():
        survivor.metadata.setdefault(key, value)
    survivor.metadata.setdefault("merged_canonical_ids", []).append(duplicate_id)
    del registry.entities[duplicate_id]
    registry._rebuild_lookup()
    registry.save()

    store = SemanticStore(PARSER_ROOT / "storage" / "canonical" / "semantic")
    old_relations = store.load_relations()
    old_to_new: dict[str, str] = {}
    relations: dict[str, CanonicalRelation] = {}
    for old in old_relations:
        subject = survivor_id if old.subject_entity_id == duplicate_id else old.subject_entity_id
        object_id = survivor_id if old.object_entity_id == duplicate_id else old.object_entity_id
        new_id = relation_id(
            subject_entity_id=subject,
            predicate=old.predicate,
            object_entity_id=object_id,
        )
        old_to_new[old.relation_id] = new_id
        current = relations.get(new_id)
        if current:
            current.metadata.update(old.metadata)
        else:
            relations[new_id] = CanonicalRelation(
                relation_id=new_id,
                subject_entity_id=subject,
                predicate=old.predicate,
                object_entity_id=object_id,
                status=old.status,
                metadata=old.metadata,
            )
    assertions = store.load_assertions()
    for assertion in assertions:
        assertion.relation_id = old_to_new.get(assertion.relation_id, assertion.relation_id)
    store.save(
        relations=list(relations.values()),
        assertions=assertions,
        stats={"operation": "merge_canonical_entities", "survivor": survivor_id,
               "duplicate": duplicate_id},
    )

    spatial_root = PARSER_ROOT / "storage" / "bronze" / "spatial_representations"
    rewritten_spatial = 0
    old_iri = f"https://aiforenergy.kz/id/entity/{duplicate_id}"
    new_iri = f"https://aiforenergy.kz/id/entity/{survivor_id}"
    for path in spatial_root.glob("spatial-*.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("canonical_entity_iri") == old_iri:
            document["canonical_entity_iri"] = new_iri
            path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            rewritten_spatial += 1

    return {
        "survivor": survivor_id,
        "removed_duplicate": duplicate_id,
        "relations_before": len(old_relations),
        "relations_after": len(relations),
        "spatial_representations_rewritten": rewritten_spatial,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("survivor_id")
    parser.add_argument("duplicate_id")
    args = parser.parse_args()
    print(json.dumps(merge(
        survivor_id=args.survivor_id,
        duplicate_id=args.duplicate_id,
    ), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
