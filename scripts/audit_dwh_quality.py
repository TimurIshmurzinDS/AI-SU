"""Persist the DWH observation/provenance quality contract."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.analytics.service import engine

OUT = ROOT / "AI-For-Energy-parser/storage/orchestration/audit"


def rows(connection, sql: str) -> list[dict]:
    return [dict(row._mapping) for row in connection.execute(text(sql))]


def scalar(connection, sql: str) -> int:
    return int(connection.execute(text(sql)).scalar() or 0)


def main() -> None:
    with engine().connect() as connection:
        summary = {
            "observations_total": scalar(connection, "SELECT COUNT(*) FROM fact_observation"),
            "observations_2024_plus": scalar(connection, "SELECT COUNT(*) FROM fact_observation WHERE observation_date >= DATE '2024-01-01'"),
            "with_provenance": scalar(connection, "SELECT COUNT(DISTINCT canonical_fact_id) FROM fact_provenance"),
            "without_provenance": scalar(connection, "SELECT COUNT(*) FROM fact_observation f WHERE NOT EXISTS (SELECT 1 FROM fact_provenance p WHERE p.canonical_fact_id=f.canonical_fact_id)"),
            "null_dates": scalar(connection, "SELECT COUNT(*) FROM fact_observation WHERE observation_date IS NULL"),
            "null_entities": scalar(connection, "SELECT COUNT(*) FROM fact_observation WHERE entity_id IS NULL"),
            "orphan_provenance": scalar(connection, "SELECT COUNT(*) FROM fact_provenance p LEFT JOIN fact_observation f USING(canonical_fact_id) WHERE f.canonical_fact_id IS NULL"),
            "duplicate_natural_key_groups": scalar(connection, """
                SELECT COUNT(*) FROM (
                  SELECT entity_id, parameter_id, observation_date, value_numeric, value_text, value_json, unit
                  FROM fact_observation GROUP BY 1,2,3,4,5,6,7 HAVING COUNT(*) > 1
                ) d
            """),
            "unit_inconsistency_parameter_groups": scalar(connection, """
                SELECT COUNT(*) FROM (
                  SELECT parameter_id FROM fact_observation
                  WHERE unit IS NOT NULL GROUP BY parameter_id HAVING COUNT(DISTINCT unit) > 1
                ) u
            """),
            "water_quality_summary_facts": scalar(connection, "SELECT COUNT(*) FROM fact_water_quality_summary"),
            "water_quality_summary_provenance": scalar(connection, "SELECT COUNT(*) FROM fact_water_quality_provenance"),
            "water_quality_summary_without_provenance": scalar(connection, """
                SELECT COUNT(*) FROM fact_water_quality_summary f
                WHERE NOT EXISTS (SELECT 1 FROM fact_water_quality_provenance p WHERE p.summary_fact_id=f.summary_fact_id)
            """),
        }
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "window_start": "2024-01-01",
            "summary": summary,
            "scope_contract": {
                "note": (
                    "Basin membership is resolved first through bridge_hydro_scope_entity, then through "
                    "fact-level explicit-region/context classification, then entity-level OUT_OF_SCOPE. "
                    "Only rows without any of those evidence paths remain UNRESOLVED_SCOPE."
                ),
                "counts": rows(connection, """
                    SELECT CASE
                             WHEN b.entity_id IS NOT NULL THEN 'BASIN_ENTITY_LINKED'
                             WHEN f.canonical_metadata->>'scope_status' = 'BASIN_DIRECT' THEN 'BASIN_DIRECT'
                             WHEN f.canonical_metadata->>'scope_status' = 'NATIONAL_CONTEXT' THEN 'NATIONAL_CONTEXT'
                             WHEN f.canonical_metadata->>'scope_status' = 'GLOBAL_CONTEXT' THEN 'GLOBAL_CONTEXT'
                             WHEN f.canonical_metadata->>'scope_status' = 'OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
                             WHEN e.metadata->>'scope_status' = 'OUT_OF_SCOPE' THEN 'OUT_OF_SCOPE'
                             ELSE 'UNRESOLVED_SCOPE'
                           END scope,
                           COUNT(*) count
                    FROM fact_observation f
                    JOIN dim_entity e ON e.entity_id=f.entity_id
                    LEFT JOIN bridge_hydro_scope_entity b ON b.entity_id=f.entity_id
                    GROUP BY 1 ORDER BY 1
                """),
            },
            "by_source": rows(connection, """
                SELECT COALESCE(s.source_name, p.source_id, 'UNKNOWN') source, COUNT(DISTINCT p.canonical_fact_id) observations
                FROM fact_provenance p LEFT JOIN dim_source s ON s.source_id=p.source_id
                GROUP BY 1 ORDER BY 2 DESC,1
            """),
            "by_parameter": rows(connection, """
                SELECT p.domain, p.parameter_name, COUNT(*) observations, COUNT(DISTINCT f.entity_id) entities,
                       ARRAY_AGG(DISTINCT f.unit) FILTER (WHERE f.unit IS NOT NULL) units
                FROM fact_observation f JOIN dim_parameter p USING(parameter_id)
                GROUP BY 1,2 ORDER BY 3 DESC,1,2
            """),
            "by_year": rows(connection, """
                SELECT EXTRACT(YEAR FROM observation_date)::int observation_year, COUNT(*) observations
                FROM fact_observation WHERE observation_date IS NOT NULL GROUP BY 1 ORDER BY 1
            """),
            "by_month_2024_plus": rows(connection, """
                SELECT TO_CHAR(observation_date,'YYYY-MM') AS observation_month, COUNT(*) observations
                FROM fact_observation WHERE observation_date >= DATE '2024-01-01' GROUP BY 1 ORDER BY 1
            """),
            "top_stations": rows(connection, """
                SELECT s.post_code, e.canonical_name AS station_name, COUNT(*) observations,
                       MIN(f.observation_date) first_date, MAX(f.observation_date) last_date
                FROM fact_observation f JOIN dim_hydrological_station s ON s.station_entity_id=f.entity_id
                JOIN dim_entity e ON e.entity_id=f.entity_id GROUP BY 1,2 ORDER BY 3 DESC,1
            """),
            "water_quality": rows(connection, """
                SELECT p.parameter_name, f.unit, EXTRACT(YEAR FROM f.observation_date)::int observation_year,
                       COUNT(*) observations, COUNT(DISTINCT f.entity_id) entities
                FROM fact_observation f JOIN dim_parameter p USING(parameter_id)
                WHERE f.domain='water_quality' OR p.domain='water_quality'
                GROUP BY 1,2,3 ORDER BY 1,3,2
            """),
        }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "dwh_quality.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = ["# DWH quality", "", "| Metric | Count |", "|---|---:|"]
    lines.extend(f"| {key} | {value} |" for key, value in summary.items())
    lines += ["", "Water-quality rows remain zero until the validated entity/date semantics are projectable."]
    (OUT / "dwh_quality.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
