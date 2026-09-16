"""Apply source-verified canonical label corrections without merging identities."""
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path.insert(0, str(PARSER_ROOT))

from src.canonical.entity_registry import EntityRegistry  # noqa: E402
from src.canonical.normalization import normalized_entity_name  # noqa: E402


CORRECTIONS = {
    "ent_abcbec2063025769803c890f24e8b2aa": {
        "canonical_name": "Оз. Балкаш – а. Каракум",
        "remove_aliases": {"Оз.Балхаш - о.Алгазы"},
        "evidence": "Kazhydromet registry post 14911",
    },
}


def apply() -> dict:
    registry = EntityRegistry(
        PARSER_ROOT / "storage" / "canonical" / "entities.jsonl"
    )
    changed = []
    for entity_id, correction in CORRECTIONS.items():
        entity = registry.entities[entity_id]
        old_name = entity.canonical_name
        entity.canonical_name = correction["canonical_name"]
        entity.normalized_name = normalized_entity_name(entity.canonical_name)
        entity.aliases = [
            alias for alias in entity.aliases
            if alias not in correction["remove_aliases"]
            and alias != entity.canonical_name
        ]
        entity.metadata["canonical_name_correction_evidence"] = correction["evidence"]
        changed.append({
            "entity_id": entity_id,
            "old_name": old_name,
            "canonical_name": entity.canonical_name,
        })
    registry._rebuild_lookup()
    registry.save()
    return {"changed": changed, "count": len(changed)}


if __name__ == "__main__":
    print(json.dumps(apply(), ensure_ascii=False, indent=2))
