from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.agent_hub.water_tools import (
    WaterToolContext,
    WaterToolServices,
    execute_water_tool,
    water_tool_schemas,
)


@pytest.fixture()
def services() -> WaterToolServices:
    return WaterToolServices(
        profile=lambda entity_id: {
            "status": "OK", "entity_id": entity_id,
            "profile": {"canonical_name": "Или", "basin_ids": ["BALKHASH_ALAKOL"]},
            "blockers": [],
        },
        network=lambda entity_id: {
            "status": "OK", "entity_id": entity_id,
            "relations": [
                {"relation": "FLOWS_INTO", "evidence_type": "DIRECT", "target": "Балхаш"},
                {"relation": "POSSIBLY_LINKED", "evidence_type": "INFERRED", "target": "X"},
            ],
            "blockers": [],
        },
        observations=lambda entity_id, parameter, start, end: {
            "status": "OK", "entity_id": entity_id, "blockers": [],
            "observations": [
                {"canonical_fact_id": f"obs-{index}", "parameter_name": parameter or "water_level",
                 "value_numeric": index, "unit": "cm", "observation_date": "2026-10-20",
                 "station_name": "Капшагай"}
                for index in range(12)
            ],
            "metadata": {"association": "INDIRECT_GAUGE_RELATION"},
        },
        forecast=lambda: {"generated_at": "2026-10-20T01:00:00Z", "models": [{
            "model_id": "gfs", "provider": "NOAA", "runs": [{
                "run_id": "gfs-20261019T00Z", "run_time": "2026-10-19T00:00:00Z",
                "valid_times": ["2026-10-20T00:00:00Z"], "variables": ["precipitation_rate"],
                "freshness": {"stale": True, "age_hours": 25}, "gaps": [],
            }],
        }]},
        satellite=lambda **kwargs: {"items": [{"product_id": "sat_" + "1" * 24}], "total": 1},
        compare=lambda product_id, parameter, tolerance_hours: {
            "product_id": product_id, "evidence_state": "INSUFFICIENT_SAMPLE",
            "sample_size": 1, "association": None,
            "caveat": "Correlation does not establish causality.",
        },
    )


def context() -> WaterToolContext:
    return WaterToolContext(user_id=7, tenant_id="minwater-kz")


def test_surface_area_tool_supports_three_years_without_relaxing_gauge_window(monkeypatch, services):
    from backend.eo import surface_area
    monkeypatch.setattr(surface_area, "analyze_surface_area", lambda entity_id, start, end: {
        "state": "NO_DATA", "series": [], "start": start, "end": end, "warnings": [],
    })
    result = execute_water_tool("analyze_surface_water_area", {
        "canonical_entity_id": "ent_balkhash", "start": "2023-10-21", "end": "2026-10-21",
    }, context=context(), services=services)
    assert result["data"]["start"] == "2023-10-21"
    assert result["evidence_kind"] == "SATELLITE_DERIVED"
    assert result["blockers"] == ["SURFACE_AREA_TIME_SERIES_INCOMPLETE"]


def test_profile_supports_canonical_and_reference_only_selection(services):
    canonical = execute_water_tool(
        "get_water_object_profile", {"canonical_entity_id": "river-ili"},
        context=context(), services=services,
    )
    assert canonical["evidence_kind"] == "REFERENCE_ONLY"
    assert canonical["data"]["profile"]["canonical_name"] == "Или"

    unresolved = execute_water_tool(
        "get_water_object_profile", {"reference_feature_id": "reach-42"},
        context=context(), services=services,
    )
    assert unresolved["data"]["reference_feature_id"] == "reach-42"
    assert "CANONICAL_RIVER_IDENTITY_UNRESOLVED" in unresolved["blockers"]


def test_observations_validate_window_parameter_and_pagination(services):
    page = execute_water_tool(
        "get_water_observations",
        {"canonical_entity_id": "river-ili", "parameter": "water_level",
         "start": "2026-10-01", "end": "2026-10-20", "page": 2, "page_size": 5},
        context=context(), services=services,
    )
    assert len(page["data"]["observations"]) == 5
    assert page["pagination"] == {"page": 2, "page_size": 5, "total": 12, "truncated": True}
    assert page["evidence_kind"] == "OBSERVATION"
    with pytest.raises(ValueError, match="parameter"):
        execute_water_tool(
            "get_water_observations",
            {"canonical_entity_id": "river-ili", "parameter": "drop table observations"},
            context=context(), services=services,
        )
    start = date(2020, 1, 1)
    with pytest.raises(ValueError, match="window"):
        execute_water_tool(
            "get_water_observations",
            {"canonical_entity_id": "river-ili", "start": start.isoformat(),
             "end": (start + timedelta(days=367)).isoformat()},
            context=context(), services=services,
        )


def test_topology_returns_only_proven_relations(services):
    result = execute_water_tool(
        "trace_water_flow", {"canonical_entity_id": "river-ili"},
        context=context(), services=services,
    )
    assert result["evidence_kind"] == "TOPOLOGY_DIRECT"
    assert [item["target"] for item in result["data"]["relations"]] == ["Балхаш"]
    assert "UNPROVEN_RELATIONS_EXCLUDED" in result["warnings"]


def test_forecast_exposes_run_time_and_staleness(services):
    result = execute_water_tool(
        "get_weather_forecast", {"model_id": "gfs", "variable_id": "precipitation_rate"},
        context=context(), services=services,
    )
    assert result["evidence_kind"] == "FORECAST"
    assert result["data"]["run"]["run_id"] == "gfs-20261019T00Z"
    assert "FORECAST_RUN_STALE" in result["warnings"]


def test_satellite_and_comparison_preserve_provenance_and_noncausal_caveat(services):
    products = execute_water_tool(
        "get_satellite_products", {"canonical_entity_id": "river-ili", "page_size": 10},
        context=context(), services=services,
    )
    assert products["evidence_kind"] == "SATELLITE_DERIVED"
    assert products["provenance"]["tool"] == "get_satellite_products"
    comparison = execute_water_tool(
        "compare_water_evidence", {"product_id": "sat_" + "1" * 24},
        context=context(), services=services,
    )
    assert comparison["data"]["association"] is None
    assert "causality" in comparison["data"]["caveat"]


def test_registry_rejects_missing_auth_arbitrary_fields_and_unknown_tools(services):
    names = {schema["name"] for schema in water_tool_schemas()}
    assert names == {
        "analyze_surface_water_area",
        "get_assessment_evidence",
        "get_basin_coverage",
        "get_basin_linkage",
        "get_basin_satellite",
        "get_water_satellite_pairs",
        "get_basin_historical_water",
        "get_basin_population",
        "get_water_object_profile", "trace_water_flow", "get_water_observations",
        "get_weather_forecast", "get_ml_weather_forecast", "get_ml_hydropower_forecast",
        "spatial_site_query", "traverse_knowledge_graph",
        "get_satellite_products", "compare_water_evidence",
    }
    with pytest.raises(PermissionError):
        execute_water_tool(
            "get_water_object_profile", {"canonical_entity_id": "river-ili"},
            context=WaterToolContext(user_id=None, tenant_id="minwater-kz"), services=services,
        )
    with pytest.raises(ValueError, match="Unsupported arguments"):
        execute_water_tool(
            "get_water_object_profile", {"canonical_entity_id": "river-ili", "sql": "select *"},
            context=context(), services=services,
        )
    with pytest.raises(ValueError, match="Unsupported water tool"):
        execute_water_tool(
            "run_readonly_sql", {"sql": "select *"}, context=context(), services=services,
        )


def test_ml_weather_and_hydropower_tools_enforce_epistemic_forecast_contract(services):
    from backend.agent_hub.evidence_contract import validate_water_evidence_bundle

    w_res = execute_water_tool(
        "get_ml_weather_forecast",
        {"q": "Almaty", "include_alerts": True, "limit": 5},
        context=context(),
        services=services,
    )
    assert w_res["evidence_kind"] == "FORECAST"
    assert w_res["data"]["is_ground_truth_observation"] is False
    assert "ML_MODEL_FORECAST_NOT_OBSERVATION" in w_res["warnings"]
    assert w_res["data"]["stations_returned"] >= 1
    assert "epistemic_disclaimer" in w_res["data"]

    h_res = execute_water_tool(
        "get_ml_hydropower_forecast",
        {"plant_id": "kapshagai"},
        context=context(),
        services=services,
    )
    assert h_res["evidence_kind"] == "FORECAST"
    assert h_res["data"]["is_ground_truth_observation"] is False
    assert "ML_MODEL_FORECAST_NOT_OBSERVATION" in h_res["warnings"]
    assert "Капшаг" in h_res["data"]["plant_name"]

    policy = validate_water_evidence_bundle([w_res, h_res])
    assert policy["status"] == "OK"
    assert "FORECAST_IS_NOT_OBSERVATION" in policy["rules"]


def test_spatial_site_query_returns_geojson_feature_collection():
    res = execute_water_tool(
        "spatial_site_query",
        {
            "min_power_mw": 5.0,
            "max_lcoe_usd_kwh": 0.08,
            "intake_type": "diversion",
            "exclude_protected_areas": True,
            "limit": 10,
        },
        context=context(),
    )
    assert res["evidence_kind"] == "TOPOLOGY_COMPUTED"
    assert res["data"]["matched_count"] >= 1
    gj = res["data"]["geojson"]
    assert gj["type"] == "FeatureCollection"
    assert len(gj["features"]) == res["data"]["matched_count"]
    for feat in gj["features"]:
        assert feat["geometry"]["type"] == "Point"
        assert feat["properties"]["installed_capacity_mw"] >= 5.0
        assert feat["properties"]["lcoe_usd_kwh"] <= 0.08


def test_traverse_knowledge_graph_rejects_unwhitelisted_predicate():
    with pytest.raises(ValueError, match="ontology whitelist"):
        execute_water_tool(
            "traverse_knowledge_graph",
            {"start_entity": "Капшагай", "relation_path": ["DROP TABLE;"]},
            context=context(),
        )


def test_numeric_firewall_and_crag_routing():
    from backend.agent_hub.evidence_validator import audit_numeric_claims, evaluate_crag_route

    sample_env = {
        "evidence_kind": "FORECAST",
        "data": {"station_name": "Алматы", "tavg_24h_c": 4.2, "wspd_24h_ms": 3.1, "energy_mwh": 1114750.0},
        "blockers": [],
        "warnings": ["ML_MODEL_FORECAST_NOT_OBSERVATION"],
    }
    good = audit_numeric_claims(
        "По ML-прогнозу для Алматы: 4.2 °C, ветер 3.1 м/с, выработка 1114.75 ГВт·ч.",
        [sample_env],
    )
    assert good["passed"] is True
    assert good["numeric_hallucination_rate"] == 0.0

    bad = audit_numeric_claims(
        "По прогнозу для Алматы: температура 38.7 °C, ветер 41.2 м/с.",
        [sample_env],
    )
    assert bad["passed"] is False
    assert bad["ungrounded_count"] == 2

    assert evaluate_crag_route([sample_env])["route"] == "CORRECT"
    empty_obs = {
        "evidence_kind": "OBSERVATION",
        "data": {"observations": []},
        "blockers": ["OBSERVATION_EVIDENCE_EMPTY"],
        "warnings": [],
    }
    crag_bad = evaluate_crag_route([empty_obs])
    assert crag_bad["route"] in ("AMBIGUOUS", "INCORRECT")
    assert crag_bad["fallback_recommended"] is True
    assert "analyze_surface_water_area" in crag_bad["recommended_fallback_tools"]

