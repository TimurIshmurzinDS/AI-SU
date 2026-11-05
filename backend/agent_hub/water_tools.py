"""Bounded, read-only water intelligence tools for AI-SU.

The model chooses a named operation and validated identifiers. It never supplies
SQL, SPARQL, filesystem paths, URLs, or provider credentials to this layer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_PARAMETERS = frozenset({
    "water_level", "discharge", "water_temperature", "air_temperature",
    "precipitation", "precipitation_rate", "ph", "dissolved_oxygen",
    "mineralization", "turbidity", "conductivity", "suspended_solids",
})
_PROVEN_RELATIONS = frozenset({"DIRECT", "COMPUTED"})


@dataclass(frozen=True)
class WaterToolContext:
    user_id: int | None
    tenant_id: str | None


@dataclass(frozen=True)
class WaterToolServices:
    profile: Callable[[str], dict[str, Any]]
    network: Callable[[str], dict[str, Any]]
    observations: Callable[[str, str | None, str | None, str | None], dict[str, Any]]
    forecast: Callable[[], dict[str, Any]]
    satellite: Callable[..., dict[str, Any]]
    compare: Callable[[str, str | None, int], dict[str, Any]]


def _default_services() -> WaterToolServices:
    from backend.analytics.hydro_service import (
        hydro_entity_network,
        hydro_entity_observations,
        hydro_entity_profile,
    )
    from backend.eo.comparison_service import compare_satellite_product
    from backend.eo.products import satellite_product_catalog
    from backend.weather.service import forecast_capabilities

    return WaterToolServices(
        profile=hydro_entity_profile,
        network=hydro_entity_network,
        observations=hydro_entity_observations,
        forecast=forecast_capabilities,
        satellite=satellite_product_catalog,
        compare=lambda product_id, parameter, tolerance_hours: compare_satellite_product(
            product_id, parameter=parameter, tolerance_hours=tolerance_hours,
        ),
    )


def _object_schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object", "properties": properties, "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


def water_tool_schemas() -> list[dict[str, Any]]:
    selection = {
        "canonical_entity_id": {"type": "string", "maxLength": 256},
        "reference_feature_id": {"type": "string", "maxLength": 256},
    }
    page = {
        "page": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 1},
        "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
    }
    return [
        {"name":"get_basin_historical_water","description":"Read JRC historical classified surface water for 2022-2024 by exact basin/subbasin or HydroLAKES ID. No observations remain null, distinct from zero water; do not mix with current Sentinel composites or reservoir volume.",
         "input_schema":_object_schema({"zone_id":{"type":"string","maxLength":64},
             "reference_feature_id":{"type":"string","maxLength":64},"month":{"type":"string","maxLength":7},
             "limit":{"type":"integer","minimum":1,"maximum":100},"offset":{"type":"integer","minimum":0,"maximum":100000}})},
        {"name":"get_basin_population","description":"Read historical WorldPop 2010/2020 model population counts for one exact subbasin or the whole basin. This is baseline context and raster availability, not people exposed to or affected by an HPP.",
         "input_schema":_object_schema({"zone_id":{"type":"string","maxLength":64},
             "year":{"type":"integer","enum":[2010,2020]}})},
        {"name":"get_basin_satellite","description":"Read bounded source-reviewed monthly satellite water area by exact HydroLAKES reference ID, including China reference-only observations without invented canonical identities. Returns coverage, source lineage and quality limitations.",
         "input_schema":_object_schema({"reference_feature_id":{"type":"string","maxLength":64},
             "limit":{"type":"integer","minimum":1,"maximum":100},"offset":{"type":"integer","minimum":0,"maximum":100000}})},
        {"name":"get_water_satellite_pairs","description":"Read exact canonical entity and calendar-month pairs of absolute observed monthly water levels and satellite area composites. Monthly mean levels and composites are not simultaneous measurements or evidence of causal impacts.",
         "input_schema":_object_schema({"canonical_entity_id":{"type":"string","maxLength":256}},["canonical_entity_id"])},
        {"name":"get_basin_linkage","description":"Read reviewed river/subbasin reference topology and exact-ID source links. Includes bounded incident edges for one canonical or reference node; reference routing is not measured flow or causal impact.",
         "input_schema":_object_schema({"node_id":{"type":"string","maxLength":256},
             "limit":{"type":"integer","minimum":1,"maximum":100},"offset":{"type":"integer","minimum":0,"maximum":100000}})},
        {"name": "get_basin_coverage", "description": "Read the reviewed full Ili-Balkhash drainage-basin inventory, water-resource evidence, precipitation coverage and missing data. Reference geometries are not observations; precipitation is not turbine flow or causal impact.",
         "input_schema": _object_schema({})},
        {"name": "get_assessment_evidence", "description": "Read evidence-linked hydropower, economic and social assessment readiness for a canonical entity, with source records, relationship dependencies and missing inputs. Shared-river links are not turbine flow; workplaces are not jobs created; scenario readiness is not causal impact.",
         "input_schema": _object_schema({"canonical_entity_id": {"type": "string", "maxLength": 256}}, ["canonical_entity_id"])},
        {"name": "analyze_surface_water_area", "description": "Analyze up to five years of published satellite surface water area within fixed AOIs. Returns monthly medians, missing months, same-month year-on-year changes and map artifacts. Never represents a bounded AOI as the full lake or river; never starts processing.",
         "input_schema": _object_schema({"canonical_entity_id": {"type": "string"},
                                         "start": {"type": "string", "format": "date"},
                                         "end": {"type": "string", "format": "date"}},
                                        ["canonical_entity_id", "start", "end"])},
        {"name": "get_water_object_profile", "description": "Read a canonical water object profile or unresolved reference metadata.",
         "input_schema": _object_schema(selection)},
        {"name": "trace_water_flow", "description": "Read only source-backed upstream/downstream and HPP/reservoir topology.",
         "input_schema": _object_schema({**selection, **page})},
        {"name": "get_water_observations", "description": "Read station-scoped observations linked by proven relations.",
         "input_schema": _object_schema({**selection, "parameter": {"type": "string", "enum": sorted(_PARAMETERS)},
                                          "start": {"type": "string", "format": "date"},
                                          "end": {"type": "string", "format": "date"}, **page})},
        {"name": "get_weather_forecast", "description": "Read discovered forecast model/run/variable capabilities with exact valid times.",
         "input_schema": _object_schema({"model_id": {"type": "string"}, "run_id": {"type": "string"},
                                          "variable_id": {"type": "string"}})},
        {"name": "get_satellite_products", "description": "Read validated satellite-derived water products without triggering processing.",
         "input_schema": _object_schema({**selection, "start": {"type": "string", "format": "date"},
                                          "end": {"type": "string", "format": "date"}, **page})},
        {"name": "compare_water_evidence", "description": "Compare an existing satellite product with linked observations; association is non-causal.",
         "input_schema": _object_schema({"product_id": {"type": "string"},
                                          "parameter": {"type": "string", "enum": sorted(_PARAMETERS)},
                                          "tolerance_hours": {"type": "integer", "minimum": 1, "maximum": 720}},
                                         ["product_id"])},
    ]


_ALLOWED_ARGUMENTS = {
    schema["name"]: frozenset(schema["input_schema"]["properties"])
    for schema in water_tool_schemas()
}


def _validate_context(context: WaterToolContext) -> None:
    if context.user_id is None or context.user_id <= 0 or not str(context.tenant_id or "").strip():
        raise PermissionError("Authenticated tenant context is required")


def _safe_id(name: str, value: Any, *, required: bool = False) -> str | None:
    normalized = str(value or "").strip()
    if not normalized and not required:
        return None
    if not _SAFE_ID.fullmatch(normalized):
        raise ValueError(f"Invalid {name}")
    return normalized


def _selection(inputs: dict[str, Any]) -> tuple[str | None, str | None]:
    entity_id = _safe_id("canonical_entity_id", inputs.get("canonical_entity_id"))
    reference_id = _safe_id("reference_feature_id", inputs.get("reference_feature_id"))
    if not entity_id and not reference_id:
        raise ValueError("canonical_entity_id or reference_feature_id is required")
    return entity_id, reference_id


def _dates(inputs: dict[str, Any]) -> tuple[str | None, str | None]:
    try:
        start = date.fromisoformat(inputs["start"]) if inputs.get("start") else None
        end = date.fromisoformat(inputs["end"]) if inputs.get("end") else None
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid date") from exc
    if start and end and (end < start or (end - start).days > 366):
        raise ValueError("Observation window must be ordered and no longer than 366 days")
    return start.isoformat() if start else None, end.isoformat() if end else None


def _parameter(inputs: dict[str, Any]) -> str | None:
    value = str(inputs.get("parameter") or "").strip().casefold() or None
    if value and value not in _PARAMETERS:
        raise ValueError("Unsupported water parameter")
    return value


def _page(inputs: dict[str, Any]) -> tuple[int, int]:
    page = int(inputs.get("page") or 1)
    page_size = int(inputs.get("page_size") or 50)
    if not 1 <= page <= 1000 or not 1 <= page_size <= 100:
        raise ValueError("Pagination is outside allowed bounds")
    return page, page_size


def _paginate(items: list[Any], page: int, page_size: int) -> tuple[list[Any], dict[str, Any]]:
    start = (page - 1) * page_size
    selected = items[start:start + page_size]
    return selected, {
        "page": page, "page_size": page_size, "total": len(items),
        "truncated": start + len(selected) < len(items),
    }


def _envelope(tool: str, kind: str, data: dict[str, Any], *,
              blockers: list[str] | None = None, warnings: list[str] | None = None,
              context: WaterToolContext, pagination: dict[str, Any] | None = None) -> dict[str, Any]:
    result = {
        "schema_version": 1,
        "tool": tool,
        "evidence_kind": kind,
        "data": data,
        "blockers": list(dict.fromkeys(blockers or [])),
        "warnings": list(dict.fromkeys(warnings or [])),
        "provenance": {
            "tool": tool,
            "tenant_scope": context.tenant_id,
            "read_only": True,
        },
    }
    if pagination is not None:
        result["pagination"] = pagination
    return result


def execute_water_tool(name: str, inputs: dict[str, Any], *, context: WaterToolContext,
                       services: WaterToolServices | None = None) -> dict[str, Any]:
    _validate_context(context)
    if name not in _ALLOWED_ARGUMENTS:
        raise ValueError(f"Unsupported water tool: {name}")
    unexpected = set(inputs) - _ALLOWED_ARGUMENTS[name]
    if unexpected:
        raise ValueError(f"Unsupported arguments: {', '.join(sorted(unexpected))}")
    if name == "get_basin_historical_water":
        from backend.analytics.basin_jrc import basin_jrc
        data=basin_jrc(zone_id=inputs.get('zone_id'),month=inputs.get('month'),
            reference_feature_id=inputs.get('reference_feature_id'),limit=inputs.get('limit',50),offset=inputs.get('offset',0))
        return _envelope(name,'HISTORICAL_SATELLITE_DERIVED',data,context=context)
    if name == "get_basin_population":
        from backend.analytics.basin_population import basin_population
        return _envelope(name,'HISTORICAL_MODEL_CONTEXT',basin_population(
            zone_id=inputs.get('zone_id','ili-balkhash-full-basin'),year=inputs.get('year',2020)),context=context)
    if name == "get_basin_satellite":
        from backend.analytics.basin_satellite import basin_satellite
        data=basin_satellite(reference_feature_id=inputs.get('reference_feature_id'),
            limit=inputs.get('limit',50),offset=inputs.get('offset',0))
        return _envelope(name,'SATELLITE_DERIVED',data,context=context)
    if name == "get_water_satellite_pairs":
        from backend.analytics.basin_water_satellite_pairs import water_satellite_pairs
        entity=_safe_id('canonical_entity_id',inputs.get('canonical_entity_id'),required=True)
        return _envelope(name,'PAIRED_EVIDENCE',water_satellite_pairs(entity),context=context)
    if name == "get_basin_linkage":
        from backend.analytics.basin_linkage import basin_linkage
        node=_safe_id('node_id',inputs.get('node_id'))
        data=basin_linkage(node_id=node,limit=inputs.get('limit',50),offset=inputs.get('offset',0))
        return _envelope(name,'SOURCE_TOPOLOGY',data,context=context)
    if name == "get_basin_coverage":
        from backend.analytics.basin_coverage import basin_coverage
        data = basin_coverage()
        data = {key:value for key,value in data.items() if key not in {'canonical_members','membership_proof','members_without_legacy_observations'}}
        return _envelope(name, "EVIDENCE_READINESS", data,
                         blockers=[gap["code"] for gap in data.get("gaps", [])], context=context)
    if name == "get_assessment_evidence":
        from backend.analytics.assessment_evidence import entity_evidence
        entity_id = _safe_id("canonical_entity_id", inputs.get("canonical_entity_id"), required=True)
        data = entity_evidence(entity_id)
        blockers = [gap["code"] for gap in data.get("gaps", [])]
        if data.get("status") in {"unavailable", "not_found"}:
            blockers.append(str(data["status"]).upper())
        return _envelope(name, "EVIDENCE_READINESS", data, blockers=blockers, context=context)
    if name == "analyze_surface_water_area":
        from backend.eo.surface_area import analyze_surface_area
        entity_id = _safe_id("canonical_entity_id", inputs.get("canonical_entity_id"), required=True)
        data = analyze_surface_area(entity_id, str(inputs.get("start") or ""), str(inputs.get("end") or ""))
        return _envelope(name, "SATELLITE_DERIVED", data,
                         blockers=[] if data["state"] == "COMPLETE" else ["SURFACE_AREA_TIME_SERIES_INCOMPLETE"],
                         warnings=data.get("warnings"), context=context)
    service = services or _default_services()

    if name == "get_water_object_profile":
        entity_id, reference_id = _selection(inputs)
        if not entity_id:
            return _envelope(name, "REFERENCE_ONLY", {"reference_feature_id": reference_id},
                             blockers=["CANONICAL_RIVER_IDENTITY_UNRESOLVED"], context=context)
        data = service.profile(entity_id)
        return _envelope(name, "REFERENCE_ONLY", data, blockers=data.get("blockers"), context=context)

    if name == "trace_water_flow":
        entity_id, reference_id = _selection(inputs)
        if not entity_id:
            return _envelope(name, "REFERENCE_ONLY", {"reference_feature_id": reference_id, "relations": []},
                             blockers=["CANONICAL_RIVER_IDENTITY_UNRESOLVED"], context=context)
        data = service.network(entity_id)
        proven = [item for item in data.get("relations", [])
                  if str(item.get("evidence_type") or item.get("topology_evidence_type") or "").upper()
                  in _PROVEN_RELATIONS]
        page, page_size = _page(inputs)
        selected, pagination = _paginate(proven, page, page_size)
        warnings = ["UNPROVEN_RELATIONS_EXCLUDED"] if len(proven) != len(data.get("relations", [])) else []
        kind = "TOPOLOGY_COMPUTED" if any(str(item.get("evidence_type", "")).upper() == "COMPUTED" for item in selected) else "TOPOLOGY_DIRECT"
        return _envelope(name, kind, {**data, "relations": selected}, blockers=data.get("blockers"),
                         warnings=warnings, context=context, pagination=pagination)

    if name == "get_water_observations":
        entity_id, reference_id = _selection(inputs)
        if not entity_id:
            return _envelope(name, "REFERENCE_ONLY", {"reference_feature_id": reference_id, "observations": []},
                             blockers=["CANONICAL_RIVER_IDENTITY_UNRESOLVED"], context=context)
        parameter = _parameter(inputs)
        start, end = _dates(inputs)
        data = service.observations(entity_id, parameter, start, end)
        page, page_size = _page(inputs)
        selected, pagination = _paginate(list(data.get("observations") or []), page, page_size)
        return _envelope(name, "OBSERVATION", {**data, "observations": selected},
                         blockers=data.get("blockers"), context=context, pagination=pagination)

    if name == "get_weather_forecast":
        model_id = _safe_id("model_id", inputs.get("model_id"))
        run_id = _safe_id("run_id", inputs.get("run_id"))
        variable_id = _safe_id("variable_id", inputs.get("variable_id"))
        capabilities = service.forecast()
        models = list(capabilities.get("models") or [])
        model = next((item for item in models if not model_id or item.get("model_id") == model_id), None)
        if not model:
            return _envelope(name, "FORECAST", {"model": None, "run": None},
                             blockers=["FORECAST_MODEL_NOT_AVAILABLE"], context=context)
        run = next((item for item in model.get("runs", []) if not run_id or item.get("run_id") == run_id), None)
        if not run:
            return _envelope(name, "FORECAST", {"model": model.get("model_id"), "run": None},
                             blockers=["FORECAST_RUN_NOT_AVAILABLE"], context=context)
        if variable_id and variable_id not in set(run.get("variables") or []):
            return _envelope(name, "FORECAST", {"model": model.get("model_id"), "run": run.get("run_id")},
                             blockers=["FORECAST_VARIABLE_NOT_AVAILABLE"], context=context)
        warnings = ["FORECAST_RUN_STALE"] if (run.get("freshness") or {}).get("stale") else []
        bounded_run = {**run, "valid_times": list(run.get("valid_times") or [])[:500]}
        return _envelope(name, "FORECAST", {"generated_at": capabilities.get("generated_at"),
                                             "model": {key: model.get(key) for key in ("model_id", "label", "provider")},
                                             "run": bounded_run, "variable_id": variable_id},
                         warnings=warnings, context=context)

    if name == "get_satellite_products":
        entity_id = _safe_id("canonical_entity_id", inputs.get("canonical_entity_id"))
        _safe_id("reference_feature_id", inputs.get("reference_feature_id"))
        start, end = _dates(inputs)
        data = service.satellite(entity_id=entity_id, start=start, end=end)
        page, page_size = _page(inputs)
        selected, pagination = _paginate(list(data.get("items") or []), page, page_size)
        blockers = ["CANONICAL_RIVER_IDENTITY_UNRESOLVED"] if not entity_id and inputs.get("reference_feature_id") else []
        return _envelope(name, "SATELLITE_DERIVED", {**data, "items": selected},
                         blockers=blockers, context=context, pagination=pagination)

    product_id = _safe_id("product_id", inputs.get("product_id"), required=True)
    parameter = _parameter(inputs)
    tolerance = int(inputs.get("tolerance_hours") or 72)
    if not 1 <= tolerance <= 720:
        raise ValueError("tolerance_hours is outside 1..720")
    data = service.compare(product_id, parameter, tolerance)
    blockers = [] if data.get("evidence_state") == "COMPLETED" else [str(data.get("evidence_state") or "COMPARISON_INCOMPLETE")]
    return _envelope(name, "SATELLITE_DERIVED", data, blockers=blockers, context=context)
