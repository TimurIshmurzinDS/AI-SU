from __future__ import annotations

from backend.agent_hub.evidence_contract import (
    classify_water_evidence,
    validate_water_evidence_bundle,
)


def envelope(kind: str, data: dict, blockers=None):
    return {
        "schema_version": 1,
        "evidence_kind": kind,
        "data": data,
        "blockers": blockers or [],
        "warnings": [],
        "provenance": {"tool": "fixture", "read_only": True},
    }


def test_observation_requires_object_parameter_unit_time_and_provenance():
    complete = envelope("OBSERVATION", {
        "entity_id": "river-ili",
        "observations": [{
            "canonical_fact_id": "obs-1", "parameter_name": "water_level",
            "value_numeric": 321, "unit": "cm", "observation_date": "2026-10-20",
            "station_entity_id": "station-kapshagay",
        }],
    })
    assert validate_water_evidence_bundle([complete])["status"] == "OK"

    missing_unit = envelope("OBSERVATION", {
        "entity_id": "river-ili",
        "observations": [{"canonical_fact_id": "obs-1", "parameter_name": "water_level",
                          "value_numeric": 321, "observation_date": "2026-10-20"}],
    })
    result = validate_water_evidence_bundle([missing_unit])
    assert result["status"] == "ABSTAIN"
    assert "NUMERIC_UNIT_MISSING" in result["blockers"]


def test_missing_value_is_not_zero_and_unresolved_identity_abstains():
    result = validate_water_evidence_bundle([
        envelope("REFERENCE_ONLY", {"reference_feature_id": "reach-42"},
                 ["CANONICAL_RIVER_IDENTITY_UNRESOLVED"]),
    ])
    assert result["status"] == "ABSTAIN"
    assert "MISSING_VALUES_ARE_NOT_ZERO" in result["rules"]
    assert "CANONICAL_RIVER_IDENTITY_UNRESOLVED" in result["blockers"]


def test_forecast_is_not_relabelled_as_observation_and_keeps_run_valid_time():
    forecast = envelope("FORECAST", {
        "model": {"model_id": "gfs", "provider": "NOAA"},
        "run": {"run_id": "gfs-20261020T00Z", "run_time": "2026-10-20T00:00:00Z",
                "valid_times": ["2026-10-21T00:00:00Z"], "freshness": {"stale": False}},
        "variable_id": "precipitation_rate",
    })
    policy = validate_water_evidence_bundle([forecast])
    assert policy["status"] == "OK"
    assert "FORECAST_IS_NOT_OBSERVATION" in policy["rules"]
    assert classify_water_evidence(forecast) == "FORECAST"


def test_correlation_is_noncausal_and_surface_area_is_not_volume():
    satellite = envelope("SATELLITE_DERIVED", {
        "product_id": "sat_" + "1" * 24,
        "roles": {"surface_area_observation": {
            "quantity": "SURFACE_AREA_NOT_VOLUME", "value": 12.4, "unit": "km2",
        }},
        "association": {"pearson": 0.8},
        "caveat": "Correlation describes co-variation and does not establish causality.",
    })
    policy = validate_water_evidence_bundle([satellite])
    assert "CORRELATION_IS_NOT_CAUSATION" in policy["rules"]
    assert "SURFACE_AREA_IS_NOT_VOLUME" in policy["rules"]


def test_experimental_flood_indicator_requires_warning():
    unsafe = envelope("FORECAST", {
        "model": {"model_id": "gfs"},
        "run": {"run_id": "gfs-run", "run_time": "2026-10-20T00:00:00Z",
                "valid_times": ["2026-10-21T00:00:00Z"]},
        "risk_indicator": {"type": "FLOOD", "score": 0.82},
    })
    result = validate_water_evidence_bundle([unsafe])
    assert result["status"] == "ABSTAIN"
    assert "EXPERIMENTAL_FLOOD_WARNING_MISSING" in result["blockers"]

    safe = envelope("FORECAST", {
        **unsafe["data"],
        "risk_indicator": {"type": "FLOOD", "score": 0.82,
                           "warning": "Experimental analytical risk indicator; not a certified public warning."},
    })
    assert "EXPERIMENTAL_FLOOD_WARNING_MISSING" not in validate_water_evidence_bundle([safe])["blockers"]
