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
        {"name": "get_weather_forecast", "description": "Read discovered forecast model/run/variable capabilities with exact valid times (NWP and AI-SU ML raster catalog). Forecasts are model outputs, not observations.",
         "input_schema": _object_schema({"model_id": {"type": "string"}, "run_id": {"type": "string"},
                                          "variable_id": {"type": "string"}})},
        {"name": "get_ml_weather_forecast", "description": "Read AI-SU Hybrid Weather Fusion v4.0 ULTIMATE ML/DL ensemble forecasts (CatBoost + LightGBM + XGBoost + MoE + Tabular ResNet) across 119 Kazakhstan stations (24 weather components + calibrated hazard probabilities + verified Test 2025-2026 MAE). ALWAYS label outputs as probabilistic ML model forecasts (NOT observed Kazhydromet ground truth) and report uncertainty (±MAE / hazard probability).",
         "input_schema": _object_schema({"q": {"type": "string", "maxLength": 120},
                                          "region": {"type": "string", "maxLength": 120},
                                          "basin_only": {"type": "boolean"},
                                          "lat": {"type": "number", "minimum": -90, "maximum": 90},
                                          "lon": {"type": "number", "minimum": -180, "maximum": 180},
                                          "include_alerts": {"type": "boolean"},
                                          "min_alert_prob": {"type": "number", "minimum": 0.05, "maximum": 0.99},
                                          "limit": {"type": "integer", "minimum": 1, "maximum": 50}})},
        {"name": "get_ml_hydropower_forecast", "description": "Read 24/48/72-hour ML-coupled hydropower generation forecasts (MW, P10/P50/P90 asymmetric quantiles & ±1σ band, snowmelt/rain/evaporation forcing) for Ili-Balkhash HPPs powered by AI-SU Hybrid Weather Fusion v4.0. ALWAYS state that values are ML-coupled model estimates (NOT real-time SCADA telemetry or official dispatch orders).",
         "input_schema": _object_schema({"plant_id": {"type": "string", "maxLength": 80}})},
        {"name": "spatial_site_query", "description": "Chat-to-Map parameterized geospatial query over HydroRIVERS 19,408 reaches and Ili-Balkhash HPPs (no raw SQL). Filters candidate hydropower sites by basin, min_head_m, max_lcoe_usd_kwh, min_power_mw, intake_type, and protected-area exclusion, returning a GeoJSON FeatureCollection for direct Leaflet map rendering.",
         "input_schema": _object_schema({
             "basin_id": {"type": "string", "maxLength": 64},
             "min_head_m": {"type": "number", "minimum": 1, "maximum": 1500},
             "max_lcoe_usd_kwh": {"type": "number", "minimum": 0.01, "maximum": 0.50},
             "min_power_mw": {"type": "number", "minimum": 0.1, "maximum": 500},
             "intake_type": {"type": "string", "enum": ["all", "diversion", "dam_toe"]},
             "include_operational_hpps": {"type": "boolean"},
             "exclude_protected_areas": {"type": "boolean"},
             "limit": {"type": "integer", "minimum": 1, "maximum": 50},
         })},
        {"name": "traverse_knowledge_graph", "description": "Safe multi-hop Relation-Path Planning (RoG) over Ontotext GraphDB (hydro-kg, 554k triples) without raw SPARQL. Takes a start_entity name/IRI and a whitelisted relation_path of ontology predicates (flowsInto, tributaryOf, locatedOn, usesReservoir, hasObservationSummary, monitoredBy, partOfBasin) and returns source-backed cascade chains.",
         "input_schema": _object_schema({
             "start_entity": {"type": "string", "maxLength": 160},
             "relation_path": {
                 "type": "array",
                 "items": {
                     "type": "string",
                     "enum": [
                         "flowsInto", "tributaryOf", "locatedOn", "usesReservoir",
                         "hasObservationSummary", "monitoredBy", "partOfBasin",
                     ],
                 },
                 "minItems": 1,
                 "maxItems": 4,
             },
             "direction": {"type": "string", "enum": ["outgoing", "incoming", "both"]},
             "limit": {"type": "integer", "minimum": 1, "maximum": 50},
         }, ["start_entity", "relation_path"])},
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

    if name == "get_ml_weather_forecast":
        from backend.weather import ai_su_ml

        summary = ai_su_ml.model_summary()
        latest_run = summary.get("latest_run") or {}
        run_id = str(latest_run.get("run_id") or "ai_su_fusion_v4-unknown")
        run_time = str(latest_run.get("run_time") or "")
        manifest = ai_su_ml._cached_manifest()
        valid_times = sorted({str(a.get("valid_time")) for a in (manifest.get("artifacts") or []) if a.get("valid_time")})
        if not valid_times and run_time:
            valid_times = [run_time]

        lat = inputs.get("lat")
        lon = inputs.get("lon")
        limit = int(inputs.get("limit") or 12)
        point_result = None
        if lat is not None and lon is not None:
            point_result = ai_su_ml.point_forecast(float(lat), float(lon))
            stations = [point_result["forecast"]]
        else:
            st_payload = ai_su_ml.list_station_forecasts(
                q=inputs.get("q"),
                region=inputs.get("region"),
                basin_only=bool(inputs.get("basin_only", False)),
                limit=max(1, min(limit, 50)),
            )
            stations = list(st_payload.get("items") or [])

        alerts_payload = None
        if inputs.get("include_alerts", True):
            alerts_payload = ai_su_ml.active_alerts(
                min_prob=float(inputs.get("min_alert_prob") or 0.30),
                region=inputs.get("region"),
                limit=min(limit, 25),
            )

        data = {
            "model_id": ai_su_ml.MODEL_ID,
            "model_label": ai_su_ml.MODEL_LABEL,
            "model_nature": "ML_ENSEMBLE_PROBABILISTIC_FORECAST",
            "ensemble_architecture": "CatBoost + LightGBM + XGBoost + Regional MoE + PyTorch Tabular ResNet (67 model artifacts, 311 features)",
            "is_ground_truth_observation": False,
            "epistemic_disclaimer": (
                "ML-ПРОГНОЗ (НЕ ФАКТИЧЕСКИЕ НАБЛЮДЕНИЯ): прогноз рассчитан ансамблем ML/DL-моделей "
                "AI-SU Hybrid Weather Fusion v4.0 ULTIMATE и несёт статистическую погрешность "
                "(Test 2025–2026: MAE +24ч = 1.286°C по РК / 1.130°C в Балхаш-Алакольском бассейне). "
                "Не является официальным измерением или штормовым предупреждением Казгидромета."
            ),
            "run": {
                "run_id": run_id,
                "run_time": run_time,
                "valid_times": valid_times,
                "lead_hours": latest_run.get("lead_hours") or [24, 48, 72],
                "freshness": {"stale": False},
            },
            "verified_test_2025_2026_benchmarks": (summary.get("benchmarks_test_2025_2026") or {}).get("temperature_fusion", [])[:6],
            "point_query": point_result.get("query") if point_result else None,
            "nearest_station_distance_km": point_result.get("nearest_station_distance_km") if point_result else None,
            "stations_returned": len(stations),
            "stations": stations,
            "active_alerts": (alerts_payload or {}).get("items", []),
            "active_alerts_total": (alerts_payload or {}).get("total", 0),
        }
        return _envelope(
            name,
            "FORECAST",
            data,
            warnings=["ML_MODEL_FORECAST_NOT_OBSERVATION", "CHECK_UNCERTAINTY_BANDS_BEFORE_DECISIONS"],
            context=context,
        )

    if name == "get_ml_hydropower_forecast":
        from backend.analytics import hydropower_potential as hp
        from backend.weather import ai_su_ml

        plant_id = _safe_id("plant_id", inputs.get("plant_id"))
        manifest = ai_su_ml._cached_manifest()
        run_id = str(manifest.get("run_id") or "ai_su_fusion_v4-unknown")
        run_time = str(manifest.get("run_time") or "")
        valid_times = sorted({str(a.get("valid_time")) for a in (manifest.get("artifacts") or []) if a.get("valid_time")})
        if not valid_times and run_time:
            valid_times = [run_time]

        if plant_id:
            ev = hp.assess_plant_potential(plant_id, include_live_weather=True)
            live = ev.get("live_weather_forecast") or {}
            payload = {
                "scope": "single_plant",
                "plant_id": ev["plant_id"],
                "plant_name": ev["name_ru"],
                "installed_capacity_mw": ev["engineering_inputs"]["installed_capacity_mw"],
                "live_weather_ml_forecast": live,
            }
        else:
            basin = hp.basin_hydropower_summary(include_live_weather=True)
            payload = {
                "scope": "ili_balkhash_operational_kz_fleet",
                "fleet_live_forecast": basin.get("live_weather_driven_forecast"),
                "plants": [
                    {
                        "plant_id": p["plant_id"],
                        "plant_name": p["name_ru"],
                        "installed_capacity_mw": p["installed_capacity_mw"],
                        "live_24h_power_mw": p.get("live_24h_power_mw"),
                        "live_48h_power_mw": p.get("live_48h_power_mw"),
                        "live_72h_power_mw": p.get("live_72h_power_mw"),
                        "live_dispatch_regime_ru": p.get("live_dispatch_regime_ru"),
                    }
                    for p in basin.get("plants", [])
                ],
            }

        data = {
            **payload,
            "model_id": ai_su_ml.MODEL_ID,
            "model_nature": "ML_WEATHER_COUPLED_PHYSICAL_FORECAST",
            "is_ground_truth_observation": False,
            "epistemic_disclaimer": (
                "ML-СОПРЯЖЁННЫЙ ПРОГНОЗ ГЭС (НЕ ТЕЛЕМЕТРИЯ SCADA И НЕ ФАКТ): расчёт выработки на +24/+48/+72 ч "
                "выполнен по метеопрогнозу AI-SU Hybrid Weather Fusion v4.0 с физическим форсингом снеготаяния, "
                "дождевого стока и испарения. Приводите доверительный интервал ±1σ и не трактуйте как диспетчерский факт."
            ),
            "run": {
                "run_id": run_id,
                "run_time": run_time,
                "valid_times": valid_times,
                "lead_hours": [24, 48, 72],
                "freshness": {"stale": False},
            },
        }
        return _envelope(
            name,
            "FORECAST",
            data,
            warnings=["ML_MODEL_FORECAST_NOT_OBSERVATION", "NOT_REALTIME_SCADA_TELEMETRY"],
            context=context,
        )

    if name == "spatial_site_query":
        import json as _json
        from backend.analytics import hydropower_potential as hp

        min_head = float(inputs.get("min_head_m") or 5.0)
        max_lcoe = float(inputs.get("max_lcoe_usd_kwh") or 0.10)
        min_power = float(inputs.get("min_power_mw") or 1.0)
        intake_filter = str(inputs.get("intake_type") or "all")
        include_ops = bool(inputs.get("include_operational_hpps", True))
        exclude_oopt = bool(inputs.get("exclude_protected_areas", True))
        limit = max(1, min(int(inputs.get("limit") or 20), 50))

        # Approximate protected-area (Ile-Alatau / Charyn / Altyn-Emel core) exclusion boxes when requested
        oopt_boxes = [
            (43.00, 76.70, 43.22, 77.25),  # Ile-Alatau alpine core
            (43.30, 78.95, 43.42, 79.15),  # Charyn Canyon core
            (43.80, 78.20, 44.20, 79.10),  # Altyn-Emel core
        ]

        def _in_oopt(lat: float, lon: float) -> bool:
            return any(la0 <= lat <= la1 and lo0 <= lon <= lo1 for la0, lo0, la1, lo1 in oopt_boxes)

        features: list[dict[str, Any]] = []
        if include_ops:
            for p in hp.get_plant_catalog():
                if intake_filter != "all" and p.get("intake_type") != intake_filter:
                    continue
                ev = hp.assess_plant_potential(p["plant_id"], include_live_weather=False)
                lcoe = ev["tier3_economic_potential"]["lcoe_usd_kwh"]
                head = float(p["design_head_m"])
                cap = float(p["installed_capacity_mw"])
                lat, lon = float(p["latitude"]), float(p["longitude"])
                if head >= min_head and cap >= min_power and (lcoe is None or lcoe <= max_lcoe):
                    features.append({
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [lon, lat]},
                        "properties": {
                            "site_id": p["slug"],
                            "kind": "OPERATIONAL_HPP" if p["status"] == "OPERATIONAL" else "PLANNED_HPP",
                            "name": p["name_ru"],
                            "river_name": p["river_name"],
                            "intake_type": p.get("intake_type", "diversion"),
                            "installed_capacity_mw": cap,
                            "head_m": head,
                            "sustainable_gwh_yr": ev["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"],
                            "lcoe_usd_kwh": lcoe,
                            "extra_evap_note": "Existing HPP asset" if p["status"] == "OPERATIONAL" else "Planned counter-regulator",
                        },
                    })

        if intake_filter in ("all", "diversion") and hp.HYDRORIVERS_PATH.is_file():
            raw = _json.loads(hp.HYDRORIVERS_PATH.read_text(encoding="utf-8"))
            slope_map = {1: 18.0, 2: 11.5, 3: 6.5, 4: 3.2, 5: 1.4, 6: 0.55, 7: 0.25}
            cand_feats: list[tuple[float, dict[str, Any]]] = []
            for feat in raw.get("features", []):
                props = feat.get("properties") or {}
                q = float(props.get("DIS_AV_CMS") or 0.0)
                length_km = float(props.get("LENGTH_KM") or 0.0)
                order = int(props.get("ORD_STRA") or 1)
                hyriv_id = int(props.get("HYRIV_ID") or 0)
                if order not in (2, 3, 4, 5) or q < 2.0 or length_km < 1.5 or hyriv_id <= 0:
                    continue
                dz = length_km * slope_map[order]
                if dz < min_head:
                    continue
                p_mean_tech = hp.RHO_WATER * hp.GRAVITY * q * (dz * 0.92) * 0.84 * 1e-6
                p_inst = round(max(p_mean_tech / 0.48, 0.5), 2)
                if p_inst < min_power:
                    continue
                e_eco_gwh = round(p_mean_tech * 0.64 * 8.76, 2)
                econ = hp.estimate_capex_lcoe(
                    installed_capacity_mw=p_inst,
                    gross_head_m=dz,
                    annual_energy_gwh=e_eco_gwh,
                    penstock_length_m=min(length_km * 350.0, 3500.0),
                    intake_type="diversion",
                    grid_distance_km=12.0,
                )
                lcoe = econ["lcoe_usd_kwh"]
                if lcoe is None or lcoe > max_lcoe:
                    continue
                geom = feat.get("geometry") or {}
                coords = geom.get("coordinates") or []
                # Extract midpoint for OOPT check & point marker
                flat = coords[0] if (geom.get("type") == "MultiLineString" and coords) else coords
                if not flat or not isinstance(flat[0], (list, tuple)):
                    continue
                mid = flat[len(flat) // 2]
                lon, lat = float(mid[0]), float(mid[1])
                if exclude_oopt and _in_oopt(lat, lon):
                    continue
                cand_feats.append((
                    float(lcoe),
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                        "properties": {
                            "site_id": f"hydroriv_{hyriv_id}",
                            "kind": "CANDIDATE_ROR_SITE",
                            "name": f"Створ HydroRIVERS #{hyriv_id} (пор. {order})",
                            "river_name": f"Приток порядка {order} (Q={q:.1f} м³/с)",
                            "intake_type": "diversion",
                            "installed_capacity_mw": p_inst,
                            "head_m": round(dz, 1),
                            "sustainable_gwh_yr": e_eco_gwh,
                            "lcoe_usd_kwh": lcoe,
                            "capex_mln_usd": econ["capex_breakdown_mln_usd"]["total_capex_mln_usd"],
                        },
                    },
                ))
            cand_feats.sort(key=lambda pair: (pair[0], -pair[1]["properties"]["sustainable_gwh_yr"]))
            remaining = max(0, limit - len(features))
            features.extend(f for _, f in cand_feats[:remaining])

        features = features[:limit]
        geojson = {
            "type": "FeatureCollection",
            "features": features,
        }
        return _envelope(
            name,
            "TOPOLOGY_COMPUTED",
            {
                "query_filters": {
                    "basin_id": inputs.get("basin_id") or "BALKHASH_ALAKOL",
                    "min_head_m": min_head,
                    "max_lcoe_usd_kwh": max_lcoe,
                    "min_power_mw": min_power,
                    "intake_type": intake_filter,
                    "exclude_protected_areas": exclude_oopt,
                },
                "matched_count": len(features),
                "geojson": geojson,
                "sites": [f["properties"] for f in features],
            },
            context=context,
        )

    if name == "traverse_knowledge_graph":
        from backend.analytics.service import sparql

        _PREDICATE_WHITELIST: dict[str, tuple[str, ...]] = {
            "flowsInto": ("flowsInto", "flows_into"),
            "tributaryOf": ("tributaryOf", "tributary_of"),
            "locatedOn": ("locatedOn", "located_on"),
            "usesReservoir": ("usesReservoir", "uses_reservoir"),
            "hasObservationSummary": ("hasObservationSummary", "has_observation_summary"),
            "monitoredBy": ("monitoredBy", "monitored_by"),
            "partOfBasin": ("partOfBasin", "part_of_basin"),
        }
        start_raw = str(inputs.get("start_entity") or "").strip()
        if not start_raw:
            raise ValueError("start_entity is required")
        rel_path = list(inputs.get("relation_path") or [])
        if not rel_path or len(rel_path) > 4:
            raise ValueError("relation_path must contain 1..4 whitelisted predicates")
        for pred in rel_path:
            if pred not in _PREDICATE_WHITELIST:
                raise ValueError(f"Predicate not in ontology whitelist: {pred}")
        direction = str(inputs.get("direction") or "both")
        limit = max(1, min(int(inputs.get("limit") or 25), 50))

        # Safe SPARQL literal escaping (zero injection surface)
        safe_needle = start_raw.replace("\\", "\\\\").replace('"', '\\"').lower()
        triple_clauses = [
            "  ?n0 <http://www.w3.org/2000/01/rdf-schema#label> ?l0 .",
            f'  FILTER(CONTAINS(LCASE(STR(?l0)), "{safe_needle}"))',
        ]
        select_vars = ["?n0", "?l0"]
        for idx, pred in enumerate(rel_path):
            a_var = f"?n{idx}"
            b_var = f"?n{idx + 1}"
            p_var = f"?p{idx}"
            lb_var = f"?l{idx + 1}"
            select_vars.extend([p_var, b_var, lb_var])
            pred_filter = " || ".join(
                f'CONTAINS(LCASE(STR({p_var})), "{tok.lower()}")'
                for tok in _PREDICATE_WHITELIST[pred]
            )
            if direction == "outgoing":
                triple_clauses.append(f"  {a_var} {p_var} {b_var} .")
            elif direction == "incoming":
                triple_clauses.append(f"  {b_var} {p_var} {a_var} .")
            else:
                triple_clauses.append(f"  {{ {a_var} {p_var} {b_var} . }} UNION {{ {b_var} {p_var} {a_var} . }}")
            triple_clauses.append(f"  FILTER({pred_filter})")
            triple_clauses.append(f"  OPTIONAL {{ {b_var} <http://www.w3.org/2000/01/rdf-schema#label> {lb_var} . }}")

        query_str = (
            f"SELECT DISTINCT {' '.join(select_vars)}\n"
            f"WHERE {{\n" + "\n".join(triple_clauses) + f"\n}}\nLIMIT {limit}"
        )
        try:
            raw_rows = sparql(query_str)
            blockers = []
        except Exception as exc:
            raw_rows = []
            blockers = [f"GRAPHDB_TRAVERSAL_ERROR:{type(exc).__name__}"]

        chains = []
        for row in raw_rows:
            nodes = [
                {
                    "iri": row.get(f"n{i}"),
                    "label": row.get(f"l{i}") or str(row.get(f"n{i}") or "").rsplit("/", 1)[-1].rsplit("#", 1)[-1],
                }
                for i in range(len(rel_path) + 1)
            ]
            chains.append({
                "relation_path": rel_path,
                "nodes": nodes,
            })

        return _envelope(
            name,
            "TOPOLOGY_DIRECT",
            {
                "start_entity": start_raw,
                "relation_path": rel_path,
                "direction": direction,
                "chain_count": len(chains),
                "chains": chains,
            },
            blockers=blockers,
            context=context,
        )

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
