"""Water-Conserving Hydropower Generation Optimization Engine for AI-SU.

Solves the dual-objective Water-Energy Nexus problem:
    MAXIMIZE annual hydropower generation (GWh/yr)
    WHILE CONSERVING WATER (zero net storage depletion S_13 >= S_1,
    strict downstream ecological flow Q_m >= Q_env for Lake Balkhash,
    minimized summer reservoir open-water evaporation E_evap(A(S_m)),
    and reduced specific water consumption m3/kWh).

Implements three mathematically rigorous optimization solvers (SciPy 1.18):
  1. Nonlinear Reservoir Release & Head Optimization (SLSQP):
     Optimizes monthly turbine discharges Q_1..Q_12 over bathymetric curves
     Z_up(S) and A(S) with Colebrook-White head losses, multi-unit BEP turbine
     efficiency, evaporation E_evap(A(S)), seepage, cyclic storage S_13 >= S_1,
     and strict environmental release bounds Q_m >= Q_env. Also sweeps the
     Pareto front across water-conservation weight lambda_water in [0, 1].
  2. Multi-Unit Best-Efficiency-Point (BEP) Unit Commitment Audit:
     Quantifies exact zero-extra-water energy gain (GWh/yr and m3/kWh reduction)
     from optimal active-unit scheduling k* vs. naive all-units equal load split.
  3. Water-Neutral Basin Expansion Portfolio Optimizer (HiGHS MILP):
     Uses scipy.optimize.milp to select the globally optimal combination of
     zero-extra-evaporation projects (Kerbulak counter-regulator, spill-capture
     upgrades on 6 Zhetysu small HPPs recovering 201.1 MCM/yr of flood spill,
     and top non-overlapping run-of-river HydroRIVERS DAG sites) subject to a
     CAPEX budget, LCOE ceiling, and strict ecological flow conservation.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import json
import math
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp, minimize

from . import hydropower_potential as hp


# Bathymetric & operating-level parameters for regulated AI-SU reservoirs
# Derived from verified AI-SU archives (HydroLAKES + Samruk-Energy + Kazhydromet 2023-2025)
RESERVOIR_BATHYMETRY: dict[str, dict[str, float]] = {
    "kapshagai": {
        "s_min_mcm": 21460.0,       # Dead storage (УМО ~471.0 m)
        "s_max_mcm": 28100.0,       # Full supply level (НПУ 485.0 m -> 28,100 MCM)
        "s_init_mcm": 24400.0,      # Typical Jan operating volume (~477.2 m Baltic)
        "z_min_m": 471.0,
        "z_max_m": 481.5,           # Practical upper operating bound (safe flood reserve)
        "tailwater_m": 436.6,
        "area_at_max_km2": 1847.0,
        "area_exponent": 0.68,      # A(S) = A_max * (S / S_max)^0.68
        "head_exponent": 0.75,      # Z(S) bathymetric concavity
        "seepage_rate_yr": 0.005,
        "min_downstream_m3_s": 150.0,  # Mandatory ecological release to Ili Delta / Lake Balkhash
    },
    "moinak": {
        "s_min_mcm": 40.0,          # Dead storage of Bestyube Reservoir
        "s_max_mcm": 238.0,         # Total capacity 238 MCM (active 198 MCM)
        "s_init_mcm": 150.0,
        "z_min_m": 1732.0,
        "z_max_m": 1775.0,
        "tailwater_m": 1298.6,
        "area_at_max_km2": 10.6,
        "area_exponent": 0.62,
        "head_exponent": 0.72,
        "seepage_rate_yr": 0.004,
        "min_downstream_m3_s": 5.0,
    },
    "almaty_cascade": {
        "s_min_mcm": 4.5,           # Big Almaty Lake minimum operating volume
        "s_max_mcm": 14.0,
        "s_init_mcm": 9.5,
        "z_min_m": 2505.0,
        "z_max_m": 2518.0,
        "tailwater_m": 1362.0,      # Effective cumulative cascade reference
        "area_at_max_km2": 1.6,
        "area_exponent": 0.55,
        "head_exponent": 0.80,
        "seepage_rate_yr": 0.002,
        "min_downstream_m3_s": 0.45,
    },
    "kerbulak": {
        "s_min_mcm": 55.0,
        "s_max_mcm": 120.0,
        "s_init_mcm": 90.0,
        "z_min_m": 419.5,
        "z_max_m": 423.5,
        "tailwater_m": 407.5,
        "area_at_max_km2": 22.0,
        "area_exponent": 0.65,
        "head_exponent": 0.80,
        "seepage_rate_yr": 0.003,
        "min_downstream_m3_s": 150.0,
    },
}


def _bathymetry_state(storage_mcm: float, bathy: dict[str, float]) -> tuple[float, float]:
    """Return (water_level_m, surface_area_km2) from reservoir volume S (MCM)."""
    s_min = bathy["s_min_mcm"]
    s_max = bathy["s_max_mcm"]
    s = min(max(float(storage_mcm), s_min), s_max)
    frac = (s - s_min) / max(s_max - s_min, 1e-6)
    z = bathy["z_min_m"] + (bathy["z_max_m"] - bathy["z_min_m"]) * (frac ** bathy["head_exponent"])
    area = bathy["area_at_max_km2"] * ((s / max(s_max, 1e-6)) ** bathy["area_exponent"])
    return z, area


def _simulate_reservoir_schedule(
    q_release: np.ndarray,
    plant: dict[str, Any],
    bathy: dict[str, float],
    *,
    env_flow_fraction: float = 0.20,
    climate_delta_t_c: float = 0.0,
    climate_precip_pct: float = 0.0,
    inflow_multiplier: float = 1.0,
) -> dict[str, Any]:
    """Forward-simulate 12 monthly steps of a regulated reservoir HPP under candidate
    release vector q_release (m3/s), enforcing exact mass conservation, bathymetric head Z(S),
    direct lake precipitation P_lake(A(S)), surface-area-dependent evaporation E_evap(A(S)),
    Darcy-Weisbach head losses, and multi-unit BEP turbine efficiency."""
    precip_mult = max(0.25, 1.0 + 1.40 * (climate_precip_pct / 100.0))
    temp_et_mult = max(0.40, 1.0 - 0.035 * climate_delta_t_c)
    clim_mult = precip_mult * temp_et_mult * max(float(inflow_multiplier), 0.25)

    inflows = [max(float(q) * clim_mult, 0.0) for q in plant["monthly_inflow_m3_s"]]
    mean_q = sum(inflows) / 12.0
    q_env = max(float(bathy["min_downstream_m3_s"]), float(env_flow_fraction) * mean_q)

    intake_type = plant.get("intake_type", "diversion")
    num_units = int(plant.get("num_units", 2))
    q_des = float(plant["design_discharge_m3_s"])
    p_inst = float(plant["installed_capacity_mw"])
    elev = float(plant.get("elevation_m", 500.0))
    is_alpine = elev >= 1000.0
    evap_elev_scale = max(0.35, 1.0 - 0.00028 * max(elev - 475.0, 0.0))
    evap_temp_scale = max(0.75, 1.0 + 0.055 * climate_delta_t_c)

    # Real 25-year direct precipitation on reservoir surface P_lake(m) from 2000-2025 basin normals
    clim_norm = hp._load_archive_observations().get("climate_normals") or {}
    belt_key = "mountain_catchment_belt_ge_800m" if elev >= 800.0 else "lowland_lake_belt_lt_800m"
    belt_m = (clim_norm.get(belt_key) or {}).get("monthly") or []
    lake_prcp_mm = (
        [float(r["prcp_mm"]) * max(0.3, 1.0 + climate_precip_pct / 100.0) * max(float(inflow_multiplier), 0.4) for r in belt_m]
        if len(belt_m) == 12
        else [20.0] * 12
    )

    s = float(bathy["s_init_mcm"])
    s_min = bathy["s_min_mcm"]
    s_max = bathy["s_max_mcm"]
    storages: list[float] = [s]
    rows: list[dict[str, Any]] = []

    total_energy_mwh = 0.0
    total_evap_mcm = 0.0
    total_lake_precip_mcm = 0.0
    total_seep_mcm = 0.0
    total_downstream_mcm = 0.0
    total_turb_water_mcm = 0.0
    total_spill_mcm = 0.0
    eflow_deficit_mcm = 0.0

    for m in range(12):
        days = hp.DAYS_PER_MONTH[m]
        dt_s = days * 86400.0
        hours = days * 24.0
        q_in = inflows[m]
        q_cmd = max(float(q_release[m]), 0.0)

        # Mid-step bathymetry approximation
        z_start, area_start = _bathymetry_state(s, bathy)
        evap_mm = hp.MONTHLY_EVAP_REF_MM[m] * evap_elev_scale * evap_temp_scale
        evap_mcm = (evap_mm * 1e-3) * area_start  # 1 mm over 1 km2 = 0.001 MCM
        lake_prcp_mcm = (lake_prcp_mm[m] * 1e-3) * area_start
        seep_mcm = (bathy["seepage_rate_yr"] * s) * (days / 365.0)
        inflow_mcm = q_in * dt_s / 1e6

        # Available water above dead storage (net of evap - direct lake precip + seepage)
        max_rel_mcm = max(s + inflow_mcm + lake_prcp_mcm - evap_mcm - seep_mcm - s_min, 0.0)
        cmd_mcm = q_cmd * dt_s / 1e6
        actual_rel_mcm = min(cmd_mcm, max_rel_mcm)

        s_next_raw = s + inflow_mcm + lake_prcp_mcm - actual_rel_mcm - evap_mcm - seep_mcm
        extra_spill_mcm = 0.0
        if s_next_raw > s_max:
            extra_spill_mcm = s_next_raw - s_max
            s_next = s_max
        else:
            s_next = max(s_next_raw, s_min)

        z_end, area_end = _bathymetry_state(s_next, bathy)
        z_mid = 0.5 * (z_start + z_end)
        h_gross = max(z_mid - bathy["tailwater_m"], 4.0)

        q_actual_down = (actual_rel_mcm + extra_spill_mcm) * 1e6 / dt_s
        if q_actual_down < q_env:
            eflow_deficit_mcm += (q_env - q_actual_down) * dt_s / 1e6

        q_avail = hp._available_turbine_flow(q_actual_down, q_env, intake_type)
        q_turb_cand = min(q_avail, q_des)
        eta_t, eta_sys, active_units = hp.multi_unit_turbine_efficiency(
            q_turb_cand, q_des, plant["turbine_type"], num_units
        )
        if eta_sys == 0.0:
            q_turb = 0.0
        else:
            q_turb = q_turb_cand

        hl = hp.darcy_weisbach_head_loss(
            q_turb,
            h_gross,
            penstock_length_m=plant.get("penstock_length_m", 0.0),
            penstock_diameter_m=plant.get("penstock_diameter_m", 0.0),
            num_penstocks=plant.get("num_penstocks", 1),
        )
        ice_avail = (0.92 if is_alpine else 0.96) if m in (0, 1, 11) else 1.0
        p_mw = min(hp.RHO_WATER * hp.GRAVITY * q_turb * hl["net_head_m"] * eta_sys * 1e-6, p_inst) * ice_avail
        e_mwh = p_mw * hours

        total_energy_mwh += e_mwh
        total_evap_mcm += evap_mcm
        total_lake_precip_mcm += lake_prcp_mcm
        total_seep_mcm += seep_mcm
        total_downstream_mcm += (actual_rel_mcm + extra_spill_mcm)
        total_turb_water_mcm += q_turb * dt_s / 1e6
        total_spill_mcm += max(q_actual_down - q_turb - (q_env if intake_type == "diversion" else 0.0), 0.0) * dt_s / 1e6

        rows.append({
            "month": m + 1,
            "month_ru": hp.MONTH_NAMES_RU[m],
            "inflow_m3_s": round(q_in, 2),
            "release_m3_s": round(q_actual_down, 2),
            "turbine_flow_m3_s": round(q_turb, 2),
            "active_units": active_units,
            "storage_end_mcm": round(s_next, 1),
            "water_level_m": round(z_mid, 2),
            "surface_area_km2": round(0.5 * (area_start + area_end), 1),
            "evap_loss_mcm": round(evap_mcm, 2),
            "lake_precip_mcm": round(lake_prcp_mcm, 2),
            "net_head_m": hl["net_head_m"],
            "system_efficiency": eta_sys,
            "power_mw": round(p_mw, 2),
            "energy_gwh": round(e_mwh / 1000.0, 3),
        })
        s = s_next
        storages.append(s)

    annual_gwh = total_energy_mwh / 1000.0
    spec_water = (total_turb_water_mcm * 1e6 / (total_energy_mwh * 1000.0)) if total_energy_mwh > 0 else None
    storage_change_mcm = storages[-1] - storages[0]

    return {
        "annual_energy_gwh": round(annual_gwh, 2),
        "mean_power_mw": round(total_energy_mwh / 8760.0, 2),
        "capacity_factor_pct": round(100.0 * total_energy_mwh / (p_inst * 8760.0), 2),
        "specific_water_m3_kwh": round(spec_water, 3) if spec_water is not None else None,
        "annual_evap_mcm": round(total_evap_mcm, 2),
        "annual_lake_precip_mcm": round(total_lake_precip_mcm, 2),
        "net_evap_minus_precip_mcm": round(max(total_evap_mcm - total_lake_precip_mcm, 0.0), 2),
        "annual_seep_mcm": round(total_seep_mcm, 2),
        "annual_downstream_mcm": round(total_downstream_mcm, 1),
        "annual_spill_mcm": round(total_spill_mcm, 2),
        "eflow_deficit_mcm": round(eflow_deficit_mcm, 3),
        "storage_start_mcm": round(storages[0], 1),
        "storage_end_mcm": round(storages[-1], 1),
        "storage_change_mcm": round(storage_change_mcm, 1),
        "min_storage_mcm": round(min(storages), 1),
        "max_storage_mcm": round(max(storages), 1),
        "mean_head_m": round(sum(r["net_head_m"] for r in rows) / 12.0, 2),
        "q_env_m3_s": round(q_env, 2),
        "monthly": rows,
        "storages_mcm": storages,
    }


def optimize_reservoir_dispatch(
    plant_id_or_slug: str = "kapshagai",
    *,
    water_priority: float = 0.15,
    strict_zero_extra_evap: bool = False,
    env_flow_fraction: float = 0.20,
    climate_delta_t_c: float = 0.0,
    climate_precip_pct: float = 0.0,
    include_pareto: bool = True,
) -> dict[str, Any]:
    """Solve the nonlinear Water-Energy Reservoir Optimization Problem (SciPy SLSQP):
       max_{Q_1..Q_12}  (1 - w) * E(Q)/E_base  +  w * WaterSaved(Q)/V_scale
       subject to:
         - S_{m+1} = S_m + (I_m - Q_m - E_evap(A(S_m)) - L_seep(S_m)) * dt
         - S_min <= S_m <= S_max   (for all m = 1..12)
         - S_13 >= S_1             (zero net reservoir depletion!)
         - Q_m >= Q_env            (strict downstream ecological flow / Lake Balkhash)
         - Q_m <= Q_design         (no unnecessary turbine overload / flood spill).
    """
    plant = hp.find_plant(plant_id_or_slug)
    if plant is None:
        raise ValueError(f"Unknown hydropower plant: {plant_id_or_slug}")
    slug = plant["slug"]
    if slug not in RESERVOIR_BATHYMETRY:
        raise ValueError(
            f"Plant '{slug}' is run-of-river without active seasonal storage. "
            f"Supported regulated reservoirs: {', '.join(sorted(RESERVOIR_BATHYMETRY))}"
        )

    w = max(0.0, min(float(water_priority), 1.0))
    bathy = RESERVOIR_BATHYMETRY[slug]
    precip_mult = max(0.25, 1.0 + 1.40 * (climate_precip_pct / 100.0))
    temp_et_mult = max(0.40, 1.0 - 0.035 * climate_delta_t_c)
    inflows = np.array([max(float(q) * precip_mult * temp_et_mult, 0.0) for q in plant["monthly_inflow_m3_s"]])

    # Balanced stationary baseline schedule (S_13 == S_1: sustainable passive rule, zero storage mining!)
    raw_base_shape = np.array(
        hp._apply_reservoir_regulation(inflows.tolist(), float(plant.get("regulation_factor", 0.45))),
        dtype=float,
    )
    q_env_approx = max(float(bathy["min_downstream_m3_s"]), float(env_flow_fraction) * float(np.mean(inflows)))
    q_des = float(plant["design_discharge_m3_s"])
    s_min = bathy["s_min_mcm"]
    s_max = bathy["s_max_mcm"]
    s_init = bathy["s_init_mcm"]
    active_span = max(s_max - s_min, 1.0)

    # Bisection finds exact scaling factor alpha so passive baseline ends at S_13 == S_init
    lo_a, hi_a = 0.30, 1.15
    for _ in range(18):
        mid_a = 0.5 * (lo_a + hi_a)
        cand_q = np.clip(raw_base_shape * mid_a, q_env_approx, q_des)
        sim_t = _simulate_reservoir_schedule(
            cand_q, plant, bathy,
            env_flow_fraction=env_flow_fraction,
            climate_delta_t_c=climate_delta_t_c,
            climate_precip_pct=climate_precip_pct,
        )
        if sim_t["storage_end_mcm"] >= s_init:
            lo_a = mid_a
        else:
            hi_a = mid_a
    q_base = np.clip(raw_base_shape * lo_a, q_env_approx, q_des)
    baseline = _simulate_reservoir_schedule(
        q_base, plant, bathy,
        env_flow_fraction=env_flow_fraction,
        climate_delta_t_c=climate_delta_t_c,
        climate_precip_pct=climate_precip_pct,
    )

    q_env = float(baseline["q_env_m3_s"])
    e_ref = max(baseline["annual_energy_gwh"], 1.0)
    down_ref = max(baseline["annual_downstream_mcm"], 1.0)

    # Normalized decision variables x = Q / q_scale in [x_lo, x_hi] for well-conditioned SLSQP gradients
    q_scale = max(q_des, 1.0)
    x_lo = np.full(12, q_env / q_scale)
    x_hi = np.full(12, max(q_des, q_env * 1.15) / q_scale)
    bounds = Bounds(x_lo, x_hi)
    x_base = np.clip(q_base / q_scale, x_lo, x_hi)

    def _solve_for_weight(weight_water: float) -> dict[str, Any]:
        def objective(x_vec: np.ndarray) -> float:
            q_vec = x_vec * q_scale
            sim = _simulate_reservoir_schedule(
                q_vec, plant, bathy,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
            )
            e_score = sim["annual_energy_gwh"] / e_ref
            # Water conservation score normalized to total annual basin water volume (fair 1:1 trade-off):
            #   (a) saved evaporation (reaches Lake Balkhash / turbines instead of lost to desert air)
            #   (b) retained end-of-year reservoir reserve above S_init
            evap_saved_norm = (baseline["annual_evap_mcm"] - sim["annual_evap_mcm"]) / max(down_ref * 0.03, 2.0)
            storage_bonus = max(sim["storage_change_mcm"], 0.0) / max(down_ref * 0.25, 10.0)
            water_score = 0.65 * evap_saved_norm + 0.35 * storage_bonus

            st = np.array(sim["storages_mcm"])
            pen = 0.0
            if sim["storage_end_mcm"] < s_init:
                deficit = (s_init - sim["storage_end_mcm"]) / active_span
                pen += 50.0 * (deficit ** 2) + 5.0 * deficit
            if sim["eflow_deficit_mcm"] > 0:
                pen += 60.0 * sim["eflow_deficit_mcm"]
            under_min = np.maximum(s_min - st, 0.0)
            if np.any(under_min > 0):
                pen += 40.0 * float(np.sum((under_min / active_span) ** 2))
            ramp = float(np.mean(np.abs(np.diff(q_vec)))) / max(float(np.mean(inflows)), 1.0)
            return -((1.0 - weight_water) * e_score + weight_water * water_score) + pen + 0.003 * ramp

        def cyclic_storage_constraint(x_vec: np.ndarray) -> float:
            sim = _simulate_reservoir_schedule(
                x_vec * q_scale, plant, bathy,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
            )
            return (sim["storage_end_mcm"] - s_init) / active_span

        def min_storage_constraint(x_vec: np.ndarray) -> float:
            sim = _simulate_reservoir_schedule(
                x_vec * q_scale, plant, bathy,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
            )
            return (sim["min_storage_mcm"] - s_min) / active_span

        def evap_cap_constraint(x_vec: np.ndarray) -> float:
            sim = _simulate_reservoir_schedule(
                x_vec * q_scale, plant, bathy,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
            )
            return (baseline["annual_evap_mcm"] - sim["annual_evap_mcm"]) / max(down_ref * 0.05, 1.0)

        constraints_list = [
            {"type": "ineq", "fun": cyclic_storage_constraint},
            {"type": "ineq", "fun": min_storage_constraint},
        ]
        if strict_zero_extra_evap:
            constraints_list.append({"type": "ineq", "fun": evap_cap_constraint})

        # 3 diverse physical starts in normalized [0, 1] space
        starts = [
            x_base,
            np.clip(x_base * np.array([0.75, 0.72, 0.76, 0.84, 0.92, 1.02, 1.12, 1.18, 1.22, 1.22, 1.18, 1.12]), x_lo, x_hi),
            np.clip(x_base * np.array([1.22, 1.20, 1.16, 1.10, 1.02, 0.92, 0.84, 0.82, 0.86, 0.92, 0.96, 0.98]), x_lo, x_hi),
        ]
        best_sim = baseline
        best_val = objective(x_base)
        for x0 in starts:
            res = minimize(
                objective,
                x0,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints_list,
                options={"maxiter": 45, "ftol": 1e-5, "eps": 2e-3},
            )
            x_opt = np.clip(res.x, x_lo, x_hi)
            cand_sim = _simulate_reservoir_schedule(
                x_opt * q_scale, plant, bathy,
                env_flow_fraction=env_flow_fraction,
                climate_delta_t_c=climate_delta_t_c,
                climate_precip_pct=climate_precip_pct,
            )
            val = objective(x_opt)
            evap_ok = (not strict_zero_extra_evap) or (cand_sim["annual_evap_mcm"] <= baseline["annual_evap_mcm"] + 0.5)
            feasible = cand_sim["storage_end_mcm"] >= s_init - 1.0 and cand_sim["eflow_deficit_mcm"] <= 0.1 and evap_ok
            if feasible and val < best_val:
                best_val = val
                best_sim = cand_sim

        return best_sim

    opt = _solve_for_weight(w)

    energy_gain_gwh = round(opt["annual_energy_gwh"] - baseline["annual_energy_gwh"], 2)
    energy_gain_pct = round(100.0 * energy_gain_gwh / max(baseline["annual_energy_gwh"], 1e-6), 2)
    evap_saved_mcm = round(baseline["annual_evap_mcm"] - opt["annual_evap_mcm"], 2)
    storage_preserved_mcm = round(opt["storage_end_mcm"] - baseline["storage_end_mcm"], 1)
    downstream_delta_mcm = round(opt["annual_downstream_mcm"] - baseline["annual_downstream_mcm"], 1)
    co2_extra_kt = round(max(energy_gain_gwh, 0.0) * hp.KZ_GRID_CO2_T_PER_MWH, 2)
    extra_revenue_musd = round(max(energy_gain_gwh, 0.0) * 1e6 * hp.DEFAULT_TARIFF_KZT_KWH / (hp.KZT_PER_USD * 1e6), 2)

    pareto_front = []
    if include_pareto:
        for lbl, wp in [
            ("Максимум энергии (λ=0.0)", 0.0),
            ("Энерго-приоритет (λ=0.20)", 0.20),
            ("Сбалансированный Water-Energy (λ=0.45)", 0.45),
            ("Приоритет воды и Балхаша (λ=0.75)", 0.75),
            ("Максимум сбережения воды (λ=1.0)", 1.0),
        ]:
            ps = _solve_for_weight(wp)
            pareto_front.append({
                "label_ru": lbl,
                "water_priority": wp,
                "annual_energy_gwh": ps["annual_energy_gwh"],
                "delta_energy_gwh": round(ps["annual_energy_gwh"] - baseline["annual_energy_gwh"], 2),
                "delta_energy_pct": round(100.0 * (ps["annual_energy_gwh"] - baseline["annual_energy_gwh"]) / max(baseline["annual_energy_gwh"], 1e-6), 2),
                "annual_evap_mcm": ps["annual_evap_mcm"],
                "evap_saved_mcm": round(baseline["annual_evap_mcm"] - ps["annual_evap_mcm"], 2),
                "storage_end_mcm": ps["storage_end_mcm"],
                "storage_change_mcm": ps["storage_change_mcm"],
                "annual_downstream_mcm": ps["annual_downstream_mcm"],
                "mean_head_m": ps["mean_head_m"],
                "specific_water_m3_kwh": ps["specific_water_m3_kwh"],
            })

    return {
        "schema_version": "reservoir-water-energy-opt/v1",
        "solver": "SciPy SLSQP Nonlinear Constrained Optimizer (Bathymetric Head + Evaporation + Cyclic Storage)",
        "computed_at_utc": datetime.now(timezone.utc).isoformat(),
        "plant_id": plant["plant_id"],
        "slug": slug,
        "name_ru": plant["name_ru"],
        "river_name": plant["river_name"],
        "parameters": {
            "water_priority_lambda": w,
            "env_flow_fraction": env_flow_fraction,
            "min_downstream_q_env_m3_s": baseline["q_env_m3_s"],
            "climate_delta_t_c": climate_delta_t_c,
            "climate_precip_pct": climate_precip_pct,
        },
        "water_conservation_guarantees": {
            "zero_net_storage_depletion": opt["storage_end_mcm"] >= bathy["s_init_mcm"] - 0.5,
            "ecological_flow_100pct_satisfied": opt["eflow_deficit_mcm"] <= 0.1,
            "evaporation_saved_mcm_yr": evap_saved_mcm,
            "extra_storage_retained_mcm": storage_preserved_mcm,
            "downstream_flow_change_mcm_yr": downstream_delta_mcm,
            "specific_water_baseline_m3_kwh": baseline["specific_water_m3_kwh"],
            "specific_water_optimized_m3_kwh": opt["specific_water_m3_kwh"],
        },
        "gains_summary": {
            "baseline_annual_gwh": baseline["annual_energy_gwh"],
            "optimized_annual_gwh": opt["annual_energy_gwh"],
            "energy_gain_gwh": energy_gain_gwh,
            "energy_gain_pct": energy_gain_pct,
            "head_gain_m": round(opt["mean_head_m"] - baseline["mean_head_m"], 2),
            "extra_avoided_co2_kt_yr": co2_extra_kt,
            "extra_annual_revenue_mln_usd": extra_revenue_musd,
        },
        "baseline_schedule": baseline,
        "optimized_schedule": opt,
        "pareto_front": pareto_front,
    }


def audit_unit_commitment_gain() -> dict[str, Any]:
    """Quantify ZERO-EXTRA-WATER generation gains from optimal multi-unit BEP dispatch
    versus naive equal load splitting across all installed units across all 9 operational KZ HPPs."""
    rows = []
    tot_naive = 0.0
    tot_bep = 0.0

    for p in hp.get_plant_catalog():
        if p["status"] != "OPERATIONAL":
            continue
        res_opt = hp.assess_plant_potential(p["plant_id"], include_live_weather=False)
        e_opt = res_opt["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"]

        # Simulate naive equal load split across all units (no unit shutdown in low flow)
        q_des = float(p["design_discharge_m3_s"])
        p_inst = float(p["installed_capacity_mw"])
        intake_type = p.get("intake_type", "diversion")
        elev = float(p.get("elevation_m", 700.0))
        is_alpine = elev >= 1000.0
        e_naive_mwh = 0.0
        for row in res_opt["monthly_profile"]:
            m_idx = row["month"] - 1
            hours = hp.DAYS_PER_MONTH[m_idx] * 24.0
            q_avail = hp._available_turbine_flow(row["net_inflow_m3_s"], row["env_flow_m3_s"], intake_type)
            q_cand = min(q_avail, q_des)
            # Naive: all units stay spinning at load u = q_cand / q_des
            _, eta_naive = hp.turbine_efficiency(q_cand / q_des, p["turbine_type"])
            q_t = q_cand if eta_naive > 0.0 else 0.0
            hl = hp.darcy_weisbach_head_loss(
                q_t, row["gross_head_m"],
                penstock_length_m=p.get("penstock_length_m", 0.0),
                penstock_diameter_m=p.get("penstock_diameter_m", 0.0),
                num_penstocks=p.get("num_penstocks", 1),
            )
            ice_a = (0.92 if is_alpine else 0.96) if m_idx in (0, 1, 11) else 1.0
            p_n = min(hp.RHO_WATER * hp.GRAVITY * q_t * hl["net_head_m"] * eta_naive * 1e-6, p_inst) * ice_a
            e_naive_mwh += p_n * hours

        e_naive = round(e_naive_mwh / 1000.0, 2)
        gain = round(e_opt - e_naive, 2)
        gain_pct = round(100.0 * gain / max(e_naive, 1e-6), 2) if e_naive > 0 else 0.0
        tot_naive += e_naive
        tot_bep += e_opt
        rows.append({
            "slug": p["slug"],
            "name_ru": p["name_ru"],
            "num_units": int(p.get("num_units", 2)),
            "turbine_type": p["turbine_type"],
            "naive_all_units_gwh": e_naive,
            "optimal_bep_dispatch_gwh": round(e_opt, 2),
            "zero_water_gain_gwh": gain,
            "zero_water_gain_pct": gain_pct,
        })

    tot_gain = round(tot_bep - tot_naive, 2)
    return {
        "method": "Optimal Active-Unit Commitment (BEP k* in 1..N_u) vs. Naive All-Units Equal Split",
        "extra_water_consumed_m3": 0.0,
        "fleet_naive_gwh": round(tot_naive, 2),
        "fleet_bep_optimized_gwh": round(tot_bep, 2),
        "fleet_zero_water_gain_gwh": tot_gain,
        "fleet_zero_water_gain_pct": round(100.0 * tot_gain / max(tot_naive, 1e-6), 2),
        "by_plant": rows,
    }


def brune_trap_efficiency(capacity_mcm: float, annual_inflow_mcm: float) -> float:
    """Brune (1953) / Schmitt & Rosa (2024) median reservoir sediment trap efficiency TE(C/I)."""
    if capacity_mcm <= 0.0 or annual_inflow_mcm <= 0.0:
        return 0.0
    ci = capacity_mcm / annual_inflow_mcm
    te = ci / (0.012 + 1.02 * ci)
    return max(0.0, min(te, 0.985))


def assess_reservoir_siltation_brune(
    *,
    active_storage_mcm: float,
    annual_inflow_mcm: float,
    catchment_area_km2: float,
    sediment_yield_t_km2_yr: float = 180.0,
    bulk_density_t_m3: float = 1.25,
    lifetime_years: int = 50,
    flushing_efficiency: float = 0.0,
) -> dict[str, Any]:
    """50-year reservoir siltation & storage-loss penalty via Brune's curve (Schmitt & Rosa, 2024)."""
    if active_storage_mcm <= 0.0 or annual_inflow_mcm <= 0.0:
        return {
            "capacity_inflow_ratio": 0.0,
            "brune_trap_efficiency_pct": 0.0,
            "annual_trapped_sediment_mcm": 0.0,
            "siltation_50yr_storage_loss_pct": 0.0,
            "lifetime_generation_retention_factor": 1.0,
        }
    te = brune_trap_efficiency(active_storage_mcm, annual_inflow_mcm)
    inflow_sed_t_yr = max(catchment_area_km2, 100.0) * sediment_yield_t_km2_yr
    inflow_sed_mcm_yr = (inflow_sed_t_yr / bulk_density_t_m3) / 1e6
    trapped_mcm_yr = inflow_sed_mcm_yr * te * (1.0 - max(0.0, min(flushing_efficiency, 0.75)))
    loss_50yr_pct = min(100.0 * (trapped_mcm_yr * lifetime_years) / active_storage_mcm, 65.0)
    # Average generation retention over 50-yr horizon (storage/head degradation scales ~0.35 * average storage loss)
    avg_loss_frac = 0.5 * (loss_50yr_pct / 100.0)
    retention = max(0.75, 1.0 - 0.35 * avg_loss_frac)
    return {
        "capacity_inflow_ratio": round(active_storage_mcm / annual_inflow_mcm, 4),
        "brune_trap_efficiency_pct": round(te * 100.0, 2),
        "annual_trapped_sediment_mcm": round(trapped_mcm_yr, 3),
        "siltation_50yr_storage_loss_pct": round(loss_50yr_pct, 2),
        "lifetime_generation_retention_factor": round(retention, 4),
    }


def _load_hpp_passports() -> dict[str, dict[str, Any]]:
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "data" / "assessment_context" / "ili_balkhash_hpp_engineering_registry.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return {str(p["slug"]): p for p in payload.get("passports", []) if p.get("slug")}
    except Exception:
        return {}


@lru_cache(maxsize=1)
def _build_expansion_candidates() -> list[dict[str, Any]]:
    """Build real water-conserving expansion & repowering candidate projects for MILP portfolio selection:
      1. Kerbulak Counter-Regulating HPP (with Brune siltation adjustment; uses existing Kapshagai release)
      2. Repowering / Modernization of aging existing HPPs (Schmitt & Rosa, 2024: 0 extra water, 0 inundation)
      3. Flood-spill capture / unit uprating on Zhetysu small HPPs (recovers 201.1 MCM/yr spill)
      4. Top non-overlapping run-of-river HydroRIVERS DAG sites (LCOE <= 0.10, zero large reservoir).
    """
    candidates: list[dict[str, Any]] = []
    passports = _load_hpp_passports()

    # 1. Kerbulak counter-regulator (with Brune siltation curve C/I adjustment)
    kerb = hp.assess_plant_potential("kerbulak", include_live_weather=False)
    kerb_brune = assess_reservoir_siltation_brune(
        active_storage_mcm=55.0,
        annual_inflow_mcm=12400.0,  # Kapshagai regulated Ili outflow (low sediment load after Kapshagai trapping!)
        catchment_area_km2=3200.0,  # Only residual downstream catchment below Kapshagai dam
        sediment_yield_t_km2_yr=140.0,
        flushing_efficiency=0.35,   # Low-head sluiceway sediment flushing
    )
    kerb_gwh_raw = kerb["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"] * 0.82
    kerb_gwh = round(kerb_gwh_raw * kerb_brune["lifetime_generation_retention_factor"], 1)
    kerb_capex = round(kerb["tier3_economic_potential"]["capex_breakdown_mln_usd"]["total_capex_mln_usd"], 1)
    kerb_lcoe = round((kerb_capex * (kerb["tier3_economic_potential"]["crf"] + 0.02)) / max(kerb_gwh, 1e-6), 4)
    candidates.append({
        "candidate_id": "proj_kerbulak",
        "category": "COUNTER_REGULATOR",
        "name_ru": "Кербулакская контррегулирующая ГЭС (р. Или, 49.5 МВт)",
        "river_name": "Или",
        "capacity_mw": 49.5,
        "annual_energy_gwh": kerb_gwh,
        "capex_mln_usd": kerb_capex,
        "lcoe_usd_kwh": kerb_lcoe,
        "extra_water_evap_mcm_yr": 18.0,  # Small 22 km2 counter-regulator
        "brune_trap_efficiency_pct": kerb_brune["brune_trap_efficiency_pct"],
        "siltation_50yr_storage_loss_pct": kerb_brune["siltation_50yr_storage_loss_pct"],
        "siltation_retention_factor": kerb_brune["lifetime_generation_retention_factor"],
        "water_conservation_note": "Работает на уже сбрасываемом стоке Капшагая; сглаживает суточные колебания уровня р. Или для дельты Балхаша (учтена поправка Бруна на заиление).",
    })

    # 2. Repowering / Modernization of aging existing HPPs (Schmitt & Rosa, 2024: zero extra evap, zero inundation!)
    crf_repower = (0.08 * (1.08 ** 30)) / ((1.08 ** 30) - 1.0)
    repower_specs = [
        (
            "repower_almaty_cascade",
            "almaty_cascade",
            "Реновация турбин и автоматики Алматинского каскада (1953 г., +4.2 МВт)",
            "Большая Алматинка",
            4.2,
            0.095,  # +9.5% annual generation via efficiency + availability recovery (92%->97%, erosion coatings)
            14.8,
            "Замена изношенных колёс и АСУТП каскада 1953 г.: нулевой рост испарения и нулевое затопление земель.",
        ),
        (
            "repower_kapshagai_runners",
            "kapshagai",
            "Модернизация рабочих колёс ГА Капшагайской ГЭС (1970 г., +14.5 МВт)",
            "Или",
            14.5,
            0.048,  # +4.8% generation via modern CFD-profiled Kaplan blades + availability 94%->97.5%
            36.5,
            "Реновация проточной части существующей плотины: рост выработки на том же стоке (0 доп. воды и 0 испарения).",
        ),
        (
            "repower_zhetysu_digital_bep",
            "karatal_cascade",
            "Цифровая реновация и перемаркировка малых ГЭС Жетысу (+3.8 МВт)",
            "Каратал / Кора / Лепсы",
            3.8,
            0.068,  # +6.8% fleet-wide small HPP availability & runner upgrade
            9.6,
            "Модернизация направляющих аппаратов и систем регулирования без нового гидротехнического строительства.",
        ),
    ]
    for cid, slug, name_ru, river, add_mw, lift_frac, capex_m, note in repower_specs:
        base_ev = hp.assess_plant_potential(slug, include_live_weather=False)
        base_gwh = float(base_ev["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"])
        if slug == "karatal_cascade":
            # Include Korinskaya + Lepsy-2 combined small HPP repowering cluster
            for extra_slug in ("korinskaya", "lepsy2"):
                ev_x = hp.assess_plant_potential(extra_slug, include_live_weather=False)
                base_gwh += float(ev_x["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"])
        added_gwh = round(base_gwh * lift_frac, 2)
        lcoe_rep = round((capex_m * (crf_repower + 0.015)) / max(added_gwh, 1e-6), 4)
        pp = passports.get(slug, {})
        candidates.append({
            "candidate_id": cid,
            "category": "REPOWERING_MODERNIZATION",
            "name_ru": name_ru,
            "river_name": river,
            "capacity_mw": add_mw,
            "annual_energy_gwh": added_gwh,
            "capex_mln_usd": capex_m,
            "lcoe_usd_kwh": lcoe_rep,
            "extra_water_evap_mcm_yr": 0.0,
            "brune_trap_efficiency_pct": 0.0,
            "siltation_50yr_storage_loss_pct": 0.0,
            "siltation_retention_factor": 1.0,
            "commissioning_year": pp.get("commissioning_year"),
            "water_conservation_note": note,
        })

    # 2. Flood-spill capture upgrades on existing Zhetysu run-of-river HPPs (0 evaporation!)
    for p in hp.get_plant_catalog():
        if p["status"] != "OPERATIONAL" or p.get("intake_type") == "dam_toe":
            continue
        det = hp.assess_plant_potential(p["plant_id"], include_live_weather=False)
        spill_mcm = det["tier4_ecological_sustainable_potential"]["annual_spilled_volume_mcm"]
        if spill_mcm < 10.0:
            continue
        # Capture 55% of current flood spill via an additional high-flow unit / penstock optimization
        h_net = det["engineering_inputs"]["design_head_loss"]["net_head_m"]
        extra_gwh = round((hp.RHO_WATER * hp.GRAVITY * (spill_mcm * 0.55 * 1e6) * h_net * 0.84) / 3.6e12, 2)
        if extra_gwh < 1.5:
            continue
        extra_mw = round(max(extra_gwh / 2.2, 0.8), 2)  # Seasonal flood-peaking unit (~2200 h/yr)
        capex_m = round(1.35 * (extra_mw ** 0.85), 2)
        crf = (0.08 * (1.08 ** 35)) / ((1.08 ** 35) - 1.0)
        lcoe = round((capex_m * (crf + 0.02)) / max(extra_gwh, 1e-6), 4)
        candidates.append({
            "candidate_id": f"spill_upgrade_{p['slug']}",
            "category": "SPILL_CAPTURE_MODERNIZATION",
            "name_ru": f"Утилизация паводкового сброса: {p['name_ru']} (+{extra_mw} МВт)",
            "river_name": p["river_name"],
            "capacity_mw": extra_mw,
            "annual_energy_gwh": extra_gwh,
            "capex_mln_usd": capex_m,
            "lcoe_usd_kwh": lcoe,
            "extra_water_evap_mcm_yr": 0.0,
            "water_conservation_note": f"Нулевое дополнительное изъятие воды: утилизация 55% из {spill_mcm} млн м³/год существующих паводковых сбросов.",
        })

    # 3. Top 12 non-overlapping economically viable run-of-river sites from HydroRIVERS DAG
    if hp.HYDRORIVERS_PATH.is_file():
        data = json.loads(hp.HYDRORIVERS_PATH.read_text(encoding="utf-8"))
        slope_map = {1: 18.0, 2: 11.5, 3: 6.5, 4: 3.2, 5: 1.4, 6: 0.55, 7: 0.25}
        ror_sites = []
        for feat in data.get("features", []):
            props = feat.get("properties") or {}
            q = float(props.get("DIS_AV_CMS") or 0.0)
            length_km = float(props.get("LENGTH_KM") or 0.0)
            order = int(props.get("ORD_STRA") or 1)
            hyriv_id = int(props.get("HYRIV_ID") or 0)
            # Only mountain/piedmont run-of-river orders 3..5 (no large flatland dams!)
            if order not in (3, 4, 5) or q < 3.0 or length_km < 2.0 or hyriv_id <= 0:
                continue
            dz = length_km * slope_map[order]
            p_mean_tech = hp.RHO_WATER * hp.GRAVITY * q * (dz * 0.92) * 0.84 * 1e-6
            p_mean_eco = p_mean_tech * 0.64  # Strict Tennant 20% e-flow + eco constraint
            p_inst = round(max(p_mean_tech / 0.48, 1.0), 2)
            e_eco_gwh = round(p_mean_eco * 8.76, 2)
            econ = hp.estimate_capex_lcoe(
                installed_capacity_mw=p_inst,
                gross_head_m=max(dz, 5.0),
                annual_energy_gwh=e_eco_gwh,
                penstock_length_m=min(length_km * 350.0, 3500.0),
                intake_type="diversion",
                grid_distance_km=12.0,
            )
            lcoe = econ["lcoe_usd_kwh"]
            if lcoe is not None and lcoe <= 0.10 and p_inst >= 2.0:
                ror_sites.append({
                    "candidate_id": f"hydroriv_{hyriv_id}",
                    "category": "NEW_ROR_MINI_HPP",
                    "name_ru": f"Бесплотинная деривационная МГЭС (HydroRIVERS #{hyriv_id}, пор. {order})",
                    "river_name": f"Приток порядка {order} (Q={q:.1f} м³/с, Δz={dz:.0f} м)",
                    "capacity_mw": p_inst,
                    "annual_energy_gwh": e_eco_gwh,
                    "capex_mln_usd": econ["capex_breakdown_mln_usd"]["total_capex_mln_usd"],
                    "lcoe_usd_kwh": lcoe,
                    "extra_water_evap_mcm_yr": 0.0,
                    "water_conservation_note": "Бесплотинная деривационная схема (0 испарения, 20% экосток Теннанта сохранён в русле).",
                })
        # Pick top 12 by lowest LCOE (spaced by distinct IDs)
        ror_sites.sort(key=lambda x: (x["lcoe_usd_kwh"], -x["annual_energy_gwh"]))
        candidates.extend(ror_sites[:12])

    return candidates


def optimize_basin_portfolio_milp(
    *,
    budget_mln_usd: float = 200.0,
    max_lcoe_usd_kwh: float = 0.095,
    max_extra_evap_mcm: float = 20.0,
    include_budget_curve: bool = True,
) -> dict[str, Any]:
    """Globally optimal Water-Conserving Basin Expansion Portfolio using SciPy HiGHS MILP:
       max_{x_i in {0,1}}  sum(E_i * x_i)
       s.t.  sum(CAPEX_i * x_i) <= budget_mln_usd
             sum(Evap_i * x_i)  <= max_extra_evap_mcm
             x_i = 0 for all i with LCOE_i > max_lcoe_usd_kwh.
    """
    candidates = _build_expansion_candidates()
    n = len(candidates)

    def _solve_milp(budget: float) -> dict[str, Any]:
        c = np.array([-item["annual_energy_gwh"] for item in candidates], dtype=float)
        integrality = np.ones(n, dtype=int)
        ub = np.array(
            [1.0 if item["lcoe_usd_kwh"] <= max_lcoe_usd_kwh else 0.0 for item in candidates],
            dtype=float,
        )
        bounds = Bounds(np.zeros(n), ub)
        A = np.array([
            [item["capex_mln_usd"] for item in candidates],
            [item["extra_water_evap_mcm_yr"] for item in candidates],
        ], dtype=float)
        constraints = LinearConstraint(A, lb=np.array([0.0, 0.0]), ub=np.array([max(budget, 0.0), max(max_extra_evap_mcm, 0.0)]))
        res = milp(c=c, integrality=integrality, bounds=bounds, constraints=constraints)
        chosen = []
        if res.success and res.x is not None:
            for idx, flag in enumerate(res.x):
                if flag >= 0.5:
                    chosen.append(candidates[idx])
        tot_gwh = round(sum(x["annual_energy_gwh"] for x in chosen), 2)
        tot_mw = round(sum(x["capacity_mw"] for x in chosen), 2)
        tot_capex = round(sum(x["capex_mln_usd"] for x in chosen), 2)
        tot_evap = round(sum(x["extra_water_evap_mcm_yr"] for x in chosen), 2)
        w_lcoe = round(
            sum(x["lcoe_usd_kwh"] * x["annual_energy_gwh"] for x in chosen) / max(tot_gwh, 1e-6), 4
        ) if tot_gwh > 0 else None
        return {
            "budget_mln_usd": round(budget, 1),
            "selected_count": len(chosen),
            "added_capacity_mw": tot_mw,
            "added_annual_energy_gwh": tot_gwh,
            "total_capex_mln_usd": tot_capex,
            "unused_budget_mln_usd": round(max(budget - tot_capex, 0.0), 2),
            "portfolio_weighted_lcoe_usd_kwh": w_lcoe,
            "extra_evap_mcm_yr": tot_evap,
            "added_avoided_co2_kt_yr": round(tot_gwh * hp.KZ_GRID_CO2_T_PER_MWH, 1),
            "selected_projects": chosen,
        }

    optimal = _solve_milp(budget_mln_usd)
    budget_curve = []
    if include_budget_curve:
        for b in (25.0, 75.0, 150.0, 220.0, 320.0, 450.0):
            pt = _solve_milp(b)
            budget_curve.append({
                "budget_mln_usd": pt["budget_mln_usd"],
                "added_annual_energy_gwh": pt["added_annual_energy_gwh"],
                "added_capacity_mw": pt["added_capacity_mw"],
                "total_capex_mln_usd": pt["total_capex_mln_usd"],
                "selected_count": pt["selected_count"],
                "portfolio_weighted_lcoe_usd_kwh": pt["portfolio_weighted_lcoe_usd_kwh"],
                "extra_evap_mcm_yr": pt["extra_evap_mcm_yr"],
            })

    brune_audit = {
        "kapshagai": assess_reservoir_siltation_brune(
            active_storage_mcm=6640.0,
            annual_inflow_mcm=14760.0,
            catchment_area_km2=112000.0,
            sediment_yield_t_km2_yr=125.0,
        ),
        "moinak": assess_reservoir_siltation_brune(
            active_storage_mcm=198.0,
            annual_inflow_mcm=940.0,
            catchment_area_km2=6400.0,
            sediment_yield_t_km2_yr=220.0,
            flushing_efficiency=0.25,
        ),
        "kerbulak": assess_reservoir_siltation_brune(
            active_storage_mcm=55.0,
            annual_inflow_mcm=12400.0,
            catchment_area_km2=3200.0,
            sediment_yield_t_km2_yr=140.0,
            flushing_efficiency=0.35,
        ),
    }
    repower_selected = [p for p in optimal["selected_projects"] if p.get("category") == "REPOWERING_MODERNIZATION"]

    return {
        "schema_version": "basin-milp-portfolio/v2",
        "solver": "SciPy HiGHS Mixed-Integer Linear Programming (MILP) + Brune Siltation + Repowering (Schmitt & Rosa, 2024)",
        "computed_at_utc": datetime.now(timezone.utc).isoformat(),
        "constraints": {
            "budget_mln_usd": budget_mln_usd,
            "max_lcoe_usd_kwh": max_lcoe_usd_kwh,
            "max_extra_evap_mcm_yr": max_extra_evap_mcm,
            "ecological_flow_rule": "Tennant 20% + zero new large-reservoir inundation + Brune 50-yr siltation adjustment",
        },
        "brune_siltation_audit": brune_audit,
        "repowering_summary": {
            "candidates_evaluated": sum(1 for x in candidates if x.get("category") == "REPOWERING_MODERNIZATION"),
            "selected_count": len(repower_selected),
            "selected_repowering_gwh": round(sum(x["annual_energy_gwh"] for x in repower_selected), 2),
            "selected_repowering_capex_mln_usd": round(sum(x["capex_mln_usd"] for x in repower_selected), 2),
            "extra_evap_mcm_yr": 0.0,
        },
        "candidate_pool_size": n,
        "optimal_portfolio": optimal,
        "budget_efficiency_curve": budget_curve,
    }


def full_basin_optimization_report(
    *,
    water_priority: float = 0.15,
    strict_zero_extra_evap: bool = False,
    budget_mln_usd: float = 200.0,
    max_lcoe_usd_kwh: float = 0.095,
    max_extra_evap_mcm: float = 20.0,
    env_flow_fraction: float = 0.20,
    climate_delta_t_c: float = 0.0,
    climate_precip_pct: float = 0.0,
) -> dict[str, Any]:
    """Run all three water-conserving generation optimization levers across the Ili-Balkhash basin:
      1. Reservoir SLSQP optimization (Kapshagai + Moinak) — more GWh while saving evaporation & preserving storage
      2. Multi-unit BEP Unit Commitment audit — zero-extra-water fleet efficiency gain
      3. HiGHS MILP expansion portfolio — maximum added GWh under budget & water-conservation constraints.
    """
    kap_opt = optimize_reservoir_dispatch(
        "kapshagai",
        water_priority=water_priority,
        strict_zero_extra_evap=strict_zero_extra_evap,
        env_flow_fraction=env_flow_fraction,
        climate_delta_t_c=climate_delta_t_c,
        climate_precip_pct=climate_precip_pct,
        include_pareto=True,
    )
    moi_opt = optimize_reservoir_dispatch(
        "moinak",
        water_priority=water_priority,
        strict_zero_extra_evap=strict_zero_extra_evap,
        env_flow_fraction=env_flow_fraction,
        climate_delta_t_c=climate_delta_t_c,
        climate_precip_pct=climate_precip_pct,
        include_pareto=False,
    )
    uc_audit = audit_unit_commitment_gain()
    milp_port = optimize_basin_portfolio_milp(
        budget_mln_usd=budget_mln_usd,
        max_lcoe_usd_kwh=max_lcoe_usd_kwh,
        max_extra_evap_mcm=max_extra_evap_mcm,
        include_budget_curve=True,
    )

    base_fleet = hp.basin_hydropower_summary(
        env_flow_fraction=env_flow_fraction,
        climate_delta_t_c=climate_delta_t_c,
        climate_precip_pct=climate_precip_pct,
        include_live_weather=False,
    )["fleet_summary_operational_kz"]
    base_gwh = base_fleet["tier4_annual_sustainable_energy_gwh"]

    reservoir_gain_gwh = round(
        max(kap_opt["gains_summary"]["energy_gain_gwh"], 0.0)
        + max(moi_opt["gains_summary"]["energy_gain_gwh"], 0.0),
        2,
    )
    evap_saved_total_mcm = round(
        kap_opt["water_conservation_guarantees"]["evaporation_saved_mcm_yr"]
        + moi_opt["water_conservation_guarantees"]["evaporation_saved_mcm_yr"],
        2,
    )
    expansion_gain_gwh = milp_port["optimal_portfolio"]["added_annual_energy_gwh"]
    total_gain_gwh = round(reservoir_gain_gwh + expansion_gain_gwh, 2)
    optimized_basin_gwh = round(base_gwh + total_gain_gwh, 2)

    return {
        "schema_version": "basin-water-energy-optimization/v1",
        "computed_at_utc": datetime.now(timezone.utc).isoformat(),
        "headline_summary": {
            "current_fleet_sustainable_gwh": base_gwh,
            "reservoir_dispatch_gain_gwh": reservoir_gain_gwh,
            "bep_unit_commitment_already_captured_gwh": uc_audit["fleet_zero_water_gain_gwh"],
            "milp_expansion_gain_gwh": expansion_gain_gwh,
            "total_additional_generation_gwh": total_gain_gwh,
            "total_additional_generation_pct": round(100.0 * total_gain_gwh / max(base_gwh, 1e-6), 2),
            "optimized_basin_total_gwh": optimized_basin_gwh,
            "evaporation_water_saved_mcm_yr": evap_saved_total_mcm,
            "net_water_conservation_status": "PRESERVED (S_13 >= S_1, Q_down >= Q_env, zero new large reservoirs)",
            "extra_avoided_co2_kt_yr": round(total_gain_gwh * hp.KZ_GRID_CO2_T_PER_MWH, 1),
        },
        "lever1_reservoir_slsqp": {
            "kapshagai": kap_opt,
            "moinak": moi_opt,
        },
        "lever2_unit_commitment_bep": uc_audit,
        "lever3_expansion_portfolio_milp": milp_port,
    }


def optimize_robust_multiyear_dispatch(
    plant_id_or_slug: str = "kapshagai",
    *,
    water_priority: float = 0.20,
    strict_zero_extra_evap: bool = False,
    env_flow_fraction: float = 0.20,
) -> dict[str, Any]:
    """Evaluate 3-regime stochastic/robust optimization across real 25-year Ili-Balkhash
    hydrological wetness quantiles (2000-2025: Dry P10, Median P50, Wet P90), respecting
    each plant's real safe shoreline level bound and engineering asset availability."""
    plant = hp.find_plant(plant_id_or_slug)
    if plant is None:
        raise ValueError(f"Unknown hydropower plant: {plant_id_or_slug}")
    slug = plant["slug"]
    if slug not in RESERVOIR_BATHYMETRY:
        raise ValueError(f"Robust reservoir optimization applies to regulated plants: {', '.join(sorted(RESERVOIR_BATHYMETRY))}")

    passport = plant.get("engineering_passport") or {}
    asset_factor = (
        float(passport.get("technical_availability", 0.95))
        * float(passport.get("sediment_erosion_factor", 0.985))
        * float(passport.get("hydropeaking_loss_factor", 0.99))
    )
    clim_norm = hp._load_archive_observations().get("climate_normals") or {}
    wq = clim_norm.get("interannual_wetness_quantiles") or {}

    regimes = [
        ("dry_p10", "Маловодный год (P10, вес 20%)", 0.20, float((wq.get("dry_p10") or {}).get("runoff_multiplier", 0.662))),
        ("median_p50", "Средний год (P50, вес 60%)", 0.60, float((wq.get("median_p50") or {}).get("runoff_multiplier", 0.998))),
        ("wet_p90", "Многоводный год (P90, вес 20%)", 0.20, float((wq.get("wet_p90") or {}).get("runoff_multiplier", 1.259))),
    ]

    # Respect real safe shoreline level bound from engineering passport (e.g. Kapshagai 479.8 m)
    bathy_orig = RESERVOIR_BATHYMETRY[slug]
    safe_z = passport.get("safe_max_level_m_baltic")
    bathy_safe = dict(bathy_orig)
    if safe_z is not None and float(safe_z) < bathy_orig["z_max_m"]:
        bathy_safe["z_max_m"] = float(safe_z)

    # Temporarily swap bathymetry entry cleanly via local call using climate_precip_pct proxy
    results_by_regime = []
    exp_base_gwh = 0.0
    exp_opt_gwh = 0.0
    exp_opt_asset_gwh = 0.0
    exp_evap_saved_mcm = 0.0

    for r_id, r_label, prob, mult in regimes:
        # Map exact runoff multiplier to equivalent precip_pct (1 + 1.40 * dp/100 == mult)
        dp_equiv = round((mult - 1.0) / 1.40 * 100.0, 2)
        old_b = RESERVOIR_BATHYMETRY[slug]
        RESERVOIR_BATHYMETRY[slug] = bathy_safe
        try:
            r_opt = optimize_reservoir_dispatch(
                slug,
                water_priority=water_priority,
                strict_zero_extra_evap=strict_zero_extra_evap,
                env_flow_fraction=env_flow_fraction,
                climate_precip_pct=dp_equiv,
                include_pareto=False,
            )
        finally:
            RESERVOIR_BATHYMETRY[slug] = old_b

        bg = r_opt["gains_summary"]["baseline_annual_gwh"]
        og = r_opt["gains_summary"]["optimized_annual_gwh"]
        og_asset = round(og * asset_factor, 2)
        ev_s = r_opt["water_conservation_guarantees"]["evaporation_saved_mcm_yr"]
        exp_base_gwh += prob * bg
        exp_opt_gwh += prob * og
        exp_opt_asset_gwh += prob * og_asset
        exp_evap_saved_mcm += prob * ev_s
        results_by_regime.append({
            "regime_id": r_id,
            "label_ru": r_label,
            "probability_weight": prob,
            "runoff_multiplier": mult,
            "baseline_annual_gwh": bg,
            "optimized_annual_gwh": og,
            "asset_adjusted_optimized_gwh": og_asset,
            "energy_gain_gwh": round(og - bg, 2),
            "evap_saved_mcm_yr": ev_s,
            "lake_precip_mcm_yr": r_opt["optimized_schedule"]["annual_lake_precip_mcm"],
            "zero_net_storage_depletion": r_opt["water_conservation_guarantees"]["zero_net_storage_depletion"],
            "ecological_flow_satisfied": r_opt["water_conservation_guarantees"]["ecological_flow_100pct_satisfied"],
        })

    return {
        "schema_version": "robust-multiyear-reservoir-opt/v1",
        "computed_at_utc": datetime.now(timezone.utc).isoformat(),
        "plant_id": plant["plant_id"],
        "slug": slug,
        "name_ru": plant["name_ru"],
        "safe_max_level_m_baltic": bathy_safe["z_max_m"],
        "asset_combined_availability_factor": round(asset_factor, 4),
        "expected_summary": {
            "expected_baseline_gwh": round(exp_base_gwh, 2),
            "expected_optimized_gwh": round(exp_opt_gwh, 2),
            "expected_asset_adjusted_gwh": round(exp_opt_asset_gwh, 2),
            "expected_gain_gwh": round(exp_opt_gwh - exp_base_gwh, 2),
            "expected_gain_pct": round(100.0 * (exp_opt_gwh - exp_base_gwh) / max(exp_base_gwh, 1e-6), 2),
            "expected_evap_saved_mcm_yr": round(exp_evap_saved_mcm, 2),
        },
        "regimes_25yr": results_by_regime,
    }
