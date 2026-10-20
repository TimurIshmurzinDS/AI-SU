"""Deterministic, explicitly non-causal satellite/hydrology comparison."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import text

from backend.analytics.service import engine

from .cross_store import discover_station_paths, station_observations
from .products import satellite_product, satellite_product_catalog


def _timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _hydrology_rows(
    entity_id: str,
    start: date,
    end: date,
    parameter: str | None,
) -> list[dict[str, Any]]:
    database = engine()
    direct: list[dict[str, Any]] = []
    try:
        query = """
            SELECT o.canonical_fact_id AS evidence_id, o.entity_id,
                   o.observation_date AS observed_at, p.parameter_name AS parameter,
                   o.value_numeric AS value, o.unit,
                   'SAME_ENTITY' AS relation_status,
                   'DIRECT' AS relation_evidence_type,
                   NULL::TEXT AS station_entity_id, NULL::TEXT AS station_name
            FROM fact_observation o
            JOIN dim_parameter p ON p.parameter_id=o.parameter_id
            WHERE o.entity_id=:entity_id
              AND o.observation_date BETWEEN :start AND :end
        """
        params: dict[str, Any] = {"entity_id": entity_id, "start": start, "end": end}
        if parameter:
            query += " AND p.parameter_name=:parameter"
            params["parameter"] = parameter
        with database.connect() as connection:
            direct = [dict(row) for row in connection.execute(text(query), params).mappings()]
    finally:
        database.dispose()
    if direct:
        return direct

    iri = f"https://aiforenergy.kz/id/entity/{entity_id}"
    related: list[dict[str, Any]] = []
    for path in discover_station_paths(iri):
        linkage = str(path.get("linkage_status") or "")
        rows = station_observations(path, start, end, parameter=parameter or "water_level")
        for row in rows:
            related.append(
                {
                    **row,
                    "observed_at": row.get("datetime") or row.get("observation_date"),
                    "relation_status": linkage,
                    "relation_evidence_type": path.get("evidence_type") or "INFERRED",
                    "station_name": path.get("station_name"),
                }
            )
    return related


def _rank(values: list[float]) -> np.ndarray:
    order = np.argsort(values)
    ranks = np.empty(len(values), dtype=float)
    ranks[order] = np.arange(1, len(values) + 1, dtype=float)
    return ranks


def _correlations(pairs: list[dict[str, Any]]) -> dict[str, float]:
    satellite = np.asarray([pair["satellite_value"] for pair in pairs], dtype=float)
    hydrology = np.asarray([pair["hydrology_value"] for pair in pairs], dtype=float)
    pearson = float(np.corrcoef(satellite, hydrology)[0, 1])
    spearman = float(np.corrcoef(_rank(satellite.tolist()), _rank(hydrology.tolist()))[0, 1])
    return {"pearson": round(pearson, 6), "spearman": round(spearman, 6)}


def compare_satellite_product(
    product_id: str,
    *,
    parameter: str | None = None,
    tolerance_hours: int = 72,
) -> dict[str, Any]:
    if not 1 <= tolerance_hours <= 720:
        raise ValueError("tolerance_hours must be between 1 and 720")
    selected = satellite_product(product_id)
    entity_id = selected["entity"]["entity_id"]
    if not entity_id:
        return {
            "product_id": product_id,
            "evidence_state": "ORPHANED_PRODUCT",
            "pairs": [],
            "sample_size": 0,
            "association": None,
            "exclusions": [{"product_id": product_id, "reason": "CANONICAL_ENTITY_ORPHANED"}],
        }
    history = satellite_product_catalog(entity_id=entity_id)["items"]
    acquired = [_timestamp(item["acquisition_datetime"]) for item in history]
    if not acquired:
        raise ValueError("satellite product history is empty")
    start = (min(acquired) - timedelta(hours=tolerance_hours)).date()
    end = (max(acquired) + timedelta(hours=tolerance_hours)).date()
    hydrology = _hydrology_rows(entity_id, start, end, parameter)

    direct_rows = [
        row for row in hydrology
        if not row.get("station_entity_id") and str(row.get("entity_id")) == entity_id
    ]
    station_rows = [
        row for row in hydrology
        if row.get("station_entity_id")
        and row.get("relation_status") == "VALIDATED_HYDROLOGICAL_LINK"
        and row.get("relation_evidence_type") in {"DIRECT", "COMPUTED"}
    ]
    if direct_rows:
        eligible = direct_rows
        join = {"type": "SAME_CANONICAL_ENTITY", "entity_id": entity_id}
    elif station_rows:
        station_id = str(station_rows[0]["station_entity_id"])
        eligible = [row for row in station_rows if str(row["station_entity_id"]) == station_id]
        join = {
            "type": "PROVEN_STATION_RELATION",
            "entity_id": entity_id,
            "station_entity_id": station_id,
            "station_name": station_rows[0].get("station_name"),
            "evidence_type": station_rows[0].get("relation_evidence_type"),
            "relation_status": "VALIDATED_HYDROLOGICAL_LINK",
        }
    else:
        return {
            "product_id": product_id,
            "entity_id": entity_id,
            "evidence_state": "INSUFFICIENT_LINKAGE" if hydrology else "NO_HYDROLOGY_OBSERVATIONS",
            "join": None,
            "pairs": [],
            "sample_size": 0,
            "association": None,
            "exclusions": [],
            "caveat": "No comparison is made without same-entity or proven-station evidence.",
        }

    exclusions: list[dict[str, str]] = []
    pairs: list[dict[str, Any]] = []
    for item in history:
        quality = item.get("quality") or {}
        valid = quality.get("valid_pixel_fraction")
        if valid is None or float(valid) < 0.6:
            exclusions.append({"product_id": item["product_id"], "reason": "LOW_VALID_PIXEL_COVERAGE"})
            continue
        if quality.get("processing") != "USABLE" or not str(
            quality.get("scientific_validation") or ""
        ).startswith("VALIDATED"):
            exclusions.append({"product_id": item["product_id"], "reason": "UNTRUSTED_SATELLITE_PRODUCT"})
            continue
        area = (item.get("roles") or {}).get("surface_area_observation") or {}
        if area.get("value") is None:
            exclusions.append({"product_id": item["product_id"], "reason": "MISSING_SURFACE_AREA"})
            continue
        sat_time = _timestamp(item["acquisition_datetime"])
        candidates = []
        for observation in eligible:
            try:
                observed = _timestamp(observation["observed_at"])
                value = float(observation["value"])
            except (KeyError, TypeError, ValueError):
                continue
            delta = abs((observed - sat_time).total_seconds()) / 3600
            candidates.append((delta, observed, str(observation.get("evidence_id") or ""), value, observation))
        if not candidates:
            exclusions.append({"product_id": item["product_id"], "reason": "NO_VALID_HYDROLOGY_VALUE"})
            continue
        delta, observed, evidence_id, value, observation = min(candidates)
        if delta > tolerance_hours:
            exclusions.append({"product_id": item["product_id"], "reason": "OUTSIDE_TOLERANCE_WINDOW"})
            continue
        pairs.append(
            {
                "product_id": item["product_id"],
                "satellite_time": sat_time.isoformat(),
                "satellite_value": float(area["value"]),
                "satellite_unit": area.get("unit"),
                "hydrology_evidence_id": evidence_id,
                "hydrology_time": observed.isoformat(),
                "hydrology_value": value,
                "hydrology_unit": observation.get("unit"),
                "parameter": observation.get("parameter"),
                "delta_hours": round(delta, 3),
            }
        )
    pairs.sort(key=lambda pair: (pair["satellite_time"], pair["product_id"]))
    enough = len(pairs) >= 3
    association = _correlations(pairs) if enough else None
    return {
        "product_id": product_id,
        "entity_id": entity_id,
        "evidence_state": "COMPLETED" if enough else "INSUFFICIENT_SAMPLE",
        "join": join,
        "tolerance_hours": tolerance_hours,
        "pairs": pairs,
        "sample_size": len(pairs),
        "time_range": {
            "start": pairs[0]["satellite_time"] if pairs else None,
            "end": pairs[-1]["satellite_time"] if pairs else None,
        },
        "association": association,
        "exclusions": exclusions,
        "summary": (
            f"Observed temporal association across {len(pairs)} paired samples."
            if enough
            else f"Only {len(pairs)} paired samples; no correlation reported."
        ),
        "caveat": "Correlation describes co-variation and does not establish causality.",
    }
