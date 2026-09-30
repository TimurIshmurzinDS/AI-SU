"""Deterministic task-specific projection of retrieved HPP evidence.

This module does not inspect expected answers.  It selects the source-backed
subrecord addressed by resolved task entities before applying the unchanged
token budget, preventing unrelated records from consuming the whole context.
"""
from __future__ import annotations

import json
from typing import Any


def _ids(items: list[dict[str, Any]]) -> list[str]:
    values: list[str] = []
    for item in items:
        for key in ("entity_id", "station_entity_id"):
            value = item.get(key)
            if value and str(value) not in values:
                values.append(str(value))
    return values


def project_hpp_evidence(task: dict[str, Any], evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    family = str((task.get("group") or {}).get("task_family") or "")
    if family not in {
        "linked_station_temporal_coverage", "generation_resolution",
        "hpp_topology", "hpp_hydrology_closure",
    } or len(evidence) != 1:
        return evidence
    source = evidence[0]
    try:
        payload = json.loads(str(source.get("content") or ""))
    except json.JSONDecodeError:
        return evidence
    result: dict[str, Any] = {
        "hpp_name": payload.get("hpp_name"),
        "capacity_mw": payload.get("capacity_mw"),
    }
    canonical_ids: list[str] = []
    if family == "linked_station_temporal_coverage":
        station_id = str((task.get("group") or {}).get("station") or "")
        station = next(
            (item for item in payload.get("relevant_stations") or []
             if str(item.get("station_entity_id") or "") == station_id),
            None,
        )
        if station is None:
            result["station_match"] = "NOT_FOUND_IN_SOURCE_EVIDENCE"
        else:
            canonical_ids.append(station_id)
            result["station"] = {
                key: station.get(key) for key in (
                    "station_name", "post_code", "river_name", "role", "role_evidence",
                    "observation_count_2024_plus", "parameters", "period_start", "period_end",
                )
            }
    elif family == "generation_resolution":
        result["generation_2024_plus"] = {
            key: (payload.get("generation_2024_plus") or {}).get(key)
            for key in ("fact_count", "period_start_year", "period_end_year", "resolutions", "units", "sources")
        }
    elif family == "hpp_topology":
        rivers = payload.get("river_relations") or []
        reservoirs = payload.get("reservoir_relations") or []
        canonical_ids.extend(_ids(rivers))
        canonical_ids.extend(_ids(reservoirs))
        result.update({
            "river_relations": [{"name": item.get("name")} for item in rivers],
            "reservoir_relations": [{"name": item.get("name")} for item in reservoirs],
            "blockers": payload.get("blockers") or [],
            "closure_status": payload.get("closure_status"),
        })
    else:
        stations = payload.get("relevant_stations") or []
        canonical_ids.extend(_ids(stations))
        result.update({
            "river_relations": [{"name": item.get("name")} for item in payload.get("river_relations") or []],
            "reservoir_relations": [{"name": item.get("name")} for item in payload.get("reservoir_relations") or []],
            "relevant_stations": [
                {
                    "station_name": item.get("station_name"), "role": item.get("role"),
                    "observation_count_2024_plus": item.get("observation_count_2024_plus"),
                }
                for item in stations
            ],
            "blockers": payload.get("blockers") or [],
            "closure_status": payload.get("closure_status"),
        })
    projected = dict(source)
    projected["stores"] = list(task.get("required_stores") or source.get("stores") or [])
    projected["canonical_entity_ids"] = canonical_ids
    projected["content"] = json.dumps(result, ensure_ascii=False, sort_keys=True)
    projected["projection"] = "TASK_SPECIFIC_SOURCE_BACKED_V026"
    return [projected]
