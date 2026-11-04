import math

import pytest

from backend.analytics.hydropower_assessment import assess_hydropower


def scenario(**changes):
    return dict(turbine_flow_m3_s=10, net_head_m=20, efficiency=0.9,
                flow_basis="TURBINE_FLOW", **changes)


def test_power_energy_and_provenance_remain_explicit_scenario():
    result = assess_hydropower(scenario(duration_hours=24,
        provenance={"net_head_m": ["asset:survey-1"]}))
    assert result["status"] == "SCENARIO_ONLY"
    assert result["power_mw"] == pytest.approx(1.765197)
    assert result["energy_mwh"] == pytest.approx(42.364728)
    assert result["inputs"]["net_head_m"]["source_references"] == ["asset:survey-1"]
    assert result["inputs"]["net_head_m"]["verification_status"] == "CALLER_SUPPLIED_UNVERIFIED"
    assert result["scientific_references"]
    assert result["uncertainty"]["status"] == "NOT_QUANTIFIED"


def test_missing_inputs_are_gaps_not_defaults_or_zero():
    result = assess_hydropower({})
    assert result["status"] == "INSUFFICIENT_EVIDENCE"
    assert result["power_mw"] is None
    assert result["energy_mwh"] is None
    assert {g["field"] for g in result["gaps"]} >= {
        "turbine_flow_m3_s", "net_head_m", "efficiency", "flow_basis"}


@pytest.mark.parametrize("basis", ["RELATED_SAME_RIVER", "HYDRORIVERS_LONG_TERM_MEAN", "RIVER_DISCHARGE"])
def test_non_turbine_flow_is_blocked(basis):
    payload = scenario()
    payload["flow_basis"] = basis
    result = assess_hydropower(payload)
    assert result["power_mw"] is None
    assert any(g["code"] == "FLOW_NOT_TURBINE_FLOW" for g in result["gaps"])


def test_zero_flow_and_capacity_cap_without_implicit_annualization():
    payload = scenario()
    payload["turbine_flow_m3_s"] = 0
    assert assess_hydropower(payload)["power_mw"] == 0
    result = assess_hydropower(scenario(installed_capacity_mw=1))
    assert result["power_mw"] == 1
    assert result["unconstrained_power_mw"] == pytest.approx(1.765197)
    assert result["energy_mwh"] is None
    assert result["capacity_limited"] is True


@pytest.mark.parametrize("field,value", [
    ("turbine_flow_m3_s", -1), ("net_head_m", -1), ("efficiency", 0),
    ("efficiency", 1.01), ("duration_hours", -1), ("installed_capacity_mw", -1),
    ("net_head_m", math.nan), ("efficiency", math.inf),
    ("net_head_m", True), ("net_head_m", "20"),
])
def test_invalid_numeric_inputs_rejected(field, value):
    payload = scenario()
    payload[field] = value
    with pytest.raises(ValueError):
        assess_hydropower(payload)


@pytest.mark.parametrize("changes", [
    {"gross_head_m": 20}, {"water_level_cm": 2000}, {"flow_unit": "cfs"},
    {"provenance": {"net_head_m": "source"}},
    {"provenance": {"invented": ["source"]}},
    {"flow_basis": 123}, {"entity_id": []},
])
def test_invalid_or_ambiguous_contract_rejected(changes):
    payload = scenario()
    payload.update(changes)
    with pytest.raises(ValueError):
        assess_hydropower(payload)


def test_overflow_rejected_and_payload_not_mutated():
    payload = scenario()
    before = dict(payload)
    assess_hydropower(payload)
    assert payload == before
    payload.update(turbine_flow_m3_s=1e308, net_head_m=1e308)
    with pytest.raises(ValueError):
        assess_hydropower(payload)


def test_hydrorivers_discharge_carries_model_and_time_basis():
    from backend.analytics.hydro_service import _hydrology_properties
    props = _hydrology_properties({"source_properties": {"DIS_AV_CMS": 12.5}})
    assert props["discharge_m3_s"] == 12.5
    assert props["discharge_temporal_basis"] == "LONG_TERM_AVERAGE"
    assert props["discharge_evidence_type"] == "MODEL_ESTIMATE"
    assert props["discharge_is_turbine_flow"] is False
    empty = _hydrology_properties({"source_properties": {"DIS_AV_CMS": -999}})
    assert "discharge_temporal_basis" not in empty
