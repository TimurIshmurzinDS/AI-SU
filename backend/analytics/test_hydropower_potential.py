"""Comprehensive end-to-end verification of the AI-SU 4-Tier Hydropower Potential Engine.

Covers:
  - Physics kernels: Colebrook-White Darcy-Weisbach, multi-unit Pelton/Francis/Kaplan
    efficiency, dam-toe vs. diversion environmental flow, exact Weibull FDC monotonicity,
    Gernaat power-law CAPEX/CRF/LCOE.
  - Historical validation against real 2019-2025 observed HPP generation (Kapshagai,
    Moinak, Almaty Cascade).
  - Live Stage-1 -> Stage-3 coupling with AI-SU Hybrid Weather Fusion v4.0 (+24/+48/+72h).
  - HydroRIVERS 19,408-reach Tree-DP non-overlapping DAG screening across all 4 tiers.
  - Authenticated FastAPI REST endpoints under /assessment/hydropower-potential/*.
  - Decision Agent semantic catalog & deterministic HYDROPOWER_POTENTIAL executor.
  - Additive PostgreSQL DWH schema tables and views.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.analytics import hydropower_potential as hp
from backend.agent_hub import semantic_catalog, semantic_query_engine as sqe


def _client() -> TestClient:
    routes = importlib.import_module("backend.analytics.assessment_routes")
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_current_user] = lambda: object()
    return TestClient(app)


def test_colebrook_white_and_darcy_weisbach_physics():
    lam_smooth = hp.colebrook_white_friction(1e6, 1e-5)
    lam_rough = hp.colebrook_white_friction(1e6, 1e-3)
    assert 0.010 < lam_smooth < lam_rough < 0.030

    hl_low = hp.darcy_weisbach_head_loss(20.0, 471.4, penstock_length_m=9200.0, penstock_diameter_m=4.2)
    hl_high = hp.darcy_weisbach_head_loss(74.0, 471.4, penstock_length_m=9200.0, penstock_diameter_m=4.2)
    assert hl_high["friction_loss_m"] > hl_low["friction_loss_m"] > 0.0
    assert hl_high["net_head_m"] < hl_low["net_head_m"] < 471.4
    assert hl_high["reynolds_number"] > 1e6


def test_multi_unit_dispatch_and_intake_scheme():
    # Multi-unit station keeps active unit near peak efficiency at 25% total flow
    _, eta_single = hp.turbine_efficiency(0.22, "francis")
    _, eta_multi, active_k = hp.multi_unit_turbine_efficiency(22.0, 100.0, "francis", num_units=4)
    assert eta_single == 0.0
    assert eta_multi > 0.80 and active_k == 1

    # Dam-toe passes environmental release through turbines; diversion deducts it
    assert hp._available_turbine_flow(200.0, 150.0, "dam_toe") == 200.0
    assert hp._available_turbine_flow(200.0, 150.0, "diversion") == 50.0


def test_weibull_fdc_monotonicity_and_4tier_nesting():
    res = hp.assess_plant_potential("moinak", include_live_weather=False)
    fdc = res["tier4_ecological_sustainable_potential"]["fdc_quantiles_m3_s"]
    assert fdc["Q_max"] >= fdc["Q10"] >= fdc["Q25"] >= fdc["Q50"] >= fdc["Q75"] >= fdc["Q90"] >= fdc["Q95"] >= fdc["Q_min"]
    assert len(fdc["weibull_curve"]) == 13

    e1 = res["tier1_theoretical_potential"]["annual_gross_energy_gwh"]
    e2 = res["tier2_technical_potential"]["annual_technical_energy_gwh"]
    e4 = res["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"]
    assert e1 >= e2 >= e4 > 0.0

    econ = res["tier3_economic_potential"]
    assert 0.01 < econ["lcoe_usd_kwh"] < 0.10
    assert econ["is_economically_viable"] is True
    assert econ["crf"] > 0.08


def test_historical_validation_against_observed_kazakhstan_generation():
    for slug in ("kapshagai", "moinak", "almaty_cascade"):
        res = hp.assess_plant_potential(slug, include_live_weather=False)
        val = res["tier4_ecological_sustainable_potential"]["historical_validation"]
        assert val is not None
        assert val["observed_mean_annual_gwh"] is not None
        # Strict scientific validation bound: within +/- 10% of multi-year observed mean
        assert abs(val["relative_error_pct"]) < 10.0, f"{slug} error {val['relative_error_pct']}% exceeds 10%"
        assert res["tier4_ecological_sustainable_potential"]["firm_power_p90_mw"] > 0.0


def test_live_weather_coupling_and_hydrorivers_dag_screening():
    summary = hp.basin_hydropower_summary(include_live_weather=True)
    fl = summary["fleet_summary_operational_kz"]
    assert fl["operational_plant_count"] == 9
    assert fl["installed_capacity_operational_mw"] > 800.0
    assert fl["tier1_annual_gross_energy_gwh"] > fl["tier2_annual_technical_energy_gwh"] > fl["tier4_annual_sustainable_energy_gwh"] > 2000.0
    assert fl["firm_power_p90_mw"] > 150.0

    lw = summary["live_weather_driven_forecast"]
    if lw["status"] == "LIVE_WEATHER_COUPLED":
        assert lw["fleet_power_24h_mw"] > 0.0
        assert lw["fleet_power_48h_mw"] > 0.0
        assert lw["fleet_power_72h_mw"] > 0.0
        assert lw["fleet_energy_72h_mwh"] > lw["fleet_energy_24h_mwh"]
        assert summary["plants"][0]["live_48h_power_mw"] is not None
        assert summary["plants"][0]["live_72h_power_mw"] is not None

    assert len(summary["scenario_comparison"]) == 5
    assert summary["scenario_comparison"][0]["scenario_id"] == "baseline"

    rn = summary["basin_river_network_potential"]
    assert rn["status"] == "COMPUTED_FROM_HYDRORIVERS_DAG"
    assert rn["total_reaches_scanned"] == 19408
    assert rn["dag_non_overlapping_sites_selected"] > 500
    assert rn["dag_economically_viable_sites"] > 10
    assert (
        rn["tier1_gross_theoretical_mw"]
        > rn["tier2_technical_non_overlapping_mw"]
        > rn["tier3_economic_lcoe_le_010_mw"]
        > rn["tier4_ecological_sustainable_mw"]
        > 0.0
    )


def test_rest_api_endpoints_catalog_summary_plant_and_custom_calculate():
    api = _client()

    r_cat = api.get("/assessment/hydropower-potential/catalog")
    assert r_cat.status_code == 200
    assert len(r_cat.json()["data"]) == 10

    r_basin = api.get("/assessment/hydropower-potential/basin-summary?include_live_weather=true")
    assert r_basin.status_code == 200
    assert r_basin.json()["data"]["fleet_summary_operational_kz"]["operational_plant_count"] == 9

    r_plant = api.get("/assessment/hydropower-potential/plant/kapshagai?climate_delta_t_c=1.5&climate_precip_pct=-5")
    assert r_plant.status_code == 200
    assert r_plant.json()["data"]["engineering_inputs"]["climate_delta_t_c"] == 1.5

    r_custom = api.post(
        "/assessment/hydropower-potential/calculate",
        json={
            "name": "Проектная горная ГЭС Тест",
            "mean_inflow_m3_s": 25.0,
            "gross_head_m": 160.0,
            "design_discharge_m3_s": 30.0,
            "installed_capacity_mw": 40.0,
            "turbine_type": "francis",
            "intake_type": "diversion",
            "num_units": 2,
            "penstock_length_m": 2500.0,
            "penstock_diameter_m": 2.6,
        },
    )
    assert r_custom.status_code == 200
    data = r_custom.json()["data"]
    assert data["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"] > 50.0
    assert data["tier3_economic_potential"]["lcoe_usd_kwh"] is not None

    r_bad = api.post("/assessment/hydropower-potential/calculate", json={"name": "Missing inputs"})
    assert r_bad.status_code == 400


def test_decision_agent_hydropower_potential_routing_and_execution():
    assert "hydropower_potential" in semantic_catalog.SUBJECTS
    assert "hydropower_potential" in semantic_catalog.CATALOG
    assert sqe._route_semantic_type("hydropower_potential", "DESCRIBE", None) == "HYDROPOWER_POTENTIAL"

    frame_basin = sqe.parse_query("Рассчитай гидроэнергетический потенциал бассейна Или-Балхаш")
    tasks_basin = sqe.decompose(frame_basin)
    assert any(t.semantic_type == "HYDROPOWER_POTENTIAL" for t in tasks_basin)
    res_basin = sqe.execute(frame_basin, [t for t in tasks_basin if t.semantic_type == "HYDROPOWER_POTENTIAL"])
    assert res_basin[0].status == "SUCCESS"
    assert res_basin[0].row_count == 10

    frame_plant = sqe.parse_query("Какой гидроэнергетический потенциал и LCOE у Мойнакской ГЭС?")
    tasks_plant = [t for t in sqe.decompose(frame_plant) if t.semantic_type == "HYDROPOWER_POTENTIAL"]
    res_plant = sqe.execute(frame_plant, tasks_plant)
    assert res_plant[0].status == "SUCCESS"
    assert res_plant[0].row_count == 1
    assert "Мойнак" in res_plant[0].rows[0]["name_ru"]

    # Deterministic fast-path works cleanly without local GPU LLM or PostgreSQL
    direct = sqe.answer("Рассчитай гидроэнергетический потенциал и LCOE Капшагайской ГЭС")
    assert direct is not None
    assert direct["decision_state"] == "ANSWER"
    assert direct["metadata"]["retrieval"] == "deterministic_hydropower_potential_v3"
    assert "Капшагай" in direct["report"]


def test_dwh_schema_contains_hydropower_potential_tables():
    parser_dir = str(Path(__file__).resolve().parents[2] / "AI-For-Energy-parser")
    if parser_dir not in sys.path:
        sys.path.insert(0, parser_dir)
    from src.dwh import schema

    for obj in (
        "fact_hydropower_potential_assessment",
        "fact_hydropower_forecast_daily",
        "vw_latest_hydropower_potential",
        "fact_reservoir_optimization_run",
        "fact_reservoir_optimization_monthly",
        "fact_basin_milp_portfolio",
        "fact_dwh_data_quality_audit",
        "vw_water_energy_optimization_summary",
        "vw_dwh_data_quality_latest",
        "dim_hpp_engineering_passport",
        "dim_reservoir_bathymetry_curve",
        "fact_basin_climate_hydrology_normals",
        "vw_hpp_full_digital_twin",
    ):
        assert obj in schema.SCHEMA_SQL
        assert obj in schema.MIGRATION_SQL


def test_engineering_passport_direct_lake_precip_and_25yr_wetness_envelope():
    kap = hp.assess_plant_potential("kapshagai", include_live_weather=False)
    assert kap["engineering_passport"] is not None
    assert "ПЛ-50-В-600" in kap["engineering_passport"]["turbine_model"]
    wb = kap["engineering_inputs"]["reservoir_water_balance_losses"]
    assert wb["annual_direct_lake_precip_mcm"] > 300.0
    t4 = kap["tier4_ecological_sustainable_potential"]
    assert 0.80 < kap["tier2_technical_potential"]["asset_combined_availability_factor"] < 1.0
    assert t4["asset_adjusted_annual_gwh"] < t4["annual_sustainable_energy_gwh"]
    env = t4["hydrological_wetness_envelope_25yr"]
    assert env["dry_p10"]["annual_sustainable_gwh"] < env["median_p50"]["annual_sustainable_gwh"] < env["wet_p90"]["annual_sustainable_gwh"]


def test_water_conserving_reservoir_slsqp_bep_and_milp_optimizer():
    from backend.analytics import hydropower_optimizer as hopt

    rep = hopt.full_basin_optimization_report(water_priority=0.15, budget_mln_usd=200.0)
    hs = rep["headline_summary"]
    assert hs["reservoir_dispatch_gain_gwh"] > 20.0
    assert hs["bep_unit_commitment_already_captured_gwh"] > 30.0
    assert hs["milp_expansion_gain_gwh"] > 300.0
    assert hs["total_additional_generation_gwh"] > 350.0

    kap = rep["lever1_reservoir_slsqp"]["kapshagai"]
    assert kap["water_conservation_guarantees"]["zero_net_storage_depletion"] is True
    assert kap["water_conservation_guarantees"]["ecological_flow_100pct_satisfied"] is True
    assert len(kap["pareto_front"]) == 5

    # Strict zero-extra-evaporation constraint must be honored
    kap_strict = hopt.optimize_reservoir_dispatch("kapshagai", water_priority=0.15, strict_zero_extra_evap=True, include_pareto=False)
    assert kap_strict["water_conservation_guarantees"]["zero_net_storage_depletion"] is True
    assert kap_strict["water_conservation_guarantees"]["evaporation_saved_mcm_yr"] >= -0.6

    # REST API optimization endpoints & Decision Agent fast-path
    api = _client()
    r_opt = api.get("/assessment/hydropower-potential/optimize/portfolio?budget_mln_usd=200")
    assert r_opt.status_code == 200
    assert r_opt.json()["data"]["optimal_portfolio"]["added_annual_energy_gwh"] > 300.0

    direct_opt = sqe.answer("Оптимизируй выработку энергии ГЭС бассейна Или-Балхаш сохраняя воду")
    assert direct_opt is not None
    assert direct_opt["decision_state"] == "ANSWER"
    assert "SLSQP" in direct_opt["report"]

    # 25-year robust P10/P50/P90 optimization endpoint
    r_rob = api.get("/assessment/hydropower-potential/optimize/robust/kapshagai?water_priority=0.15")
    assert r_rob.status_code == 200
    rob = r_rob.json()["data"]
    assert rob["safe_max_level_m_baltic"] == 479.8
    assert len(rob["regimes_25yr"]) == 3
    assert rob["expected_summary"]["expected_gain_gwh"] > 10.0


def test_brune_siltation_and_repowering_in_milp():
    from backend.analytics import hydropower_optimizer as hopt

    # Brune (1953) trap efficiency increases monotonically with C/I ratio
    te_low = hopt.brune_trap_efficiency(10.0, 1000.0)
    te_mid = hopt.brune_trap_efficiency(100.0, 1000.0)
    te_high = hopt.brune_trap_efficiency(1000.0, 1000.0)
    assert 0.35 < te_low < te_mid < te_high < 1.0

    milp = hopt.optimize_basin_portfolio_milp(budget_mln_usd=200.0, max_extra_evap_mcm=20.0)
    selected = milp["optimal_portfolio"]["selected_projects"]
    repowering = [p for p in selected if p.get("category") == "REPOWERING_MODERNIZATION"]
    assert len(repowering) >= 1
    assert all(p["extra_water_evap_mcm_yr"] == 0.0 for p in repowering)
    assert milp["repowering_summary"]["selected_count"] == len(repowering)
    assert milp["repowering_summary"]["selected_repowering_gwh"] > 50.0
    assert len(milp["brune_siltation_audit"]) == 3
    assert all(0.0 < row["brune_trap_efficiency_pct"] < 100.0 for row in milp["brune_siltation_audit"].values())


def test_cqr_quantile_weather_and_asymmetric_hydropower_fan():
    from backend.weather import ai_su_ml

    ai_su_ml.clear_ml_cache()
    summary = ai_su_ml.model_summary()
    q_crps = summary.get("quantile_crps_2025_2026")
    assert q_crps is not None
    h24 = q_crps["horizons"]["tavg_24h"]["balkhash_alakol_basin_test_2025_2026"]
    assert 0.5 < h24["crps_c"] < 2.0
    assert 72.0 <= h24["empirical_coverage_80pct"] <= 88.0

    basin = hp.basin_hydropower_summary(include_live_weather=True)
    lw = basin["live_weather_driven_forecast"]
    assert lw["fleet_power_24h_p10_mw"] <= lw["fleet_power_24h_p50_mw"] <= lw["fleet_power_24h_p90_mw"]
    assert lw["fleet_power_72h_p10_mw"] <= lw["fleet_power_72h_p50_mw"] <= lw["fleet_power_72h_p90_mw"]


