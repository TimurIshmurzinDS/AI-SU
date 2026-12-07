"""Official Weather Forecast & WMO/METAR Observation Parser + Adaptive ML Drift/Trend Reconciler.

Parses authoritative official forecasts (ECMWF IFS, NOAA GFS, DWD ICON via Open-Meteo)
and live WMO/ICAO METAR surface observations (aviationweather.gov) for Kazakhstan stations,
compares both level and day-to-day trend (slope) against AI-SU Hybrid Weather Fusion v4.0,
and applies bounded, provenance-audited Kalman/MOS nudging when ML diverges from official
synoptic dynamics.
"""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Official ICAO/WMO synoptic stations in Kazakhstan mapped to approximate coordinates
KZ_METAR_STATIONS: tuple[tuple[str, str, float, float], ...] = (
    ("UAAA", "Almaty", 43.352, 77.041),
    ("UACC", "Astana", 51.022, 71.467),
    ("UAII", "Shymkent", 42.364, 69.479),
    ("UAKK", "Karaganda", 49.671, 73.334),
    ("UASK", "Ust-Kamenogorsk", 50.037, 82.494),
    ("UATG", "Atyrau", 47.122, 51.821),
    ("UATT", "Aktobe", 50.246, 57.207),
    ("UARR", "Uralsk", 51.151, 51.543),
    ("UAOO", "Kyzylorda", 44.707, 65.593),
    ("UASP", "Pavlodar", 52.195, 77.074),
    ("UAKD", "Kokshetau", 53.329, 69.595),
    ("UACP", "Petropavl", 54.775, 69.184),
    ("UADD", "Taraz", 42.854, 71.304),
    ("UATE", "Aktau", 43.860, 51.092),
    ("UAUU", "Kostanay", 53.207, 63.550),
)

OFFICIAL_MODEL_WEIGHTS: dict[str, float] = {
    "ecmwf_ifs025": 0.50,
    "gfs_seamless": 0.30,
    "icon_seamless": 0.20,
}


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def fetch_official_metar_observations(timeout: int = 12) -> dict[str, dict[str, Any]]:
    """Fetch live official WMO/ICAO METAR observations for Kazakhstan airports."""
    ids = ",".join(code for code, _, _, _ in KZ_METAR_STATIONS)
    url = f"https://aviationweather.gov/api/data/metar?ids={urllib.parse.quote(ids)}&format=json"
    req = urllib.request.Request(url, headers={"User-Agent": "AI-SU-Kazakhstan/4.0"})
    out: dict[str, dict[str, Any]] = {}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not isinstance(payload, list):
            return out
        for row in payload:
            icao = str(row.get("icaoId") or "").upper()
            temp = row.get("temp")
            if not icao or temp is None:
                continue
            out[icao] = {
                "icao": icao,
                "lat": float(row.get("lat") or 0.0),
                "lon": float(row.get("lon") or 0.0),
                "temp_c": float(temp),
                "dewp_c": float(row["dewp"]) if row.get("dewp") is not None else None,
                "wspd_ms": round(float(row["wspd"]) * 0.514444, 2) if row.get("wspd") is not None else None,
                "altim_hpa": float(row["altim"]) if row.get("altim") is not None else None,
                "report_time": row.get("reportTime"),
                "raw_metar": row.get("rawOb"),
            }
    except Exception:
        return out
    return out


def fetch_official_nwp_daily(
    lats: list[float],
    lons: list[float],
    *,
    forecast_days: int = 7,
    chunk_size: int = 50,
    timeout: int = 25,
) -> list[dict[str, dict[str, dict[str, float]]]]:
    """Fetch official daily forecasts from ECMWF IFS, NOAA GFS, and DWD ICON via Open-Meteo.

    Returns a list (one dict per input coordinate) mapping:
        model_id -> { "YYYY-MM-DD": {"tavg_c", "tmin_c", "tmax_c", "prcp_mm"} }
    """
    per_point: list[dict[str, dict[str, dict[str, float]]]] = [{} for _ in lats]
    daily_vars = "temperature_2m_mean,temperature_2m_min,temperature_2m_max,precipitation_sum"

    for model_id in OFFICIAL_MODEL_WEIGHTS:
        for start in range(0, len(lats), chunk_size):
            sub_lats = lats[start : start + chunk_size]
            sub_lons = lons[start : start + chunk_size]
            params = {
                "latitude": ",".join(f"{v:.4f}" for v in sub_lats),
                "longitude": ",".join(f"{v:.4f}" for v in sub_lons),
                "daily": daily_vars,
                "models": model_id,
                "forecast_days": str(forecast_days),
                "timezone": "UTC",
            }
            url = f"https://api.open-meteo.com/v1/forecast?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(url, headers={"User-Agent": "AI-SU-Kazakhstan/4.0"})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                items = payload if isinstance(payload, list) else [payload]
                for offset, item in enumerate(items):
                    daily = item.get("daily") or {}
                    dates = daily.get("time") or []
                    tmean = daily.get("temperature_2m_mean") or []
                    tmin = daily.get("temperature_2m_min") or []
                    tmax = daily.get("temperature_2m_max") or []
                    prcp = daily.get("precipitation_sum") or []
                    series: dict[str, dict[str, float]] = {}
                    for idx, day in enumerate(dates):
                        if idx >= len(tmean) or tmean[idx] is None:
                            continue
                        series[str(day)] = {
                            "tavg_c": float(tmean[idx]),
                            "tmin_c": float(tmin[idx]) if idx < len(tmin) and tmin[idx] is not None else float(tmean[idx]) - 3.0,
                            "tmax_c": float(tmax[idx]) if idx < len(tmax) and tmax[idx] is not None else float(tmean[idx]) + 3.0,
                            "prcp_mm": max(0.0, float(prcp[idx])) if idx < len(prcp) and prcp[idx] is not None else 0.0,
                        }
                    if start + offset < len(per_point):
                        per_point[start + offset][model_id] = series
            except Exception:
                continue
    return per_point


def compute_official_consensus(
    official_by_model: dict[str, dict[str, dict[str, float]]],
    day: str,
) -> dict[str, Any] | None:
    """Compute weighted official NWP consensus and inter-model spread for a given date."""
    t_vals: list[tuple[float, float]] = []
    tmin_vals: list[tuple[float, float]] = []
    tmax_vals: list[tuple[float, float]] = []
    prcp_vals: list[tuple[float, float]] = []
    used_models: list[str] = []

    for model_id, weight in OFFICIAL_MODEL_WEIGHTS.items():
        row = (official_by_model.get(model_id) or {}).get(day)
        if not row or row.get("tavg_c") is None:
            continue
        t_vals.append((float(row["tavg_c"]), weight))
        tmin_vals.append((float(row.get("tmin_c", row["tavg_c"])), weight))
        tmax_vals.append((float(row.get("tmax_c", row["tavg_c"])), weight))
        prcp_vals.append((float(row.get("prcp_mm", 0.0)), weight))
        used_models.append(model_id)

    if not t_vals:
        return None

    w_sum = sum(w for _, w in t_vals)
    t_cons = sum(v * w for v, w in t_vals) / w_sum
    tmin_cons = sum(v * w for v, w in tmin_vals) / w_sum
    tmax_cons = sum(v * w for v, w in tmax_vals) / w_sum
    prcp_cons = sum(v * w for v, w in prcp_vals) / w_sum
    raw_temps = [v for v, _ in t_vals]
    spread = max(raw_temps) - min(raw_temps) if len(raw_temps) >= 2 else 1.0

    return {
        "tavg_c": round(t_cons, 2),
        "tmin_c": round(tmin_cons, 2),
        "tmax_c": round(tmax_cons, 2),
        "prcp_mm": round(max(0.0, prcp_cons), 2),
        "spread_c": round(spread, 2),
        "models": used_models,
    }


def reconcile_station_forecast(
    station: dict[str, Any],
    official_by_model: dict[str, dict[str, dict[str, float]]],
    *,
    metar_obs: dict[str, dict[str, Any]] | None = None,
    level_threshold_c: float = 1.5,
    trend_threshold_c: float = 2.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compare ML daily_7d against official NWP consensus (+ METAR) and apply adaptive nudging.

    Returns (updated_station_record, audit_summary).
    """
    rec = json.loads(json.dumps(station))
    daily_7d: list[dict[str, Any]] = rec.get("daily_7d") or []
    if not daily_7d:
        return rec, {"station_id": rec.get("station_id"), "status": "NO_DAILY_SERIES", "days_adjusted": 0}

    # Optional nearest live METAR check (within 60 km) for Day 0 anchor
    nearest_metar: dict[str, Any] | None = None
    if metar_obs and rec.get("latitude") is not None and rec.get("longitude") is not None:
        slat, slon = float(rec["latitude"]), float(rec["longitude"])
        best_dist = 60.0
        for obs in metar_obs.values():
            d_km = _haversine_km(slat, slon, float(obs["lat"]), float(obs["lon"]))
            if d_km < best_dist:
                best_dist = d_km
                nearest_metar = {**obs, "distance_km": round(d_km, 1)}

    raw_ml_temps = [float(d["tavg_c"]) for d in daily_7d]
    official_series: list[dict[str, Any] | None] = [
        compute_official_consensus(official_by_model, str(d.get("date") or "")) for d in daily_7d
    ]

    days_adjusted = 0
    trend_corrections = 0
    max_abs_delta = 0.0
    day_audits: list[dict[str, Any]] = []

    for idx, day_row in enumerate(daily_7d):
        cons = official_series[idx]
        if cons is None:
            continue

        ml_t = raw_ml_temps[idx]
        off_t = float(cons["tavg_c"])
        # Anchor day 0 with live WMO/METAR if station is within 60 km
        if idx == 0 and nearest_metar is not None:
            off_t = 0.6 * off_t + 0.4 * float(nearest_metar["temp_c"])

        level_diff = off_t - ml_t
        abs_level_diff = abs(level_diff)

        # Compute day-to-day slope (trend) comparison
        trend_ml = None
        trend_off = None
        trend_diverges = False
        if idx > 0 and official_series[idx - 1] is not None:
            trend_ml = ml_t - raw_ml_temps[idx - 1]
            trend_off = off_t - float(official_series[idx - 1]["tavg_c"])
            opposite_sign = (trend_ml * trend_off < 0) and (abs(trend_off - trend_ml) >= 1.5)
            large_slope_gap = abs(trend_off - trend_ml) >= trend_threshold_c
            trend_diverges = opposite_sign or large_slope_gap

        spread = float(cons["spread_c"])
        # High official consensus (small spread) => higher confidence in nudging
        consensus_confidence = 1.0 if spread <= 1.5 else (0.70 if spread <= 3.0 else 0.35)

        alpha = 0.0
        status = "ALIGNED"
        if trend_diverges:
            # Stronger adaptive gain when ML trend moves against official synoptic evolution
            base_gain = min(0.75, 0.35 + 0.08 * abs_level_diff)
            alpha = round(base_gain * consensus_confidence, 3)
            status = "TREND_CORRECTED"
            trend_corrections += 1
        elif abs_level_diff > level_threshold_c:
            # Smooth MOS level nudging proportional to excess drift
            excess = abs_level_diff - level_threshold_c
            base_gain = min(0.65, 0.25 + 0.10 * excess)
            alpha = round(base_gain * consensus_confidence, 3)
            status = "LEVEL_NUDGED"

        delta_t = round(alpha * level_diff, 2)
        if abs(delta_t) >= 0.1:
            days_adjusted += 1
            max_abs_delta = max(max_abs_delta, abs(delta_t))
            new_tavg = round(ml_t + delta_t, 2)
            new_tmin = round(min(new_tavg - 0.5, float(day_row["tmin_c"]) + delta_t), 2)
            new_tmax = round(max(new_tavg + 0.5, float(day_row["tmax_c"]) + delta_t), 2)
            day_row["raw_ml_tavg_c"] = round(ml_t, 2)
            day_row["official_consensus_tavg_c"] = round(off_t, 2)
            day_row["nudging_delta_c"] = delta_t
            day_row["tavg_c"] = new_tavg
            day_row["tmin_c"] = new_tmin
            day_row["tmax_c"] = new_tmax

        # Reconcile precipitation if ML completely misses an official rain/snow event (>= 2mm) or false-alarms
        ml_prcp = float(day_row.get("prcp_mm") or 0.0)
        off_prcp = float(cons["prcp_mm"])
        if abs(off_prcp - ml_prcp) >= 2.0:
            p_alpha = 0.45 * consensus_confidence
            day_row["prcp_mm"] = round(max(0.0, ml_prcp + p_alpha * (off_prcp - ml_prcp)), 2)

        day_audits.append({
            "date": day_row.get("date"),
            "status": status,
            "raw_ml_tavg_c": round(ml_t, 2),
            "official_consensus_tavg_c": round(off_t, 2),
            "adjusted_tavg_c": day_row["tavg_c"],
            "delta_c": delta_t,
            "alpha": alpha,
            "official_spread_c": spread,
            "trend_ml_c": round(trend_ml, 2) if trend_ml is not None else None,
            "trend_official_c": round(trend_off, 2) if trend_off is not None else None,
        })

    # Sync top-level +24h / +48h / +72h summary fields with reconciled daily_7d
    by_date = {str(d.get("date")): d for d in daily_7d}
    if str(rec.get("valid_date_24h")) in by_date:
        d24 = by_date[str(rec["valid_date_24h"])]
        rec["tavg_24h_c"] = d24["tavg_c"]
        rec["tmin_24h_c"] = d24["tmin_c"]
        rec["tmax_24h_c"] = d24["tmax_c"]
        rec["prcp_24h_mm"] = d24["prcp_mm"]
    if str(rec.get("valid_date_48h")) in by_date:
        rec["tavg_48h_c"] = by_date[str(rec["valid_date_48h"])]["tavg_c"]
    if str(rec.get("valid_date_72h")) in by_date:
        rec["tavg_72h_c"] = by_date[str(rec["valid_date_72h"])]["tavg_c"]

    overall_status = (
        "TREND_CORRECTED" if trend_corrections > 0 else ("LEVEL_NUDGED" if days_adjusted > 0 else "ALIGNED")
    )
    audit = {
        "station_id": rec.get("station_id"),
        "station_name": rec.get("station_name"),
        "status": overall_status,
        "days_adjusted": days_adjusted,
        "trend_corrections": trend_corrections,
        "max_abs_delta_c": round(max_abs_delta, 2),
        "metar_anchor": nearest_metar["icao"] if nearest_metar else None,
        "reconciled_at": datetime.now(UTC).isoformat(),
        "daily": day_audits,
    }
    rec["official_reconciliation"] = {
        "status": overall_status,
        "days_adjusted": days_adjusted,
        "trend_corrections": trend_corrections,
        "max_abs_delta_c": round(max_abs_delta, 2),
        "metar_anchor": nearest_metar["icao"] if nearest_metar else None,
        "reconciled_at": audit["reconciled_at"],
        "sources": ["ECMWF IFS", "NOAA GFS", "DWD ICON"] + (["WMO/ICAO METAR"] if nearest_metar else []),
    }
    return rec, audit


def reconcile_forecast_store(
    ml_store_dir: Path,
    *,
    level_threshold_c: float = 1.5,
    trend_threshold_c: float = 2.0,
) -> dict[str, Any]:
    """Run live official forecast & METAR parsing and reconcile all stations in ML_STORE_DIR."""
    stations_path = ml_store_dir / "latest_station_forecasts.json"
    quantiles_path = ml_store_dir / "latest_quantile_forecasts.json"
    audit_path = ml_store_dir / "official_reconciliation_audit.json"

    if not stations_path.is_file():
        raise FileNotFoundError(f"Station forecasts file not found: {stations_path}")

    stations = json.loads(stations_path.read_text(encoding="utf-8"))
    quantiles = (
        json.loads(quantiles_path.read_text(encoding="utf-8"))
        if quantiles_path.is_file()
        else {}
    )

    lats = [float(s["latitude"]) for s in stations]
    lons = [float(s["longitude"]) for s in stations]

    metar_obs = fetch_official_metar_observations()
    official_nwp = fetch_official_nwp_daily(lats, lons, forecast_days=7)

    updated_stations: list[dict[str, Any]] = []
    audits: list[dict[str, Any]] = []
    adjusted_station_count = 0
    trend_corrected_stations = 0

    for st, off_map in zip(stations, official_nwp):
        old_24 = float(st.get("tavg_24h_c") or 0.0)
        old_48 = float(st.get("tavg_48h_c") or 0.0)
        old_72 = float(st.get("tavg_72h_c") or 0.0)

        new_st, st_audit = reconcile_station_forecast(
            st,
            off_map,
            metar_obs=metar_obs,
            level_threshold_c=level_threshold_c,
            trend_threshold_c=trend_threshold_c,
        )
        updated_stations.append(new_st)
        audits.append(st_audit)

        if st_audit["days_adjusted"] > 0:
            adjusted_station_count += 1
        if st_audit["trend_corrections"] > 0:
            trend_corrected_stations += 1

        # Shift CQR quantiles consistently with reconciled +24/+48/+72h center
        sid = str(st.get("station_id"))
        if sid in quantiles:
            q = quantiles[sid]
            for h_key, old_v, new_v in (
                ("24h", old_24, float(new_st.get("tavg_24h_c") or old_24)),
                ("48h", old_48, float(new_st.get("tavg_48h_c") or old_48)),
                ("72h", old_72, float(new_st.get("tavg_72h_c") or old_72)),
            ):
                shift = round(new_v - old_v, 2)
                if abs(shift) >= 0.05:
                    for q_col in (f"tavg_{h_key}_q10_c", f"tavg_{h_key}_q50_c", f"tavg_{h_key}_q90_c"):
                        if q_col in q and q[q_col] is not None:
                            q[q_col] = round(float(q[q_col]) + shift, 2)

    stations_path.write_text(json.dumps(updated_stations, ensure_ascii=False, indent=2), encoding="utf-8")
    if quantiles:
        quantiles_path.write_text(json.dumps(quantiles, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "schema": "ai-su-official-weather-reconciliation/v1",
        "reconciled_at": datetime.now(UTC).isoformat(),
        "total_stations": len(updated_stations),
        "stations_adjusted": adjusted_station_count,
        "stations_trend_corrected": trend_corrected_stations,
        "metar_stations_fetched": len(metar_obs),
        "official_models": list(OFFICIAL_MODEL_WEIGHTS.keys()),
        "thresholds": {
            "level_threshold_c": level_threshold_c,
            "trend_threshold_c": trend_threshold_c,
        },
        "station_audits": audits,
    }
    audit_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary
