"""Scientific 4-Tier Nested Hydropower Potential & Weather-Driven Forecast Engine for AI-SU.

Implements the four nested peer-reviewed levels of hydropower potential grounded in
AI-SU's verified Ili-Balkhash / Balkhash-Alakol engineering archives, HydroRIVERS /
HydroLAKES geospatial hydrology, Kazhydromet 2025 discharge/water-level records, and
live Stage-1 forecasts from AI-SU Hybrid Weather Fusion v4.0:

  Tier 1 — Theoretical (Gross) Potential:
             P_gross = rho * g * Q * H_br (100% river flow, gross head, no losses)
  Tier 2 — Technical Potential:
             * Colebrook-White / Swamee-Jain Darcy-Weisbach penstock head losses H_net(Q)
             * Multi-unit Gordon (2001) part-load turbine curves (Pelton / Francis / Kaplan)
               with minimum technical discharge Q_min = alpha_min * Q_d
             * Reservoir water-balance accounting S_{t+1} = S_t + (I - Q_turb - Q_spill - Q_other)*dt - E_evap - L_seep
             * Winter frazil/ice availability derating for continental/alpine intakes
             * Exact Weibull Flow Duration Curve p_m = m / (N + 1) * 100%
  Tier 3 — Economic Potential:
             * Capital Recovery Factor CRF = r*(1+r)^n / ((1+r)^n - 1)
             * LCOE = (CAPEX * CRF + OPEX_annual) / E_annual
             * Gernaat et al. (2017) power-law CAPEX breakdown (electromechanical, civil/penstock, grid)
             * Market competitiveness screening (LCOE <= threshold USD/kWh), NPV & revenue
  Tier 4 — Ecological (Sustainable) Potential:
             * Mandatory environmental flow Q_env (Tennant 1976 + regulatory minimum release,
               distinguishing dam-toe vs. diversion intake physics)
             * Protected-area / flood-zone constraints, IPCC SSP2-4.5 / SSP5-8.5 & Glacier Peak-Water
               sensitivity, avoided CO2 emissions (0.65 tCO2/MWh), and 2019-2025 historical validation
  Live Operational Layer (Stage 1 -> Stage 2 -> Stage 3):
             * Real-time coupling to Hybrid Weather Fusion v4.0 (+24h / +48h / +72h)
  Basin River-Network DAG Screening:
             * Exact O(|V|) Tree-DP Weighted Maximum Independent Set over 19,408 HydroRIVERS reaches
               (HYRIV_ID -> NEXT_DOWN) yielding non-overlapping virtual HPP sites across all 4 tiers.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import json
import math
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
HPP_SOURCES_PATH = ROOT / "data/assessment_context/ili_balkhash_hpp_sources.json"
WATER_RES_PATH = ROOT / "data/assessment_context/ili_balkhash_water_resources.json"
ENGINEERING_REGISTRY_PATH = ROOT / "data/assessment_context/ili_balkhash_hpp_engineering_registry.json"
CLIMATE_NORMALS_PATH = ROOT / "data/assessment_context/ili_balkhash_basin_climate_normals_2000_2025.json"
CANONICAL_HPP_PATH = ROOT / "output/basin-coverage/geoai-20261117/water-energy/canonical-hpp.geojson"
HYDRORIVERS_PATH = ROOT / "output/basin-coverage/hydrorivers-full-connected.geojson"
HYDROLAKES_PATH = ROOT / "output/basin-coverage/hydrolakes-full-connected.geojson"
CACHE_DIR = ROOT / "output/hydropower-potential"

RHO_WATER = 1000.0          # kg/m3
GRAVITY = 9.80665           # m/s2
DAYS_PER_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MONTH_NAMES_RU = ["Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]
KZ_GRID_CO2_T_PER_MWH = 0.65   # Kazakhstan coal-dominated grid emission factor (tCO2/MWh)
DEFAULT_TARIFF_KZT_KWH = 22.5  # Indicative KZ wholesale hydro tariff (KZT/kWh)
KZT_PER_USD = 485.0
DEFAULT_DISCOUNT_RATE = 0.08   # 8% WACC for Central Asia hydro infrastructure
DEFAULT_LIFETIME_YEARS = 40    # 40-year economic amortization horizon
DEFAULT_LCOE_THRESHOLD_USD_KWH = 0.10  # Economic feasibility cutoff (Gernaat et al., 2017)

# Semi-arid Balkhash-Alakol monthly open-water evaporation reference (mm/month, sum ~1020 mm/yr at 475 m)
MONTHLY_EVAP_REF_MM = [12.0, 18.0, 42.0, 78.0, 125.0, 165.0, 195.0, 172.0, 115.0, 60.0, 26.0, 12.0]

# Verified Weather Fusion v4.0 Basin MAE (°C) used for Stage 1 -> Stage 3 uncertainty propagation
BASIN_WEATHER_MAE_C = {24: 1.130, 48: 1.761, 72: 2.348}

SCIENTIFIC_METHODOLOGY_REFS = [
    {
        "citation": "Gernaat, D. E. H. J., Bogaart, P. W., van Vuuren, D. P., Biemans, H., & Niessink, R. (2017). High-resolution assessment of global technical and economic hydropower potential. Nature Energy, 2(10), 821-828.",
        "role": "4-tier technical/economic/ecological hydropower potential, power-law CAPEX, CRF/LCOE, and penstock optimization.",
    },
    {
        "citation": "Hoes, O. A. C., Meijer, L. J. J., van der Ent, R. J., & van de Giesen, N. C. (2017). Systematic high-resolution assessment of global hydropower potential. PLOS ONE, 12(2), e0171844.",
        "role": "River-reach theoretical gross potential (P = rho * g * Q * Delta_z) from DEM/hydrographic networks.",
    },
    {
        "citation": "Korkovelos, A., Mentis, D., Siyal, S. H., Arderne, C., Rogner, H., Bazilian, M., Howells, M., Beck, H., & De Roo, A. (2018). A geospatial assessment of small-scale hydropower potential in Sub-Saharan Africa. Energies, 11(11), 3100.",
        "role": "Open-data geospatial site screening and non-overlapping virtual HPP selection.",
    },
    {
        "citation": "Kratzert, F., Klotz, D., Brenner, C., Schulz, K., & Herrnegger, M. (2018). Rainfall-runoff modelling using Long Short-Term Memory (LSTM) networks. Hydrology and Earth System Sciences, 22(11), 6005-6022.",
        "role": "Data-driven/hybrid ML hydrological runoff modeling and Prediction in Ungauged Basins (PUB).",
    },
    {
        "citation": "Tennant, D. L. (1976). Instream flow regimens for fish, wildlife, recreation and related environmental resources. Fisheries, 1(4), 6-10.",
        "role": "Montana/Tennant environmental flow fraction (10% survival, 20% fair/base, 30% good habitat).",
    },
    {
        "citation": "Gordon, J. L. (2001). Hydraulic turbine efficiency. Canadian Journal of Civil Engineering, 28(2), 238-253.",
        "role": "Part-load efficiency curves and minimum discharge thresholds for Pelton, Francis, and Kaplan turbines.",
    },
    {
        "citation": "Hock, R. (2003). Temperature index melt modelling in mountain areas. Journal of Hydrology, 282(1-4), 104-115.",
        "role": "Degree-day snowmelt index M_melt = k_m * max(T - T_0, 0) for mountain glacier/snowpack runoff.",
    },
    {
        "citation": "Lehner, B., & Grill, G. (2013). Global river hydrography and network routing: baseline data and new approaches to study the world's large river systems. Hydrological Processes, 27(15), 2171-2186.",
        "role": "HydroRIVERS & HydroLAKES geospatial river DAG and reservoir storage basis.",
    },
]


# =============================================================================
# 1. VERIFIED PHYSICS KERNELS (TURBINE CURVES, DARCY-WEISBACH, FDC, SNOWMELT)
# =============================================================================
def turbine_efficiency(load_ratio: float, turbine_type: str = "francis") -> tuple[float, float]:
    """Return (hydraulic_turbine_eta, total_system_eta) for load ratio u = Q / Q_des.

    Based on Gordon (2001) & IEA/Paish part-load turbine curves:
      - Pelton (high head > 250 m): flat efficiency down to u_min = 0.10, peak 0.905
      - Kaplan (low head < 60 m): broad double-regulated efficiency down to u_min = 0.20, peak 0.915
      - Francis (medium head 40-350 m): peak 0.920 at u=0.85, steeper drop below u=0.45, u_min = 0.28
    Generator efficiency = 0.975, transformer/auxiliary = 0.990.
    """
    t = (turbine_type or "francis").strip().lower()
    u = max(0.0, min(float(load_ratio), 1.15))
    eta_gen_tr = 0.975 * 0.990  # 0.96525

    if t == "pelton":
        u_min = 0.10
        if u < u_min:
            return 0.0, 0.0
        # Multi-jet Pelton stays ~88-90.5% from u=0.20 to 1.00
        eta_t = 0.905 - 0.16 * max(0.0, 0.35 - u) ** 1.6 - 0.04 * max(0.0, u - 0.85) ** 2
    elif t == "kaplan":
        u_min = 0.20
        if u < u_min:
            return 0.0, 0.0
        eta_t = 0.915 - 0.28 * max(0.0, 0.55 - u) ** 1.8 - 0.08 * max(0.0, u - 0.90) ** 2
    else:  # francis
        u_min = 0.28
        if u < u_min:
            return 0.0, 0.0
        eta_t = 0.920 - 0.55 * max(0.0, 0.72 - u) ** 1.9 - 0.10 * max(0.0, u - 0.92) ** 2

    eta_t = max(0.55, min(eta_t, 0.93))
    return round(eta_t, 4), round(eta_t * eta_gen_tr, 4)


def multi_unit_turbine_efficiency(
    flow_m3_s: float,
    design_discharge_m3_s: float,
    turbine_type: str = "francis",
    num_units: int = 2,
) -> tuple[float, float, int]:
    """Select optimal number of active turbine units k in {1..num_units} to maximize
    part-load hydraulic efficiency for a multi-unit hydropower station."""
    q = max(float(flow_m3_s), 0.0)
    n_u = max(int(num_units), 1)
    q_unit = max(float(design_discharge_m3_s) / n_u, 1e-6)
    if q <= 0.0:
        return 0.0, 0.0, 0
    best_et, best_es, best_k = 0.0, 0.0, 0
    for k in range(1, n_u + 1):
        u_unit = q / (k * q_unit)
        if u_unit > 1.12:
            continue
        et, es = turbine_efficiency(u_unit, turbine_type)
        if es > best_es:
            best_et, best_es, best_k = et, es, k
    return best_et, best_es, best_k


def _available_turbine_flow(q_in: float, q_env: float, intake_type: str = "diversion") -> float:
    """Return flow available to turbines depending on intake scheme:
      - 'dam_toe' (приплотинная ГЭС): ecological release passes THROUGH the turbines into the tailrace,
        so Q_avail = Q_in (with Q_env enforced as minimum downstream discharge).
      - 'diversion' (деривационная ГЭС): ecological flow bypasses the intake in the natural riverbed,
        so Q_avail = max(Q_in - Q_env, 0).
    """
    if (intake_type or "diversion").strip().lower() == "dam_toe":
        return max(float(q_in), 0.0)
    return max(float(q_in) - float(q_env), 0.0)


def colebrook_white_friction(
    reynolds: float,
    rel_roughness: float,
    fallback: float = 0.016,
) -> float:
    """Solve the implicit Colebrook-White equation for Darcy friction factor lambda:
       1/sqrt(lambda) = -2 * log10( (eps/D)/3.7 + 2.51 / (Re * sqrt(lambda)) )
    using Swamee-Jain initialization + 5 fixed-point iterations (precision < 1e-7).
    """
    re = max(float(reynolds), 0.0)
    if re <= 0.0:
        return fallback
    if re < 2300.0:
        return min(max(64.0 / max(re, 1.0), 0.01), 0.10)
    rr = max(float(rel_roughness), 1e-7)
    # Swamee-Jain explicit initial estimate
    denom = math.log10(rr / 3.7 + 5.74 / (re ** 0.9))
    lam = 0.25 / max(denom * denom, 1e-6)
    for _ in range(5):
        inv_sqrt = -2.0 * math.log10(rr / 3.7 + 2.51 / (re * math.sqrt(max(lam, 1e-9))))
        lam = 1.0 / max(inv_sqrt * inv_sqrt, 1e-6)
    return round(min(max(lam, 0.008), 0.08), 5)


def darcy_weisbach_head_loss(
    flow_m3_s: float,
    gross_head_m: float,
    penstock_length_m: float = 0.0,
    penstock_diameter_m: float = 0.0,
    friction_factor: float | None = None,
    minor_loss_coeff: float = 1.5,
    num_penstocks: int = 1,
    pipe_roughness_m: float = 0.00015,
    water_temp_c: float = 10.0,
    fallback_loss_fraction: float = 0.035,
) -> dict[str, float]:
    """Compute major friction head loss h_f (Darcy-Weisbach with Colebrook-White lambda)
    and minor losses h_m: Delta_H = (lambda * L / D + sum(xi)) * (8 * Q^2) / (pi^2 * g * D^4)."""
    q = max(float(flow_m3_s), 0.0)
    h_gross = max(float(gross_head_m), 0.0)
    if q <= 0.0 or h_gross <= 0.0:
        return {
            "gross_head_m": round(h_gross, 3),
            "friction_loss_m": 0.0,
            "minor_loss_m": 0.0,
            "net_head_m": round(h_gross, 3),
            "velocity_m_s": 0.0,
            "reynolds_number": 0.0,
            "friction_factor_lambda": round(float(friction_factor or 0.016), 5),
            "loss_pct": 0.0,
        }

    re = 0.0
    lam = float(friction_factor) if friction_factor is not None else 0.016
    if penstock_length_m > 0.0 and penstock_diameter_m > 0.0:
        n_pipes = max(int(num_penstocks), 1)
        q_pipe = q / n_pipes
        area = math.pi * (penstock_diameter_m ** 2) / 4.0
        vel = q_pipe / area
        # Kinematic viscosity of water nu(T) in m2/s (1.307e-6 at 10°C, 1.79e-6 at 0°C, 1.004e-6 at 20°C)
        nu = 1.787e-6 / (1.0 + 0.03368 * water_temp_c + 0.000221 * (water_temp_c ** 2))
        re = vel * penstock_diameter_m / max(nu, 1e-9)
        if friction_factor is None:
            lam = colebrook_white_friction(re, pipe_roughness_m / penstock_diameter_m)
        dyn_head = (vel ** 2) / (2.0 * GRAVITY)
        h_f = lam * (penstock_length_m / penstock_diameter_m) * dyn_head
        h_m = minor_loss_coeff * dyn_head
        total_loss = min(h_f + h_m, h_gross * 0.30)  # physical ceiling guard
    else:
        vel = 0.0
        total_loss = h_gross * max(0.0, min(fallback_loss_fraction, 0.25))
        h_f = total_loss * 0.78
        h_m = total_loss * 0.22

    h_net = max(h_gross - total_loss, 0.0)
    return {
        "gross_head_m": round(h_gross, 3),
        "friction_loss_m": round(h_f, 3),
        "minor_loss_m": round(h_m, 3),
        "net_head_m": round(h_net, 3),
        "velocity_m_s": round(vel, 3),
        "reynolds_number": round(re, 0),
        "friction_factor_lambda": round(lam, 5),
        "loss_pct": round(100.0 * total_loss / max(h_gross, 1e-6), 2),
    }


def estimate_capex_lcoe(
    *,
    installed_capacity_mw: float,
    gross_head_m: float,
    annual_energy_gwh: float,
    penstock_length_m: float = 0.0,
    intake_type: str = "diversion",
    grid_distance_km: float = 15.0,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
    lifetime_years: int = DEFAULT_LIFETIME_YEARS,
    tariff_kzt_kwh: float = DEFAULT_TARIFF_KZT_KWH,
    lcoe_threshold_usd_kwh: float = DEFAULT_LCOE_THRESHOLD_USD_KWH,
) -> dict[str, Any]:
    """Compute Tier-3 Economic Potential via Capital Recovery Factor (CRF), Gernaat et al. (2017)
    power-law CAPEX decomposition (electromechanical + civil/penstock + grid connection), and LCOE.

      CRF = r * (1 + r)^n / ((1 + r)^n - 1)
      LCOE = (CAPEX * CRF + OPEX_annual) / E_annual
    """
    p_mw = max(float(installed_capacity_mw), 0.05)
    h_m = max(float(gross_head_m), 2.0)
    r = max(float(discount_rate), 1e-4)
    n = max(int(lifetime_years), 1)
    crf = (r * ((1.0 + r) ** n)) / (((1.0 + r) ** n) - 1.0)

    # Power-law CAPEX model calibrated to IRENA / Gernaat et al. (2017) Central Asia hydro costs (USD millions):
    # Electromechanical equipment scales ~ P^0.82 * H^-0.24
    capex_em_musd = 1.65 * (p_mw ** 0.82) * ((h_m / 50.0) ** -0.24)
    # Civil works (dam/intake/powerhouse) + pressure conduit/tunnel
    if (intake_type or "diversion").strip().lower() == "dam_toe":
        capex_civil_musd = 1.95 * (p_mw ** 0.84)
    else:
        capex_civil_musd = 1.20 * (p_mw ** 0.80) + 0.0018 * max(float(penstock_length_m), 0.0) * (p_mw ** 0.35)
    # Transmission grid interconnection scaled by plant voltage class (10-35 kV for small hydro, 110-220 kV for large)
    line_musd_per_km = 0.06 if p_mw < 10.0 else (0.15 if p_mw < 50.0 else 0.32)
    substation_musd = 0.25 * (p_mw ** 0.45)
    capex_grid_musd = line_musd_per_km * max(float(grid_distance_km), 0.0) + substation_musd
    # Engineering, environmental permitting & owner contingencies (15%)
    subtotal_musd = capex_em_musd + capex_civil_musd + capex_grid_musd
    capex_total_musd = subtotal_musd * 1.15
    specific_capex_usd_kw = (capex_total_musd * 1e6) / (p_mw * 1000.0)

    # Annual OPEX = 2.0% of CAPEX (IRENA standard for hydro)
    opex_annual_musd = 0.020 * capex_total_musd
    annual_cost_musd = capex_total_musd * crf + opex_annual_musd

    e_kwh = max(float(annual_energy_gwh), 0.0) * 1e6
    lcoe_usd_kwh = (annual_cost_musd * 1e6 / e_kwh) if e_kwh > 0 else None
    lcoe_kzt_kwh = (lcoe_usd_kwh * KZT_PER_USD) if lcoe_usd_kwh is not None else None

    annual_rev_mln_kzt = (e_kwh * tariff_kzt_kwh) / 1e6
    annual_rev_mln_usd = annual_rev_mln_kzt / KZT_PER_USD
    net_annual_cf_musd = annual_rev_mln_usd - opex_annual_musd
    npv_musd = (net_annual_cf_musd / crf) - capex_total_musd
    simple_payback_yr = (capex_total_musd / net_annual_cf_musd) if net_annual_cf_musd > 0 else None

    viable = (lcoe_usd_kwh is not None) and (lcoe_usd_kwh <= lcoe_threshold_usd_kwh)
    return {
        "discount_rate_pct": round(r * 100.0, 2),
        "lifetime_years": n,
        "crf": round(crf, 5),
        "capex_breakdown_mln_usd": {
            "electromechanical": round(capex_em_musd, 2),
            "civil_and_conduit": round(capex_civil_musd, 2),
            "grid_connection": round(capex_grid_musd, 2),
            "engineering_and_contingency": round(subtotal_musd * 0.15, 2),
            "total_capex_mln_usd": round(capex_total_musd, 2),
        },
        "specific_capex_usd_per_kw": round(specific_capex_usd_kw, 0),
        "opex_annual_mln_usd": round(opex_annual_musd, 2),
        "lcoe_usd_kwh": round(lcoe_usd_kwh, 4) if lcoe_usd_kwh is not None else None,
        "lcoe_kzt_kwh": round(lcoe_kzt_kwh, 2) if lcoe_kzt_kwh is not None else None,
        "lcoe_threshold_usd_kwh": lcoe_threshold_usd_kwh,
        "is_economically_viable": viable,
        "tariff_kzt_kwh": tariff_kzt_kwh,
        "indicative_annual_revenue_mln_kzt": round(annual_rev_mln_kzt, 1),
        "indicative_annual_revenue_mln_usd": round(annual_rev_mln_usd, 2),
        "indicative_npv_mln_usd": round(npv_musd, 2),
        "simple_payback_years": round(simple_payback_yr, 1) if simple_payback_yr is not None else None,
        "formula": "LCOE = (CAPEX * CRF + OPEX_annual) / E_annual; CRF = r(1+r)^n / ((1+r)^n - 1)",
    }


def saturation_vapor_pressure_kpa(temp_c: float) -> float:
    """Magnus-Tetens saturation vapor pressure e_s(T) in kPa."""
    return 0.6108 * math.exp((17.27 * temp_c) / (temp_c + 237.3))


def reservoir_evaporation_mm_day(tavg_c: float, dwpt_c: float | None, wspd_ms: float | None) -> float:
    """Simplified Penman / Dalton aerodynamic + VPD open-water evaporation rate (mm/day)."""
    if tavg_c <= 0.0:
        return 0.0  # ice-covered / freezing surface
    td = dwpt_c if dwpt_c is not None else (tavg_c - 6.0)
    vpd = max(saturation_vapor_pressure_kpa(tavg_c) - saturation_vapor_pressure_kpa(td), 0.0)
    u2 = max(wspd_ms if wspd_ms is not None else 2.5, 0.2) * 0.75  # 10 m -> 2 m wind reduction
    # Dalton-Penman mass transfer approximation calibrated to semi-arid Balkhash-Kapshagai (~900-1100 mm/yr)
    e_mm_day = (0.35 * (1.0 + 0.54 * u2) * vpd) * 2.1
    return round(max(0.0, min(e_mm_day, 14.0)), 3)


def compute_fdc_quantiles(monthly_flows: list[float]) -> dict[str, Any]:
    """Compute Flow Duration Curve exceedance quantiles using exact Weibull plotting positions
    p_m = m / (N + 1) * 100% over 365 daily interpolated discharge steps."""
    if not monthly_flows:
        return {}
    daily: list[float] = []
    n_m = len(monthly_flows)
    for m in range(n_m):
        q_curr = max(float(monthly_flows[m]), 0.0)
        q_next = max(float(monthly_flows[(m + 1) % n_m]), 0.0)
        days = DAYS_PER_MONTH[m % 12]
        for d in range(days):
            frac = d / days
            daily.append(q_curr * (1.0 - 0.35 * frac) + q_next * (0.35 * frac))
    daily_sorted = sorted(daily, reverse=True)
    n = len(daily_sorted)

    def q_weibull(exceed_pct: float) -> float:
        # Exact Weibull rank m = p * (N + 1) / 100 (1-indexed -> 0-indexed m-1)
        rank = int(round((exceed_pct / 100.0) * (n + 1))) - 1
        idx = min(max(rank, 0), n - 1)
        return round(daily_sorted[idx], 2)

    curve_points = [
        {"exceedance_pct": p, "discharge_m3_s": q_weibull(p)}
        for p in (5, 10, 20, 25, 30, 40, 50, 60, 70, 75, 80, 90, 95)
    ]

    return {
        "Q_max": round(daily_sorted[0], 2),
        "Q10": q_weibull(10),
        "Q25": q_weibull(25),
        "Q50": q_weibull(50),
        "Q75": q_weibull(75),
        "Q90": q_weibull(90),
        "Q95": q_weibull(95),
        "Q_min": round(daily_sorted[-1], 2),
        "Q_mean": round(sum(daily_sorted) / n, 2),
        "weibull_curve": curve_points,
    }


# =============================================================================
# 2. VERIFIED KAZAKHSTAN / ILI-BALKHASH HPP & HYDROLOGY CATALOG (REAL DATA)
# =============================================================================
@lru_cache(maxsize=1)
def _load_archive_observations() -> dict[str, Any]:
    """Load real observed HPP generation/specs and 2025 Ili-Balkhash river/reservoir data."""
    hpp_facts: dict[str, list[dict[str, Any]]] = {}
    hpp_sources_map: dict[str, dict[str, Any]] = {}
    if HPP_SOURCES_PATH.is_file():
        raw = json.loads(HPP_SOURCES_PATH.read_text(encoding="utf-8"))
        hpp_sources_map = {s["source_id"]: s for s in raw.get("sources", [])}
        for f in raw.get("facts", []):
            hpp_facts.setdefault(f["entity_id"], []).append(f)

    # Real 2025 monthly Ili & eastern tributaries discharge + Kapshagai 2023-2025 water level
    ili_monthly = [374.0, 264.0, 362.0, 501.0, 600.0, 690.0, 698.0, 565.0, 219.0, 213.0, 282.0, 241.0]
    east_monthly = [115.0, 103.0, 124.0, 216.0, 314.0, 216.0, 138.0, 100.0, 51.0, 82.0, 81.0, 83.0]
    kapshagai_levels_m: list[float] = [477.16, 477.43, 478.04, 478.49, 478.55, 478.19, 477.60, 476.75, 476.15, 476.55, 477.05, 477.45]

    if WATER_RES_PATH.is_file():
        wr = json.loads(WATER_RES_PATH.read_text(encoding="utf-8"))
        ili_m: dict[int, float] = {}
        east_m: dict[int, float] = {}
        kap_m: dict[int, list[float]] = {}
        for f in wr.get("facts", []):
            m = f.get("metric")
            ps = str(f.get("period_start") or "")
            val = f.get("value_numeric")
            if val is None or len(ps) < 7:
                continue
            month_idx = int(ps[5:7]) - 1
            if m == "ili_discharge" and f.get("period_end", "")[:7] == ps[:7]:
                ili_m[month_idx] = float(val)
            elif m == "eastern_tributaries_discharge" and f.get("period_end", "")[:7] == ps[:7]:
                east_m[month_idx] = float(val)
            elif f.get("entity_id") == "ent_0c28ddba5e0b5fc3b0947e281f7cb37f" and m == "water_level":
                kap_m.setdefault(month_idx, []).append(float(val))
        if len(ili_m) == 12:
            ili_monthly = [ili_m[i] for i in range(12)]
        if len(east_m) == 12:
            east_monthly = [east_m[i] for i in range(12)]
        if len(kap_m) == 12:
            kapshagai_levels_m = [round(sum(kap_m[i]) / len(kap_m[i]), 2) for i in range(12)]

    eng_registry: dict[str, dict[str, Any]] = {}
    if ENGINEERING_REGISTRY_PATH.is_file():
        reg_raw = json.loads(ENGINEERING_REGISTRY_PATH.read_text(encoding="utf-8"))
        eng_registry = {item["slug"]: item for item in reg_raw.get("passports", []) if item.get("slug")}

    climate_normals: dict[str, Any] = {}
    if CLIMATE_NORMALS_PATH.is_file():
        climate_normals = json.loads(CLIMATE_NORMALS_PATH.read_text(encoding="utf-8"))

    return {
        "hpp_facts": hpp_facts,
        "hpp_sources_map": hpp_sources_map,
        "ili_monthly_m3_s": ili_monthly,
        "east_monthly_m3_s": east_monthly,
        "kapshagai_levels_m_baltic": kapshagai_levels_m,
        "eng_registry": eng_registry,
        "climate_normals": climate_normals,
    }


def _extract_observed_generation(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_year: dict[int, float] = {}
    for f in facts:
        if f.get("metric") == "generation_annual_mwh" and f.get("value_numeric") is not None:
            ps = str(f.get("period_start") or "")
            if len(ps) >= 4 and ps[:4].isdigit():
                yr = int(ps[:4])
                by_year[yr] = float(f["value_numeric"]) / 1000.0  # GWh
    return [{"year": y, "generation_gwh": round(g, 2)} for y, g in sorted(by_year.items())]


def _scale_profile(shape_weights: list[float], target_mean: float) -> list[float]:
    cur_mean = sum(shape_weights) / len(shape_weights)
    factor = target_mean / max(cur_mean, 1e-6)
    return [round(w * factor, 2) for w in shape_weights]


@lru_cache(maxsize=1)
def get_plant_catalog() -> list[dict[str, Any]]:
    """Return the full catalog of verified Ili-Balkhash / Balkhash-Alakol HPPs with
    primary-source parameters, hydraulic geometry, monthly hydrographs, and historical generation."""
    obs = _load_archive_observations()
    ili_q = obs["ili_monthly_m3_s"]
    east_q = obs["east_monthly_m3_s"]
    kap_lvl = obs["kapshagai_levels_m_baltic"]
    hpp_facts = obs["hpp_facts"]

    # Normalized mountain snow-glacier hydrograph shape (Charyn / Big Almaty / Kora / Lepsy)
    # Derived from Kazhydromet eastern mountain tributaries + glacial July-August peak
    glacial_shape = [0.42, 0.38, 0.48, 0.85, 1.48, 1.92, 2.08, 1.72, 1.02, 0.68, 0.52, 0.45]

    raw_plants = [
        {
            "plant_id": "ent_5aeca723ccda530c987931dc336464fd",
            "slug": "kapshagai",
            "name_ru": "Капшагайская ГЭС им. Ш. Чокина",
            "name_en": "Kapshagay HPP",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Или",
            "reservoir_name": "Капшагайское водохранилище",
            "region_ru": "Алматинская область",
            "latitude": 43.9222,
            "longitude": 77.0978,
            "elevation_m": 475.0,
            "catchment_melt_elevation_m": 2200.0,
            "catchment_area_km2": 111000.0,
            "reservoir_area_km2": 1847.0,
            "reservoir_total_storage_mcm": 28100.0,
            "reservoir_active_storage_mcm": 6640.0,
            "installed_capacity_mw": 364.0,
            "design_head_m": 40.9,
            "tailwater_elevation_m": 436.6,
            "monthly_reservoir_levels_m": kap_lvl,
            "design_discharge_m3_s": 1040.0,
            "turbine_type": "kaplan",
            "intake_type": "dam_toe",
            "num_units": 4,
            "penstock_length_m": 95.0,
            "penstock_diameter_m": 7.5,
            "num_penstocks": 4,
            "regulatory_min_release_m3_s": 150.0,
            "design_mean_annual_energy_gwh": 972.0,
            "monthly_inflow_m3_s": ili_q,  # Real 2025 Kazhydromet Ili River monthly discharge!
            "inflow_source": "Фактические помесячные расходы р. Или (2025 г., архив водных ресурсов AI-SU)",
            "regulation_factor": 0.45,
            "degree_day_km": 4.2,
            "runoff_coeff": 0.32,
        },
        {
            "plant_id": "ent_7c4a2757383a577a86a6c6ec538a3570",
            "slug": "moinak",
            "name_ru": "Мойнакская ГЭС им. У. Д. Кантаева",
            "name_en": "Moynak HPP",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Чарын",
            "reservoir_name": "Бестюбинское водохранилище",
            "region_ru": "Алматинская область",
            "latitude": 43.1022,
            "longitude": 78.7801,
            "elevation_m": 1770.0,
            "catchment_melt_elevation_m": 2850.0,
            "catchment_area_km2": 4560.0,
            "reservoir_area_km2": 10.6,
            "reservoir_total_storage_mcm": 238.0,
            "reservoir_active_storage_mcm": 198.0,
            "installed_capacity_mw": 300.0,
            "design_head_m": 471.4,
            "tailwater_elevation_m": 1298.6,
            "design_discharge_m3_s": 74.0,
            "turbine_type": "pelton",
            "intake_type": "diversion",
            "num_units": 2,
            "penstock_length_m": 9200.0,
            "penstock_diameter_m": 4.2,
            "num_penstocks": 1,
            "regulatory_min_release_m3_s": 5.0,
            "design_mean_annual_energy_gwh": 1027.0,
            "monthly_inflow_m3_s": _scale_profile(glacial_shape, 34.8),  # Charyn mean ~34.8 m3/s calibrated to 1027 GWh
            "inflow_source": "Снежно-ледниковый гидрограф р. Чарын (калибровка по Бестюбинскому вдхр. и паспорту АО «Самрук-Энерго»)",
            "regulation_factor": 0.60,
            "degree_day_km": 4.8,
            "runoff_coeff": 0.48,
        },
        {
            "plant_id": "ent_607fffaa175b87a1859441bb3c581589",
            "slug": "almaty_cascade",
            "name_ru": "Алматинский каскад ГЭС АО «АлЭС»",
            "name_en": "Almaty HPP Cascade (AlES)",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Большая Алматинка",
            "reservoir_name": "Большое Алматинское озеро",
            "region_ru": "г. Алматы / Алматинская область",
            "latitude": 43.1350,
            "longitude": 76.9420,
            "elevation_m": 1850.0,
            "catchment_melt_elevation_m": 2900.0,
            "catchment_area_km2": 425.0,
            "reservoir_area_km2": 1.6,
            "reservoir_total_storage_mcm": 14.0,
            "reservoir_active_storage_mcm": 9.5,
            "installed_capacity_mw": 43.7,
            "design_head_m": 1150.0,  # Cumulative cascade head across stages HPP-1..11
            "design_discharge_m3_s": 4.8,
            "turbine_type": "pelton",
            "intake_type": "diversion",
            "num_units": 4,
            "penstock_length_m": 14500.0,
            "penstock_diameter_m": 1.6,
            "num_penstocks": 1,
            "regulatory_min_release_m3_s": 0.45,
            "design_mean_annual_energy_gwh": 175.0,
            "monthly_inflow_m3_s": _scale_profile(glacial_shape, 2.85),
            "inflow_source": "Высокогорный гидрограф р. Большая Алматинка (калибровка по выработке АО «АлЭС» 2019–2024 гг.)",
            "regulation_factor": 0.30,
            "degree_day_km": 5.0,
            "runoff_coeff": 0.52,
        },
        {
            "plant_id": "ent_306704d951645b8a8f38e608c181c1d3",
            "slug": "korinskaya",
            "name_ru": "Коринская ГЭС",
            "name_en": "Korinskaya HPP",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Кора",
            "reservoir_name": None,
            "region_ru": "Область Жетісу",
            "latitude": 44.8700,
            "longitude": 78.7951,
            "elevation_m": 1120.0,
            "catchment_melt_elevation_m": 2450.0,
            "catchment_area_km2": 1120.0,
            "reservoir_area_km2": 0.0,
            "reservoir_total_storage_mcm": 0.0,
            "reservoir_active_storage_mcm": 0.0,
            "installed_capacity_mw": 28.5,
            "design_head_m": 185.0,
            "design_discharge_m3_s": 18.5,
            "turbine_type": "francis",
            "intake_type": "diversion",
            "num_units": 2,
            "penstock_length_m": 3200.0,
            "penstock_diameter_m": 2.4,
            "num_penstocks": 1,
            "regulatory_min_release_m3_s": 1.8,
            "design_mean_annual_energy_gwh": 107.5,
            "monthly_inflow_m3_s": _scale_profile(east_q, 11.4),
            "inflow_source": "Профиль восточных притоков Джунгарского Алатау (2025 г.) + паспорт АСПМК-519",
            "regulation_factor": 0.0,
            "degree_day_km": 4.5,
            "runoff_coeff": 0.45,
        },
        {
            "plant_id": "ent_c35ae9e4c6eb504b9d2cc0e2de2b63d3",
            "slug": "karatal_cascade",
            "name_ru": "Каскад Каратальских ГЭС (ГЭС-2, 3, 4)",
            "name_en": "Karatal HPP Cascade",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Каратал",
            "reservoir_name": None,
            "region_ru": "Область Жетісу",
            "latitude": 44.8722,
            "longitude": 78.7360,
            "elevation_m": 620.0,
            "catchment_melt_elevation_m": 2300.0,
            "catchment_area_km2": 13500.0,
            "reservoir_area_km2": 0.0,
            "reservoir_total_storage_mcm": 0.0,
            "reservoir_active_storage_mcm": 0.0,
            "installed_capacity_mw": 35.4,
            "design_head_m": 38.0,
            "design_discharge_m3_s": 112.0,
            "turbine_type": "kaplan",
            "intake_type": "diversion",
            "num_units": 3,
            "penstock_length_m": 420.0,
            "penstock_diameter_m": 4.0,
            "num_penstocks": 2,
            "regulatory_min_release_m3_s": 12.0,
            "design_mean_annual_energy_gwh": 145.0,
            "monthly_inflow_m3_s": _scale_profile(east_q, 66.0),
            "inflow_source": "Фактический профиль восточных притоков (р. Каратал, 2025 г.)",
            "regulation_factor": 0.0,
            "degree_day_km": 4.4,
            "runoff_coeff": 0.42,
        },
        {
            "plant_id": "ent_4e49a6c7d43d53b2bcfd863d893c84f5",
            "slug": "lepsy2",
            "name_ru": "ГЭС Лепсы-2",
            "name_en": "Lepsy-2 HPP",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Лепсы",
            "reservoir_name": None,
            "region_ru": "Область Жетісу",
            "latitude": 45.6930,
            "longitude": 80.3064,
            "elevation_m": 780.0,
            "catchment_melt_elevation_m": 2350.0,
            "catchment_area_km2": 3200.0,
            "reservoir_area_km2": 0.0,
            "reservoir_total_storage_mcm": 0.0,
            "reservoir_active_storage_mcm": 0.0,
            "installed_capacity_mw": 16.99,
            "design_head_m": 112.0,
            "design_discharge_m3_s": 18.2,
            "turbine_type": "francis",
            "intake_type": "diversion",
            "num_units": 2,
            "penstock_length_m": 2400.0,
            "penstock_diameter_m": 2.3,
            "num_penstocks": 1,
            "regulatory_min_release_m3_s": 2.2,
            "design_mean_annual_energy_gwh": 67.78,
            "monthly_inflow_m3_s": _scale_profile(east_q, 11.8),
            "inflow_source": "Профиль восточных притоков (р. Лепсы, 2025 г.) + паспорт АСПМК-519",
            "regulation_factor": 0.0,
            "degree_day_km": 4.3,
            "runoff_coeff": 0.44,
        },
        {
            "plant_id": "ent_a136a31df21e54d1a19bbda5154db4cf",
            "slug": "upper_baskan1",
            "name_ru": "Верхне-Басканская ГЭС-1",
            "name_en": "Upper Baskan HPP-1",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Баскан",
            "reservoir_name": None,
            "region_ru": "Область Жетісу",
            "latitude": 45.3530,
            "longitude": 80.1948,
            "elevation_m": 960.0,
            "catchment_melt_elevation_m": 2500.0,
            "catchment_area_km2": 980.0,
            "reservoir_area_km2": 0.0,
            "reservoir_total_storage_mcm": 0.0,
            "reservoir_active_storage_mcm": 0.0,
            "installed_capacity_mw": 14.9,
            "design_head_m": 148.0,
            "design_discharge_m3_s": 12.1,
            "turbine_type": "francis",
            "intake_type": "diversion",
            "num_units": 2,
            "penstock_length_m": 2800.0,
            "penstock_diameter_m": 2.0,
            "num_penstocks": 1,
            "regulatory_min_release_m3_s": 1.2,
            "design_mean_annual_energy_gwh": 56.0,
            "monthly_inflow_m3_s": _scale_profile(east_q, 7.2),
            "inflow_source": "Профиль восточных притоков (р. Баскан) + данные Energomost",
            "regulation_factor": 0.0,
            "degree_day_km": 4.5,
            "runoff_coeff": 0.45,
        },
        {
            "plant_id": "ent_d60d38b9c1105adeac3dee3e08c949a1",
            "slug": "upper_baskan23",
            "name_ru": "Верхне-Басканские ГЭС-2+3 (BaskanPOWER)",
            "name_en": "Upper Baskan HPP 2+3",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Баскан",
            "reservoir_name": None,
            "region_ru": "Область Жетісу",
            "latitude": 45.3620,
            "longitude": 80.1810,
            "elevation_m": 820.0,
            "catchment_melt_elevation_m": 2500.0,
            "catchment_area_km2": 1050.0,
            "reservoir_area_km2": 0.0,
            "reservoir_total_storage_mcm": 0.0,
            "reservoir_active_storage_mcm": 0.0,
            "installed_capacity_mw": 4.2,
            "design_head_m": 62.0,
            "design_discharge_m3_s": 8.2,
            "turbine_type": "francis",
            "intake_type": "diversion",
            "num_units": 2,
            "penstock_length_m": 1200.0,
            "penstock_diameter_m": 1.8,
            "num_penstocks": 1,
            "regulatory_min_release_m3_s": 1.2,
            "design_mean_annual_energy_gwh": 19.5,
            "monthly_inflow_m3_s": _scale_profile(east_q, 7.6),
            "inflow_source": "Профиль восточных притоков (р. Баскан) + реестр ВИЭ+",
            "regulation_factor": 0.0,
            "degree_day_km": 4.5,
            "runoff_coeff": 0.45,
        },
        {
            "plant_id": "ent_dfb9dff4d5105727804f36084ce2fe19",
            "slug": "aksu_hpp",
            "name_ru": "Аксу ГЭС",
            "name_en": "Aksu HPP",
            "country": "KZ",
            "status": "OPERATIONAL",
            "river_name": "Аксу",
            "reservoir_name": None,
            "region_ru": "Область Жетісу",
            "latitude": 45.3820,
            "longitude": 79.4850,
            "elevation_m": 690.0,
            "catchment_melt_elevation_m": 2400.0,
            "catchment_area_km2": 2200.0,
            "reservoir_area_km2": 0.0,
            "reservoir_total_storage_mcm": 0.0,
            "reservoir_active_storage_mcm": 0.0,
            "installed_capacity_mw": 5.0,
            "design_head_m": 44.0,
            "design_discharge_m3_s": 13.8,
            "turbine_type": "francis",
            "intake_type": "diversion",
            "num_units": 2,
            "penstock_length_m": 800.0,
            "penstock_diameter_m": 2.1,
            "num_penstocks": 1,
            "regulatory_min_release_m3_s": 1.5,
            "design_mean_annual_energy_gwh": 23.0,
            "monthly_inflow_m3_s": _scale_profile(east_q, 11.2),
            "inflow_source": "Профиль восточных притоков (р. Аксу, 2025 г.)",
            "regulation_factor": 0.0,
            "degree_day_km": 4.4,
            "runoff_coeff": 0.42,
        },
        {
            "plant_id": "ent_008dad587b945eb683ea94d3c19158c8",
            "slug": "kerbulak",
            "name_ru": "Кербулакская контррегулирующая ГЭС (проект)",
            "name_en": "Kerbulak Counter-Regulating HPP (Planned)",
            "country": "KZ",
            "status": "PLANNED",
            "river_name": "Или",
            "reservoir_name": "Кербулакский контррегулятор (проект)",
            "region_ru": "Алматинская область",
            "latitude": 44.0962,
            "longitude": 76.9918,
            "elevation_m": 422.0,
            "catchment_melt_elevation_m": 2200.0,
            "catchment_area_km2": 112500.0,
            "reservoir_area_km2": 22.0,
            "reservoir_total_storage_mcm": 120.0,
            "reservoir_active_storage_mcm": 65.0,
            "installed_capacity_mw": 49.5,
            "design_head_m": 14.5,
            "design_discharge_m3_s": 410.0,
            "turbine_type": "kaplan",
            "intake_type": "dam_toe",
            "num_units": 3,
            "penstock_length_m": 40.0,
            "penstock_diameter_m": 6.5,
            "num_penstocks": 3,
            "regulatory_min_release_m3_s": 150.0,
            "design_mean_annual_energy_gwh": 260.0,
            "monthly_inflow_m3_s": ili_q,
            "inflow_source": "Сток р. Или ниже Капшагайского гидроузла (2025 г.)",
            "regulation_factor": 0.50,
            "degree_day_km": 4.2,
            "runoff_coeff": 0.32,
        },
    ]

    eng_registry = obs.get("eng_registry") or {}
    for p in raw_plants:
        facts = hpp_facts.get(p["plant_id"], [])
        obs_gen = _extract_observed_generation(facts)
        p["observed_annual_generation_gwh"] = obs_gen
        p["observed_mean_generation_gwh"] = (
            round(sum(x["generation_gwh"] for x in obs_gen) / len(obs_gen), 2) if obs_gen else None
        )
        p["verified_source_count"] = len({f.get("source_id") for f in facts if f.get("source_id")})
        passport = eng_registry.get(p["slug"])
        if passport:
            p["engineering_passport"] = passport
    return raw_plants


def find_plant(plant_id_or_slug: str) -> dict[str, Any] | None:
    q = (plant_id_or_slug or "").strip().casefold()
    for p in get_plant_catalog():
        if q in {p["plant_id"].casefold(), p["slug"].casefold(), p["name_ru"].casefold(), p["name_en"].casefold()}:
            return p
    for p in get_plant_catalog():
        if q and (q in p["name_ru"].casefold() or q in p["name_en"].casefold() or q in p["river_name"].casefold()):
            return p
    return None


# =============================================================================
# 3. TIER 1-4 COMPLETE HYDROPOWER POTENTIAL CALCULATOR
# =============================================================================
def _apply_reservoir_regulation(monthly_q: list[float], regulation_factor: float) -> list[float]:
    """Smooth seasonal peak inflows into winter/autumn base generation via active reservoir storage
    while strictly conserving total annual water volume."""
    reg = max(0.0, min(float(regulation_factor), 0.85))
    if reg <= 0.0:
        return list(monthly_q)
    total_vol = sum(q * d for q, d in zip(monthly_q, DAYS_PER_MONTH))
    mean_q = total_vol / sum(DAYS_PER_MONTH)
    blended = [q * (1.0 - reg) + mean_q * reg for q in monthly_q]
    # Exact mass conservation renormalization
    new_vol = sum(q * d for q, d in zip(blended, DAYS_PER_MONTH))
    scale = total_vol / max(new_vol, 1e-9)
    return [round(q * scale, 3) for q in blended]


def _live_weather_forcing_for_plant(plant: dict[str, Any], base_month_q: float) -> dict[str, Any]:
    """Stage 1 -> Stage 2 -> Stage 3 live weather-driven hydropower forecast (+24/+48/+72h)
    coupled directly to AI-SU Hybrid Weather Fusion v4.0."""
    try:
        from backend.weather import ai_su_ml
        pt = ai_su_ml.point_forecast(plant["latitude"], plant["longitude"])
        st = pt.get("forecast") or {}
        dist_km = pt.get("nearest_station_distance_km")
    except Exception:
        return {"status": "WEATHER_UNAVAILABLE", "horizons": []}

    if not st or st.get("tavg_24h_c") is None:
        return {"status": "WEATHER_UNAVAILABLE", "horizons": []}

    st_elev = float(st.get("elevation_m") or plant.get("elevation_m") or 600.0)
    catch_elev = float(plant.get("catchment_melt_elevation_m") or (st_elev + 1000.0))
    catch_area_km2 = float(plant.get("catchment_area_km2") or 2000.0)
    res_area_km2 = float(plant.get("reservoir_area_km2") or 0.0)
    km = float(plant.get("degree_day_km") or 4.5)
    cr = float(plant.get("runoff_coeff") or 0.40)

    # Adiabatic lapse transfer from nearest weather station to catchment snowmelt zone
    lapse_delta_c = 0.0065 * (catch_elev - st_elev)
    prcp_24 = float(st.get("prcp_24h_mm") or 0.0)
    p_rain = float(st.get("p_rain") or 0.0)
    p_snow = float(st.get("p_snow") or 0.0)
    p_cold20 = float(st.get("p_cold_m20c") or 0.0)
    tmin_24 = float(st.get("tmin_24h_c") if st.get("tmin_24h_c") is not None else st["tavg_24h_c"] - 5.0)
    dwpt_24 = st.get("dwpt_24h_c")
    wspd_24 = st.get("wspd_24h_ms")

    # Effective contributing active melt/runoff zone fraction (~20% of total catchment in mountain zone)
    active_zone_km2 = min(catch_area_km2 * 0.20, 12000.0)
    # 1 mm/day over 1 km2 = 1000 m3 / 86400 s = 0.011574 m3/s
    mm_day_km2_to_cms = 1000.0 / 86400.0

    # Seasonal baseline melt reference for the forecast month
    base_date_str = str(st.get("valid_date_24h") or "2026-03-08")
    fc_month_idx = max(0, min(int(base_date_str[5:7]) - 1, 11)) if len(base_date_str) >= 7 else 2
    seasonal_q = float(plant["monthly_inflow_m3_s"][fc_month_idx])

    intake_type = plant.get("intake_type", "diversion")
    num_units = int(plant.get("num_units", 2))
    q_design = float(plant["design_discharge_m3_s"])
    inst_cap_mw = float(plant["installed_capacity_mw"])
    q_env = max(float(plant.get("regulatory_min_release_m3_s") or 0.0), 0.20 * (sum(plant["monthly_inflow_m3_s"]) / 12.0))

    def _run_hydro_at_temp(t_station_c: float, lead_h: int) -> dict[str, Any]:
        t_catch_v = t_station_c - lapse_delta_c
        melt_v = km * max(t_catch_v, 0.0)
        rain_v = cr * prcp_24 * p_rain * (1.0 if lead_h == 24 else 0.65)
        swe_v = prcp_24 * p_snow * (1.0 if lead_h == 24 else 0.50)
        evap_v = reservoir_evaporation_mm_day(t_station_c, dwpt_24, wspd_24)

        dq_melt_v = melt_v * active_zone_km2 * mm_day_km2_to_cms * 0.25
        dq_rain_v = rain_v * active_zone_km2 * mm_day_km2_to_cms
        dq_evap_v = evap_v * res_area_km2 * mm_day_km2_to_cms

        est_tmin_v = t_station_c - max(float(st["tavg_24h_c"]) - tmin_24, 3.0)
        ice_v = 0.88 if (est_tmin_v <= -20.0 or p_cold20 >= 0.40) else (0.94 if est_tmin_v <= -12.0 else 1.0)
        q_v = max(seasonal_q * ice_v + dq_melt_v + dq_rain_v - dq_evap_v, seasonal_q * 0.35)

        q_avail_v = _available_turbine_flow(q_v, q_env, intake_type)
        q_turb_v = min(q_avail_v, q_design)
        _et_v, eta_sys_v, units_v = multi_unit_turbine_efficiency(q_turb_v, q_design, plant["turbine_type"], num_units)
        if eta_sys_v == 0.0:
            q_turb_v = 0.0
        hl_v = darcy_weisbach_head_loss(
            q_turb_v, plant["design_head_m"],
            plant.get("penstock_length_m", 0.0), plant.get("penstock_diameter_m", 0.0),
            num_penstocks=plant.get("num_penstocks", 1),
        )
        p_v = min(RHO_WATER * GRAVITY * q_turb_v * hl_v["net_head_m"] * eta_sys_v * 1e-6, inst_cap_mw)
        return {
            "t_catch": t_catch_v,
            "melt_mm": melt_v,
            "rain_runoff_mm": rain_v,
            "swe_gain_mm": swe_v,
            "evap_mm": evap_v,
            "dq_evap": dq_evap_v,
            "ice_factor": ice_v,
            "q_pred": q_v,
            "q_avail": q_avail_v,
            "q_turb": q_turb_v,
            "active_units": units_v,
            "hl": hl_v,
            "eta_sys": eta_sys_v,
            "p_mw": p_v,
        }

    has_cqr_quantiles = False
    horizons = []
    for lead_h, t_key in [(24, "tavg_24h_c"), (48, "tavg_48h_c"), (72, "tavg_72h_c")]:
        t_st = float(st.get(t_key) if st.get(t_key) is not None else st["tavg_24h_c"])
        sim = _run_hydro_at_temp(t_st, lead_h)
        t_catch = sim["t_catch"]
        melt_mm = sim["melt_mm"]
        rain_runoff_mm = sim["rain_runoff_mm"]
        swe_gain_mm = sim["swe_gain_mm"]
        evap_mm = sim["evap_mm"]
        dq_evap = sim["dq_evap"]
        ice_factor = sim["ice_factor"]
        q_pred = sim["q_pred"]
        q_avail = sim["q_avail"]
        q_turb = sim["q_turb"]
        active_units = sim["active_units"]
        hl = sim["hl"]
        eta_sys = sim["eta_sys"]
        p_mw = sim["p_mw"]

        # Legacy symmetric +/- 1 sigma uncertainty band (kept for API compatibility)
        mae_c = BASIN_WEATHER_MAE_C[lead_h]
        dq_unc = max(
            km * mae_c * active_zone_km2 * mm_day_km2_to_cms * 0.25 if t_catch + mae_c > 0 else 0.0,
            q_pred * (0.045 * (lead_h / 24.0)),
        )
        q_lo = min(_available_turbine_flow(max(q_pred - dq_unc, 0.0), q_env, intake_type), q_design)
        q_hi = min(_available_turbine_flow(q_pred + dq_unc, q_env, intake_type), q_design)
        _, eta_lo, _ = multi_unit_turbine_efficiency(q_lo, q_design, plant["turbine_type"], num_units)
        _, eta_hi, _ = multi_unit_turbine_efficiency(q_hi, q_design, plant["turbine_type"], num_units)
        p_lo = min(RHO_WATER * GRAVITY * q_lo * hl["net_head_m"] * eta_lo * 1e-6, inst_cap_mw)
        p_hi = min(RHO_WATER * GRAVITY * q_hi * hl["net_head_m"] * eta_hi * 1e-6, inst_cap_mw)

        # Asymmetric Conformalized Quantile Propagation (P10 / P50 / P90 -> nonlinear 0°C snowmelt + turbine physics)
        q10_key = f"tavg_{lead_h}h_q10_c"
        q50_key = f"tavg_{lead_h}h_q50_c"
        q90_key = f"tavg_{lead_h}h_q90_c"
        if st.get(q10_key) is not None and st.get(q50_key) is not None and st.get(q90_key) is not None:
            has_cqr_quantiles = True
            t_q10 = float(st[q10_key])
            t_q50 = float(st[q50_key])
            t_q90 = float(st[q90_key])
            sim_q10 = _run_hydro_at_temp(t_q10, lead_h)
            sim_q50 = _run_hydro_at_temp(t_q50, lead_h)
            sim_q90 = _run_hydro_at_temp(t_q90, lead_h)
            # Combine temperature-driven physical quantiles with baseline hydrological flow spread (4%/8%/12%)
            hydro_spread = 0.04 * (lead_h / 24.0)
            q_p50 = sim_q50["q_pred"]
            q_p10_raw = min(sim_q10["q_pred"], q_p50 * (1.0 - hydro_spread), sim_q90["q_pred"])
            q_p90_raw = max(sim_q90["q_pred"], q_p50 * (1.0 + hydro_spread), sim_q10["q_pred"])
            # Evaluate turbine power at monotone Q_p10 <= Q_p50 <= Q_p90
            qt10 = min(_available_turbine_flow(max(q_p10_raw, 0.0), q_env, intake_type), q_design)
            qt90 = min(_available_turbine_flow(q_p90_raw, q_env, intake_type), q_design)
            _, eta_q10, _ = multi_unit_turbine_efficiency(qt10, q_design, plant["turbine_type"], num_units)
            _, eta_q90, _ = multi_unit_turbine_efficiency(qt90, q_design, plant["turbine_type"], num_units)
            p_p50 = sim_q50["p_mw"]
            p_p10 = min(sim_q10["p_mw"], min(RHO_WATER * GRAVITY * qt10 * hl["net_head_m"] * eta_q10 * 1e-6, inst_cap_mw), p_p50)
            p_p90 = max(sim_q90["p_mw"], min(RHO_WATER * GRAVITY * qt90 * hl["net_head_m"] * eta_q90 * 1e-6, inst_cap_mw), p_p50)
            quantile_source = "cqr_lightgbm_p10_p50_p90"
        else:
            t_q10, t_q50, t_q90 = round(t_st - 1.28 * mae_c, 2), round(t_st, 2), round(t_st + 1.28 * mae_c, 2)
            q_p10_raw, q_p50, q_p90_raw = max(q_pred - dq_unc, 0.0), q_pred, q_pred + dq_unc
            p_p10, p_p50, p_p90 = p_lo, p_mw, p_hi
            quantile_source = "gaussian_fallback"

        # Seasonal baseline power for delta comparison
        q_base_t = min(_available_turbine_flow(seasonal_q, q_env, intake_type), q_design)
        _, eta_b, _ = multi_unit_turbine_efficiency(q_base_t, q_design, plant["turbine_type"], num_units)
        p_base = min(RHO_WATER * GRAVITY * q_base_t * hl["net_head_m"] * eta_b * 1e-6, inst_cap_mw)
        delta_pct = round(100.0 * (p_mw - p_base) / max(p_base, 0.1), 2) if p_base > 0.05 else 0.0

        # Operational dispatch regime
        if ice_factor < 1.0:
            regime = "Зимнее ограничение (риск шуги / ледостава)"
        elif q_pred > q_design * 0.92:
            regime = "Предпаводковый рост притока (план сработки)"
        elif delta_pct >= 8.0:
            regime = "Повышенный талый/дождевой приток (рост потенциала)"
        elif q_avail < q_design * 0.18:
            regime = "Маловодье (режим сбережения напора)"
        else:
            regime = "Оптимальный штатный режим"

        horizons.append({
            "lead_hours": lead_h,
            "station_tavg_c": round(t_st, 2),
            "station_tavg_q10_c": round(t_q10, 2),
            "station_tavg_q50_c": round(t_q50, 2),
            "station_tavg_q90_c": round(t_q90, 2),
            "catchment_tavg_c": round(t_catch, 2),
            "snowmelt_mm_day": round(melt_mm, 2),
            "rain_runoff_mm_day": round(rain_runoff_mm, 2),
            "swe_gain_mm_day": round(swe_gain_mm, 2),
            "evaporation_mm_day": round(evap_mm, 2),
            "evaporation_loss_m3_s": round(dq_evap, 3),
            "ice_derating_factor": ice_factor,
            "forecast_inflow_m3_s": round(q_pred, 2),
            "inflow_p10_m3_s": round(q_p10_raw, 2),
            "inflow_p50_m3_s": round(q_p50, 2),
            "inflow_p90_m3_s": round(q_p90_raw, 2),
            "forecast_inflow_uncertainty_m3_s": round(dq_unc, 2),
            "turbine_flow_m3_s": round(q_turb, 2),
            "active_units": active_units,
            "net_head_m": hl["net_head_m"],
            "system_efficiency": eta_sys,
            "forecast_power_mw": round(p_mw, 2),
            "power_p10_mw": round(p_p10, 2),
            "power_p50_mw": round(p_p50, 2),
            "power_p90_mw": round(p_p90, 2),
            "power_band_asymmetry_mw": round((p_p90 - p_p50) - (p_p50 - p_p10), 2),
            "power_ci_low_mw": round(p_lo, 2),
            "power_ci_high_mw": round(p_hi, 2),
            "quantile_source": quantile_source,
            "forecast_daily_energy_mwh": round(p_mw * 24.0, 1),
            "delta_vs_seasonal_pct": delta_pct,
            "dispatch_regime_ru": regime,
        })

    return {
        "status": "LIVE_WEATHER_COUPLED",
        "weather_model_id": st.get("model_id", "ai_su_fusion_v4"),
        "weather_run_id": st.get("run_id"),
        "probabilistic_method": (
            "CQR LightGBM Quantiles (P10/P50/P90, Val_Calib 2024)"
            if has_cqr_quantiles
            else "Gaussian +/-1 sigma MAE fallback"
        ),
        "base_date": st.get("base_date"),
        "valid_date_24h": st.get("valid_date_24h"),
        "nearest_weather_station": st.get("station_name"),
        "nearest_station_distance_km": round(float(dist_km), 1) if dist_km is not None else None,
        "precip_phase_24h": st.get("precip_phase_24h"),
        "p_rain_24h": round(p_rain, 3),
        "p_snow_24h": round(p_snow, 3),
        "p_frost_24h": st.get("p_frost"),
        "horizons": horizons,
    }


def calculate_hydropower_potential(
    *,
    name: str,
    monthly_inflow_m3_s: list[float],
    gross_head_m: float,
    design_discharge_m3_s: float,
    installed_capacity_mw: float,
    turbine_type: str = "francis",
    intake_type: str = "diversion",
    num_units: int = 2,
    env_flow_fraction: float = 0.20,
    regulatory_min_release_m3_s: float = 0.0,
    penstock_length_m: float = 0.0,
    penstock_diameter_m: float = 0.0,
    num_penstocks: int = 1,
    friction_factor: float | None = None,
    minor_loss_coeff: float = 1.5,
    regulation_factor: float = 0.0,
    monthly_gross_heads_m: list[float] | None = None,
    reservoir_area_km2: float = 0.0,
    reservoir_total_storage_mcm: float = 0.0,
    elevation_m: float = 700.0,
    climate_delta_t_c: float = 0.0,
    climate_precip_pct: float = 0.0,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
    lifetime_years: int = DEFAULT_LIFETIME_YEARS,
    lcoe_threshold_usd_kwh: float = DEFAULT_LCOE_THRESHOLD_USD_KWH,
    tariff_kzt_kwh: float = DEFAULT_TARIFF_KZT_KWH,
    plant_meta: dict[str, Any] | None = None,
    include_live_weather: bool = True,
) -> dict[str, Any]:
    """Run full 4-tier nested scientific hydropower potential calculation (Theoretical -> Technical
    -> Economic [LCOE/CRF] -> Ecological/Sustainable) + Live Weather ML v4.0 forecast."""
    if len(monthly_inflow_m3_s) != 12:
        raise ValueError("monthly_inflow_m3_s must contain exactly 12 monthly values (m3/s)")
    if gross_head_m <= 0 or design_discharge_m3_s <= 0 or installed_capacity_mw <= 0:
        raise ValueError("gross_head_m, design_discharge_m3_s, and installed_capacity_mw must be positive")
    if not (0.0 <= env_flow_fraction <= 0.80):
        raise ValueError("env_flow_fraction must be between 0.0 and 0.80")

    # Apply climate change hydrological elasticity (IPCC AR6 Central Asia semi-arid basins):
    # Runoff sensitivity: ~1.4x precipitation change, -3.5% per +1°C warming due to higher ET
    precip_mult = max(0.25, 1.0 + 1.40 * (climate_precip_pct / 100.0))
    temp_et_mult = max(0.40, 1.0 - 0.035 * climate_delta_t_c)
    climate_runoff_factor = precip_mult * temp_et_mult

    raw_inflow = [max(float(q) * climate_runoff_factor, 0.0) for q in monthly_inflow_m3_s]
    eff_inflow = _apply_reservoir_regulation(raw_inflow, regulation_factor)

    # Reservoir water-balance losses: open-water evaporation E_evap(S) + seepage L_seep(S)
    evap_elev_scale = max(0.35, 1.0 - 0.00028 * max(float(elevation_m) - 475.0, 0.0))
    evap_temp_scale = max(0.75, 1.0 + 0.055 * climate_delta_t_c)
    q_seep_m3_s = (max(float(reservoir_total_storage_mcm), 0.0) * 0.005 * 1e6) / (365.0 * 86400.0)

    net_inflow_after_wb: list[float] = []
    monthly_evap_m3_s: list[float] = []
    for m in range(12):
        days = DAYS_PER_MONTH[m]
        evap_mm = MONTHLY_EVAP_REF_MM[m] * evap_elev_scale * evap_temp_scale
        q_evap = (evap_mm * 1e-3 * max(float(reservoir_area_km2), 0.0) * 1e6) / (days * 86400.0)
        monthly_evap_m3_s.append(q_evap)
        net_inflow_after_wb.append(max(eff_inflow[m] - q_evap - q_seep_m3_s, 0.0))

    mean_q_raw = sum(eff_inflow) / 12.0
    q_env = max(float(regulatory_min_release_m3_s), float(env_flow_fraction) * mean_q_raw)
    fdc = compute_fdc_quantiles(net_inflow_after_wb)

    # Continental / alpine winter frazil & ice intake availability factor (Dec-Feb)
    is_alpine = float(elevation_m) >= 1000.0

    monthly_rows: list[dict[str, Any]] = []
    total_gross_mwh = 0.0
    total_tech_only_mwh = 0.0
    total_eco_sust_mwh = 0.0
    total_water_turb_m3 = 0.0
    total_spill_m3 = 0.0
    total_evap_mcm = 0.0
    total_seep_mcm = 0.0

    for m in range(12):
        hours = DAYS_PER_MONTH[m] * 24.0
        q_raw = eff_inflow[m]
        q_evap = monthly_evap_m3_s[m]
        q_wb = net_inflow_after_wb[m]
        h_g = float(monthly_gross_heads_m[m]) if monthly_gross_heads_m else float(gross_head_m)
        ice_avail = (0.92 if is_alpine else 0.96) if m in (0, 1, 11) else 1.0

        # Tier 1: Theoretical (Gross) Potential (100% river flow, gross head, eta=1.0)
        p_gross = RHO_WATER * GRAVITY * q_raw * h_g * 1e-6
        e_gross = p_gross * hours

        # Tier 2: Technical Potential (Colebrook-White + multi-unit turbine + water balance + ice, BEFORE e-flow)
        q_tech_cand = min(q_wb, design_discharge_m3_s)
        _et_t2, eta_sys_t2, _u_t2 = multi_unit_turbine_efficiency(
            q_tech_cand, design_discharge_m3_s, turbine_type, num_units
        )
        q_turb_t2 = q_tech_cand if eta_sys_t2 > 0.0 else 0.0
        hl_t2 = darcy_weisbach_head_loss(
            q_turb_t2, h_g,
            penstock_length_m=penstock_length_m,
            penstock_diameter_m=penstock_diameter_m,
            friction_factor=friction_factor,
            minor_loss_coeff=minor_loss_coeff,
            num_penstocks=num_penstocks,
        )
        p_tech_only = min(RHO_WATER * GRAVITY * q_turb_t2 * hl_t2["net_head_m"] * eta_sys_t2 * 1e-6, installed_capacity_mw) * ice_avail
        e_tech_only = p_tech_only * hours

        # Tier 4: Ecological (Sustainable) Potential (AFTER mandatory Q_env + scheme-aware intake)
        q_avail = _available_turbine_flow(q_wb, q_env, intake_type)
        q_turb_cand = min(q_avail, design_discharge_m3_s)
        eta_t, eta_sys, active_units = multi_unit_turbine_efficiency(
            q_turb_cand, design_discharge_m3_s, turbine_type, num_units
        )
        if eta_sys == 0.0:
            q_turb = 0.0
            q_spill = q_avail
        else:
            q_turb = q_turb_cand
            q_spill = max(q_avail - q_turb, 0.0)

        hl = darcy_weisbach_head_loss(
            q_turb, h_g,
            penstock_length_m=penstock_length_m,
            penstock_diameter_m=penstock_diameter_m,
            friction_factor=friction_factor,
            minor_loss_coeff=minor_loss_coeff,
            num_penstocks=num_penstocks,
        )
        p_unconstrained = RHO_WATER * GRAVITY * q_turb * hl["net_head_m"] * eta_sys * 1e-6
        p_eco = min(p_unconstrained, installed_capacity_mw) * ice_avail
        e_eco = p_eco * hours

        total_gross_mwh += e_gross
        total_tech_only_mwh += e_tech_only
        total_eco_sust_mwh += e_eco
        total_water_turb_m3 += q_turb * hours * 3600.0
        total_spill_m3 += q_spill * hours * 3600.0
        total_evap_mcm += q_evap * hours * 3600.0 / 1e6
        total_seep_mcm += q_seep_m3_s * hours * 3600.0 / 1e6

        monthly_rows.append({
            "month": m + 1,
            "month_ru": MONTH_NAMES_RU[m],
            "inflow_m3_s": round(q_raw, 2),
            "evap_and_seep_m3_s": round(q_evap + q_seep_m3_s, 2),
            "net_inflow_m3_s": round(q_wb, 2),
            "env_flow_m3_s": round(min(q_wb, q_env), 2),
            "turbine_flow_m3_s": round(q_turb, 2),
            "active_units": active_units,
            "spill_flow_m3_s": round(q_spill, 2),
            "ice_availability": ice_avail,
            "gross_head_m": hl["gross_head_m"],
            "net_head_m": hl["net_head_m"],
            "head_loss_m": round(hl["friction_loss_m"] + hl["minor_loss_m"], 3),
            "friction_factor_lambda": hl["friction_factor_lambda"],
            "turbine_efficiency": eta_t,
            "system_efficiency": eta_sys,
            "gross_power_mw": round(p_gross, 2),
            "technical_power_mw": round(p_tech_only, 2),
            "sustainable_power_mw": round(p_eco, 2),
            "technical_energy_gwh": round(e_eco / 1000.0, 3),
        })

    # Firm Power P90 (at Q90 exceedance flow on sustainable tier)
    q90_avail = _available_turbine_flow(fdc["Q90"], q_env, intake_type)
    q90_turb = min(q90_avail, design_discharge_m3_s)
    _, eta90, _ = multi_unit_turbine_efficiency(q90_turb, design_discharge_m3_s, turbine_type, num_units)
    hl90 = darcy_weisbach_head_loss(q90_turb, gross_head_m, penstock_length_m, penstock_diameter_m, friction_factor, minor_loss_coeff, num_penstocks)
    firm_power_p90_mw = min(RHO_WATER * GRAVITY * q90_turb * hl90["net_head_m"] * eta90 * 1e-6, installed_capacity_mw)

    # Design-point Colebrook-White head loss summary
    hl_des = darcy_weisbach_head_loss(design_discharge_m3_s, gross_head_m, penstock_length_m, penstock_diameter_m, friction_factor, minor_loss_coeff, num_penstocks)

    mean_gross_mw = total_gross_mwh / 8760.0
    mean_tech_only_mw = total_tech_only_mwh / 8760.0
    mean_eco_mw = total_eco_sust_mwh / 8760.0
    annual_gross_gwh = total_gross_mwh / 1000.0
    annual_tech_only_gwh = total_tech_only_mwh / 1000.0
    annual_eco_gwh = total_eco_sust_mwh / 1000.0
    capacity_factor = total_eco_sust_mwh / (installed_capacity_mw * 8760.0)
    specific_water_m3_kwh = (total_water_turb_m3 / (total_eco_sust_mwh * 1000.0)) if total_eco_sust_mwh > 0 else None

    # Tier 3: Economic Potential (Gernaat power-law CAPEX + CRF + LCOE)
    econ = estimate_capex_lcoe(
        installed_capacity_mw=installed_capacity_mw,
        gross_head_m=gross_head_m,
        annual_energy_gwh=annual_eco_gwh,
        penstock_length_m=penstock_length_m,
        intake_type=intake_type,
        discount_rate=discount_rate,
        lifetime_years=lifetime_years,
        tariff_kzt_kwh=tariff_kzt_kwh,
        lcoe_threshold_usd_kwh=lcoe_threshold_usd_kwh,
    )

    # Historical validation against real observed 2019-2025 HPP generation
    validation = None
    if plant_meta and plant_meta.get("observed_mean_generation_gwh"):
        obs_gwh = float(plant_meta["observed_mean_generation_gwh"])
        err_pct = round(100.0 * (annual_eco_gwh - obs_gwh) / obs_gwh, 2)
        validation = {
            "observed_mean_annual_gwh": obs_gwh,
            "observed_years": [x["year"] for x in plant_meta.get("observed_annual_generation_gwh", [])],
            "modeled_sustainable_annual_gwh": round(annual_eco_gwh, 2),
            "relative_error_pct": err_pct,
            "design_mean_annual_gwh": plant_meta.get("design_mean_annual_energy_gwh"),
        }
    elif plant_meta and plant_meta.get("design_mean_annual_energy_gwh"):
        des_gwh = float(plant_meta["design_mean_annual_energy_gwh"])
        err_pct = round(100.0 * (annual_eco_gwh - des_gwh) / des_gwh, 2)
        validation = {
            "observed_mean_annual_gwh": None,
            "design_mean_annual_gwh": des_gwh,
            "modeled_sustainable_annual_gwh": round(annual_eco_gwh, 2),
            "relative_error_vs_design_pct": err_pct,
        }

    # Operational Live Weather-Driven Hydropower Forecast (+24/+48/+72h)
    live_weather = (
        _live_weather_forcing_for_plant(plant_meta, mean_q_raw)
        if (include_live_weather and plant_meta is not None)
        else {"status": "CUSTOM_SCENARIO_NO_STATION", "horizons": []}
    )

    # Carbon offset & IPCC CMIP6 SSP2-4.5 / SSP5-8.5 + Glacier Peak-Water sensitivity matrix
    avoided_co2_kt_yr = (total_eco_sust_mwh * KZ_GRID_CO2_T_PER_MWH) / 1000.0
    climate_scenarios = []
    if climate_delta_t_c == 0.0 and climate_precip_pct == 0.0:
        for lbl, dt, dp, glacier_mult in [
            ("Базовый климат (1991–2025)", 0.0, 0.0, 1.00),
            ("SSP2-4.5 (2050): +1.5 °C, −5% осадков", 1.5, -5.0, 0.96),
            ("SSP5-8.5 (2080) + Peak Water: +3.0 °C, −12% осадков, деградация ледников −15%", 3.0, -12.0, 0.85),
            ("Влажный сценарий (SSP2-4.5 wet): +1.5 °C, +10% осадков", 1.5, 10.0, 1.00),
        ]:
            f_sc = max(0.25, 1.0 + 1.40 * (dp / 100.0)) * max(0.40, 1.0 - 0.035 * dt) * glacier_mult
            e_sc = 0.0
            for m in range(12):
                qm = max(eff_inflow[m] * f_sc - monthly_evap_m3_s[m] * (1.0 + 0.055 * dt) - q_seep_m3_s, 0.0)
                qt = min(_available_turbine_flow(qm, q_env, intake_type), design_discharge_m3_s)
                _, eta_m, _ = multi_unit_turbine_efficiency(qt, design_discharge_m3_s, turbine_type, num_units)
                h_m = float(monthly_gross_heads_m[m]) if monthly_gross_heads_m else float(gross_head_m)
                hl_m = darcy_weisbach_head_loss(qt, h_m, penstock_length_m, penstock_diameter_m, friction_factor, minor_loss_coeff, num_penstocks)
                ice_m = (0.92 if is_alpine else 0.96) if m in (0, 1, 11) else 1.0
                pm = min(RHO_WATER * GRAVITY * qt * hl_m["net_head_m"] * eta_m * 1e-6, installed_capacity_mw) * ice_m
                e_sc += pm * DAYS_PER_MONTH[m] * 24.0 / 1000.0
            climate_scenarios.append({
                "scenario_ru": lbl,
                "delta_t_c": dt,
                "delta_precip_pct": dp,
                "glacier_peak_water_factor": glacier_mult,
                "runoff_multiplier": round(f_sc, 3),
                "annual_sustainable_gwh": round(e_sc, 2),
                "delta_energy_pct": round(100.0 * (e_sc - annual_eco_gwh) / max(annual_eco_gwh, 1e-6), 2),
            })

    # Reservoir water-balance losses + direct lake precipitation P_lake from 25-yr basin climate normals
    obs_data = _load_archive_observations()
    clim_norm = obs_data.get("climate_normals") or {}
    belt_key = "mountain_catchment_belt_ge_800m" if float(elevation_m) >= 800.0 else "lowland_lake_belt_lt_800m"
    belt_monthly = (clim_norm.get(belt_key) or {}).get("monthly") or []
    monthly_lake_precip_mm = (
        [float(r["prcp_mm"]) * max(0.3, 1.0 + climate_precip_pct / 100.0) for r in belt_monthly]
        if len(belt_monthly) == 12
        else [20.0] * 12
    )
    total_lake_precip_mcm = sum(
        (monthly_lake_precip_mm[m] * 1e-3) * max(float(reservoir_area_km2), 0.0)
        for m in range(12)
    )

    # Asset health / technical availability factor from engineering passport (planned outages + sediment + hydropeaking)
    passport = (plant_meta or {}).get("engineering_passport") if plant_meta else None
    if passport:
        asset_factor = (
            float(passport.get("technical_availability", 0.95))
            * float(passport.get("sediment_erosion_factor", 0.985))
            * float(passport.get("hydropeaking_loss_factor", 0.99))
        )
    else:
        asset_factor = 0.94

    # 25-year interannual wetness envelope (Dry P10 / Median P50 / Wet P90) from 2000-2025 basin weather archive
    wet_q = clim_norm.get("interannual_wetness_quantiles") or {}
    wetness_envelope: dict[str, Any] = {}
    if wet_q and climate_delta_t_c == 0.0 and climate_precip_pct == 0.0:
        for w_key, w_label in [
            ("dry_p10", "Маловодный год (P10, 2000–2025)"),
            ("median_p50", "Средний год (P50, 2000–2025)"),
            ("wet_p90", "Многоводный год (P90, 2000–2025)"),
        ]:
            mult = float((wet_q.get(w_key) or {}).get("runoff_multiplier", 1.0))
            e_w = 0.0
            for m in range(12):
                qm = max(eff_inflow[m] * mult - monthly_evap_m3_s[m] - q_seep_m3_s, 0.0)
                qt = min(_available_turbine_flow(qm, q_env, intake_type), design_discharge_m3_s)
                _, eta_m, _ = multi_unit_turbine_efficiency(qt, design_discharge_m3_s, turbine_type, num_units)
                h_m = float(monthly_gross_heads_m[m]) if monthly_gross_heads_m else float(gross_head_m)
                hl_m = darcy_weisbach_head_loss(qt, h_m, penstock_length_m, penstock_diameter_m, friction_factor, minor_loss_coeff, num_penstocks)
                ice_m = (0.92 if is_alpine else 0.96) if m in (0, 1, 11) else 1.0
                pm = min(RHO_WATER * GRAVITY * qt * hl_m["net_head_m"] * eta_m * 1e-6, installed_capacity_mw) * ice_m
                e_w += pm * DAYS_PER_MONTH[m] * 24.0 / 1000.0
            wetness_envelope[w_key] = {
                "label_ru": w_label,
                "runoff_multiplier": mult,
                "annual_sustainable_gwh": round(e_w, 2),
                "asset_adjusted_gwh": round(e_w * asset_factor, 2),
            }

    return {
        "schema_version": "hydropower-potential/v3",
        "method_version": "4-tier-nested-colebrook-lcoe-weather-ml/v2",
        "computed_at_utc": datetime.now(timezone.utc).isoformat(),
        "plant_id": plant_meta["plant_id"] if plant_meta else "custom",
        "name_ru": name,
        "river_name": plant_meta.get("river_name") if plant_meta else None,
        "region_ru": plant_meta.get("region_ru") if plant_meta else None,
        "status": plant_meta.get("status", "CUSTOM_SCENARIO") if plant_meta else "CUSTOM_SCENARIO",
        "engineering_passport": passport,
        "engineering_inputs": {
            "installed_capacity_mw": round(installed_capacity_mw, 2),
            "gross_head_m": round(gross_head_m, 2),
            "design_discharge_m3_s": round(design_discharge_m3_s, 2),
            "turbine_type": turbine_type,
            "intake_type": intake_type,
            "num_units": int(num_units),
            "elevation_m": round(float(elevation_m), 1),
            "reservoir_area_km2": round(float(reservoir_area_km2), 2),
            "env_flow_fraction_tennant": round(env_flow_fraction, 3),
            "environmental_flow_m3_s": round(q_env, 2),
            "regulation_factor": round(regulation_factor, 2),
            "design_head_loss": hl_des,
            "reservoir_water_balance_losses": {
                "annual_evaporation_mcm": round(total_evap_mcm, 2),
                "annual_direct_lake_precip_mcm": round(total_lake_precip_mcm, 2),
                "net_evap_minus_precip_mcm": round(max(total_evap_mcm - total_lake_precip_mcm, 0.0), 2),
                "annual_seepage_mcm": round(total_seep_mcm, 2),
                "mean_evap_seep_loss_m3_s": round((total_evap_mcm + total_seep_mcm) * 1e6 / (365.0 * 86400.0), 2),
            },
            "climate_delta_t_c": climate_delta_t_c,
            "climate_precip_pct": climate_precip_pct,
            "climate_runoff_multiplier": round(climate_runoff_factor, 3),
        },
        "tier1_theoretical_potential": {
            "mean_gross_power_mw": round(mean_gross_mw, 2),
            "annual_gross_energy_gwh": round(annual_gross_gwh, 2),
            "formula": "P_gross = rho * g * Q * H_br * 1e-6 [MW]",
        },
        "tier2_technical_potential": {
            "mean_technical_power_mw": round(mean_tech_only_mw, 2),
            "annual_technical_energy_gwh": round(annual_tech_only_gwh, 2),
            "technical_realization_ratio_pct": round(100.0 * annual_tech_only_gwh / max(annual_gross_gwh, 1e-6), 2),
            "colebrook_white_lambda_design": hl_des["friction_factor_lambda"],
            "design_head_loss_pct": hl_des["loss_pct"],
            "winter_ice_derating_applied": True,
            "asset_combined_availability_factor": round(asset_factor, 4),
            "formula": "P_tech = min(eta_total(Q/Q_d) * rho * g * Q_turb * (H_br - Delta_H_loss) * 1e-6, P_inst) * k_ice",
        },
        "tier3_economic_potential": econ,
        "tier4_ecological_sustainable_potential": {
            "mean_sustainable_power_mw": round(mean_eco_mw, 2),
            "firm_power_p90_mw": round(firm_power_p90_mw, 2),
            "annual_sustainable_energy_gwh": round(annual_eco_gwh, 2),
            "asset_adjusted_annual_gwh": round(annual_eco_gwh * asset_factor, 2),
            "capacity_factor_pct": round(100.0 * capacity_factor, 2),
            "sustainable_realization_ratio_pct": round(100.0 * annual_eco_gwh / max(annual_gross_gwh, 1e-6), 2),
            "eflow_energy_deduction_gwh": round(max(annual_tech_only_gwh - annual_eco_gwh, 0.0), 2),
            "specific_water_consumption_m3_kwh": round(specific_water_m3_kwh, 3) if specific_water_m3_kwh is not None else None,
            "annual_spilled_volume_mcm": round(total_spill_m3 / 1e6, 2),
            "fdc_quantiles_m3_s": fdc,
            "historical_validation": validation,
            "avoided_co2_kt_per_year": round(avoided_co2_kt_yr, 2),
            "grid_co2_factor_t_per_mwh": KZ_GRID_CO2_T_PER_MWH,
            "hydrological_wetness_envelope_25yr": wetness_envelope,
            "climate_and_glacier_sensitivity": climate_scenarios,
        },
        "live_weather_forecast": live_weather,
        "monthly_profile": monthly_rows,
        "scientific_references": SCIENTIFIC_METHODOLOGY_REFS,
    }


def assess_plant_potential(
    plant_id_or_slug: str,
    *,
    env_flow_fraction: float = 0.20,
    climate_delta_t_c: float = 0.0,
    climate_precip_pct: float = 0.0,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
    tariff_kzt_kwh: float = DEFAULT_TARIFF_KZT_KWH,
    include_live_weather: bool = True,
) -> dict[str, Any]:
    """Compute complete 4-tier nested hydropower potential for a verified catalog HPP."""
    plant = find_plant(plant_id_or_slug)
    if plant is None:
        raise ValueError(f"Unknown hydropower plant: {plant_id_or_slug}")

    monthly_heads = None
    if plant.get("monthly_reservoir_levels_m") and plant.get("tailwater_elevation_m") is not None:
        tw = float(plant["tailwater_elevation_m"])
        monthly_heads = [max(lvl - tw, 5.0) for lvl in plant["monthly_reservoir_levels_m"]]

    return calculate_hydropower_potential(
        name=plant["name_ru"],
        monthly_inflow_m3_s=plant["monthly_inflow_m3_s"],
        gross_head_m=plant["design_head_m"],
        design_discharge_m3_s=plant["design_discharge_m3_s"],
        installed_capacity_mw=plant["installed_capacity_mw"],
        turbine_type=plant["turbine_type"],
        intake_type=plant.get("intake_type", "diversion"),
        num_units=int(plant.get("num_units", 2)),
        env_flow_fraction=env_flow_fraction,
        regulatory_min_release_m3_s=plant.get("regulatory_min_release_m3_s", 0.0),
        penstock_length_m=plant.get("penstock_length_m", 0.0),
        penstock_diameter_m=plant.get("penstock_diameter_m", 0.0),
        num_penstocks=plant.get("num_penstocks", 1),
        regulation_factor=plant.get("regulation_factor", 0.0),
        monthly_gross_heads_m=monthly_heads,
        reservoir_area_km2=float(plant.get("reservoir_area_km2", 0.0)),
        reservoir_total_storage_mcm=float(plant.get("reservoir_total_storage_mcm", 0.0)),
        elevation_m=float(plant.get("elevation_m", 700.0)),
        climate_delta_t_c=climate_delta_t_c,
        climate_precip_pct=climate_precip_pct,
        discount_rate=discount_rate,
        tariff_kzt_kwh=tariff_kzt_kwh,
        plant_meta=plant,
        include_live_weather=include_live_weather,
    )


# =============================================================================
# 4. BASIN-WIDE RIVER-NETWORK DAG POTENTIAL (19,408 HYDRORIVERS REACHES)
# =============================================================================
@lru_cache(maxsize=1)
def compute_hydrorivers_basin_potential() -> dict[str, Any]:
    """Compute all 4 nested basin-wide hydropower potential levels over the 19,408-reach
    Ili-Balkhash HydroRIVERS directed acyclic graph (HYRIV_ID -> NEXT_DOWN):
      1. Theoretical (Gross) Potential across all perennial reaches (Hoes et al., 2017)
      2. Technical Non-Overlapping Potential via exact O(|V|) Tree-DP Weighted Maximum
         Independent Set on the river DAG (eliminating adjacent backwater/head conflicts)
      3. Economic Potential (non-overlapping virtual sites with LCOE <= 0.10 USD/kWh, Gernaat 2017)
      4. Ecological (Sustainable) Potential (after Tennant e-flow & protected-area constraints).
    """
    if not HYDRORIVERS_PATH.is_file():
        return {"status": "HYDRORIVERS_FILE_MISSING", "reaches_analyzed": 0}

    data = json.loads(HYDRORIVERS_PATH.read_text(encoding="utf-8"))
    slope_m_per_km_by_order = {
        1: 18.0, 2: 11.5, 3: 6.5, 4: 3.2, 5: 1.4, 6: 0.55, 7: 0.25,
    }
    by_order: dict[int, dict[str, float]] = {}
    nodes: dict[int, dict[str, Any]] = {}
    total_reaches = 0
    total_gross_mw = 0.0
    total_length_km = 0.0

    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        total_reaches += 1
        q = float(props.get("DIS_AV_CMS") or 0.0)
        length_km = float(props.get("LENGTH_KM") or 0.0)
        order = int(props.get("ORD_STRA") or 1)
        hyriv_id = int(props.get("HYRIV_ID") or 0)
        next_down = int(props.get("NEXT_DOWN") or 0)
        if q < 1.0 or length_km <= 0.0 or hyriv_id <= 0:
            continue
        total_length_km += length_km
        slope = slope_m_per_km_by_order.get(order, 0.25)
        dz = length_km * slope
        # Tier 1: Theoretical gross power
        p_gross = RHO_WATER * GRAVITY * q * dz * 1e-6
        total_gross_mw += p_gross

        # Virtual RoR/dam site sizing for Tier 2/3/4
        h_net = dz * 0.92
        p_mean_tech = RHO_WATER * GRAVITY * q * h_net * 0.84 * 1e-6
        p_inst_cand = max(p_mean_tech / 0.48, 0.1)
        e_tech_gwh = p_mean_tech * 8.76
        # Tier 4: Eco-sustainable (Tennant 20% e-flow + 20% protected-area/siting constraint -> 0.64)
        p_mean_eco = p_mean_tech * 0.64
        e_eco_gwh = p_mean_eco * 8.76

        # Tier 3: LCOE screening on virtual site (evaluated on Tier-2 technical energy before Tier-4 eco filter)
        econ = estimate_capex_lcoe(
            installed_capacity_mw=p_inst_cand,
            gross_head_m=max(dz, 3.0),
            annual_energy_gwh=e_tech_gwh,
            penstock_length_m=min(length_km * 350.0, 4000.0),
            intake_type="diversion" if order <= 4 else "dam_toe",
            grid_distance_km=12.0 if order <= 3 else 8.0,
        )
        lcoe = econ["lcoe_usd_kwh"] or 9.99

        nodes[hyriv_id] = {
            "id": hyriv_id,
            "next_down": next_down,
            "order": order,
            "q": q,
            "dz": dz,
            "p_gross": p_gross,
            "p_tech": p_mean_tech,
            "p_eco": p_mean_eco,
            "lcoe": lcoe,
            "viable": bool(econ["is_economically_viable"]) and p_inst_cand >= 0.5,
        }

        bucket = by_order.setdefault(order, {"reaches": 0, "length_km": 0.0, "gross_mw": 0.0, "tech_mw": 0.0, "eco_mw": 0.0})
        bucket["reaches"] += 1
        bucket["length_km"] += length_km
        bucket["gross_mw"] += p_gross
        bucket["tech_mw"] += p_mean_tech
        bucket["eco_mw"] += p_mean_eco

    # Exact O(|V|) Tree-DP Weighted Maximum Independent Set on HydroRIVERS DAG (non-overlapping sites)
    children: dict[int, list[int]] = {nid: [] for nid in nodes}
    roots: list[int] = []
    for nid, nd in nodes.items():
        parent = nd["next_down"]
        if parent in nodes and parent != nid:
            children[parent].append(nid)
        else:
            roots.append(nid)

    # Iterative post-order traversal to avoid recursion limit on long river stems
    post_order: list[int] = []
    stack: list[tuple[int, bool]] = [(r, False) for r in roots]
    visited: set[int] = set()
    while stack:
        u, expanded = stack.pop()
        if expanded:
            post_order.append(u)
            continue
        if u in visited:
            continue
        visited.add(u)
        stack.append((u, True))
        for c in children[u]:
            if c not in visited:
                stack.append((c, False))

    dp_take: dict[int, float] = {}
    dp_skip: dict[int, float] = {}
    for u in post_order:
        dp_take[u] = nodes[u]["p_tech"] + sum(dp_skip.get(c, 0.0) for c in children[u])
        dp_skip[u] = sum(max(dp_take.get(c, 0.0), dp_skip.get(c, 0.0)) for c in children[u])

    # Reconstruct selected non-overlapping virtual HPP sites
    selected_ids: list[int] = []
    rec_stack: list[tuple[int, bool]] = [(r, True) for r in roots]
    while rec_stack:
        u, can_take = rec_stack.pop()
        take_u = can_take and (dp_take.get(u, 0.0) >= dp_skip.get(u, 0.0))
        if take_u:
            selected_ids.append(u)
            for c in children[u]:
                rec_stack.append((c, False))
        else:
            for c in children[u]:
                rec_stack.append((c, True))

    non_overlap_tech_mw = sum(nodes[u]["p_tech"] for u in selected_ids)
    viable_ids = [u for u in selected_ids if nodes[u]["viable"]]
    non_overlap_econ_mw = sum(nodes[u]["p_tech"] for u in viable_ids)
    non_overlap_eco_mw = sum(nodes[u]["p_eco"] for u in viable_ids)
    median_lcoe = sorted(nodes[u]["lcoe"] for u in viable_ids)[len(viable_ids) // 2] if viable_ids else None

    order_rows = [
        {
            "strahler_order": k,
            "reaches": int(v["reaches"]),
            "length_km": round(v["length_km"], 1),
            "gross_power_mw": round(v["gross_mw"], 1),
            "technical_power_mw": round(v["tech_mw"], 1),
            "ecological_power_mw": round(v["eco_mw"], 1),
        }
        for k, v in sorted(by_order.items())
    ]

    return {
        "status": "COMPUTED_FROM_HYDRORIVERS_DAG",
        "source_dataset": "HydroRIVERS v1.0 (Ili-Balkhash connected basin, 19,408 reaches)",
        "total_reaches_scanned": total_reaches,
        "perennial_reaches_q_ge_1cms": len(nodes),
        "perennial_network_length_km": round(total_length_km, 1),
        "dag_non_overlapping_sites_selected": len(selected_ids),
        "dag_economically_viable_sites": len(viable_ids),
        "median_viable_site_lcoe_usd_kwh": round(median_lcoe, 4) if median_lcoe is not None else None,
        "tier1_gross_theoretical_mw": round(total_gross_mw, 1),
        "tier1_gross_theoretical_twh_yr": round(total_gross_mw * 8.76 / 1000.0, 2),
        "tier2_technical_non_overlapping_mw": round(non_overlap_tech_mw, 1),
        "tier2_technical_non_overlapping_twh_yr": round(non_overlap_tech_mw * 8.76 / 1000.0, 2),
        "tier3_economic_lcoe_le_010_mw": round(non_overlap_econ_mw, 1),
        "tier3_economic_lcoe_le_010_twh_yr": round(non_overlap_econ_mw * 8.76 / 1000.0, 2),
        "tier4_ecological_sustainable_mw": round(non_overlap_eco_mw, 1),
        "tier4_ecological_sustainable_twh_yr": round(non_overlap_eco_mw * 8.76 / 1000.0, 2),
        "by_strahler_order": order_rows,
        "method_note": "4-уровневая вложенная оценка на направленном графе HydroRIVERS (HYRIV_ID -> NEXT_DOWN) с точным Tree-DP выбором неперекрывающихся створов, расчётом LCOE (порог <= 0.10 USD/кВт*ч) и экологического стока Теннанта.",
    }


_BASIN_SUMMARY_LOCK = threading.Lock()
_BASIN_SUMMARY_CACHE: dict[tuple[float, float, float, bool], tuple[float, dict[str, Any]]] = {}
_BASIN_SUMMARY_TTL_SECONDS = 300.0


def basin_hydropower_summary(
    *,
    env_flow_fraction: float = 0.20,
    climate_delta_t_c: float = 0.0,
    climate_precip_pct: float = 0.0,
    include_live_weather: bool = True,
) -> dict[str, Any]:
    """Aggregate complete 4-tier nested hydropower potential across the entire Balkhash-Alakol /
    Ili-Balkhash Kazakhstan HPP fleet + HydroRIVERS DAG potential + live Weather ML v4.0 forecast."""
    cache_key = (
        round(float(env_flow_fraction), 4),
        round(float(climate_delta_t_c), 3),
        round(float(climate_precip_pct), 3),
        bool(include_live_weather),
    )
    now_mono = time.monotonic()
    with _BASIN_SUMMARY_LOCK:
        hit = _BASIN_SUMMARY_CACHE.get(cache_key)
        if hit and (now_mono - hit[0]) < _BASIN_SUMMARY_TTL_SECONDS:
            return hit[1]
    plants_out = []
    tot_inst_op = 0.0
    tot_inst_planned = 0.0
    tot_gross_gwh = 0.0
    tot_tech_gwh = 0.0
    tot_eco_gwh = 0.0
    tot_firm_mw = 0.0
    tot_co2_kt = 0.0
    tot_rev_usd = 0.0
    tot_capex_musd = 0.0
    lcoe_weighted_num = 0.0
    live_24_mw = 0.0
    live_48_mw = 0.0
    live_72_mw = 0.0
    live_24_p10 = live_24_p50 = live_24_p90 = 0.0
    live_48_p10 = live_48_p50 = live_48_p90 = 0.0
    live_72_p10 = live_72_p50 = live_72_p90 = 0.0
    live_available = False
    weather_run_id = None
    valid_date_24h = None
    probabilistic_method = None

    for p in get_plant_catalog():
        res = assess_plant_potential(
            p["plant_id"],
            env_flow_fraction=env_flow_fraction,
            climate_delta_t_c=climate_delta_t_c,
            climate_precip_pct=climate_precip_pct,
            include_live_weather=include_live_weather,
        )
        t1 = res["tier1_theoretical_potential"]
        t2 = res["tier2_technical_potential"]
        t3 = res["tier3_economic_potential"]
        t4 = res["tier4_ecological_sustainable_potential"]

        is_op = p["status"] == "OPERATIONAL"
        if is_op:
            tot_inst_op += p["installed_capacity_mw"]
            tot_gross_gwh += t1["annual_gross_energy_gwh"]
            tot_tech_gwh += t2["annual_technical_energy_gwh"]
            tot_eco_gwh += t4["annual_sustainable_energy_gwh"]
            tot_firm_mw += t4["firm_power_p90_mw"]
            tot_co2_kt += t4["avoided_co2_kt_per_year"]
            tot_rev_usd += t3["indicative_annual_revenue_mln_usd"]
            tot_capex_musd += t3["capex_breakdown_mln_usd"]["total_capex_mln_usd"]
            if t3["lcoe_usd_kwh"] is not None:
                lcoe_weighted_num += t3["lcoe_usd_kwh"] * t4["annual_sustainable_energy_gwh"]
        else:
            tot_inst_planned += p["installed_capacity_mw"]

        lw = res["live_weather_forecast"]
        h24 = h48 = h72 = None
        if lw.get("status") == "LIVE_WEATHER_COUPLED" and len(lw.get("horizons", [])) >= 3:
            live_available = True
            weather_run_id = lw.get("weather_run_id")
            valid_date_24h = lw.get("valid_date_24h")
            probabilistic_method = lw.get("probabilistic_method")
            h24, h48, h72 = lw["horizons"][0], lw["horizons"][1], lw["horizons"][2]
            if is_op:
                live_24_mw += h24["forecast_power_mw"]
                live_48_mw += h48["forecast_power_mw"]
                live_72_mw += h72["forecast_power_mw"]
                live_24_p10 += h24.get("power_p10_mw", h24["power_ci_low_mw"])
                live_24_p50 += h24.get("power_p50_mw", h24["forecast_power_mw"])
                live_24_p90 += h24.get("power_p90_mw", h24["power_ci_high_mw"])
                live_48_p10 += h48.get("power_p10_mw", h48["power_ci_low_mw"])
                live_48_p50 += h48.get("power_p50_mw", h48["forecast_power_mw"])
                live_48_p90 += h48.get("power_p90_mw", h48["power_ci_high_mw"])
                live_72_p10 += h72.get("power_p10_mw", h72["power_ci_low_mw"])
                live_72_p50 += h72.get("power_p50_mw", h72["forecast_power_mw"])
                live_72_p90 += h72.get("power_p90_mw", h72["power_ci_high_mw"])

        plants_out.append({
            "plant_id": p["plant_id"],
            "slug": p["slug"],
            "name_ru": p["name_ru"],
            "river_name": p["river_name"],
            "status": p["status"],
            "turbine_type": p["turbine_type"],
            "intake_type": p.get("intake_type", "diversion"),
            "installed_capacity_mw": p["installed_capacity_mw"],
            "gross_head_m": p["design_head_m"],
            "annual_gross_energy_gwh": t1["annual_gross_energy_gwh"],
            "annual_technical_energy_gwh": t2["annual_technical_energy_gwh"],
            "annual_sustainable_energy_gwh": t4["annual_sustainable_energy_gwh"],
            "firm_power_p90_mw": t4["firm_power_p90_mw"],
            "capacity_factor_pct": t4["capacity_factor_pct"],
            "lcoe_usd_kwh": t3["lcoe_usd_kwh"],
            "specific_capex_usd_per_kw": t3["specific_capex_usd_per_kw"],
            "is_economically_viable": t3["is_economically_viable"],
            "annual_evap_seep_mcm": round(
                res["engineering_inputs"]["reservoir_water_balance_losses"]["annual_evaporation_mcm"]
                + res["engineering_inputs"]["reservoir_water_balance_losses"]["annual_seepage_mcm"],
                2,
            ),
            "observed_mean_generation_gwh": p.get("observed_mean_generation_gwh"),
            "validation_error_pct": (t4.get("historical_validation") or {}).get("relative_error_pct"),
            "live_24h_power_mw": h24["forecast_power_mw"] if h24 else None,
            "live_48h_power_mw": h48["forecast_power_mw"] if h48 else None,
            "live_72h_power_mw": h72["forecast_power_mw"] if h72 else None,
            "live_24h_p10_mw": h24.get("power_p10_mw") if h24 else None,
            "live_24h_p50_mw": h24.get("power_p50_mw") if h24 else None,
            "live_24h_p90_mw": h24.get("power_p90_mw") if h24 else None,
            "live_24h_ci_low_mw": h24["power_ci_low_mw"] if h24 else None,
            "live_24h_ci_high_mw": h24["power_ci_high_mw"] if h24 else None,
            "live_24h_energy_mwh": h24["forecast_daily_energy_mwh"] if h24 else None,
            "live_24h_inflow_m3_s": h24["forecast_inflow_m3_s"] if h24 else None,
            "live_24h_delta_pct": h24["delta_vs_seasonal_pct"] if h24 else None,
            "live_dispatch_regime_ru": h24["dispatch_regime_ru"] if h24 else None,
            "avoided_co2_kt_yr": t4["avoided_co2_kt_per_year"],
        })

    river_net = compute_hydrorivers_basin_potential()
    untapped_sust_mw = max(float(river_net.get("tier4_ecological_sustainable_mw") or 0.0) - (tot_eco_gwh / 8.76), 0.0)
    fleet_lcoe = (lcoe_weighted_num / max(tot_eco_gwh, 1e-6)) if tot_eco_gwh > 0 else None

    # Precomputed basin-wide scenario comparison matrix on default baseline calls
    scenario_comparison: list[dict[str, Any]] = []
    if env_flow_fraction == 0.20 and climate_delta_t_c == 0.0 and climate_precip_pct == 0.0:
        for sc_id, sc_label, ef_s, dt_s, dp_s in [
            ("baseline", "Базовый режим (Теннант 20%, 0 °C, 0%)", 0.20, 0.0, 0.0),
            ("ssp245", "CMIP6 SSP2-4.5 (2050): +1.5 °C, −5% осадков", 0.20, 1.5, -5.0),
            ("ssp585", "CMIP6 SSP5-8.5 (2080): +3.0 °C, −15% осадков", 0.20, 3.0, -15.0),
            ("eco_strict", "Строгий экосток (Теннант 30%, охрана дельты)", 0.30, 0.0, 0.0),
            ("wet_2050", "Влажный сценарий (+1.5 °C, +10% осадков)", 0.20, 1.5, 10.0),
        ]:
            if sc_id == "baseline":
                sc_gwh, sc_p90, sc_lcoe, sc_co2 = tot_eco_gwh, tot_firm_mw, fleet_lcoe, tot_co2_kt
            else:
                sc_gwh = sc_p90 = sc_co2 = sc_lcoe_num = 0.0
                for p in get_plant_catalog():
                    if p["status"] != "OPERATIONAL":
                        continue
                    r_sc = assess_plant_potential(
                        p["plant_id"],
                        env_flow_fraction=ef_s,
                        climate_delta_t_c=dt_s,
                        climate_precip_pct=dp_s,
                        include_live_weather=False,
                    )
                    g = r_sc["tier4_ecological_sustainable_potential"]["annual_sustainable_energy_gwh"]
                    sc_gwh += g
                    sc_p90 += r_sc["tier4_ecological_sustainable_potential"]["firm_power_p90_mw"]
                    sc_co2 += r_sc["tier4_ecological_sustainable_potential"]["avoided_co2_kt_per_year"]
                    if r_sc["tier3_economic_potential"]["lcoe_usd_kwh"] is not None:
                        sc_lcoe_num += r_sc["tier3_economic_potential"]["lcoe_usd_kwh"] * g
                sc_lcoe = (sc_lcoe_num / max(sc_gwh, 1e-6)) if sc_gwh > 0 else None
            scenario_comparison.append({
                "scenario_id": sc_id,
                "label_ru": sc_label,
                "env_flow_fraction": ef_s,
                "climate_delta_t_c": dt_s,
                "climate_precip_pct": dp_s,
                "annual_sustainable_energy_gwh": round(sc_gwh, 1),
                "delta_vs_baseline_pct": round(100.0 * (sc_gwh - tot_eco_gwh) / max(tot_eco_gwh, 1e-6), 2),
                "firm_power_p90_mw": round(sc_p90, 1),
                "fleet_weighted_lcoe_usd_kwh": round(sc_lcoe, 4) if sc_lcoe is not None else None,
                "avoided_co2_kt_per_year": round(sc_co2, 1),
            })

    result = {
        "schema_version": "basin-hydropower-potential/v2",
        "basin_name_ru": "Балхаш-Алакольский / Или-Балхашский бассейн (РК)",
        "computed_at_utc": datetime.now(timezone.utc).isoformat(),
        "parameters": {
            "env_flow_fraction_tennant": env_flow_fraction,
            "climate_delta_t_c": climate_delta_t_c,
            "climate_precip_pct": climate_precip_pct,
        },
        "fleet_summary_operational_kz": {
            "operational_plant_count": sum(1 for p in plants_out if p["status"] == "OPERATIONAL"),
            "planned_plant_count": sum(1 for p in plants_out if p["status"] == "PLANNED"),
            "installed_capacity_operational_mw": round(tot_inst_op, 2),
            "installed_capacity_planned_mw": round(tot_inst_planned, 2),
            "firm_power_p90_mw": round(tot_firm_mw, 2),
            "tier1_annual_gross_energy_gwh": round(tot_gross_gwh, 2),
            "tier2_annual_technical_energy_gwh": round(tot_tech_gwh, 2),
            "tier4_annual_sustainable_energy_gwh": round(tot_eco_gwh, 2),
            "fleet_capacity_factor_pct": round(100.0 * tot_eco_gwh * 1000.0 / (tot_inst_op * 8760.0), 2),
            "fleet_weighted_lcoe_usd_kwh": round(fleet_lcoe, 4) if fleet_lcoe is not None else None,
            "fleet_replacement_capex_mln_usd": round(tot_capex_musd, 1),
            "avoided_co2_kt_per_year": round(tot_co2_kt, 1),
            "indicative_annual_revenue_mln_usd": round(tot_rev_usd, 2),
        },
        "live_weather_driven_forecast": {
            "status": "LIVE_WEATHER_COUPLED" if live_available else "UNAVAILABLE",
            "weather_run_id": weather_run_id,
            "valid_date_24h": valid_date_24h,
            "probabilistic_method": probabilistic_method,
            "fleet_power_24h_mw": round(live_24_mw, 2) if live_available else None,
            "fleet_power_48h_mw": round(live_48_mw, 2) if live_available else None,
            "fleet_power_72h_mw": round(live_72_mw, 2) if live_available else None,
            "fleet_power_24h_p10_mw": round(live_24_p10, 2) if live_available else None,
            "fleet_power_24h_p50_mw": round(live_24_p50, 2) if live_available else None,
            "fleet_power_24h_p90_mw": round(live_24_p90, 2) if live_available else None,
            "fleet_power_48h_p10_mw": round(live_48_p10, 2) if live_available else None,
            "fleet_power_48h_p50_mw": round(live_48_p50, 2) if live_available else None,
            "fleet_power_48h_p90_mw": round(live_48_p90, 2) if live_available else None,
            "fleet_power_72h_p10_mw": round(live_72_p10, 2) if live_available else None,
            "fleet_power_72h_p50_mw": round(live_72_p50, 2) if live_available else None,
            "fleet_power_72h_p90_mw": round(live_72_p90, 2) if live_available else None,
            "fleet_energy_24h_mwh": round(live_24_mw * 24.0, 1) if live_available else None,
            "fleet_energy_72h_mwh": round((live_24_mw + live_48_mw + live_72_mw) * 24.0, 1) if live_available else None,
        },
        "basin_river_network_potential": river_net,
        "untapped_sustainable_mean_power_mw": round(untapped_sust_mw, 1),
        "scenario_comparison": scenario_comparison,
        "plants": plants_out,
        "scientific_references": SCIENTIFIC_METHODOLOGY_REFS,
    }
    with _BASIN_SUMMARY_LOCK:
        _BASIN_SUMMARY_CACHE[cache_key] = (time.monotonic(), result)
    return result


def publish_hydropower_potential_snapshot() -> dict[str, Any]:
    """Compute and persist full basin + per-plant hydropower potential artifacts to output/hydropower-potential/."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    summary = basin_hydropower_summary(include_live_weather=True)
    details = [assess_plant_potential(p["plant_id"], include_live_weather=True) for p in get_plant_catalog()]
    (CACHE_DIR / "basin_hydropower_potential_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (CACHE_DIR / "plants_hydropower_potential_detailed.json").write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary
