"""Reconcile reviewed duplicate river identities without deleting evidence.

The script rewires only explicit station ``LOCATED_ON`` relations.  It keeps
the source entities as REVIEW records with a canonical redirect, records the
equivalence in DWH, and removes the duplicate IDs from the application scope.
It is safe to run repeatedly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text


ROOT = Path(__file__).resolve().parents[1]
PARSER = ROOT / "AI-For-Energy-parser"
ENTITIES = PARSER / "storage" / "canonical" / "entities.jsonl"
SEMANTIC = PARSER / "storage" / "canonical" / "semantic"
RELATIONS = SEMANTIC / "relations.jsonl"
ASSERTIONS = SEMANTIC / "assertions.jsonl"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PARSER))

from backend.analytics.service import engine
from src.semantics.ids import assertion_id, relation_id


MAPPINGS: tuple[dict[str, Any], ...] = (
    {
        "alias_entity_id": "ent_4f86518791b75230a0ea37dcd66bc074",
        "canonical_entity_id": "ent_799af1161b6455369bd5e5c666e896c0",
        "aliases": ["Aksu", "Аксу", "Ақсу", "Aqsu", "Aqsū"],
        "basis": "SHARED_GEONAMES_ID_1526270_AND_REVIEWED_HYDROPOST_CODE_113201894",
        "water_object_code": 113201894,
    },
    {
        "alias_entity_id": "ent_14b15aa30d2b5c488c763e483515fa6d",
        "canonical_entity_id": "ent_a7be38222b3a505688294ae52628145d",
        "aliases": ["Лепси", "Лепсы", "Лепсі", "Lepsi", "Lepsy"],
        "basis": "REVIEWED_HYDROPOST_CODE_113201797_AND_SOURCE_ALIAS_TRANSLITERATION",
        "water_object_code": 113201797,
    },
    {
        "alias_entity_id": "ent_cb703fd05db055d8b942ac464c1898e7",
        "canonical_entity_id": "ent_4a9b98e9e27f5e8aa8df7365dcff98b8",
        "aliases": ["Коргас", "Қорғас", "Хоргос", "Khorgos", "Horgos"],
        "basis": "REVIEWED_HYDROPOST_CODE_113200060_AND_SOURCE_ALIAS_TRANSLITERATION",
        "water_object_code": 113200060,
    },
)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, rows: list[dict[str, Any]], key: str) -> None:
    path.write_text(
        "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            for row in sorted(rows, key=lambda item: str(item[key]))
        ),
        encoding="utf-8",
    )


def _alias_id(entity_id: str, alias: str) -> str:
    return "alias_reviewed_" + hashlib.sha256(
        f"{entity_id}|{alias.casefold()}".encode("utf-8")
    ).hexdigest()[:24]


def _update_canonical_files() -> dict[str, int]:
    entities = _read_jsonl(ENTITIES)
    by_id = {str(row["entity_id"]): row for row in entities}
    entity_changes = 0
    redirect = {item["alias_entity_id"]: item for item in MAPPINGS}
    for mapping in MAPPINGS:
        old = by_id[mapping["alias_entity_id"]]
        target = by_id[mapping["canonical_entity_id"]]
        aliases = sorted(
            set(target.get("aliases") or [])
            | set(mapping["aliases"])
            | {str(old["canonical_name"])}
        )
        if aliases != sorted(target.get("aliases") or []):
            target["aliases"] = aliases
            entity_changes += 1
        metadata = dict(old.get("metadata") or {})
        desired = {
            "canonical_redirect_to": mapping["canonical_entity_id"],
            "canonical_equivalence_basis": mapping["basis"],
            "application_scope_status": "SUPERSEDED_BY_CANONICAL",
            "human_graph_hidden": True,
        }
        if any(metadata.get(key) != value for key, value in desired.items()) or old.get("status") != "REVIEW":
            metadata.update(desired)
            old["metadata"] = metadata
            old["status"] = "REVIEW"
            entity_changes += 1

    relations = _read_jsonl(RELATIONS)
    assertions = _read_jsonl(ASSERTIONS)
    assertion_by_relation: dict[str, list[dict[str, Any]]] = {}
    for row in assertions:
        assertion_by_relation.setdefault(str(row["relation_id"]), []).append(row)
    kept_relations: dict[str, dict[str, Any]] = {}
    replaced_relation_ids: set[str] = set()
    new_assertions: dict[str, dict[str, Any]] = {
        str(row["assertion_id"]): row for row in assertions
    }
    relation_changes = 0
    for row in relations:
        mapping = redirect.get(str(row.get("object_entity_id")))
        should_rewire = bool(mapping and row.get("predicate") == "LOCATED_ON")
        if should_rewire:
            subject = by_id.get(str(row.get("subject_entity_id")), {})
            should_rewire = subject.get("entity_type") == "hydrological_station"
        if not should_rewire:
            kept_relations[str(row["relation_id"])] = row
            continue
        old_rid = str(row["relation_id"])
        new_rid = relation_id(
            subject_entity_id=str(row["subject_entity_id"]),
            predicate="LOCATED_ON",
            object_entity_id=str(mapping["canonical_entity_id"]),
        )
        metadata = dict(row.get("metadata") or {})
        metadata.update({
            "canonical_redirect_from": mapping["alias_entity_id"],
            "canonical_equivalence_basis": mapping["basis"],
        })
        kept_relations[new_rid] = {
            **row,
            "relation_id": new_rid,
            "object_entity_id": mapping["canonical_entity_id"],
            "metadata": metadata,
        }
        replaced_relation_ids.add(old_rid)
        relation_changes += int(old_rid != new_rid)
        for assertion in assertion_by_relation.get(old_rid, []):
            new_aid = assertion_id(
                relation_id_value=new_rid,
                asset_id=str(assertion["asset_id"]),
                source_name=assertion.get("source_name"),
            )
            new_assertions[new_aid] = {
                **assertion,
                "assertion_id": new_aid,
                "relation_id": new_rid,
                "metadata": {
                    **(assertion.get("metadata") or {}),
                    "canonical_redirect_from": mapping["alias_entity_id"],
                },
            }
    if replaced_relation_ids:
        new_assertions = {
            key: value for key, value in new_assertions.items()
            if str(value["relation_id"]) not in replaced_relation_ids
        }

    _write_jsonl(ENTITIES, list(by_id.values()), "entity_id")
    _write_jsonl(RELATIONS, list(kept_relations.values()), "relation_id")
    _write_jsonl(ASSERTIONS, list(new_assertions.values()), "assertion_id")
    return {"entity_changes": entity_changes, "relation_changes": relation_changes}


def run(*, apply: bool) -> dict[str, Any]:
    database = engine()
    rewired = 0
    with database.begin() as connection:
        connection.execute(text("""
          CREATE TABLE IF NOT EXISTS bridge_canonical_entity_equivalence (
            alias_entity_id TEXT PRIMARY KEY REFERENCES dim_entity(entity_id),
            canonical_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id),
            equivalence_type TEXT NOT NULL,
            evidence JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CHECK(alias_entity_id <> canonical_entity_id)
          )
        """))
        for mapping in MAPPINGS:
            found = connection.execute(text("""
              SELECT entity_id,entity_type FROM dim_entity
              WHERE entity_id IN (:old_id,:new_id)
            """), {
                "old_id": mapping["alias_entity_id"],
                "new_id": mapping["canonical_entity_id"],
            }).mappings().all()
            if len(found) != 2 or any(row["entity_type"] != "river" for row in found):
                raise RuntimeError(f"Invalid reviewed river mapping: {mapping}")
            if not apply:
                continue
            evidence = json.dumps({
                "basis": mapping["basis"],
                "water_object_code": mapping["water_object_code"],
                "aliases": mapping["aliases"],
                "review_status": "VALIDATED",
            }, ensure_ascii=False)
            connection.execute(text("""
              INSERT INTO bridge_canonical_entity_equivalence(
                alias_entity_id,canonical_entity_id,equivalence_type,evidence
              ) VALUES (:alias_id,:canonical_id,'SAME_REAL_WORLD_RIVER',CAST(:evidence AS JSONB))
              ON CONFLICT(alias_entity_id) DO UPDATE SET
                canonical_entity_id=EXCLUDED.canonical_entity_id,
                equivalence_type=EXCLUDED.equivalence_type,
                evidence=EXCLUDED.evidence,
                updated_at=NOW()
            """), {
                "alias_id": mapping["alias_entity_id"],
                "canonical_id": mapping["canonical_entity_id"],
                "evidence": evidence,
            })
            old_relations = connection.execute(text("""
              SELECT r.* FROM bridge_energy_relation r
              JOIN dim_entity s ON s.entity_id=r.subject_entity_id
              WHERE r.object_entity_id=:alias_id AND r.predicate='LOCATED_ON'
                AND s.entity_type='hydrological_station'
            """), {"alias_id": mapping["alias_entity_id"]}).mappings().all()
            for old in old_relations:
                new_rid = relation_id(
                    subject_entity_id=str(old["subject_entity_id"]),
                    predicate="LOCATED_ON",
                    object_entity_id=mapping["canonical_entity_id"],
                )
                metadata = dict(old["metadata"] or {})
                metadata.update({
                    "canonical_redirect_from": mapping["alias_entity_id"],
                    "canonical_equivalence_basis": mapping["basis"],
                })
                connection.execute(text("""
                  INSERT INTO bridge_energy_relation(
                    relation_id,subject_entity_id,predicate,object_entity_id,
                    relation_status,share_percent,metadata
                  ) VALUES (
                    :relation_id,:subject_id,'LOCATED_ON',:object_id,
                    'ACTIVE',:share_percent,CAST(:metadata AS JSONB)
                  ) ON CONFLICT(relation_id) DO UPDATE SET
                    relation_status='ACTIVE',metadata=EXCLUDED.metadata,updated_at=NOW()
                """), {
                    "relation_id": new_rid,
                    "subject_id": old["subject_entity_id"],
                    "object_id": mapping["canonical_entity_id"],
                    "share_percent": old["share_percent"],
                    "metadata": json.dumps(metadata, ensure_ascii=False),
                })
                connection.execute(text(
                    "DELETE FROM bridge_energy_relation WHERE relation_id=:relation_id"
                ), {"relation_id": old["relation_id"]})
                rewired += int(str(old["relation_id"]) != new_rid)
            for alias in mapping["aliases"]:
                connection.execute(text("""
                  INSERT INTO bridge_entity_alias(
                    alias_id,entity_id,alias,normalized_alias,metadata
                  ) VALUES (:alias_id,:entity_id,:alias,:normalized,CAST(:metadata AS JSONB))
                  ON CONFLICT(alias_id) DO UPDATE SET
                    entity_id=EXCLUDED.entity_id,alias=EXCLUDED.alias,
                    normalized_alias=EXCLUDED.normalized_alias,metadata=EXCLUDED.metadata
                """), {
                    "alias_id": _alias_id(mapping["canonical_entity_id"], alias),
                    "entity_id": mapping["canonical_entity_id"],
                    "alias": alias,
                    "normalized": alias.casefold(),
                    "metadata": evidence,
                })
            connection.execute(text("""
              UPDATE dim_entity SET status='REVIEW',
                metadata=metadata || CAST(:metadata AS JSONB),updated_at=NOW()
              WHERE entity_id=:alias_id
            """), {
                "alias_id": mapping["alias_entity_id"],
                "metadata": json.dumps({
                    "canonical_redirect_to": mapping["canonical_entity_id"],
                    "canonical_equivalence_basis": mapping["basis"],
                    "application_scope_status": "SUPERSEDED_BY_CANONICAL",
                    "human_graph_hidden": True,
                }, ensure_ascii=False),
            })
            connection.execute(text(
                "DELETE FROM bridge_hydro_scope_entity WHERE entity_id=:alias_id"
            ), {"alias_id": mapping["alias_entity_id"]})
            connection.execute(text("""
              INSERT INTO bridge_hydro_scope_entity(entity_id,scope_name)
              VALUES (:canonical_id,'Ili-Balkhash Basin — Kazakhstan')
              ON CONFLICT(entity_id) DO UPDATE SET updated_at=NOW()
            """), {"canonical_id": mapping["canonical_entity_id"]})
    database.dispose()
    canonical = _update_canonical_files() if apply else {"entity_changes": 0, "relation_changes": 0}
    return {
        "state": "APPLIED" if apply else "DRY_RUN",
        "reviewed_mappings": len(MAPPINGS),
        "dwh_relations_rewired": rewired,
        **canonical,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
