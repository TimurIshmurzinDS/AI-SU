"""Project conservative HPP -> river links from explicit registry names.

No fuzzy matching or nearest-river logic is allowed.  A link is eligible only
when one unique in-scope river alias occurs as complete normalized tokens in
the source-backed HPP name, or equals the source ``river_source`` field.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER = ROOT / "AI-For-Energy-parser"
RELATIONS = PARSER / "storage" / "canonical" / "semantic" / "relations.jsonl"
sys.path.insert(0, str(ROOT))

from backend.analytics.service import engine

STOP = {"hpp", "hydroelectric", "plant", "river", "ges", "гэс", "река", "р"}


def tokens(value: Any) -> tuple[str, ...]:
    normalized = str(value or "").casefold().replace("ё", "е")
    parts = re.split(r"[^0-9a-zа-яәғқңөұүһі]+", normalized)
    return tuple(item for item in parts if item and item not in STOP)


def _matches(alias: str, hpp_name: str, river_source: str | None) -> bool:
    alias_tokens = tokens(alias)
    hpp_tokens = tokens(hpp_name)
    source_tokens = tokens(river_source)
    if not alias_tokens or sum(len(item) for item in alias_tokens) < 4:
        return False
    return all(item in hpp_tokens for item in alias_tokens) or bool(source_tokens and alias_tokens == source_tokens)


def _relation_id(hpp_id: str, river_id: str) -> str:
    return "rel_" + hashlib.sha256(
        f"{hpp_id}|LOCATED_ON|{river_id}|exact-source-name".encode("utf-8")
    ).hexdigest()[:32]


def discover(connection) -> list[dict[str, Any]]:
    hpps = connection.execute(text("""
      SELECT f.entity_id,e.canonical_name,f.metadata
      FROM dim_energy_facility f JOIN dim_entity e ON e.entity_id=f.entity_id
      WHERE f.facility_type='hydropower_plant' ORDER BY e.canonical_name
    """)).mappings().all()
    rivers = connection.execute(text("""
      SELECT e.entity_id,e.canonical_name,ARRAY_REMOVE(ARRAY_AGG(a.alias),NULL) aliases
      FROM dim_entity e JOIN bridge_hydro_scope_entity scope ON scope.entity_id=e.entity_id
      LEFT JOIN bridge_entity_alias a ON a.entity_id=e.entity_id
      WHERE e.entity_type='river'
      GROUP BY e.entity_id,e.canonical_name ORDER BY e.canonical_name
    """)).mappings().all()
    existing = {(str(row[0]), str(row[1])) for row in connection.execute(text("""
      SELECT subject_entity_id,object_entity_id FROM bridge_energy_relation
      WHERE predicate='LOCATED_ON' AND relation_status='ACTIVE'
    """))}
    result = []
    for hpp in hpps:
        metadata = hpp["metadata"] or {}
        source_river = metadata.get("river_source")
        candidates = []
        for river in rivers:
            aliases = [str(river["canonical_name"]), *(str(item) for item in river["aliases"] or [])]
            evidence_aliases = sorted({item for item in aliases if _matches(item, hpp["canonical_name"], source_river)})
            if evidence_aliases:
                candidates.append((river, evidence_aliases))
        if len(candidates) != 1:
            continue
        river, evidence_aliases = candidates[0]
        if (str(hpp["entity_id"]), str(river["entity_id"])) in existing:
            continue
        source_locator = {
            "source_name": metadata.get("source_name"),
            "source_sheet": metadata.get("source_sheet"),
            "source_row": metadata.get("source_row"),
            "source_hpp_name": hpp["canonical_name"],
            "source_river_field": source_river,
        }
        result.append({
            "relation_id": _relation_id(str(hpp["entity_id"]), str(river["entity_id"])),
            "subject_entity_id": str(hpp["entity_id"]),
            "subject_name": str(hpp["canonical_name"]),
            "object_entity_id": str(river["entity_id"]),
            "object_name": str(river["canonical_name"]),
            "evidence_aliases": evidence_aliases,
            "source_locator": source_locator,
        })
    return result


def run(*, apply: bool) -> dict[str, Any]:
    database = engine()
    with database.begin() as connection:
        candidates = discover(connection)
        if apply and candidates:
            connection.execute(text("""
              INSERT INTO bridge_energy_relation(
                relation_id,subject_entity_id,predicate,object_entity_id,
                relation_status,metadata
              ) VALUES (
                :relation_id,:subject_entity_id,'LOCATED_ON',:object_entity_id,
                'ACTIVE',CAST(:metadata AS JSONB)
              ) ON CONFLICT(relation_id) DO UPDATE SET
                relation_status='ACTIVE',metadata=EXCLUDED.metadata,updated_at=NOW()
            """), [{
                **item,
                "metadata": json.dumps({
                    "source_backed": True,
                    "derivation_method": "UNIQUE_EXACT_RIVER_ALIAS_IN_SOURCE_HPP_NAME",
                    "evidence_aliases": item["evidence_aliases"],
                    "source_locator": item["source_locator"],
                    "confidence": 0.98,
                    "limitations": "LOCATED_ON identity only; no upstream/downstream role inferred",
                }, ensure_ascii=False),
            } for item in candidates])
    database.dispose()
    if apply and candidates:
        _persist_canonical_relations(candidates)
    return {"state": "APPLIED" if apply else "DRY_RUN", "eligible": len(candidates),
            "relations": candidates}


def _persist_canonical_relations(candidates: list[dict[str, Any]]) -> None:
    existing: dict[str, dict[str, Any]] = {}
    if RELATIONS.is_file():
        for line in RELATIONS.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                existing[str(row["relation_id"])] = row
    for item in candidates:
        existing[item["relation_id"]] = {
            "relation_id": item["relation_id"],
            "subject_entity_id": item["subject_entity_id"],
            "predicate": "LOCATED_ON",
            "object_entity_id": item["object_entity_id"],
            "status": "ACTIVE",
            "metadata": {
                "source_backed": True,
                "derivation_method": "UNIQUE_EXACT_RIVER_ALIAS_IN_SOURCE_HPP_NAME",
                "evidence_aliases": item["evidence_aliases"],
                "source_locator": item["source_locator"],
                "confidence": 0.98,
                "limitations": "LOCATED_ON identity only; no upstream/downstream role inferred",
            },
        }
    RELATIONS.write_text("".join(
        json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n"
        for item in sorted(existing.values(), key=lambda row: str(row["relation_id"]))
    ), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
