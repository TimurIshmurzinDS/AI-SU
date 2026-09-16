"""Exact KG canonical path to DWH facts; shared river is not a reservoir gauge."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from backend.analytics import service as analytics
from .association import association_result, pair_observations

ENTITY_PREFIX = "https://aiforenergy.kz/id/entity/"


def discover_station_paths(reservoir_iri: str) -> list[dict]:
    reservoir = analytics.graph_entity(reservoir_iri)
    if reservoir.get("type") != "Reservoir":
        raise ValueError("CANONICAL_RESERVOIR_REQUIRED")
    rivers = [p["value"] for p in reservoir.get("properties", [])
              if str(p.get("predicate", "")).endswith("locatedOn")
              and str(p.get("value", "")).startswith(ENTITY_PREFIX)]
    paths = []
    for river_iri in rivers[:3]:
        river = analytics.graph_entity(river_iri)
        if river.get("type") != "River":
            continue
        for incoming in river.get("incoming", [])[:150]:
            station_iri = incoming.get("subject")
            if not str(station_iri).startswith(ENTITY_PREFIX) or str(station_iri) == reservoir_iri:
                continue
            if incoming.get("predicate_label", "").casefold() != "locatedon":
                continue
            station = analytics.graph_entity(station_iri)
            if station.get("type") == "HydrologicalStation":
                paths.append({"reservoir_iri": reservoir_iri, "river_iri": river_iri,
                              "station_iri": station_iri, "station_entity_id": station_iri[len(ENTITY_PREFIX):],
                              "predicate_path": ["locatedOn", "inverse:locatedOn"],
                              "linkage_status": "SAME_RIVER_ONLY"})
    return paths


def station_observations(path: dict, start: date, end: date, *, parameter: str = "water_level") -> list[dict]:
    if path.get("linkage_status") != "SAME_RIVER_ONLY" or parameter not in {"water_level", "discharge"}:
        raise ValueError("UNSUPPORTED_LINKAGE_OR_PARAMETER")
    if end < start or (end - start).days > 366:
        raise ValueError("DWH_WINDOW_LIMIT")
    station_id = path["station_entity_id"]
    if path["station_iri"] != ENTITY_PREFIX + station_id:
        raise ValueError("CANONICAL_STATION_MISMATCH")
    eng = analytics.engine()
    try:
        with eng.connect() as connection:
            rows = connection.execute(text("""
                SELECT f.canonical_fact_id, f.entity_id, f.observation_date,
                       f.value_numeric, COALESCE(f.unit,p.canonical_unit) AS unit,
                       p.parameter_name
                FROM fact_observation f JOIN dim_parameter p ON p.parameter_id=f.parameter_id
                WHERE f.entity_id=:station_id AND p.parameter_name=:parameter
                  AND f.observation_date BETWEEN :start AND :end
                  AND f.value_numeric IS NOT NULL
                ORDER BY f.observation_date, f.canonical_fact_id LIMIT 300
            """), {"station_id": station_id, "parameter": parameter,
                   "start": start, "end": end}).mappings().all()
        return [{"evidence_id": str(row["canonical_fact_id"]),
                 "station_entity_id": str(row["entity_id"]),
                 "datetime": str(row["observation_date"]),
                 "value": float(row["value_numeric"]), "unit": row["unit"],
                 "parameter": row["parameter_name"]} for row in rows]
    finally:
        eng.dispose()


def cross_store_package(execution: dict, *, tolerance_hours: float = 48,
                        parameter: str = "water_level") -> dict:
    if execution.get("state") != "COMPLETED":
        return {"state": "PARTIAL", "reason": "REAL_EO_OBSERVATIONS_REQUIRED"}
    eo_rows = [{"evidence_id": item["computation"]["computation_id"],
                "datetime": item["scene"]["datetime"], "area_m2": item["area_m2"]}
               for item in execution["observations"]]
    if not eo_rows:
        return {"state": "PARTIAL", "reason": "REAL_EO_OBSERVATIONS_REQUIRED"}
    paths = discover_station_paths(execution["entity_iri"])
    if not paths:
        return {"state": "PARTIAL", "reason": "NO_KG_STATION_PATH"}
    dates = [date.fromisoformat(item["datetime"][:10]) for item in eo_rows]
    start, end = min(dates) - timedelta(days=7), max(dates) + timedelta(days=7)
    if (end - start).days > 366:
        return {"state": "PARTIAL", "reason": "DWH_WINDOW_LIMIT"}
    station_packages = []
    for path in paths:
        dwh = station_observations(path, start, end, parameter=parameter)
        pairs, alignments = pair_observations(eo_rows, dwh, tolerance_hours=tolerance_hours)
        analysis = association_result(pairs, reservoir_entity_id=execution["entity_iri"],
                                      station_entity_id=path["station_entity_id"],
                                      relation_status=path["linkage_status"],
                                      tolerance_hours=tolerance_hours)
        station_packages.append({"path": path, "available_dwh_observations": len(dwh),
                                 "paired_observations": pairs,
                                 "alignment": [item.__dict__ for item in alignments],
                                 "association": analysis.__dict__})
    return {"state": "PARTIAL", "reason": "SAME_RIVER_NOT_RESERVOIR_GAUGE",
            "stations": station_packages}
