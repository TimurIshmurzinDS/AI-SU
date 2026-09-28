"""Build the evidence-backed HPP → river → station → observation closure.

No coordinate proximity, fuzzy name match, or inferred river identity is used.
The only bridge derivation is equality of two active canonical LOCATED_ON river
relations already present in the DWH.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PARSER_ROOT))

from backend.analytics.service import engine
from src.dwh.hpp_hydrology import ensure_schema

OUT = PARSER_ROOT / "storage" / "orchestration" / "audit"
JSON_PATH = OUT / "hpp_hydrology_closure_matrix.json"
CSV_PATH = OUT / "hpp_hydrology_closure_matrix.csv"
CANONICAL_RELATIONS = PARSER_ROOT / "storage" / "canonical" / "semantic" / "relations.jsonl"


def _link_id(hpp_id: str, station_id: str, river_id: str) -> str:
    value = f"{hpp_id}|{station_id}|{river_id}".encode("utf-8")
    return "hpphyd_" + hashlib.sha256(value).hexdigest()[:32]


def _normalise(value: str | None) -> str:
    return re.sub(r"[^0-9a-zа-яё]+", " ", str(value or "").casefold()).strip()


def _station_role(station_name: str, hpp_names: list[str]) -> tuple[str, str]:
    """Use only an explicit direction phrase naming this HPP."""
    station = _normalise(station_name)
    names = [_normalise(name) for name in hpp_names if len(_normalise(name)) >= 4]
    explicitly_names_hpp = any(name in station or station in name for name in names)
    if explicitly_names_hpp and any(token in station.split() for token in ("выше", "upstream")):
        return "UPSTREAM", "EXPLICIT_STATION_LABEL"
    if explicitly_names_hpp and any(token in station.split() for token in ("ниже", "downstream")):
        return "DOWNSTREAM", "EXPLICIT_STATION_LABEL"
    if explicitly_names_hpp and any(token in station for token in ("водохранилищ", "reservoir")):
        return "RESERVOIR_GAUGE", "EXPLICIT_STATION_LABEL"
    return "RELATED_SAME_RIVER", "SHARED_SOURCE_BACKED_CANONICAL_RIVER"


def _rows(connection, sql: str) -> list[dict]:
    return [dict(row._mapping) for row in connection.execute(text(sql))]


def _project_station_river_relations(connection) -> int:
    """Project already-canonical, explicitly source-backed station relations."""
    candidates = []
    if CANONICAL_RELATIONS.is_file():
        with CANONICAL_RELATIONS.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                relation = json.loads(line)
                metadata = relation.get("metadata") or {}
                if (
                    relation.get("predicate") == "LOCATED_ON"
                    and relation.get("status") == "ACTIVE"
                    and (
                        metadata.get("source_backed") is True
                        or metadata.get("semantic_origin") == "hydropost_registry_explicit"
                    )
                ):
                    candidates.append({
                        "relation_id": relation["relation_id"],
                        "subject_entity_id": relation["subject_entity_id"],
                        "object_entity_id": relation["object_entity_id"],
                        "metadata": json.dumps(metadata, ensure_ascii=False, default=str),
                    })
    if not candidates:
        return 0
    result = connection.execute(text("""
      INSERT INTO bridge_energy_relation (
        relation_id, subject_entity_id, predicate, object_entity_id,
        relation_status, metadata, updated_at
      )
      SELECT :relation_id, :subject_entity_id, 'LOCATED_ON', :object_entity_id,
             'ACTIVE', CAST(:metadata AS JSONB), NOW()
      WHERE EXISTS (
        SELECT 1 FROM dim_hydrological_station s
        WHERE s.station_entity_id=:subject_entity_id
      )
      AND EXISTS (
        SELECT 1 FROM dim_entity e
        WHERE e.entity_id=:object_entity_id AND e.entity_type='river'
      )
      ON CONFLICT (relation_id) DO UPDATE SET
        subject_entity_id=EXCLUDED.subject_entity_id,
        predicate=EXCLUDED.predicate,
        object_entity_id=EXCLUDED.object_entity_id,
        relation_status='ACTIVE',
        metadata=EXCLUDED.metadata,
        updated_at=NOW()
      WHERE bridge_energy_relation.subject_entity_id IS DISTINCT FROM EXCLUDED.subject_entity_id
         OR bridge_energy_relation.predicate IS DISTINCT FROM EXCLUDED.predicate
         OR bridge_energy_relation.object_entity_id IS DISTINCT FROM EXCLUDED.object_entity_id
         OR bridge_energy_relation.relation_status IS DISTINCT FROM 'ACTIVE'
         OR bridge_energy_relation.metadata IS DISTINCT FROM EXCLUDED.metadata
    """), candidates)
    return int(result.rowcount or 0)


def collect_and_load() -> dict:
    with engine().begin() as connection:
        ensure_schema(connection)
        projected_station_relations = _project_station_river_relations(connection)
        hpps = _rows(connection, """
          SELECT f.entity_id, e.canonical_name AS hpp_name, f.capacity_mw,
                 f.latitude, f.longitude, f.facility_status, f.metadata,
                 ARRAY_REMOVE(ARRAY_AGG(DISTINCT a.alias ORDER BY a.alias), NULL) AS aliases
          FROM dim_energy_facility f
          JOIN dim_entity e ON e.entity_id=f.entity_id
          LEFT JOIN bridge_entity_alias a ON a.entity_id=f.entity_id
          WHERE f.facility_type='hydropower_plant'
          GROUP BY f.entity_id, e.canonical_name
          ORDER BY e.canonical_name, f.entity_id
        """)
        relations = _rows(connection, """
          SELECT r.relation_id, r.subject_entity_id, r.predicate,
                 r.object_entity_id, target.entity_type AS object_type,
                 target.canonical_name AS object_name, r.relation_status, r.metadata
          FROM bridge_energy_relation r
          JOIN dim_entity target ON target.entity_id=r.object_entity_id
          WHERE r.relation_status='ACTIVE'
            AND r.predicate IN ('LOCATED_ON','USES_RESERVOIR')
          ORDER BY r.subject_entity_id, r.predicate, r.object_entity_id
        """)
        stations = _rows(connection, """
          SELECT s.station_entity_id, e.canonical_name AS station_name,
                 s.post_code, s.water_object_name, s.distance_from_mouth_km
          FROM dim_hydrological_station s
          JOIN dim_entity e ON e.entity_id=s.station_entity_id
          JOIN bridge_hydro_scope_entity scope ON scope.entity_id=s.station_entity_id
          ORDER BY e.canonical_name, s.station_entity_id
        """)
        observation = _rows(connection, """
          SELECT o.entity_id AS station_entity_id,
                 COUNT(*) FILTER (WHERE o.observation_date >= DATE '2024-01-01') AS observation_count,
                 COUNT(DISTINCT o.parameter_id) FILTER (
                   WHERE o.observation_date >= DATE '2024-01-01'
                 ) AS parameter_count,
                 MIN(o.observation_date) FILTER (
                   WHERE o.observation_date >= DATE '2024-01-01'
                 ) AS period_start,
                 MAX(o.observation_date) FILTER (
                   WHERE o.observation_date >= DATE '2024-01-01'
                 ) AS period_end,
                 ARRAY_REMOVE(ARRAY_AGG(DISTINCT p.parameter_name ORDER BY p.parameter_name)
                   FILTER (WHERE o.observation_date >= DATE '2024-01-01'), NULL) AS parameters
          FROM fact_observation o
          JOIN dim_parameter p ON p.parameter_id=o.parameter_id
          GROUP BY o.entity_id
        """)
        generation = _rows(connection, """
          WITH facts AS (
            SELECT station_entity_id AS hpp_entity_id, year,
                   'ANNUAL'::TEXT AS resolution, generation_unit AS unit,
                   source_name, source_asset_id AS asset_id
            FROM fact_hydropower_generation_annual WHERE year >= 2024
            UNION ALL
            SELECT station_entity_id, year, 'QUARTERLY', generation_unit,
                   source_name, NULL::TEXT
            FROM fact_hydropower_generation_quarterly WHERE year >= 2024
          )
          SELECT hpp_entity_id, COUNT(*) AS fact_count,
                 MIN(year) AS period_start_year, MAX(year) AS period_end_year,
                 ARRAY_AGG(DISTINCT resolution ORDER BY resolution) AS resolutions,
                 ARRAY_REMOVE(ARRAY_AGG(DISTINCT unit ORDER BY unit), NULL) AS units,
                 ARRAY_AGG(DISTINCT source_name ORDER BY source_name) AS sources,
                 ARRAY_REMOVE(ARRAY_AGG(DISTINCT asset_id ORDER BY asset_id), NULL) AS asset_ids
          FROM facts GROUP BY hpp_entity_id
        """)

        relation_by_subject: dict[str, list[dict]] = {}
        station_rivers: dict[str, list[dict]] = {}
        for relation in relations:
            relation_by_subject.setdefault(str(relation["subject_entity_id"]), []).append(relation)
            if relation["predicate"] == "LOCATED_ON" and relation["object_type"] == "river":
                station_rivers.setdefault(str(relation["object_entity_id"]), []).append(relation)

        station_by_id = {str(row["station_entity_id"]): row for row in stations}
        observation_by_station = {
            str(row["station_entity_id"]): row for row in observation
        }
        generation_by_hpp = {str(row["hpp_entity_id"]): row for row in generation}

        links: list[dict] = []
        records: list[dict] = []
        for hpp in hpps:
            hpp_id = str(hpp["entity_id"])
            hpp_relations = relation_by_subject.get(hpp_id, [])
            river_relations = [
                row for row in hpp_relations
                if row["predicate"] == "LOCATED_ON" and row["object_type"] == "river"
            ]
            reservoir_relations = [
                row for row in hpp_relations
                if row["predicate"] == "USES_RESERVOIR" and row["object_type"] == "reservoir"
            ]
            hpp_names = [str(hpp["hpp_name"]), *(hpp.get("aliases") or [])]
            related_station_rows: list[dict] = []
            for hpp_river in river_relations:
                river_id = str(hpp_river["object_entity_id"])
                for station_river in station_rivers.get(river_id, []):
                    station_id = str(station_river["subject_entity_id"])
                    station = station_by_id.get(station_id)
                    if station is None:
                        continue
                    role, role_evidence = _station_role(str(station["station_name"]), hpp_names)
                    obs = observation_by_station.get(station_id) or {}
                    evidence = {
                        "derivation_rule": "same canonical river entity on two ACTIVE LOCATED_ON relations",
                        "hpp_river_relation": {
                            "relation_id": hpp_river["relation_id"],
                            "metadata": hpp_river.get("metadata") or {},
                        },
                        "station_river_relation": {
                            "relation_id": station_river["relation_id"],
                            "metadata": station_river.get("metadata") or {},
                        },
                        "role_evidence": role_evidence,
                        "prohibited_derivations_not_used": [
                            "nearest_station", "nearest_river", "fuzzy_name_identity"
                        ],
                    }
                    link = {
                        "link_id": _link_id(hpp_id, station_id, river_id),
                        "hpp_entity_id": hpp_id,
                        "station_entity_id": station_id,
                        "river_entity_id": river_id,
                        "station_role": role,
                        "derivation_method": "SHARED_SOURCE_BACKED_CANONICAL_RIVER",
                        "evidence": evidence,
                    }
                    links.append(link)
                    related_station_rows.append({
                        "station_entity_id": station_id,
                        "station_name": station["station_name"],
                        "post_code": station.get("post_code"),
                        "river_entity_id": river_id,
                        "river_name": hpp_river["object_name"],
                        "role": role,
                        "role_evidence": role_evidence,
                        "observation_count_2024_plus": int(obs.get("observation_count") or 0),
                        "parameters": obs.get("parameters") or [],
                        "period_start": obs.get("period_start"),
                        "period_end": obs.get("period_end"),
                        "link_evidence": evidence,
                    })

            blockers: list[str] = []
            if not river_relations:
                blockers.append("NO_SOURCE_BACKED_HPP_RIVER_RELATION")
            if not reservoir_relations:
                blockers.append("NO_SOURCE_BACKED_HPP_RESERVOIR_RELATION")
            if river_relations and not related_station_rows:
                blockers.append("NO_STATION_ON_CONFIRMED_CANONICAL_RIVER")
            if related_station_rows and not any(
                row["observation_count_2024_plus"] > 0 for row in related_station_rows
            ):
                blockers.append("NO_2024_PLUS_HYDROLOGY_ON_CONFIRMED_RIVER")
            if hpp_id not in generation_by_hpp:
                blockers.append("NO_2024_PLUS_GENERATION_IN_PERMITTED_EVIDENCE")

            records.append({
                "hpp_entity_id": hpp_id,
                "hpp_name": hpp["hpp_name"],
                "capacity_mw": hpp.get("capacity_mw"),
                "river_relations": [{
                    "entity_id": row["object_entity_id"],
                    "name": row["object_name"],
                    "relation_id": row["relation_id"],
                    "metadata": row.get("metadata") or {},
                } for row in river_relations],
                "reservoir_relations": [{
                    "entity_id": row["object_entity_id"],
                    "name": row["object_name"],
                    "relation_id": row["relation_id"],
                    "metadata": row.get("metadata") or {},
                } for row in reservoir_relations],
                "relevant_stations": related_station_rows,
                "generation_2024_plus": generation_by_hpp.get(hpp_id),
                "blockers": blockers,
                "closure_status": "EVIDENCE_LINKED" if related_station_rows else "BLOCKED",
            })

        existing_links = {
            str(row["link_id"]): row for row in _rows(connection, """
              SELECT link_id, hpp_entity_id, station_entity_id, river_entity_id,
                     station_role, derivation_method, evidence
              FROM bridge_hpp_hydrology_station
            """)
        }
        desired_links = {row["link_id"]: row for row in links}
        stale_ids = sorted(set(existing_links) - set(desired_links))
        if stale_ids:
            connection.execute(
                text("DELETE FROM bridge_hpp_hydrology_station WHERE link_id = ANY(:ids)"),
                {"ids": stale_ids},
            )
        changed_links = []
        for link_id, row in desired_links.items():
            previous = existing_links.get(link_id)
            if previous is None or any(
                previous.get(key) != row.get(key)
                for key in (
                    "hpp_entity_id", "station_entity_id", "river_entity_id",
                    "station_role", "derivation_method", "evidence",
                )
            ):
                changed_links.append(row)
        if changed_links:
            connection.execute(text("""
              INSERT INTO bridge_hpp_hydrology_station (
                link_id, hpp_entity_id, station_entity_id, river_entity_id,
                station_role, derivation_method, evidence, updated_at
              ) VALUES (
                :link_id, :hpp_entity_id, :station_entity_id, :river_entity_id,
                :station_role, :derivation_method, CAST(:evidence AS JSONB), NOW()
              )
              ON CONFLICT (link_id) DO UPDATE SET
                station_role=EXCLUDED.station_role,
                derivation_method=EXCLUDED.derivation_method,
                evidence=EXCLUDED.evidence,
                updated_at=NOW()
            """), [{**row, "evidence": json.dumps(row["evidence"], ensure_ascii=False, default=str)}
                    for row in changed_links])
        load_delta = {
            "inserted": sum(link_id not in existing_links for link_id in desired_links),
            "updated": sum(link_id in existing_links for link_id in (row["link_id"] for row in changed_links)),
            "deleted": len(stale_ids),
        }

        view_counts = {
            name: int(connection.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one())
            for name in (
                "vw_hpp_hydrology_closure", "vw_hpp_hydrology_daily",
                "vw_hpp_hydrology_monthly", "vw_hpp_hydrology_quarterly",
                "vw_hpp_hydrology_quarterly_features",
                "vw_hpp_hydrology_quarterly_association",
            )
        }
        invariant_counts = {
            "duplicate_links": int(connection.execute(text("""
              SELECT COUNT(*) FROM (
                SELECT hpp_entity_id, station_entity_id, river_entity_id
                FROM bridge_hpp_hydrology_station
                GROUP BY 1,2,3 HAVING COUNT(*) > 1
              ) duplicates
            """)).scalar_one()),
            "unsupported_derivation": int(connection.execute(text("""
              SELECT COUNT(*) FROM bridge_hpp_hydrology_station
              WHERE derivation_method <> 'SHARED_SOURCE_BACKED_CANONICAL_RIVER'
            """)).scalar_one()),
            "broken_relation_chain": int(connection.execute(text("""
              SELECT COUNT(*) FROM bridge_hpp_hydrology_station b
              WHERE NOT EXISTS (
                SELECT 1 FROM bridge_energy_relation r
                WHERE r.subject_entity_id=b.hpp_entity_id
                  AND r.object_entity_id=b.river_entity_id
                  AND r.predicate='LOCATED_ON' AND r.relation_status='ACTIVE'
              ) OR NOT EXISTS (
                SELECT 1 FROM bridge_energy_relation r
                WHERE r.subject_entity_id=b.station_entity_id
                  AND r.object_entity_id=b.river_entity_id
                  AND r.predicate='LOCATED_ON' AND r.relation_status='ACTIVE'
              )
            """)).scalar_one()),
            "coverage_ratio_out_of_range": int(connection.execute(text("""
              SELECT COUNT(*) FROM (
                SELECT coverage_ratio FROM vw_hpp_hydrology_monthly
                UNION ALL
                SELECT coverage_ratio FROM vw_hpp_hydrology_quarterly
              ) coverage
              WHERE coverage_ratio < 0 OR coverage_ratio > 1
            """)).scalar_one()),
        }
        data_revision_at = connection.execute(text("""
          SELECT MAX(value) FROM (
            SELECT MAX(updated_at) AS value FROM bridge_energy_relation
            UNION ALL SELECT MAX(updated_at) FROM bridge_hpp_hydrology_station
            UNION ALL SELECT MAX(updated_at) FROM fact_observation
            UNION ALL SELECT MAX(updated_at) FROM fact_hydropower_generation_quarterly
          ) revisions
        """)).scalar_one()

    payload = {
        "generated_at": data_revision_at.isoformat() if data_revision_at else None,
        "scope": "Ile-Balkhash Basin",
        "period_start": "2024-01-01",
        "contract": {
            "identity_rule": "shared ACTIVE source-backed LOCATED_ON canonical river",
            "forbidden": ["proximity identity", "nearest river", "fuzzy name identity"],
            "coverage_threshold": 0.75,
            "generation_resolution": "quarterly values join only exact quarters; no daily/monthly downscaling",
            "causality": "associations are statistical and must not be described as causal",
        },
        "summary": {
            "hpp_total": len(records),
            "hpp_with_confirmed_river": sum(bool(row["river_relations"]) for row in records),
            "hpp_with_confirmed_reservoir": sum(bool(row["reservoir_relations"]) for row in records),
            "hpp_with_relevant_stations": sum(bool(row["relevant_stations"]) for row in records),
            "hpp_with_2024_plus_generation": sum(bool(row["generation_2024_plus"]) for row in records),
            "derived_hpp_station_links": len(links),
            "canonical_station_river_relations_projected": projected_station_relations,
            "bridge_load_delta": load_delta,
            "station_role_counts": {
                role: sum(link["station_role"] == role for link in links)
                for role in sorted({link["station_role"] for link in links})
            },
            "view_counts": view_counts,
            "invariants": invariant_counts,
        },
        "records": records,
    }
    return payload


def _csv(payload: dict) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow([
        "hpp_entity_id", "hpp_name", "river_count", "reservoir_count",
        "relevant_station_count", "generation_2024_plus", "closure_status", "blockers",
    ])
    for row in payload["records"]:
        writer.writerow([
            row["hpp_entity_id"], row["hpp_name"], len(row["river_relations"]),
            len(row["reservoir_relations"]), len(row["relevant_stations"]),
            bool(row["generation_2024_plus"]), row["closure_status"],
            "|".join(row["blockers"]),
        ])
    return stream.getvalue()


def main() -> int:
    payload = collect_and_load()
    OUT.mkdir(parents=True, exist_ok=True)
    # ``generated_at`` is the immutable creation time of this audit artifact,
    # not the execution time of an idempotent refresh. Preserve it on rebuild.
    if JSON_PATH.is_file():
        existing = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        payload["generated_at"] = existing.get("generated_at") or payload["generated_at"]
    JSON_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    CSV_PATH.write_text(_csv(payload), encoding="utf-8-sig", newline="")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
