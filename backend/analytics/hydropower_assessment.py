"""Deterministic, SI-unit hydropower scenarios; never observed plant output.

Caller references are retained as claims, not authenticated evidence. Entity
identity and reference resolution belong to the evidence dossier layer.
"""
from __future__ import annotations

import math
from numbers import Real
from typing import Any


INPUT_UNITS = {
    "turbine_flow_m3_s": "m3/s",
    "net_head_m": "m",
    "efficiency": "1",
    "duration_hours": "h",
    "installed_capacity_mw": "MW",
}
SCIENTIFIC_REFERENCES = [
    {"title": "US DOE: How Hydropower Works",
     "url": "https://www.energy.gov/cmei/water/how-hydropower-works",
     "supports": "Hydropower depends on water flow and head."},
    {"title": "USGS: Hydroelectric Water Use",
     "url": "https://water.usgs.gov/usgs/watuse/1995guidelines/hy.html",
     "supports": "Distinguishes penstock flow, head and plant efficiency."},
    {"title": "EMSD: Hydroelectric Resources",
     "url": "https://re.emsd.gov.hk/english/other/hydroelectric/hyd_res.html",
     "supports": "Hydraulic power is head times flow times gravity times density; electrical output depends on efficiency."},
]


def assess_hydropower(payload: dict) -> dict[str, Any]:
    """Evaluate a constant-operating-point scenario with explicit SI inputs.

    Missing physical inputs return structured gaps. Invalid or ambiguous input
    raises ValueError. ``flow_basis=TURBINE_FLOW`` is an explicit caller
    assumption, never inferred from a same-river station relationship.
    """
    if not isinstance(payload, dict):
        raise ValueError("Hydropower payload must be an object")
    unknown = set(payload) - set(INPUT_UNITS) - {"flow_basis", "entity_id", "provenance"}
    if unknown:
        raise ValueError("Unsupported hydropower fields: " + ", ".join(sorted(map(str, unknown))))
    entity_id = payload.get("entity_id")
    if entity_id is not None and (not isinstance(entity_id, str) or not entity_id.strip() or len(entity_id) > 256):
        raise ValueError("entity_id must be a nonempty string of at most 256 characters")
    flow_basis = payload.get("flow_basis")
    if flow_basis is not None and (not isinstance(flow_basis, str) or not flow_basis.strip() or len(flow_basis) > 100):
        raise ValueError("flow_basis must be a nonempty string of at most 100 characters")
    provenance = payload.get("provenance", {})
    if not isinstance(provenance, dict) or set(provenance) - set(INPUT_UNITS):
        raise ValueError("provenance must map physical input names to source-reference lists")
    for key, refs in provenance.items():
        if (not isinstance(refs, list) or len(refs) > 20
                or any(not isinstance(ref, str) or not ref.strip() or len(ref) > 2048 for ref in refs)):
            raise ValueError(f"provenance.{key} must contain at most 20 nonempty reference strings")
        if payload.get(key) is None:
            raise ValueError(f"provenance.{key} refers to a missing input")

    values: dict[str, float | None] = {}
    for key in INPUT_UNITS:
        value = payload.get(key)
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, Real):
                raise ValueError(f"{key} must be a finite number in {INPUT_UNITS[key]}")
            try:
                value = float(value)
            except (OverflowError, ValueError) as exc:
                raise ValueError(f"{key} must be finite") from exc
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{key} must be finite and nonnegative")
            if key == "efficiency" and not 0 < value <= 1:
                raise ValueError("efficiency must be greater than zero and at most one")
        values[key] = value

    gaps = [{"field": key, "code": "MISSING_REQUIRED_INPUT",
             "message": f"An explicit scenario value for {key} is required."}
            for key in ("turbine_flow_m3_s", "net_head_m", "efficiency")
            if values[key] is None]
    if flow_basis != "TURBINE_FLOW":
        gaps.append({"field": "flow_basis",
                     "code": "MISSING_REQUIRED_INPUT" if flow_basis is None else "FLOW_NOT_TURBINE_FLOW",
                     "message": "Explicit turbine flow is required; river discharge, same-river links and climatology are not turbine flow."})
    assumptions = [
        "All supplied inputs describe a hypothetical scenario, including those with caller-supplied references.",
        "Water density is fixed at 1000 kg/m3 and gravitational acceleration at 9.80665 m/s2.",
        "Net head includes hydraulic losses; efficiency represents combined turbine-generator conversion efficiency.",
        "Turbine flow excludes bypass, environmental releases and spillage; no river-to-turbine transfer is inferred.",
    ]
    result: dict[str, Any] = {
        "schema_version": "hydropower-assessment/v1",
        "method_version": "constant-operating-point-si/v1",
        "status": "INSUFFICIENT_EVIDENCE" if gaps else "SCENARIO_ONLY",
        "entity_id": entity_id,
        "flow_basis": flow_basis,
        "inputs": {key: {"value": value, "unit": INPUT_UNITS[key],
                         "basis": "EXPLICIT_SCENARIO_INPUT" if value is not None else "MISSING",
                         "source_references": list(provenance.get(key, [])),
                         "verification_status": "CALLER_SUPPLIED_UNVERIFIED" if value is not None else "NOT_AVAILABLE"}
                   for key, value in values.items()},
        "power_mw": None,
        "unconstrained_power_mw": None,
        "energy_mwh": None,
        "capacity_limited": False,
        "gaps": gaps,
        "assumptions": assumptions,
        "uncertainty": {"status": "NOT_QUANTIFIED", "confidence_interval": None,
                        "reason": "No input error distributions or validated operational model are supplied."},
        "formula": "P_MW = 1000 * 9.80665 * Q_m3_s * H_net_m * efficiency / 1e6; E_MWh = P_MW * duration_hours",
        "scientific_references": [dict(reference) for reference in SCIENTIFIC_REFERENCES],
        "limitations": ["Not measured generation, a forecast, annual yield, or causal socioeconomic impact.",
                        "No operational availability, seasonal flow, dispatch, storage or environmental-flow model is inferred."],
    }
    if gaps:
        return result
    power = 0.00980665 * values["turbine_flow_m3_s"] * values["net_head_m"] * values["efficiency"]
    if not math.isfinite(power):
        raise ValueError("Calculated power exceeds finite numeric range")
    result["unconstrained_power_mw"] = power
    capacity = values["installed_capacity_mw"]
    if capacity is not None:
        result["capacity_limited"] = power > capacity
        power = min(power, capacity)
        assumptions.append("Electrical output is capped at the explicitly supplied installed capacity.")
    result["power_mw"] = power
    duration = values["duration_hours"]
    if duration is not None:
        energy = power * duration
        if not math.isfinite(energy):
            raise ValueError("Calculated energy exceeds finite numeric range")
        result["energy_mwh"] = energy
        assumptions.append("Flow, net head, efficiency and resulting output are held constant for the full supplied duration; no calendar period is implied.")
    return result
