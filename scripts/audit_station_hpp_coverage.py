"""Evidence-field coverage for basin stations and hydropower plants."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.service import engine

PARSER_ROOT = PROJECT_ROOT / "AI-For-Energy-parser"
OUT = PARSER_ROOT / "storage/orchestration/audit"


def _in_graph(entity_id: str, graph_text: str) -> bool:
    return f"/id/entity/{entity_id}>" in graph_text


def collect() -> dict:
    graph_path = PARSER_ROOT / "storage/graph/export/semantic.nt"
    graph_text = graph_path.read_text(encoding="utf-8") if graph_path.is_file() else ""
    relation_subjects: dict[str, set[str]] = {}
    relation_path = PARSER_ROOT / "storage/canonical/semantic/relations.jsonl"
    if relation_path.is_file():
        with relation_path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                relation = json.loads(line)
                relation_subjects.setdefault(str(relation.get("predicate")), set()).add(
                    str(relation.get("subject_entity_id"))
                )
    with engine().connect() as connection:
        station_rows = [dict(row._mapping) for row in connection.execute(text("""
            SELECT s.station_entity_id AS entity_id, s.post_code, s.station_name,
                   s.water_object_name, s.station_status, s.latitude, s.longitude,
                   EXISTS(SELECT 1 FROM fact_observation o WHERE o.entity_id=s.station_entity_id) AS has_observations,
                   EXISTS(SELECT 1 FROM fact_observation o WHERE o.entity_id=s.station_entity_id
                          AND o.observation_date >= DATE '2024-01-01') AS has_observations_2024_plus,
                   EXISTS(SELECT 1 FROM bridge_entity_alias a WHERE a.entity_id=s.station_entity_id) AS has_aliases,
                   EXISTS(SELECT 1 FROM bridge_energy_relation r JOIN dim_entity w ON w.entity_id=r.object_entity_id
                          WHERE r.subject_entity_id=s.station_entity_id AND r.predicate='LOCATED_ON'
                            AND w.entity_type='river') AS has_river_relation
            FROM dim_hydrological_station s
            JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
            ORDER BY s.post_code
        """))]
        hpp_rows = [dict(row._mapping) for row in connection.execute(text("""
            SELECT f.entity_id, e.canonical_name AS name, f.capacity_mw, f.latitude, f.longitude,
                   f.facility_status, f.unit_count, f.metadata,
                   EXISTS(SELECT 1 FROM fact_hydropower_generation_annual a
                          WHERE a.station_entity_id=f.entity_id AND a.year >= 2024) OR
                   EXISTS(SELECT 1 FROM fact_hydropower_generation_quarterly q
                          WHERE q.station_entity_id=f.entity_id AND q.year >= 2024) AS has_generation_2024_plus,
                   EXISTS(SELECT 1 FROM fact_hydropower_tariff t WHERE t.station_entity_id=f.entity_id) AS has_tariff,
                   EXISTS(SELECT 1 FROM fact_hydropower_workforce w WHERE w.station_entity_id=f.entity_id) AS has_workforce,
                   EXISTS(SELECT 1 FROM bridge_energy_relation r JOIN dim_entity x ON x.entity_id=r.object_entity_id
                          WHERE r.subject_entity_id=f.entity_id AND r.predicate='LOCATED_ON' AND x.entity_type='river') AS has_river,
                   EXISTS(SELECT 1 FROM bridge_energy_relation r JOIN dim_entity x ON x.entity_id=r.object_entity_id
                          WHERE r.subject_entity_id=f.entity_id AND r.predicate='USES_RESERVOIR' AND x.entity_type='reservoir') AS has_reservoir,
                   EXISTS(SELECT 1 FROM bridge_energy_relation r WHERE r.subject_entity_id=f.entity_id AND r.predicate='OWNED_BY') AS has_owner,
                   EXISTS(SELECT 1 FROM bridge_energy_relation r WHERE r.subject_entity_id=f.entity_id AND r.predicate='OPERATED_BY') AS has_operator
                   ,EXISTS(SELECT 1 FROM bridge_energy_relation r WHERE r.subject_entity_id=f.entity_id AND r.predicate='LOCATED_IN') AS has_region_relation
            FROM dim_energy_facility f JOIN dim_entity e USING(entity_id)
            WHERE f.facility_type='hydropower_plant'
            ORDER BY e.canonical_name
        """))]

    for row in station_rows:
        row["has_coordinates"] = row["latitude"] is not None and row["longitude"] is not None
        row["has_source_id"] = row["post_code"] is not None
        row["has_identity"] = bool(row["station_name"] and row["water_object_name"])
        row["has_river_relation"] = row["has_river_relation"] or str(row["entity_id"]) in relation_subjects.get("LOCATED_ON", set())
        row["in_kg"] = _in_graph(str(row["entity_id"]), graph_text)
        row["on_map"] = row["has_coordinates"]
        reasons = []
        if not row["has_coordinates"]:
            reasons.append("NO_COORDINATES" if row["has_identity"] else "INSUFFICIENT_EVIDENCE")
        if not row["has_river_relation"]:
            reasons.append("NO_SOURCE_BACKED_RIVER_RELATION")
        if not row["has_observations_2024_plus"]:
            reasons.append("NO_2024_PLUS_OBSERVATIONS")
        row["unresolved_reasons"] = reasons

    for row in hpp_rows:
        metadata = row.get("metadata") or {}
        row["has_coordinates"] = row["latitude"] is not None and row["longitude"] is not None
        row["has_capacity"] = row["capacity_mw"] is not None
        row["has_commissioning"] = bool(metadata.get("commissioning_year") or metadata.get("commissioning_date"))
        row["has_region"] = bool(
            metadata.get("region") or metadata.get("major_area") or metadata.get("district")
            or metadata.get("subnational_unit_source") or metadata.get("kegoc_generation_region")
        )
        entity_id = str(row["entity_id"])
        row["has_river"] = row["has_river"] or entity_id in relation_subjects.get("LOCATED_ON", set())
        row["has_reservoir"] = row["has_reservoir"] or entity_id in relation_subjects.get("USES_RESERVOIR", set())
        row["has_owner"] = row["has_owner"] or entity_id in relation_subjects.get("OWNED_BY", set())
        row["has_operator"] = row["has_operator"] or entity_id in relation_subjects.get("OPERATED_BY", set())
        row["in_kg"] = _in_graph(str(row["entity_id"]), graph_text)
        row["on_map"] = row["has_coordinates"]
        row["source_metadata"] = metadata
        row.pop("metadata", None)
        blockers = {}
        for field, present, reason in (
            ("coordinates", row["has_coordinates"], (
                "CONFLICTING_COORDINATES" if len(metadata.get("coordinate_variants") or []) > 1
                else "NO_SOURCE_COORDINATES_IN_PERMITTED_EVIDENCE"
            )),
            ("capacity", row["has_capacity"], "NO_EXPLICIT_CAPACITY_IN_PERMITTED_EVIDENCE"),
            ("river", row["has_river"], "NO_EXPLICIT_RIVER_RELATION_IN_PERMITTED_EVIDENCE"),
            ("reservoir", row["has_reservoir"], "NO_EXPLICIT_RESERVOIR_RELATION_IN_PERMITTED_EVIDENCE"),
            ("owner", row["has_owner"], "NO_EXPLICIT_OWNER_RELATION_IN_PERMITTED_EVIDENCE"),
            ("operator", row["has_operator"], "NO_EXPLICIT_OPERATOR_RELATION_IN_PERMITTED_EVIDENCE"),
            ("generation_2024_plus", row["has_generation_2024_plus"], "NO_2024_PLUS_GENERATION_IN_PERMITTED_EVIDENCE"),
            ("tariff", row["has_tariff"], "NO_EXPLICIT_TARIFF_IN_PERMITTED_EVIDENCE"),
            ("workforce", row["has_workforce"], "NO_EXPLICIT_WORKFORCE_IN_PERMITTED_EVIDENCE"),
            ("commissioning", row["has_commissioning"], "NO_EXPLICIT_COMMISSIONING_DATE_IN_PERMITTED_EVIDENCE"),
            ("region", row["has_region"], "NO_EXPLICIT_REGION_IN_PERMITTED_EVIDENCE"),
        ):
            if not present:
                blockers[field] = reason
        row["blockers"] = blockers

    def coverage(rows: list[dict], keys: list[str]) -> dict:
        total = len(rows)
        return {
            key: {"count": sum(bool(row.get(key)) for row in rows),
                  "percent": round(100 * sum(bool(row.get(key)) for row in rows) / total, 1) if total else 0.0}
            for key in keys
        }

    station_keys = ["has_identity", "has_source_id", "has_coordinates", "has_river_relation",
                    "has_observations", "has_observations_2024_plus", "has_aliases", "in_kg", "on_map"]
    hpp_keys = ["has_coordinates", "has_capacity", "has_river", "has_reservoir", "has_owner",
                "has_operator", "has_generation_2024_plus", "has_tariff", "has_workforce",
                "has_commissioning", "has_region", "has_region_relation", "in_kg", "on_map"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin",
        "stations": {"total": len(station_rows), "coverage": coverage(station_rows, station_keys),
                     "unresolved": [row for row in station_rows if row["unresolved_reasons"]], "records": station_rows},
        "hpp": {
            "total": len(hpp_rows),
            "baseline": {"has_operator": 3, "has_region": 22, "has_region_relation": 0},
            "coverage": coverage(hpp_rows, hpp_keys),
            "records": hpp_rows,
        },
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    payload = collect()
    (OUT / "station_hpp_coverage.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = ["# Station and HPP field coverage", "", "## Stations", "", "```json",
             json.dumps(payload["stations"]["coverage"], ensure_ascii=False, indent=2), "```", "",
             "## HPP", "", "```json", json.dumps(payload["hpp"]["coverage"], ensure_ascii=False, indent=2), "```", ""]
    (OUT / "station_hpp_coverage.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"stations": {"total": payload["stations"]["total"], "coverage": payload["stations"]["coverage"]},
                      "hpp": {"total": payload["hpp"]["total"], "coverage": payload["hpp"]["coverage"]}}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
