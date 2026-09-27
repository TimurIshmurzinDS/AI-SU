"""Emit the acceptance-coverage counters for the Ile-Balkhash application."""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.analytics.map_service import map_features
from backend.analytics.service import engine, graph_summary


QUERIES = {
    "stations": """SELECT COUNT(*) FROM dim_hydrological_station s
        JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id""",
    "stations_with_coordinates": """SELECT COUNT(*) FROM dim_hydrological_station s
        JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
        WHERE s.latitude IS NOT NULL AND s.longitude IS NOT NULL""",
    "stations_with_observations": """SELECT COUNT(DISTINCT o.entity_id)
        FROM fact_observation o JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
        JOIN dim_entity e ON e.entity_id=o.entity_id WHERE e.entity_type='hydrological_station'""",
    "station_observations": """SELECT COUNT(*) FROM fact_observation o
        JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
        JOIN dim_entity e ON e.entity_id=o.entity_id WHERE e.entity_type='hydrological_station'""",
    "station_map_points": "SELECT COUNT(*) FROM vw_hydro_scope_station_map",
    "hydropost_observation_view_rows": "SELECT COUNT(*) FROM vw_hydropost_observations",
    "hydropost_observation_view_stations": "SELECT COUNT(DISTINCT station_name) FROM vw_hydropost_observations",
    "hpps": "SELECT COUNT(*) FROM dim_energy_facility WHERE facility_type='hydropower_plant'",
    "hpps_with_coordinates": """SELECT COUNT(*) FROM dim_energy_facility
        WHERE facility_type='hydropower_plant' AND latitude IS NOT NULL AND longitude IS NOT NULL""",
    "hpps_with_capacity": """SELECT COUNT(*) FROM dim_energy_facility
        WHERE facility_type='hydropower_plant' AND capacity_mw IS NOT NULL""",
    "hpps_with_annual_generation": "SELECT COUNT(DISTINCT station_entity_id) FROM fact_hydropower_generation_annual",
    "annual_generation_observations": "SELECT COUNT(*) FROM fact_hydropower_generation_annual",
    "hpps_with_any_generation": """SELECT COUNT(DISTINCT entity_id) FROM (
        SELECT station_entity_id AS entity_id FROM fact_hydropower_generation_annual
        UNION SELECT station_entity_id AS entity_id FROM fact_hydropower_generation_quarterly
    ) q""",
    "waterbodies": """SELECT COUNT(*) FROM dim_entity e JOIN bridge_hydro_scope_entity b USING(entity_id)
        WHERE e.entity_type IN ('lake','reservoir')""",
    "lakes": """SELECT COUNT(*) FROM dim_entity e JOIN bridge_hydro_scope_entity b USING(entity_id)
        WHERE e.entity_type='lake'""",
    "reservoirs": """SELECT COUNT(*) FROM dim_entity e JOIN bridge_hydro_scope_entity b USING(entity_id)
        WHERE e.entity_type='reservoir'""",
    "scope_entities": "SELECT COUNT(*) FROM bridge_hydro_scope_entity",
}


def collect() -> dict:
    with engine().connect() as connection:
        dwh = {name: int(connection.execute(text(sql)).scalar_one()) for name, sql in QUERIES.items()}
        station_rows = list(connection.execute(text(
            "SELECT station_entity_id, station_name FROM vw_hydro_scope_station_map"
        )))
        dwh["scope_entity_types"] = {
            str(row.entity_type): int(row.n)
            for row in connection.execute(text("""
                SELECT e.entity_type, COUNT(1) AS n
                FROM dim_entity e JOIN bridge_hydro_scope_entity b USING(entity_id)
                GROUP BY e.entity_type ORDER BY e.entity_type
            """))
        }
        station_gaps = {
            "missing_coordinates": [dict(row._mapping) for row in connection.execute(text("""
                SELECT s.station_entity_id AS entity_id, s.post_code, s.station_name,
                       s.water_object_name, s.station_kind, s.station_status
                FROM dim_hydrological_station s
                JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
                WHERE s.latitude IS NULL OR s.longitude IS NULL
                ORDER BY s.post_code
            """))],
            "missing_observations": [dict(row._mapping) for row in connection.execute(text("""
                SELECT s.station_entity_id AS entity_id, s.post_code, s.station_name,
                       s.water_object_name, s.station_kind, s.station_status,
                       (s.latitude IS NOT NULL AND s.longitude IS NOT NULL) AS has_coordinates
                FROM dim_hydrological_station s
                JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
                WHERE NOT EXISTS (
                    SELECT 1 FROM fact_observation o WHERE o.entity_id=s.station_entity_id
                )
                ORDER BY s.post_code
            """))],
        }
        station_gaps["active_missing_observations"] = [
            row for row in station_gaps["missing_observations"]
            if str(row.get("station_status") or "").casefold() == "действует"
        ]
        hpp_gaps = {
            "missing_coordinates": [dict(row._mapping) for row in connection.execute(text("""
                SELECT f.entity_id, e.canonical_name AS name, f.facility_status
                FROM dim_energy_facility f JOIN dim_entity e USING(entity_id)
                WHERE f.facility_type='hydropower_plant'
                  AND (f.latitude IS NULL OR f.longitude IS NULL)
                ORDER BY e.canonical_name
            """))],
            "missing_capacity": [dict(row._mapping) for row in connection.execute(text("""
                SELECT f.entity_id, e.canonical_name AS name, f.facility_status
                FROM dim_energy_facility f JOIN dim_entity e USING(entity_id)
                WHERE f.facility_type='hydropower_plant' AND f.capacity_mw IS NULL
                ORDER BY e.canonical_name
            """))],
            "missing_generation": [dict(row._mapping) for row in connection.execute(text("""
                SELECT f.entity_id, e.canonical_name AS name, f.facility_status
                FROM dim_energy_facility f JOIN dim_entity e USING(entity_id)
                WHERE f.facility_type='hydropower_plant'
                  AND NOT EXISTS (
                    SELECT 1 FROM fact_hydropower_generation_annual a
                    WHERE a.station_entity_id=f.entity_id
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM fact_hydropower_generation_quarterly q
                    WHERE q.station_entity_id=f.entity_id
                  )
                ORDER BY e.canonical_name
            """))],
        }
        non_operational = {"announced", "pre-construction", "construction", "shelved", "cancelled"}
        hpp_gaps["operational_missing_generation"] = [
            row for row in hpp_gaps["missing_generation"]
            if str(row.get("facility_status") or "").strip().casefold() not in non_operational
        ]
    graph = graph_summary()
    mapped = map_features(limit=7000)
    mapped_station_ids = {
        str(feature.get("canonical_entity_id")) for feature in mapped.get("features", [])
        if feature.get("category") == "station"
    }
    missing_map_stations = [
        {"entity_id": str(row.station_entity_id), "name": str(row.station_name)}
        for row in station_rows if str(row.station_entity_id) not in mapped_station_ids
    ]
    dwh_station_ids = {str(row.station_entity_id) for row in station_rows}
    extra_map_stations = [
        {"entity_id": str(feature.get("canonical_entity_id")), "name": str(feature.get("label"))}
        for feature in mapped.get("features", [])
        if feature.get("category") == "station"
        and str(feature.get("canonical_entity_id")) not in dwh_station_ids
    ]
    station_id_counts = Counter(
        str(feature.get("canonical_entity_id")) for feature in mapped.get("features", [])
        if feature.get("category") == "station"
    )
    parser_root = Path(__file__).resolve().parents[1] / "AI-For-Energy-parser"
    hydro_resolution = json.loads((parser_root / "storage/orchestration/source_closure/hydrolakes_resolution.json").read_text(encoding="utf-8"))
    entities = sum(1 for line in (parser_root / "storage/canonical/entities.jsonl").open(encoding="utf-8")
                   if line.strip() and json.loads(line).get("metadata", {}).get("human_graph_hidden"))
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin — Kazakhstan",
        "dwh": dwh,
        "station_gaps": station_gaps,
        "hpp_gaps": hpp_gaps,
        "hydrolakes": {key: hydro_resolution[key] for key in (
            "basin_features", "named_features", "canonical_matches", "unnamed_reference_features"
        )},
        "kg": {key: graph.get(key) for key in (
            "status", "semantic_triples", "provenance_triples", "knowledge_triples",
            "instance_count", "domain_relation_count"
        )},
        "gis": {"features": len(mapped.get("features", [])), "categories": mapped.get("categories", {}),
                "missing_station_points": missing_map_stations,
                "extra_station_points": extra_map_stations,
                "duplicate_station_entity_ids": {
                    key: value for key, value in station_id_counts.items() if value > 1
                }},
        "out_of_basin_hidden_entities": entities,
    }


if __name__ == "__main__":
    result = collect()
    output = Path("AI-For-Energy-parser/storage/orchestration/basin_coverage/latest.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
