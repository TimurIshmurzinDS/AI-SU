"""Project explicit HPP operator evidence already present in the permitted registry."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.analytics.service import engine

RELATIONS = ROOT / "AI-For-Energy-parser/storage/canonical/semantic/relations.jsonl"
OUT = ROOT / "AI-For-Energy-parser/storage/orchestration/audit/hpp_evidence_enrichment.json"


def _relation_id(subject: str, predicate: str, object_id: str, source_key: str) -> str:
    raw = f"{subject}|{predicate}|{object_id}|{source_key}"
    return "rel_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def main() -> int:
    with engine().begin() as connection:
        rows = [dict(row._mapping) for row in connection.execute(text("""
            SELECT f.entity_id subject_entity_id, e.canonical_name facility_name,
                   f.metadata->>'organization_entity_id' object_entity_id,
                   f.metadata->>'organization_name' organization_name,
                   f.metadata->>'source_name' source_name,
                   f.metadata->>'source_sheet' source_sheet,
                   f.metadata->>'source_row' source_row,
                   target.entity_type target_type, target.canonical_name target_name
            FROM dim_energy_facility f
            JOIN dim_entity e ON e.entity_id=f.entity_id
            LEFT JOIN dim_entity target ON target.entity_id=f.metadata->>'organization_entity_id'
            WHERE f.facility_type='hydropower_plant'
              AND NULLIF(f.metadata->>'organization_entity_id','') IS NOT NULL
            ORDER BY e.canonical_name
        """))]
        projected = []
        rejected = []
        for row in rows:
            if row["target_type"] != "organization":
                rejected.append({**row, "reason": "ORGANIZATION_ENTITY_NOT_RESOLVED"})
                continue
            source_key = f"{row['source_name']}:{row['source_sheet']}:{row['source_row']}"
            relation_id = _relation_id(row["subject_entity_id"], "OPERATED_BY", row["object_entity_id"], source_key)
            metadata = {
                "source_name": row["source_name"],
                "source_sheet": row["source_sheet"],
                "source_row": row["source_row"],
                "source_backed": True,
                "evidence_semantics": "official_registry_organization_responsible_for_hpp",
                "confidence": 0.99,
            }
            connection.execute(text("""
                INSERT INTO bridge_energy_relation(
                  relation_id,subject_entity_id,predicate,object_entity_id,relation_status,metadata
                ) VALUES (:relation_id,:subject,'OPERATED_BY',:object_id,'ACTIVE',CAST(:metadata AS jsonb))
                ON CONFLICT(relation_id) DO UPDATE SET
                  relation_status='ACTIVE', metadata=bridge_energy_relation.metadata || EXCLUDED.metadata,
                  updated_at=NOW()
            """), {
                "relation_id": relation_id, "subject": row["subject_entity_id"],
                "object_id": row["object_entity_id"], "metadata": json.dumps(metadata, ensure_ascii=False),
            })
            projected.append({
                "relation_id": relation_id,
                "subject_entity_id": row["subject_entity_id"],
                "predicate": "OPERATED_BY",
                "object_entity_id": row["object_entity_id"],
                "status": "ACTIVE",
                "metadata": metadata,
            })

        region_entities = {
            str(row.canonical_name): str(row.entity_id)
            for row in connection.execute(text(
                "SELECT entity_id,canonical_name FROM dim_entity WHERE entity_type='region'"
            ))
        }
        region_aliases = {
            "Almaty Region": "Almaty",
            "Almaty oblast": "Almaty",
            "Jetisu Region": "Jetisu Region",
            "Jambyl Region": "Jambyl Region",
        }
        facility_regions = [dict(row._mapping) for row in connection.execute(text("""
            SELECT f.entity_id subject_entity_id, e.canonical_name facility_name,
                   COALESCE(NULLIF(f.metadata->>'region',''),
                            NULLIF(f.metadata->>'subnational_unit_source',''),
                            NULLIF(f.metadata->>'kegoc_generation_region','')) source_region,
                   f.metadata->>'source_name' source_name,
                   f.metadata->>'source_sheet' source_sheet,
                   f.metadata->>'source_row' source_row
            FROM dim_energy_facility f JOIN dim_entity e ON e.entity_id=f.entity_id
            WHERE f.facility_type='hydropower_plant'
        """))]
        for row in facility_regions:
            canonical_region = region_aliases.get(str(row["source_region"] or ""))
            object_id = region_entities.get(canonical_region or "")
            if not object_id:
                rejected.append({**row, "reason": "REGION_ENTITY_NOT_RESOLVED"})
                continue
            source_key = f"{row['source_name']}:{row['source_sheet']}:{row['source_row']}:{row['source_region']}"
            relation_id = _relation_id(row["subject_entity_id"], "LOCATED_IN", object_id, source_key)
            metadata = {
                "source_name": row["source_name"] or "kegoc",
                "source_sheet": row["source_sheet"],
                "source_row": row["source_row"],
                "source_region": row["source_region"],
                "source_backed": True,
                "confidence": 0.99,
            }
            connection.execute(text("""
                INSERT INTO bridge_energy_relation(
                  relation_id,subject_entity_id,predicate,object_entity_id,relation_status,metadata
                ) VALUES (:relation_id,:subject,'LOCATED_IN',:object_id,'ACTIVE',CAST(:metadata AS jsonb))
                ON CONFLICT(relation_id) DO UPDATE SET
                  relation_status='ACTIVE', metadata=bridge_energy_relation.metadata || EXCLUDED.metadata,
                  updated_at=NOW()
            """), {
                "relation_id": relation_id, "subject": row["subject_entity_id"],
                "object_id": object_id, "metadata": json.dumps(metadata, ensure_ascii=False),
            })
            projected.append({
                "relation_id": relation_id,
                "subject_entity_id": row["subject_entity_id"],
                "predicate": "LOCATED_IN",
                "object_entity_id": object_id,
                "status": "ACTIVE",
                "metadata": metadata,
            })

    existing: dict[str, dict] = {}
    if RELATIONS.is_file():
        for line in RELATIONS.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            relation = json.loads(line)
            existing[str(relation["relation_id"])] = relation
    for relation in projected:
        existing[relation["relation_id"]] = relation
    RELATIONS.parent.mkdir(parents=True, exist_ok=True)
    RELATIONS.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in existing.values()),
        encoding="utf-8",
    )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate_registry_organizations": len(rows),
        "projected_operator_relations": sum(row["predicate"] == "OPERATED_BY" for row in projected),
        "projected_region_relations": sum(row["predicate"] == "LOCATED_IN" for row in projected),
        "rejected": rejected,
        "policy": "OPERATED_BY only; registry organization is not silently promoted to owner",
        "relations": projected,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "relations"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
