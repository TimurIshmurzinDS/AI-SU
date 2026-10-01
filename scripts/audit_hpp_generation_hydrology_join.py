"""Forensic, read-only audit of the HPP-generation-hydrology join."""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

from sqlalchemy import text


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.analytics.service import engine  # noqa: E402


HPP_MATRIX_SQL = """
WITH hpps AS (
  SELECT f.entity_id AS hpp_entity_id, e.canonical_name
  FROM dim_energy_facility f
  JOIN dim_entity e ON e.entity_id=f.entity_id
  WHERE f.facility_type='hydropower_plant'
), annual AS (
  SELECT station_entity_id AS hpp_entity_id, COUNT(*) AS annual_count,
         MIN(MAKE_DATE(year,1,1)) AS period_start,
         MAX(MAKE_DATE(year,12,31)) AS period_end
  FROM fact_hydropower_generation_annual WHERE year >= 2024 GROUP BY 1
), quarterly AS (
  SELECT station_entity_id AS hpp_entity_id, COUNT(*) AS quarterly_count,
         MIN(MAKE_DATE(year,(quarter-1)*3+1,1)) AS period_start,
         MAX((MAKE_DATE(year,(quarter-1)*3+1,1) + INTERVAL '3 months - 1 day')::DATE) AS period_end
  FROM fact_hydropower_generation_quarterly WHERE year >= 2024 GROUP BY 1
), links AS (
  SELECT hpp_entity_id, COUNT(DISTINCT station_entity_id) AS linked_station_count
  FROM bridge_hpp_hydrology_station GROUP BY 1
), daily AS (
  SELECT hpp_entity_id, COUNT(*) AS hydrology_daily_count
  FROM vw_hpp_hydrology_daily GROUP BY 1
), hydro_q AS (
  SELECT hpp_entity_id, COUNT(*) AS hydrology_quarterly_count,
         COUNT(DISTINCT quarter_start) AS hydrology_distinct_quarters,
         COUNT(DISTINCT quarter_start) FILTER (WHERE generation_value IS NOT NULL) AS overlapping_quarters
  FROM vw_hpp_hydrology_quarterly GROUP BY 1
)
SELECT h.hpp_entity_id AS canonical_hpp_id, h.canonical_name,
       COALESCE(a.annual_count,0) AS generation_annual_count,
       COALESCE(q.quarterly_count,0) AS generation_quarterly_count,
       LEAST(a.period_start,q.period_start) AS generation_period_start,
       GREATEST(a.period_end,q.period_end) AS generation_period_end,
       COALESCE(l.linked_station_count,0) AS linked_station_count,
       COALESCE(d.hydrology_daily_count,0) AS hydrology_daily_count,
       COALESCE(hq.hydrology_quarterly_count,0) AS hydrology_quarterly_count,
       COALESCE(hq.hydrology_distinct_quarters,0) AS hydrology_distinct_quarters,
       COALESCE(hq.overlapping_quarters,0) AS overlapping_quarters
FROM hpps h
LEFT JOIN annual a USING (hpp_entity_id)
LEFT JOIN quarterly q USING (hpp_entity_id)
LEFT JOIN links l USING (hpp_entity_id)
LEFT JOIN daily d USING (hpp_entity_id)
LEFT JOIN hydro_q hq USING (hpp_entity_id)
ORDER BY h.canonical_name, h.hpp_entity_id
"""

GENERATION_MAPPING_SQL = """
WITH facts AS (
  SELECT 'ANNUAL'::TEXT AS resolution, station_entity_id, year, NULL::INTEGER AS quarter,
         source_name, source_row
  FROM fact_hydropower_generation_annual WHERE year >= 2024
  UNION ALL
  SELECT 'QUARTERLY', station_entity_id, year, quarter, source_name, source_row
  FROM fact_hydropower_generation_quarterly WHERE year >= 2024
)
SELECT f.resolution, f.source_name AS source_dataset, f.source_row,
       f.station_entity_id AS canonical_hpp_id, e.canonical_name,
       ARRAY_REMOVE(ARRAY_AGG(DISTINCT a.alias ORDER BY a.alias),NULL) AS source_aliases,
       COUNT(*) AS row_count, MIN(f.year) AS period_start_year, MAX(f.year) AS period_end_year,
       ARRAY_REMOVE(ARRAY_AGG(DISTINCT f.quarter ORDER BY f.quarter),NULL) AS quarters
FROM facts f
JOIN dim_entity e ON e.entity_id=f.station_entity_id
LEFT JOIN bridge_entity_alias a ON a.entity_id=f.station_entity_id
GROUP BY f.resolution,f.source_name,f.source_row,f.station_entity_id,e.canonical_name
ORDER BY e.canonical_name,f.resolution,f.source_row
"""

LINK_TRACE_SQL = """
WITH hydro AS (
  SELECT DISTINCT hpp_entity_id, station_entity_id, quarter_start
  FROM vw_hpp_hydrology_quarterly
), generation AS (
  SELECT station_entity_id AS hpp_entity_id,
         MAKE_DATE(year,(quarter-1)*3+1,1) AS quarter_start,
         COUNT(*) AS generation_rows
  FROM fact_hydropower_generation_quarterly
  WHERE year >= 2024 GROUP BY 1,2
)
SELECT b.hpp_entity_id AS canonical_hpp_id, he.canonical_name,
       b.station_entity_id, se.canonical_name AS station_name,
       h.quarter_start AS hydrology_quarter,
       g.quarter_start AS generation_quarter,
       COALESCE(g.generation_rows,0) AS generation_rows,
       (g.quarter_start IS NOT NULL) AS exact_quarter_match
FROM bridge_hpp_hydrology_station b
JOIN dim_entity he ON he.entity_id=b.hpp_entity_id
JOIN dim_entity se ON se.entity_id=b.station_entity_id
LEFT JOIN hydro h ON h.hpp_entity_id=b.hpp_entity_id AND h.station_entity_id=b.station_entity_id
LEFT JOIN generation g ON g.hpp_entity_id=b.hpp_entity_id AND g.quarter_start=h.quarter_start
ORDER BY he.canonical_name,se.canonical_name,h.quarter_start
"""

IDENTITY_COLLISION_SQL = """
WITH focus AS (
  SELECT e.entity_id, e.canonical_name AS name
  FROM dim_entity e
  WHERE e.entity_type='hydropower_plant' AND (
    LOWER(e.canonical_name) LIKE '%kapshagay%' OR LOWER(e.canonical_name) LIKE '%kerbulak%'
    OR LOWER(e.canonical_name) LIKE '%moynak%' OR LOWER(e.canonical_name) LIKE '%shelek%'
  )
  UNION
  SELECT a.entity_id, a.alias FROM bridge_entity_alias a
  JOIN dim_entity e ON e.entity_id=a.entity_id
  WHERE e.entity_type='hydropower_plant' AND (
    LOWER(e.canonical_name) LIKE '%kapshagay%' OR LOWER(e.canonical_name) LIKE '%kerbulak%'
    OR LOWER(e.canonical_name) LIKE '%moynak%' OR LOWER(e.canonical_name) LIKE '%shelek%'
  )
), quarterly_names AS (
  SELECT DISTINCT e.entity_id, e.canonical_name AS name
  FROM fact_hydropower_generation_quarterly g JOIN dim_entity e ON e.entity_id=g.station_entity_id
  WHERE g.year>=2024
  UNION
  SELECT DISTINCT a.entity_id, a.alias
  FROM fact_hydropower_generation_quarterly g JOIN bridge_entity_alias a ON a.entity_id=g.station_entity_id
  WHERE g.year>=2024
), normalized_focus AS (
  SELECT entity_id, name, REGEXP_REPLACE(LOWER(name),'[^[:alnum:]]+','','g') AS normalized_name FROM focus
), normalized_quarterly AS (
  SELECT entity_id, name, REGEXP_REPLACE(LOWER(name),'[^[:alnum:]]+','','g') AS normalized_name FROM quarterly_names
)
SELECT f.entity_id AS focus_hpp_id, f.name AS focus_name,
       q.entity_id AS quarterly_hpp_id, q.name AS quarterly_name, f.normalized_name
FROM normalized_focus f JOIN normalized_quarterly q USING (normalized_name)
WHERE f.entity_id<>q.entity_id AND LENGTH(f.normalized_name)>=6
ORDER BY f.entity_id,q.entity_id
"""


def _rows(connection, sql: str) -> list[dict]:
    return [dict(row._mapping) for row in connection.execute(text(sql))]


def _blocker(row: dict) -> str | None:
    annual = int(row["generation_annual_count"] or 0)
    quarterly = int(row["generation_quarterly_count"] or 0)
    stations = int(row["linked_station_count"] or 0)
    daily = int(row["hydrology_daily_count"] or 0)
    hydro_q = int(row["hydrology_quarterly_count"] or 0)
    overlap = int(row["overlapping_quarters"] or 0)
    if annual == 0 and quarterly == 0:
        return "NO_GENERATION"
    if quarterly == 0:
        return "NO_QUARTERLY_GENERATION"
    if stations == 0:
        return "NO_STATION_LINK"
    if daily == 0 or hydro_q == 0:
        return "NO_HYDROLOGY"
    if overlap == 0:
        return "NO_TEMPORAL_OVERLAP"
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with engine().connect() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        matrix = _rows(connection, HPP_MATRIX_SQL)
        mappings = _rows(connection, GENERATION_MAPPING_SQL)
        traces = _rows(connection, LINK_TRACE_SQL)
        identity_collisions = _rows(connection, IDENTITY_COLLISION_SQL)
        database_counts = dict(connection.execute(text("""
          SELECT
            (SELECT COUNT(*) FROM dim_energy_facility WHERE facility_type='hydropower_plant') AS hpp_count,
            (SELECT COUNT(*) FROM fact_hydropower_generation_annual WHERE year>=2024) AS annual_rows,
            (SELECT COUNT(*) FROM fact_hydropower_generation_quarterly WHERE year>=2024) AS quarterly_rows,
            (SELECT COUNT(DISTINCT station_entity_id) FROM (
               SELECT station_entity_id FROM fact_hydropower_generation_annual WHERE year>=2024
               UNION ALL
               SELECT station_entity_id FROM fact_hydropower_generation_quarterly WHERE year>=2024
             ) generation_entities) AS hpp_with_any_generation,
            (SELECT COUNT(DISTINCT station_entity_id) FROM fact_hydropower_generation_quarterly
             WHERE year>=2024) AS hpp_with_quarterly_generation,
            (SELECT COUNT(*) FROM bridge_hpp_hydrology_station) AS hpp_station_links,
            (SELECT COUNT(DISTINCT hpp_entity_id) FROM bridge_hpp_hydrology_station) AS linked_hpp_count,
            (SELECT COUNT(DISTINCT b.hpp_entity_id)
             FROM bridge_hpp_hydrology_station b
             JOIN fact_hydropower_generation_quarterly g ON g.station_entity_id=b.hpp_entity_id
             WHERE g.year>=2024) AS linked_hpp_with_quarterly_generation,
            (SELECT COUNT(*) FROM vw_hpp_hydrology_quarterly) AS analytical_quarterly_rows,
            (SELECT COUNT(*) FROM vw_hpp_hydrology_quarterly
             WHERE generation_value IS NOT NULL) AS analytical_rows_with_generation,
            (SELECT COUNT(*) FROM vw_hpp_hydrology_quarterly_association) AS association_rows,
            (SELECT COUNT(*) FROM vw_hpp_hydrology_quarterly_association
             WHERE paired_quarter_count>0) AS association_rows_with_pairs,
            (SELECT COUNT(*) FROM vw_hpp_hydrology_quarterly_association
             WHERE pearson_correlation IS NOT NULL) AS association_rows_with_correlation
        """)).one()._mapping)
    for row in matrix:
        row["entity_mapping_status"] = (
            "DIRECT_CANONICAL_QUARTERLY" if row["generation_quarterly_count"] else
            "DIRECT_CANONICAL_ANNUAL_ONLY" if row["generation_annual_count"] else
            "NO_GENERATION_MAPPING"
        )
        row["blocker"] = _blocker(row)
    linked_trace_summary = []
    by_pair: dict[tuple[str, str], list[dict]] = {}
    for row in traces:
        by_pair.setdefault((row["canonical_hpp_id"], row["station_entity_id"]), []).append(row)
    for pair_rows in by_pair.values():
        first = pair_rows[0]
        linked_trace_summary.append({
            "canonical_hpp_id": first["canonical_hpp_id"],
            "canonical_name": first["canonical_name"],
            "station_entity_id": first["station_entity_id"],
            "station_name": first["station_name"],
            "hydrology_quarters": sum(row["hydrology_quarter"] is not None for row in pair_rows),
            "generation_quarters": sum(row["generation_quarter"] is not None for row in pair_rows),
            "overlapping_quarters": sum(bool(row["exact_quarter_match"]) for row in pair_rows),
        })
    payload = {
        "contract": "read-only HPP-generation-hydrology forensic audit",
        "database_counts": database_counts,
        "hpp_matrix": matrix,
        "generation_source_mappings": mappings,
        "linked_hpp_station_quarter_trace": linked_trace_summary,
        "linked_hpp_station_quarter_rows": traces,
        "focus_identity_collision_candidates": identity_collisions,
        "focus_hpps": [
            row for row in matrix if any(token in row["canonical_name"].casefold()
            for token in ("kapshagay", "kerbulak", "moynak", "shelek"))
        ],
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        csv_path = args.output.with_suffix(".csv")
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(matrix[0]) if matrix else [])
        writer.writeheader()
        writer.writerows(matrix)
        csv_path.write_text(buffer.getvalue(), encoding="utf-8-sig")
    print(json.dumps({
        "database_counts": database_counts,
        "blockers": {name: sum(row["blocker"] == name for row in matrix) for name in (
            "NO_GENERATION", "NO_QUARTERLY_GENERATION", "NO_STATION_LINK", "NO_HYDROLOGY",
            "ENTITY_ID_MISMATCH", "TEMPORAL_ALIGNMENT_ERROR", "NO_TEMPORAL_OVERLAP", "OTHER",
        )},
        "focus_hpps": payload["focus_hpps"],
    }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
