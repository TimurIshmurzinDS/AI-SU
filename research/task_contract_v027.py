"""Versioned task instructions for the v0.2.7 evidence-synthesis contract."""
from __future__ import annotations

from typing import Any


def instruction_for(task: dict[str, Any]) -> str | None:
    family = str((task.get("group") or {}).get("task_family") or "")
    if family == "linked_station_temporal_coverage":
        return (
            "Required answer fields: role, period_start, period_end, parameters. "
            "If observation_count_2024_plus is 0, decision must be INSUFFICIENT; "
            "otherwise it is SATISFIED. Preserve exact evidence values."
        )
    if family == "generation_resolution":
        return (
            "Required answer fields: fact_count, period_start_year, period_end_year, "
            "resolutions, sources, units. If fact_count is zero, decision is INSUFFICIENT; "
            "otherwise it is SATISFIED. Preserve exact values and do not downscale."
        )
    if family == "hpp_topology":
        return (
            "Required answer fields: river_relations, reservoir_relations, blockers. "
            "Decision is SATISFIED when at least one source-backed relation exists; it is "
            "INSUFFICIENT when both relation lists are empty. Preserve every blocker token."
        )
    if family == "hpp_hydrology_closure":
        return (
            "Required answer fields: station roles and blockers. Decision is INSUFFICIENT "
            "when closure_status is BLOCKED or no relevant station exists; otherwise it is "
            "SATISFIED. Preserve every literal role and blocker token."
        )
    query = str(task.get("query") or "").lower()
    if "measured ingestion state" in query:
        return (
            "Required answer fields: asset_count and status. The question asks for the "
            "measured registry values, including zero; copy both exact values from evidence."
        )
    return None


def augment_messages(messages: list[dict[str, str]], task: dict[str, Any]) -> None:
    instruction = instruction_for(task)
    if instruction:
        messages[-1]["content"] += (
            "\nTask-specific contract v0.2.7: " + instruction
            + " The answer value must remain one compact JSON string, never an object or list."
        )
