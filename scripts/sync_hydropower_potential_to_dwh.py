"""Publish & sync 4-tier AI-SU Hydropower Potential assessments and live forecasts.

Always writes deterministic local JSON snapshots to `output/hydropower-potential/`.
When PostgreSQL DWH (`hydro_dwh` / DATABASE_URL) is reachable, executes idempotent
DDL (`HYDROPOWER_POTENTIAL_SCHEMA_SQL`) and upserts into:
  - fact_hydropower_potential_assessment
  - fact_hydropower_forecast_daily
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.analytics import hydropower_potential as hp


def sync_to_postgres(details: list[dict]) -> dict[str, object]:
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env", override=False)
    except Exception:
        pass
    db_url = os.getenv("DWH_DATABASE_URL") or os.getenv("DATABASE_URL") or "postgresql+psycopg://hydro:hydro@127.0.0.1:5433/hydro_dwh"
    if db_url.startswith("postgresql://"):
        db_url = "postgresql+psycopg://" + db_url[len("postgresql://"):]
    try:
        from sqlalchemy import create_engine, text
        sys.path.insert(0, str(ROOT / "AI-For-Energy-parser"))
        from src.dwh.schema import (
            DWH_HYDROPOWER_MODERNIZATION_SQL,
            HYDROPOWER_OPTIMIZATION_AND_DWH_UPGRADE_SQL,
            HYDROPOWER_POTENTIAL_SCHEMA_SQL,
        )
    except Exception as exc:
        return {"postgres_synced": False, "reason": f"import_error: {exc}"}

    try:
        engine = create_engine(db_url, connect_args={"connect_timeout": 3})
        with engine.begin() as conn:
            conn.execute(text(HYDROPOWER_POTENTIAL_SCHEMA_SQL))
            conn.execute(text(HYDROPOWER_OPTIMIZATION_AND_DWH_UPGRADE_SQL))
            conn.execute(text(DWH_HYDROPOWER_MODERNIZATION_SQL))

            # Upsert engineering passports & bathymetry curves
            if hp.ENGINEERING_REGISTRY_PATH.is_file():
                reg = json.loads(hp.ENGINEERING_REGISTRY_PATH.read_text(encoding="utf-8"))
                for p in reg.get("passports", []):
                    conn.execute(
                        text("""
                            INSERT INTO dim_hpp_engineering_passport (
                                plant_id, slug, operator_name, commissioning_year, last_modernization_year,
                                turbine_model, num_units, unit_rated_mw, kegoc_dispatch_role,
                                technical_availability, sediment_erosion_factor, hydropeaking_loss_factor,
                                safe_max_level_m_baltic, min_operating_level_m_baltic, irrigation_downstream_note
                            ) VALUES (
                                :plant_id, :slug, :operator, :commissioning_year, :last_modernization_year,
                                :turbine_model, :num_units, :unit_rated_mw, :kegoc_dispatch_role,
                                :technical_availability, :sediment_erosion_factor, :hydropeaking_loss_factor,
                                :safe_max_level_m_baltic, :min_operating_level_m_baltic, :irrigation_downstream_note
                            )
                            ON CONFLICT (plant_id) DO UPDATE SET
                                turbine_model = EXCLUDED.turbine_model,
                                technical_availability = EXCLUDED.technical_availability,
                                sediment_erosion_factor = EXCLUDED.sediment_erosion_factor,
                                safe_max_level_m_baltic = EXCLUDED.safe_max_level_m_baltic,
                                updated_at_utc = NOW()
                        """),
                        p,
                    )
                    for pt in p.get("bathymetry_curve", []):
                        conn.execute(
                            text("""
                                INSERT INTO dim_reservoir_bathymetry_curve (
                                    plant_id, level_m_baltic, storage_mcm, surface_area_km2
                                ) VALUES (:plant_id, :level_m, :storage_mcm, :area_km2)
                                ON CONFLICT (plant_id, level_m_baltic) DO UPDATE SET
                                    storage_mcm = EXCLUDED.storage_mcm,
                                    surface_area_km2 = EXCLUDED.surface_area_km2
                            """),
                            {"plant_id": p["plant_id"], **pt},
                        )

            # Upsert 25-year basin climate normals
            if hp.CLIMATE_NORMALS_PATH.is_file():
                cn = json.loads(hp.CLIMATE_NORMALS_PATH.read_text(encoding="utf-8"))
                wq = cn.get("interannual_wetness_quantiles") or {}
                for b_key, b_name in [("lowland_lake_belt_lt_800m", "lowland_lt_800m"), ("mountain_catchment_belt_ge_800m", "mountain_ge_800m")]:
                    belt = cn.get(b_key) or {}
                    for mr in belt.get("monthly", []):
                        conn.execute(
                            text("""
                                INSERT INTO fact_basin_climate_hydrology_normals (
                                    basin_code, elevation_belt, month_num, period_label, stations_used,
                                    tavg_c, tmin_c, tmax_c, prcp_mm, wspd_ms,
                                    dry_p10_runoff_mult, median_p50_runoff_mult, wet_p90_runoff_mult
                                ) VALUES (
                                    'ili_balkhash', :belt, :month, :period, :stations_used,
                                    :tavg_c, :tmin_c, :tmax_c, :prcp_mm, :wspd_ms,
                                    :p10, :p50, :p90
                                )
                                ON CONFLICT (basin_code, elevation_belt, month_num, period_label) DO UPDATE SET
                                    tavg_c = EXCLUDED.tavg_c, prcp_mm = EXCLUDED.prcp_mm, updated_at_utc = NOW()
                            """),
                            {
                                "belt": b_name,
                                "month": mr["month"],
                                "period": cn.get("period", "2000-2025"),
                                "stations_used": belt.get("station_count", 0),
                                "tavg_c": mr["tavg_c"],
                                "tmin_c": mr["tmin_c"],
                                "tmax_c": mr["tmax_c"],
                                "prcp_mm": mr["prcp_mm"],
                                "wspd_ms": mr["wspd_ms"],
                                "p10": (wq.get("dry_p10") or {}).get("runoff_multiplier"),
                                "p50": (wq.get("median_p50") or {}).get("runoff_multiplier"),
                                "p90": (wq.get("wet_p90") or {}).get("runoff_multiplier"),
                            },
                        )

            upserted_assessments = 0
            upserted_forecasts = 0
            for res in details:
                eng = res["engineering_inputs"]
                t1 = res["tier1_theoretical_potential"]
                t2 = res["tier2_technical_potential"]
                t3 = res["tier3_economic_potential"]
                t4 = res["tier4_ecological_sustainable_potential"]
                val = t4.get("historical_validation") or {}
                plant_meta = hp.find_plant(res["plant_id"]) or {}
                conn.execute(
                    text("""
                        INSERT INTO fact_hydropower_potential_assessment (
                            plant_id, slug, name_ru, river_name, status, turbine_type, intake_type,
                            installed_capacity_mw, gross_head_m, env_flow_fraction,
                            climate_delta_t_c, climate_precip_pct,
                            tier1_gross_gwh, tier2_technical_gwh,
                            tier3_lcoe_usd_kwh, tier3_capex_mln_usd, tier3_economically_viable,
                            tier4_sustainable_gwh, firm_power_p90_mw, capacity_factor_pct,
                            avoided_co2_kt_yr, observed_mean_gwh, validation_error_pct, payload_json
                        ) VALUES (
                            :plant_id, :slug, :name_ru, :river_name, :status, :turbine_type, :intake_type,
                            :installed_capacity_mw, :gross_head_m, :env_flow_fraction,
                            :climate_delta_t_c, :climate_precip_pct,
                            :tier1_gross_gwh, :tier2_technical_gwh,
                            :tier3_lcoe_usd_kwh, :tier3_capex_mln_usd, :tier3_economically_viable,
                            :tier4_sustainable_gwh, :firm_power_p90_mw, :capacity_factor_pct,
                            :avoided_co2_kt_yr, :observed_mean_gwh, :validation_error_pct, CAST(:payload_json AS JSONB)
                        )
                        ON CONFLICT (plant_id, env_flow_fraction, climate_delta_t_c, climate_precip_pct)
                        DO UPDATE SET
                            run_timestamp_utc = NOW(),
                            tier1_gross_gwh = EXCLUDED.tier1_gross_gwh,
                            tier2_technical_gwh = EXCLUDED.tier2_technical_gwh,
                            tier3_lcoe_usd_kwh = EXCLUDED.tier3_lcoe_usd_kwh,
                            tier3_capex_mln_usd = EXCLUDED.tier3_capex_mln_usd,
                            tier3_economically_viable = EXCLUDED.tier3_economically_viable,
                            tier4_sustainable_gwh = EXCLUDED.tier4_sustainable_gwh,
                            firm_power_p90_mw = EXCLUDED.firm_power_p90_mw,
                            capacity_factor_pct = EXCLUDED.capacity_factor_pct,
                            avoided_co2_kt_yr = EXCLUDED.avoided_co2_kt_yr,
                            observed_mean_gwh = EXCLUDED.observed_mean_gwh,
                            validation_error_pct = EXCLUDED.validation_error_pct,
                            payload_json = EXCLUDED.payload_json
                    """),
                    {
                        "plant_id": res["plant_id"],
                        "slug": plant_meta.get("slug", res["plant_id"]),
                        "name_ru": res["name_ru"],
                        "river_name": res.get("river_name"),
                        "status": res["status"],
                        "turbine_type": eng["turbine_type"],
                        "intake_type": eng["intake_type"],
                        "installed_capacity_mw": eng["installed_capacity_mw"],
                        "gross_head_m": eng["gross_head_m"],
                        "env_flow_fraction": eng["env_flow_fraction_tennant"],
                        "climate_delta_t_c": eng["climate_delta_t_c"],
                        "climate_precip_pct": eng["climate_precip_pct"],
                        "tier1_gross_gwh": t1["annual_gross_energy_gwh"],
                        "tier2_technical_gwh": t2["annual_technical_energy_gwh"],
                        "tier3_lcoe_usd_kwh": t3["lcoe_usd_kwh"],
                        "tier3_capex_mln_usd": t3["capex_breakdown_mln_usd"]["total_capex_mln_usd"],
                        "tier3_economically_viable": t3["is_economically_viable"],
                        "tier4_sustainable_gwh": t4["annual_sustainable_energy_gwh"],
                        "firm_power_p90_mw": t4["firm_power_p90_mw"],
                        "capacity_factor_pct": t4["capacity_factor_pct"],
                        "avoided_co2_kt_yr": t4["avoided_co2_kt_per_year"],
                        "observed_mean_gwh": val.get("observed_mean_annual_gwh"),
                        "validation_error_pct": val.get("relative_error_pct"),
                        "payload_json": json.dumps(res, ensure_ascii=False),
                    },
                )
                upserted_assessments += 1

                lw = res.get("live_weather_forecast") or {}
                if lw.get("status") == "LIVE_WEATHER_COUPLED" and lw.get("weather_run_id"):
                    for h in lw.get("horizons", []):
                        conn.execute(
                            text("""
                                INSERT INTO fact_hydropower_forecast_daily (
                                    weather_run_id, plant_id, valid_date_24h, lead_hours,
                                    station_tavg_c, catchment_tavg_c, snowmelt_mm_day,
                                    rain_runoff_mm_day, evaporation_mm_day,
                                    forecast_inflow_m3_s, turbine_flow_m3_s, active_units,
                                    forecast_power_mw, power_ci_low_mw, power_ci_high_mw,
                                    forecast_daily_energy_mwh, delta_vs_seasonal_pct, dispatch_regime_ru
                                ) VALUES (
                                    :weather_run_id, :plant_id, CAST(:valid_date_24h AS DATE), :lead_hours,
                                    :station_tavg_c, :catchment_tavg_c, :snowmelt_mm_day,
                                    :rain_runoff_mm_day, :evaporation_mm_day,
                                    :forecast_inflow_m3_s, :turbine_flow_m3_s, :active_units,
                                    :forecast_power_mw, :power_ci_low_mw, :power_ci_high_mw,
                                    :forecast_daily_energy_mwh, :delta_vs_seasonal_pct, :dispatch_regime_ru
                                )
                                ON CONFLICT (weather_run_id, plant_id, lead_hours)
                                DO UPDATE SET
                                    forecast_inflow_m3_s = EXCLUDED.forecast_inflow_m3_s,
                                    forecast_power_mw = EXCLUDED.forecast_power_mw,
                                    forecast_daily_energy_mwh = EXCLUDED.forecast_daily_energy_mwh,
                                    dispatch_regime_ru = EXCLUDED.dispatch_regime_ru
                            """),
                            {
                                "weather_run_id": lw["weather_run_id"],
                                "plant_id": res["plant_id"],
                                "valid_date_24h": lw["valid_date_24h"],
                                "lead_hours": h["lead_hours"],
                                "station_tavg_c": h["station_tavg_c"],
                                "catchment_tavg_c": h["catchment_tavg_c"],
                                "snowmelt_mm_day": h["snowmelt_mm_day"],
                                "rain_runoff_mm_day": h["rain_runoff_mm_day"],
                                "evaporation_mm_day": h["evaporation_mm_day"],
                                "forecast_inflow_m3_s": h["forecast_inflow_m3_s"],
                                "turbine_flow_m3_s": h["turbine_flow_m3_s"],
                                "active_units": h.get("active_units"),
                                "forecast_power_mw": h["forecast_power_mw"],
                                "power_ci_low_mw": h["power_ci_low_mw"],
                                "power_ci_high_mw": h["power_ci_high_mw"],
                                "forecast_daily_energy_mwh": h["forecast_daily_energy_mwh"],
                                "delta_vs_seasonal_pct": h["delta_vs_seasonal_pct"],
                                "dispatch_regime_ru": h["dispatch_regime_ru"],
                            },
                        )
                        upserted_forecasts += 1

            # Upsert Water-Energy Optimization (SLSQP + MILP) and DQ Audit snapshots
            opt_snap_p = ROOT / "output/dwh-marts/basin_water_energy_optimization_snapshot.json"
            dq_snap_p = ROOT / "output/dwh-marts/dwh_data_quality_report.json"
            opt_upserted = 0
            if opt_snap_p.is_file():
                opt_rep = json.loads(opt_snap_p.read_text(encoding="utf-8"))
                for slug in ("kapshagai", "moinak"):
                    item = opt_rep["lever1_reservoir_slsqp"][slug]
                    g = item["gains_summary"]
                    wc = item["water_conservation_guarantees"]
                    par = item["parameters"]
                    conn.execute(
                        text("""
                            INSERT INTO fact_reservoir_optimization_run (
                                plant_id, slug, water_priority_lambda, strict_zero_extra_evap,
                                env_flow_fraction, climate_delta_t_c, climate_precip_pct,
                                baseline_annual_gwh, optimized_annual_gwh, energy_gain_gwh, energy_gain_pct,
                                head_gain_m, evap_saved_mcm_yr, storage_change_mcm,
                                specific_water_baseline_m3_kwh, specific_water_optimized_m3_kwh,
                                zero_net_storage_depletion, ecological_flow_satisfied,
                                extra_avoided_co2_kt_yr, payload_json
                            ) VALUES (
                                :plant_id, :slug, :wp, FALSE,
                                :ef, :dt, :dp,
                                :bg, :og, :eg, :ep,
                                :hg, :ev, :sc,
                                :swb, :swo,
                                :znd, :efs,
                                :co2, CAST(:pj AS JSONB)
                            )
                            ON CONFLICT (plant_id, water_priority_lambda, strict_zero_extra_evap, env_flow_fraction, climate_delta_t_c, climate_precip_pct)
                            DO UPDATE SET
                                optimized_annual_gwh = EXCLUDED.optimized_annual_gwh,
                                energy_gain_gwh = EXCLUDED.energy_gain_gwh,
                                evap_saved_mcm_yr = EXCLUDED.evap_saved_mcm_yr,
                                run_timestamp_utc = NOW()
                        """),
                        {
                            "plant_id": item["plant_id"], "slug": slug, "wp": par["water_priority_lambda"],
                            "ef": par["env_flow_fraction"], "dt": par["climate_delta_t_c"], "dp": par["climate_precip_pct"],
                            "bg": g["baseline_annual_gwh"], "og": g["optimized_annual_gwh"], "eg": g["energy_gain_gwh"],
                            "ep": g["energy_gain_pct"], "hg": g["head_gain_m"], "ev": wc["evaporation_saved_mcm_yr"],
                            "sc": item["optimized_schedule"]["storage_change_mcm"],
                            "swb": wc["specific_water_baseline_m3_kwh"], "swo": wc["specific_water_optimized_m3_kwh"],
                            "znd": wc["zero_net_storage_depletion"], "efs": wc["ecological_flow_100pct_satisfied"],
                            "co2": g["extra_avoided_co2_kt_yr"], "pj": json.dumps(item, ensure_ascii=False),
                        },
                    )
                    opt_upserted += 1
                    for bm, om in zip(item["baseline_schedule"]["monthly"], item["optimized_schedule"]["monthly"]):
                        conn.execute(
                            text("""
                                INSERT INTO fact_reservoir_optimization_monthly (
                                    plant_id, water_priority_lambda, month_num, inflow_m3_s,
                                    baseline_release_m3_s, optimized_release_m3_s,
                                    optimized_storage_end_mcm, optimized_water_level_m,
                                    optimized_evap_loss_mcm, baseline_power_mw, optimized_power_mw, active_units
                                ) VALUES (
                                    :pid, :wp, :m, :qi, :qb, :qo, :st, :wl, :ev, :pb, :po, :au
                                )
                                ON CONFLICT (plant_id, water_priority_lambda, month_num) DO UPDATE SET
                                    optimized_release_m3_s = EXCLUDED.optimized_release_m3_s,
                                    optimized_power_mw = EXCLUDED.optimized_power_mw,
                                    updated_at_utc = NOW()
                            """),
                            {
                                "pid": item["plant_id"], "wp": par["water_priority_lambda"], "m": om["month"],
                                "qi": om["inflow_m3_s"], "qb": bm["release_m3_s"], "qo": om["release_m3_s"],
                                "st": om["storage_end_mcm"], "wl": om["water_level_m"], "ev": om["evap_loss_mcm"],
                                "pb": bm["power_mw"], "po": om["power_mw"], "au": om["active_units"],
                            },
                        )

                mp_block = opt_rep["lever3_expansion_portfolio_milp"]
                mp = mp_block["optimal_portfolio"]
                mc = mp_block["constraints"]
                conn.execute(
                    text("""
                        INSERT INTO fact_basin_milp_portfolio (
                            budget_mln_usd, max_lcoe_usd_kwh, max_extra_evap_mcm_yr,
                            selected_count, added_capacity_mw, added_annual_energy_gwh,
                            total_capex_mln_usd, portfolio_weighted_lcoe_usd_kwh,
                            extra_evap_mcm_yr, added_avoided_co2_kt_yr, selected_projects_json
                        ) VALUES (
                            :b, :ml, :me, :sc, :mw, :gwh, :cap, :wl, :ev, :co2, CAST(:pj AS JSONB)
                        )
                        ON CONFLICT (budget_mln_usd, max_lcoe_usd_kwh, max_extra_evap_mcm_yr) DO UPDATE SET
                            added_annual_energy_gwh = EXCLUDED.added_annual_energy_gwh,
                            selected_projects_json = EXCLUDED.selected_projects_json,
                            run_timestamp_utc = NOW()
                    """),
                    {
                        "b": mc["budget_mln_usd"], "ml": mc["max_lcoe_usd_kwh"], "me": mc["max_extra_evap_mcm_yr"],
                        "sc": mp["selected_count"], "mw": mp["added_capacity_mw"], "gwh": mp["added_annual_energy_gwh"],
                        "cap": mp["total_capex_mln_usd"], "wl": mp["portfolio_weighted_lcoe_usd_kwh"],
                        "ev": mp["extra_evap_mcm_yr"], "co2": mp["added_avoided_co2_kt_yr"],
                        "pj": json.dumps(mp["selected_projects"], ensure_ascii=False),
                    },
                )

            dq_inserted = 0
            if dq_snap_p.is_file():
                dq_rep = json.loads(dq_snap_p.read_text(encoding="utf-8"))
                for ds in dq_rep.get("datasets", []):
                    conn.execute(
                        text("""
                            INSERT INTO fact_dwh_data_quality_audit (
                                dataset_name, layer_name, record_count, null_value_cells,
                                duplicate_key_count, outlier_count, completeness_pct,
                                quality_status, issues_json
                            ) VALUES (
                                :dn, :ln, :rc, :nc, :dc, :oc, :cp, :qs, CAST(:ij AS JSONB)
                            )
                        """),
                        {
                            "dn": ds["dataset_name"], "ln": ds["layer_name"], "rc": ds["record_count"],
                            "nc": ds["null_value_cells"], "dc": ds["duplicate_key_count"], "oc": ds["outlier_count"],
                            "cp": ds["completeness_pct"], "qs": ds["quality_status"],
                            "ij": json.dumps(ds.get("issues", []), ensure_ascii=False),
                        },
                    )
                    dq_inserted += 1

        return {
            "postgres_synced": True,
            "assessments_upserted": upserted_assessments,
            "forecasts_upserted": upserted_forecasts,
            "optimization_runs_upserted": opt_upserted,
            "dq_audit_rows_inserted": dq_inserted,
        }
    except Exception as exc:
        return {"postgres_synced": False, "reason": f"db_unreachable_or_error: {type(exc).__name__}"}


def main() -> None:
    summary = hp.publish_hydropower_potential_snapshot()
    details = json.loads((hp.CACHE_DIR / "plants_hydropower_potential_detailed.json").read_text(encoding="utf-8"))
    pg_status = sync_to_postgres(details)
    print(json.dumps({
        "local_cache_dir": str(hp.CACHE_DIR),
        "operational_plants": summary["fleet_summary_operational_kz"]["operational_plant_count"],
        "sustainable_energy_gwh": summary["fleet_summary_operational_kz"]["tier4_annual_sustainable_energy_gwh"],
        "live_24h_mw": summary["live_weather_driven_forecast"]["fleet_power_24h_mw"],
        "postgres": pg_status,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
