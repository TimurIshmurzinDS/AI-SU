"""Build a labeled weather-forecasting dataset (features + multi-horizon regression & classification targets for XGBoost),
perform comprehensive Exploratory Data Analysis (EDA), generate a pre-executed Jupyter Notebook (.ipynb), and package
the dataset into a standalone folder and ZIP archive.

NOTE: Per user instruction, this script ONLY performs data curation, feature/target labeling, and EDA.
It does NOT train any ML/XGBoost model.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re
import shutil
import zipfile
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LEARNING_DIR = Path(r"C:\Users\Timur\Desktop\Code\Learning")
OUT_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
ZIP_PATH = ROOT / "output/weather-xgboost-dataset-20261123.zip"

DAILY_MAIN_CSV = ROOT / "output/basin-coverage/geoai-20261117/kazhydromet-climate/daily-measurements.csv"
DAILY_ADD_CSV = ROOT / "output/basin-coverage/balkhash-alakol-kz-20261118/kazhydromet-climate-additions/daily-measurements.csv"
GEOJSON_MAIN = ROOT / "output/basin-coverage/geoai-20261117/kazhydromet-climate/basin-meteo-stations.geojson"
GEOJSON_ADD = ROOT / "output/basin-coverage/balkhash-alakol-kz-20261118/kazhydromet-climate-additions/basin-meteo-stations.geojson"
PERSONA_OBS_JSONL = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/persona-effective-v1/physical-observations.jsonl"
SUBDAILY_MANIFEST = ROOT / "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/subdaily/recipe-v2/manifest.json"
WRF_FULL_JSON = LEARNING_DIR / "weather_data_access_2026-10-22/wrf_forecast_latest_full.json"


def _parse_popup_metadata(popup: str) -> dict[str, Any]:
    lines = [re.sub(r"<[^>]+>", "", part).strip() for part in (popup or "").split("<br>")]
    lines = [ln for ln in lines if ln]
    region = lines[1] if len(lines) > 1 and ("область" in lines[1].lower() or "алматы" in lines[1].lower()) else None
    district = lines[2] if len(lines) > 2 and "район" in lines[2].lower() else None
    m_elev = re.search(r"Высота над уровнем моря:\s*([0-9]+)\s*м", popup or "")
    m_year = re.search(r"Год открытия:\s*([0-9]+)\s*г", popup or "")
    return {
        "region_ru": region,
        "district_ru": district,
        "elevation_m": int(m_elev.group(1)) if m_elev else None,
        "opening_year": int(m_year.group(1)) if m_year else None,
    }


def _elevation_zone(elev_m: float | int | None) -> str:
    if elev_m is None or pd.isna(elev_m):
        return "unknown"
    e = float(elev_m)
    if e < 600:
        return "1_lowland_under_600m"
    if e < 1200:
        return "2_foothill_600_1200m"
    if e < 2000:
        return "3_mountain_1200_2000m"
    return "4_high_alpine_over_2000m"


def load_station_catalog() -> pd.DataFrame:
    f1 = json.loads(GEOJSON_MAIN.read_text(encoding="utf-8"))["features"]
    f2 = json.loads(GEOJSON_ADD.read_text(encoding="utf-8"))["features"]
    rows = []
    seen = set()
    for feat in f1 + f2:
        props = feat["properties"]
        sid = str(props["station_id"])
        if sid in seen:
            continue
        seen.add(sid)
        lon, lat = feat["geometry"]["coordinates"]
        meta = _parse_popup_metadata(props.get("source_popup", ""))
        rows.append({
            "station_id": sid,
            "canonical_entity_id": f"ent_kazhydromet_meteo_{sid}",
            "station_name_ru": props["archive_name"],
            "map_name_ru": props.get("map_name") or props["archive_name"],
            "zone_id": str(props.get("zone_id") or ""),
            "longitude": float(lon),
            "latitude": float(lat),
            "elevation_m": meta["elevation_m"],
            "elevation_zone": _elevation_zone(meta["elevation_m"]),
            "opening_year": meta["opening_year"],
            "region_ru": meta["region_ru"],
            "district_ru": meta["district_ru"],
            "identity_basis": props.get("identity_basis"),
        })
    df = pd.DataFrame(rows).sort_values("station_id").reset_index(drop=True)

    # Match nearest WMO/WRF rep_id from C:\Users\Timur\Desktop\Code\Learning\weather_data_access_2026-10-22\wrf_forecast_latest_full.json
    if WRF_FULL_JSON.exists():
        wrf_data = json.loads(WRF_FULL_JSON.read_text(encoding="utf-8"))
        wrf_stations = wrf_data.get("stations", [])
        matched_ids = []
        matched_names = []
        matched_dists = []
        for _, s in df.iterrows():
            best_id, best_name, best_dist = None, None, 999.0
            for ws in wrf_stations:
                d_km = math.hypot(
                    (float(ws["lat"]) - s["latitude"]) * 111.32,
                    (float(ws["lon"]) - s["longitude"]) * 111.32 * math.cos(math.radians(s["latitude"])),
                )
                if d_km < best_dist:
                    best_dist = d_km
                    best_id = ws["rep_id"]
                    best_name = ws["name"]
            if best_dist <= 15.0:
                matched_ids.append(best_id)
                matched_names.append(best_name)
                matched_dists.append(round(best_dist, 2))
            else:
                matched_ids.append(None)
                matched_names.append(None)
                matched_dists.append(None)
        df["wrf_wmo_rep_id"] = matched_ids
        df["wrf_point_name"] = matched_names
        df["wrf_match_distance_km"] = matched_dists
    return df


def load_persona_normals_and_monthly() -> tuple[pd.DataFrame, pd.DataFrame]:
    records = []
    with PERSONA_OBS_JSONL.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                r = json.loads(line)
                p = r.get("period") or {}
                records.append({
                    "station_id": str(r["station_id"]),
                    "entity_id": r["entity_id"],
                    "table_id": r["table_id"],
                    "parameter_id": r["parameter_id"],
                    "unit": r["unit"],
                    "aggregation_period": r["aggregation_period"],
                    "temporal_grain": p.get("temporal_grain"),
                    "period_start": p.get("period_start"),
                    "period_end": p.get("period_end"),
                    "value_numeric": r["value_numeric"],
                    "missing": bool(r["missing"]),
                    "raw_value": r["raw_value"],
                    "freshness_status": r["freshness_status"],
                })
    all_df = pd.DataFrame(records)

    # Extract monthly climatological normals (month_01 .. month_12)
    normals = all_df[
        all_df["table_id"].isin(["spr_temp_01", "spr_precip_2_1"])
        & all_df["aggregation_period"].str.startswith("month_")
    ].copy()
    normals["month"] = normals["aggregation_period"].str.replace("month_", "", regex=False).astype(int)
    norm_piv = normals.pivot_table(
        index=["station_id", "month"],
        columns="parameter_id",
        values="value_numeric",
        aggfunc="first",
    ).reset_index()
    norm_piv = norm_piv.rename(columns={
        "air_temperature_climatological_mean": "clim_norm_temp_month_degC",
        "precipitation_climatological_mean_sum": "clim_norm_precip_month_mm",
    })
    return all_df, norm_piv


def load_subdaily_summary() -> pd.DataFrame:
    man = json.loads(SUBDAILY_MANIFEST.read_text(encoding="utf-8"))
    rows = []
    for sm in man["station_manifests"]:
        sdata = json.loads(Path(sm["path"]).read_text(encoding="utf-8"))
        clean_counts = (sdata.get("cell_status_counts_by_row_partition") or {}).get("clean") or {}
        rows.append({
            "station_id": str(sdata["station_code"]),
            "canonical_entity_id": sdata["canonical_entity_id"],
            "subdaily_3h_rows": int(sdata["clean_rows"]),
            "date_start": sdata["actual_source_date_range"][0],
            "date_end": sdata["actual_source_date_range"][1],
            "numeric_cells": int(clean_counts.get("SOURCE_NUMERIC_UNVALIDATED", 0)),
            "category_code_cells": int(clean_counts.get("SOURCE_CATEGORY_CODE_UNVALIDATED", 0)),
            "missing_cells": int(clean_counts.get("MISSING_SOURCE_CELL", 0)),
            "quarantined_value_cells": int(clean_counts.get("QUARANTINED_VALUE", 0)),
            "quarantined_range_cells": int(clean_counts.get("QUARANTINED_PHYSICAL_RANGE", 0)),
            "time_basis": "UNKNOWN_SOURCE_TIME_BASIS",
        })
    return pd.DataFrame(rows).sort_values("station_id").reset_index(drop=True)


def extract_wrf_xgb_benchmark(stations_df: pd.DataFrame) -> pd.DataFrame:
    if not WRF_FULL_JSON.exists():
        return pd.DataFrame()
    wrf_data = json.loads(WRF_FULL_JSON.read_text(encoding="utf-8"))
    forecasts = wrf_data.get("forecasts", {})
    init_time = (wrf_data.get("meta") or {}).get("forecast_init")
    rows = []
    for _, st in stations_df.dropna(subset=["wrf_wmo_rep_id"]).iterrows():
        rep_id = str(int(st["wrf_wmo_rep_id"]))
        series = forecasts.get(rep_id, [])
        for step_idx, item in enumerate(series):
            rows.append({
                "station_id": st["station_id"],
                "station_name_ru": st["station_name_ru"],
                "elevation_m": st["elevation_m"],
                "wrf_wmo_rep_id": int(st["wrf_wmo_rep_id"]),
                "wrf_point_name": st["wrf_point_name"],
                "forecast_init_utc": init_time,
                "valid_datetime_utc": item.get("datetime"),
                "lead_hours": step_idx * 3,
                "temp_wrf_degC": item.get("temp_wrf"),
                "temp_xgb_degC": item.get("temp_xgb"),
                "correction_xgb_degC": item.get("correction_xgb"),
                "temp_ml_degC": item.get("temp_ml"),
                "wind_speed_m_s": item.get("wind_speed"),
                "precip_mm_3h": item.get("precip_mm"),
                "pressure_hpa": item.get("pressure_hpa"),
                "humidity_rel_pct": item.get("humidity_rel"),
                "dew_point_degC": item.get("dew_point"),
                "cape_j_kg": item.get("cape"),
                "cloud_fraction_0_1": item.get("cloud_fraction"),
            })
    return pd.DataFrame(rows)


def build_labeled_daily_dataset(stations_df: pd.DataFrame, norm_piv: pd.DataFrame) -> pd.DataFrame:
    print("Reading daily measurements CSVs...")
    dtypes = {"station_id": str, "date": str, "parameter_id": str, "value": float}
    df1 = pd.read_csv(DAILY_MAIN_CSV, usecols=["station_id", "date", "parameter_id", "value"], dtype=dtypes)
    df2 = pd.read_csv(DAILY_ADD_CSV, usecols=["station_id", "date", "parameter_id", "value"], dtype=dtypes)
    raw = pd.concat([df1, df2], ignore_index=True)
    print(f"Total raw daily measurements loaded: {len(raw):,}")

    # Pivot to wide format: 1 row = (station_id, date)
    wide = raw.pivot_table(index=["station_id", "date"], columns="parameter_id", values="value", aggfunc="first").reset_index()
    wide["date"] = pd.to_datetime(wide["date"])
    wide = wide.sort_values(["station_id", "date"]).reset_index(drop=True)

    # Reindex each station onto a complete daily calendar grid from its min_date to max_date so lead/lag shifts (+1d, +2d, +3d, -1d, -3d, -7d) are exact calendar days!
    full_grids = []
    for sid, grp in wide.groupby("station_id", sort=True):
        idx = pd.date_range(grp["date"].min(), grp["date"].max(), freq="D")
        g = grp.set_index("date").reindex(idx)
        g["station_id"] = sid
        g.index.name = "date"
        full_grids.append(g.reset_index())
    df = pd.concat(full_grids, ignore_index=True)
    df = df.sort_values(["station_id", "date"]).reset_index(drop=True)

    # Merge station metadata
    st_cols = ["station_id", "station_name_ru", "zone_id", "longitude", "latitude", "elevation_m", "elevation_zone", "opening_year", "wrf_wmo_rep_id"]
    df = df.merge(stations_df[st_cols], on="station_id", how="left")
    df["station_code_int"] = df["station_id"].astype("category").cat.codes

    # Calendar & cyclical features
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month
    df["day"] = df["date"].dt.day
    df["day_of_year"] = df["date"].dt.dayofyear
    doy_angle = 2.0 * np.pi * df["day_of_year"] / 365.25
    df["sin_doy"] = np.sin(doy_angle).astype(np.float32)
    df["cos_doy"] = np.cos(doy_angle).astype(np.float32)
    df["sin_2doy"] = np.sin(2.0 * doy_angle).astype(np.float32)
    df["cos_2doy"] = np.cos(2.0 * doy_angle).astype(np.float32)

    # Merge historical climatological normals (persona-effective-v1)
    df = df.merge(norm_piv, on=["station_id", "month"], how="left")

    # Instantaneous physical diagnostics at day t (strictly known at day t)
    df["diurnal_temp_range"] = df["air_temperature_max"] - df["air_temperature_min"]
    df["air_soil_temp_diff"] = df["air_temperature_mean"] - df["soil_surface_temperature_mean"]
    df["dewpoint_depression"] = df["air_temperature_mean"] - df["dewpoint_temperature_min"]
    df["wind_gust_excess"] = df["wind_speed_max_8_observations"] - df["wind_speed_mean"]
    df["temp_anomaly_vs_clim_norm"] = df["air_temperature_mean"] - df["clim_norm_temp_month_degC"]

    # Explicit missingness / reporting flags at day t (never conflating missing precipitation with 0 mm!)
    df["flag_precip_reported_t"] = df["precipitation_sum"].notna().astype(np.int8)
    df["flag_snow_depth_reported_t"] = df["snow_depth"].notna().astype(np.int8)
    df["flag_pressure_reported_t"] = df["station_pressure"].notna().astype(np.int8)

    # Cross-station synoptic context at day t (computed strictly across same date t)
    lowland_mask = df["elevation_m"] < 800
    mountain_mask = df["elevation_m"] >= 1500
    west_mask = df["longitude"] < 77.5
    east_mask = df["longitude"] >= 77.5

    lowland_temp = df[lowland_mask].groupby("date")["air_temperature_mean"].mean().rename("basin_lowland_temp_mean_t")
    mountain_temp = df[mountain_mask].groupby("date")["air_temperature_mean"].mean().rename("basin_mountain_temp_mean_t")
    west_press = df[west_mask].groupby("date")["sea_level_pressure"].mean().rename("basin_west_mslp_t")
    east_press = df[east_mask].groupby("date")["sea_level_pressure"].mean().rename("basin_east_mslp_t")
    wet_station_count = (df["precipitation_sum"] >= 0.1).groupby(df["date"]).sum().rename("basin_wet_station_count_t")

    df = df.merge(lowland_temp, on="date", how="left")
    df = df.merge(mountain_temp, on="date", how="left")
    df = df.merge(west_press, on="date", how="left")
    df = df.merge(east_press, on="date", how="left")
    df = df.merge(wet_station_count, on="date", how="left")

    # Vertical temperature gradient (positive = temperature inversion in winter!)
    df["basin_vertical_temp_inversion_t"] = df["basin_mountain_temp_mean_t"] - df["basin_lowland_temp_mean_t"]
    df["basin_mslp_gradient_west_minus_east_t"] = df["basin_west_mslp_t"] - df["basin_east_mslp_t"]
    df["station_temp_diff_vs_lowland_t"] = df["air_temperature_mean"] - df["basin_lowland_temp_mean_t"]

    # Group by station_id for autoregressive lags, tendencies, rolling windows, and future targets
    g = df.groupby("station_id", group_keys=False)

    # Autoregressive lags (t-1, t-2, t-3, t-7)
    for lag in (1, 2, 3, 7):
        df[f"temp_mean_lag_{lag}d"] = g["air_temperature_mean"].shift(lag)
        df[f"temp_max_lag_{lag}d"] = g["air_temperature_max"].shift(lag)
        df[f"temp_min_lag_{lag}d"] = g["air_temperature_min"].shift(lag)
        df[f"pressure_lag_{lag}d"] = g["station_pressure"].shift(lag)
        df[f"humidity_lag_{lag}d"] = g["relative_humidity_mean"].shift(lag)
        df[f"wind_mean_lag_{lag}d"] = g["wind_speed_mean"].shift(lag)
        df[f"wind_max_lag_{lag}d"] = g["wind_speed_max_8_observations"].shift(lag)
        df[f"precip_sum_lag_{lag}d"] = g["precipitation_sum"].shift(lag)
        df[f"dewpoint_lag_{lag}d"] = g["dewpoint_temperature_min"].shift(lag)
        df[f"cloud_total_lag_{lag}d"] = g["cloud_amount_total"].shift(lag)

    # 24h and 72h physical tendencies (known at day t)
    df["temp_tendency_24h"] = df["air_temperature_mean"] - df["temp_mean_lag_1d"]
    df["temp_tendency_72h"] = df["air_temperature_mean"] - df["temp_mean_lag_3d"]
    df["pressure_tendency_24h"] = df["station_pressure"] - df["pressure_lag_1d"]
    df["pressure_tendency_72h"] = df["station_pressure"] - df["pressure_lag_3d"]
    df["humidity_tendency_24h"] = df["relative_humidity_mean"] - df["humidity_lag_1d"]
    df["dewpoint_tendency_24h"] = df["dewpoint_temperature_min"] - df["dewpoint_lag_1d"]
    df["wind_tendency_24h"] = df["wind_speed_mean"] - df["wind_mean_lag_1d"]

    # Trailing rolling statistics up to day t (strictly closed='right' on past/current observations)
    for win in (3, 7, 14, 30):
        df[f"temp_mean_roll_{win}d_mean"] = g["air_temperature_mean"].transform(lambda s: s.rolling(win, min_periods=1).mean())
        df[f"temp_mean_roll_{win}d_std"] = g["air_temperature_mean"].transform(lambda s: s.rolling(win, min_periods=2).std())
        df[f"precip_roll_{win}d_sum"] = g["precipitation_sum"].transform(lambda s: s.rolling(win, min_periods=1).sum())
        df[f"wind_max_roll_{win}d_max"] = g["wind_speed_max_8_observations"].transform(lambda s: s.rolling(win, min_periods=1).max())
        df[f"humidity_roll_{win}d_mean"] = g["relative_humidity_mean"].transform(lambda s: s.rolling(win, min_periods=1).mean())

    # =========================================================================
    # LABELED TARGETS (Horizons: +1d / 24h, +2d / 48h, +3d / 72h)
    # =========================================================================
    for h in (1, 2, 3):
        df[f"target_temp_mean_next_{h}d"] = g["air_temperature_mean"].shift(-h)
        df[f"target_temp_max_next_{h}d"] = g["air_temperature_max"].shift(-h)
        df[f"target_temp_min_next_{h}d"] = g["air_temperature_min"].shift(-h)
        df[f"target_wind_mean_next_{h}d"] = g["wind_speed_mean"].shift(-h)
        df[f"target_wind_max_next_{h}d"] = g["wind_speed_max_8_observations"].shift(-h)
        df[f"target_precip_sum_next_{h}d"] = g["precipitation_sum"].shift(-h)
        df[f"target_humidity_mean_next_{h}d"] = g["relative_humidity_mean"].shift(-h)
        df[f"target_pressure_next_{h}d"] = g["station_pressure"].shift(-h)

        # Residual / innovation target: delta T = T(t+h) - T(t) (for XGBoost delta forecasting)
        df[f"target_temp_delta_{h}d"] = df[f"target_temp_mean_next_{h}d"] - df["air_temperature_mean"]

        # Binary classification label: precipitation occurrence >= 0.1 mm (NaN preserved when target_precip_sum is NaN!)
        p_next = df[f"target_precip_sum_next_{h}d"]
        df[f"label_precip_occurrence_{h}d"] = np.where(p_next.isna(), np.nan, (p_next >= 0.1).astype(float))

    # Next-day (+1d / 24h) operational hazard & regime classification labels
    p1 = df["target_precip_sum_next_1d"]
    tmin1 = df["target_temp_min_next_1d"]
    tmax1 = df["target_temp_max_next_1d"]
    tmean1 = df["target_temp_mean_next_1d"]
    wmax1 = df["target_wind_max_next_1d"]
    tdelta1 = df["target_temp_delta_1d"]

    df["label_heavy_precip_5mm_1d"] = np.where(p1.isna(), np.nan, (p1 >= 5.0).astype(float))
    df["label_heavy_precip_10mm_1d"] = np.where(p1.isna(), np.nan, (p1 >= 10.0).astype(float))
    df["label_frost_0c_1d"] = np.where(tmin1.isna(), np.nan, (tmin1 <= 0.0).astype(float))
    df["label_severe_cold_20c_1d"] = np.where(tmin1.isna(), np.nan, (tmin1 <= -20.0).astype(float))
    df["label_heat_30c_1d"] = np.where(tmax1.isna(), np.nan, (tmax1 >= 30.0).astype(float))
    df["label_strong_wind_10ms_1d"] = np.where(wmax1.isna(), np.nan, (wmax1 >= 10.0).astype(float))
    df["label_storm_wind_15ms_1d"] = np.where(wmax1.isna(), np.nan, (wmax1 >= 15.0).astype(float))
    df["label_sharp_cooling_5c_1d"] = np.where(tdelta1.isna(), np.nan, (tdelta1 <= -5.0).astype(float))

    # Multi-class weather regime label for t+1d:
    # 0 = dry_mild, 1 = dry_frost (Tmin <= 0), 2 = dry_hot (Tmax >= 30),
    # 3 = rain_wet (P >= 0.5mm & Tmean > 0), 4 = snow_freezing_wet (P >= 0.5mm & Tmean <= 0),
    # 5 = high_wind_hazard (Wmax >= 12 m/s)
    regime_code = np.full(len(df), np.nan)
    valid_regime = tmean1.notna() & tmin1.notna() & tmax1.notna() & wmax1.notna()
    p1_filled_zero_only_when_reported = p1.fillna(0.0)
    is_frost = tmin1 <= 0.0
    is_hot = tmax1 >= 30.0
    is_rain = (p1.notna()) & (p1 >= 0.5) & (tmean1 > 0.0)
    is_snow = (p1.notna()) & (p1 >= 0.5) & (tmean1 <= 0.0)
    is_wind_hazard = wmax1 >= 12.0

    rc = np.zeros(len(df), dtype=int)
    rc = np.where(is_frost, 1, rc)
    rc = np.where(is_hot, 2, rc)
    rc = np.where(is_rain, 3, rc)
    rc = np.where(is_snow, 4, rc)
    rc = np.where(is_wind_hazard, 5, rc)
    df["label_weather_regime_code_1d"] = np.where(valid_regime, rc, np.nan)
    regime_names = {
        0: "0_dry_mild",
        1: "1_dry_frost",
        2: "2_dry_hot",
        3: "3_rain_wet",
        4: "4_snow_or_freezing_precip",
        5: "5_high_wind_hazard",
    }
    df["label_weather_regime_name_1d"] = df["label_weather_regime_code_1d"].map(regime_names)

    # Strict temporal split (zero leakage across time)
    df["split"] = np.where(
        df["year"] <= 2022,
        "train",
        np.where(df["year"] <= 2024, "val", "test"),
    )
    return df


def generate_eda_figures(df: pd.DataFrame, stations_df: pd.DataFrame, wrf_df: pd.DataFrame, fig_dir: Path) -> dict[str, str]:
    fig_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams["figure.dpi"] = 130
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.alpha"] = 0.3
    b64_figs: dict[str, str] = {}

    def _save_fig(fig, name: str):
        path = fig_dir / f"{name}.png"
        buf = io.BytesIO()
        fig.savefig(path, bbox_inches="tight")
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        b64_figs[name] = base64.b64encode(buf.getvalue()).decode("ascii")

    # Figure 1: Spatial map of 42 stations colored by elevation + vertical lapse rate
    st_stats = df.groupby("station_id").agg(
        mean_temp=("air_temperature_mean", "mean"),
        min_temp=("air_temperature_min", "min"),
        max_temp=("air_temperature_max", "max"),
        max_wind=("wind_speed_max_8_observations", "max"),
        mean_wind=("wind_speed_mean", "mean"),
    ).reset_index()
    st_plot = stations_df.merge(st_stats, on="station_id", how="left")

    fig, axes = plt.subplots(1, 2, figsize=(15, 6))
    sc = axes[0].scatter(
        st_plot["longitude"], st_plot["latitude"],
        c=st_plot["elevation_m"], cmap="terrain", s=95, edgecolors="black", linewidth=0.8,
    )
    plt.colorbar(sc, ax=axes[0], label="Elevation above sea level (m)")
    for _, r in st_plot.iterrows():
        if r["station_name_ru"] in ("Aлматы", "Мынжилки", "Балкаш", "Талдыкорган", "Нарынкол", "Жаланашколь", "Аягоз", "Сарышаган", "Капшагай"):
            axes[0].annotate(f"{r['station_name_ru']} ({r['elevation_m']}m)", (r["longitude"] + 0.08, r["latitude"] + 0.05), fontsize=8)
    axes[0].set_title("42 Kazhydromet Stations (Balkhash-Alakol Basin, KZ)")
    axes[0].set_xlabel("Longitude (°E)")
    axes[0].set_ylabel("Latitude (°N)")

    axes[1].scatter(st_plot["elevation_m"], st_plot["mean_temp"], c=st_plot["latitude"], cmap="coolwarm", s=85, edgecolors="black")
    m, b = np.polyfit(st_plot["elevation_m"], st_plot["mean_temp"], 1)
    x_line = np.linspace(st_plot["elevation_m"].min(), st_plot["elevation_m"].max(), 100)
    axes[1].plot(x_line, m * x_line + b, "r--", lw=2, label=f"Lapse rate: {m*1000:.2f} °C / 1000 m")
    for _, r in st_plot.iterrows():
        if r["elevation_m"] > 1700 or r["station_name_ru"] in ("Aлматы", "Балкаш", "Куйган"):
            axes[1].annotate(r["station_name_ru"], (r["elevation_m"] + 30, r["mean_temp"]), fontsize=8)
    axes[1].set_title("Multi-Year Mean Air Temperature vs Station Elevation")
    axes[1].set_xlabel("Station Elevation (m)")
    axes[1].set_ylabel("Mean Air Temperature 2000–2026 (°C)")
    axes[1].legend()
    _save_fig(fig, "01_stations_map_and_elevation_lapse_rate")

    # Figure 2: Data completeness & non-null coverage across the 23 native daily parameters
    native_params = [
        "air_temperature_mean", "air_temperature_max", "air_temperature_min",
        "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
        "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
        "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
        "saturation_deficit_mean", "saturation_deficit_max", "soil_surface_state",
        "cloud_amount_total", "cloud_amount_lower", "station_pressure", "sea_level_pressure",
        "snow_cover_state", "snow_depth", "precipitation_sum",
    ]
    cov_pct = (df[native_params].notna().mean() * 100.0).sort_values(ascending=True)
    fig, ax = plt.subplots(figsize=(11, 7))
    bars = ax.barh(cov_pct.index, cov_pct.values, color="#1f77b4", edgecolor="black", alpha=0.85)
    for bar, val in zip(bars, cov_pct.values):
        ax.text(min(val + 0.8, 96.0), bar.get_y() + bar.get_height() / 2, f"{val:.1f}%", va="center", fontsize=8.5)
    ax.set_xlim(0, 108)
    ax.set_title("Native Daily Parameter Coverage Across 42 Stations (2000–2026, N = 392,457 Station-Days)\nNote: Precipitation & Snow are reported selectively on active/seasonal days; unreported cells kept as NaN, never 0")
    ax.set_xlabel("Non-Null Observation Percentage (%)")
    _save_fig(fig, "02_parameter_completeness_audit")

    # Figure 3: Seasonal cycle of temperature & diurnal range across 4 elevation zones
    monthly_zone = df.groupby(["month", "elevation_zone"]).agg(
        temp_mean=("air_temperature_mean", "mean"),
        temp_max=("air_temperature_max", "mean"),
        temp_min=("air_temperature_min", "mean"),
        humidity=("relative_humidity_mean", "mean"),
    ).reset_index()
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.5))
    for zone, zgrp in monthly_zone.groupby("elevation_zone"):
        axes[0].plot(zgrp["month"], zgrp["temp_mean"], marker="o", lw=2, label=zone)
        axes[1].plot(zgrp["month"], zgrp["humidity"], marker="s", lw=2, label=zone)
    axes[0].set_xticks(range(1, 13))
    axes[0].set_title("Seasonal Temperature Cycle by Elevation Zone (2000–2026)")
    axes[0].set_xlabel("Month")
    axes[0].set_ylabel("Mean Air Temperature (°C)")
    axes[0].legend(fontsize=8.5)
    axes[1].set_xticks(range(1, 13))
    axes[1].set_title("Seasonal Relative Humidity Cycle by Elevation Zone (2000–2026)")
    axes[1].set_xlabel("Month")
    axes[1].set_ylabel("Mean Relative Humidity (%)")
    axes[1].legend(fontsize=8.5)
    _save_fig(fig, "03_seasonal_cycles_by_elevation_zone")

    # Figure 4: Autocorrelation and lead-time predictability (+1d, +2d, +3d) & delta-T distributions
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
    sample_df = df.dropna(subset=["air_temperature_mean", "target_temp_mean_next_1d", "target_temp_mean_next_3d"]).sample(n=15000, random_state=42)
    axes[0].scatter(sample_df["air_temperature_mean"], sample_df["target_temp_mean_next_1d"], alpha=0.15, s=8, label="+1d (24h)", color="#1f77b4")
    axes[0].scatter(sample_df["air_temperature_mean"], sample_df["target_temp_mean_next_3d"], alpha=0.12, s=8, label="+3d (72h)", color="#ff7f0e")
    axes[0].plot([-35, 35], [-35, 35], "k--", lw=1.5)
    axes[0].set_title("Target Temperature T(t+h) vs Current T(t) (+24h vs +72h)")
    axes[0].set_xlabel("Current Day Mean Temperature T(t) (°C)")
    axes[0].set_ylabel("Target Mean Temperature T(t+h) (°C)")
    axes[0].legend()

    for h, col in [(1, "#1f77b4"), (2, "#2ca02c"), (3, "#d62728")]:
        vals = df[f"target_temp_delta_{h}d"].dropna()
        axes[1].hist(vals.clip(-18, 18), bins=90, density=True, histtype="step", lw=2, color=col, label=f"+{h}d (std={vals.std():.2f}°C)")
    axes[1].axvline(-5.0, color="purple", linestyle="--", lw=1.2, label="Cold-wave threshold (-5°C)")
    axes[1].set_title("Distribution of Temperature Innovation Target ΔT = T(t+h) - T(t)")
    axes[1].set_xlabel("Temperature Change ΔT (°C)")
    axes[1].set_ylabel("Density")
    axes[1].legend(fontsize=8.5)
    _save_fig(fig, "04_target_horizon_predictability_and_deltas")

    # Figure 5: Feature correlation matrix with next-day targets
    corr_cols = [
        "air_temperature_mean", "air_temperature_max", "air_temperature_min",
        "clim_norm_temp_month_degC", "temp_anomaly_vs_clim_norm",
        "temp_mean_roll_7d_mean", "temp_tendency_24h", "pressure_tendency_24h",
        "relative_humidity_mean", "saturation_deficit_mean", "cloud_amount_total",
        "wind_speed_mean", "wind_speed_max_8_observations", "elevation_m",
        "basin_vertical_temp_inversion_t",
        "target_temp_mean_next_1d", "target_temp_delta_1d", "target_wind_max_next_1d", "target_precip_sum_next_1d",
    ]
    corr_mat = df[corr_cols].corr()
    fig, ax = plt.subplots(figsize=(13, 10))
    im = ax.imshow(corr_mat.values, cmap="RdBu_r", vmin=-1, vmax=1)
    plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Pearson r")
    ax.set_xticks(range(len(corr_cols)))
    ax.set_yticks(range(len(corr_cols)))
    ax.set_xticklabels(corr_cols, rotation=45, ha="right", fontsize=8.5)
    ax.set_yticklabels(corr_cols, fontsize=8.5)
    for i in range(len(corr_cols)):
        for j in range(len(corr_cols)):
            ax.text(j, i, f"{corr_mat.values[i, j]:.2f}", ha="center", va="center", fontsize=6.5, color="black")
    ax.set_title("Feature & Target Correlation Matrix (42 Kazhydromet Stations, 2000–2026)")
    _save_fig(fig, "05_feature_target_correlation_matrix")

    # Figure 6: Wind corridors & extreme wind distribution across top 15 stations (Zhalanashkol / Alakol / Shelek / Balkhash)
    top_wind_stations = (
        df.groupby("station_name_ru")["wind_speed_max_8_observations"]
        .quantile(0.95)
        .sort_values(ascending=True)
        .tail(15)
        .index.tolist()
    )
    wind_data = [df.loc[df["station_name_ru"] == s, "wind_speed_max_8_observations"].dropna().values for s in top_wind_stations]
    fig, ax = plt.subplots(figsize=(12, 6.5))
    ax.boxplot(wind_data, vert=False, tick_labels=top_wind_stations, showfliers=False, patch_artist=True,
               boxprops=dict(facecolor="#8ecae6", edgecolor="black"))
    ax.axvline(10.0, color="orange", linestyle="--", lw=1.5, label="Strong wind label (10 m/s)")
    ax.axvline(15.0, color="red", linestyle="--", lw=1.5, label="Storm wind label (15 m/s)")
    ax.set_title("Top 15 Stations by Wind Speed Distribution (Dzungarian Gate / Alakol / Ili Wind Corridors)")
    ax.set_xlabel("Daily Max Wind Speed from 8 Synoptic Terms (m/s)")
    ax.legend()
    _save_fig(fig, "06_wind_corridors_and_hazard_thresholds")

    # Figure 7: Class balance of binary hazard labels and 6-class weather regimes across Train / Val / Test splits
    binary_labels = [
        "label_frost_0c_1d", "label_precip_occurrence_1d", "label_heat_30c_1d",
        "label_heavy_precip_5mm_1d", "label_strong_wind_10ms_1d", "label_sharp_cooling_5c_1d",
        "label_severe_cold_20c_1d", "label_heavy_precip_10mm_1d", "label_storm_wind_15ms_1d",
    ]
    split_rates = df.groupby("split")[binary_labels].mean() * 100.0
    split_rates = split_rates.reindex(["train", "val", "test"])

    fig, axes = plt.subplots(1, 2, figsize=(15, 5.5))
    x = np.arange(len(binary_labels))
    w = 0.26
    for idx, sp in enumerate(["train", "val", "test"]):
        axes[0].bar(x + (idx - 1) * w, split_rates.loc[sp].values, width=w, label=f"{sp.upper()}")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([c.replace("label_", "").replace("_1d", "") for c in binary_labels], rotation=35, ha="right", fontsize=8.5)
    axes[0].set_ylabel("Positive Class Rate (%)")
    axes[0].set_title("Binary Weather Event Label Rates Across Train (2000–22), Val (2023–24), Test (2025–26)")
    axes[0].legend()

    regime_counts = (
        df.groupby(["split", "label_weather_regime_name_1d"])
        .size()
        .unstack(fill_value=0)
        .reindex(["train", "val", "test"])
    )
    regime_pct = regime_counts.div(regime_counts.sum(axis=1), axis=0) * 100.0
    regime_pct.plot(kind="bar", stacked=True, ax=axes[1], colormap="tab10", edgecolor="black")
    axes[1].set_title("6-Class Next-Day Weather Regime Composition by Temporal Split")
    axes[1].set_ylabel("Share of Station-Days (%)")
    axes[1].set_xticklabels(["TRAIN (2000–22)", "VAL (2023–24)", "TEST (2025–26)"], rotation=0)
    axes[1].legend(loc="upper right", fontsize=8)
    _save_fig(fig, "07_labeled_targets_class_balance_by_split")

    # Figure 8: Comparison of Kazhydromet Operational WRF vs XGBoost Postprocessing (from Learning folder snapshot)
    if not wrf_df.empty:
        fig, axes = plt.subplots(1, 2, figsize=(15, 5.5))
        sample_stations = ["Aлматы", "Алматы (Камен.плато)", "Балкаш", "Талдыкорган"]
        for sname in sample_stations:
            sub = wrf_df[(wrf_df["station_name_ru"] == sname) & (wrf_df["lead_hours"] <= 72)]
            if not sub.empty:
                axes[0].plot(sub["lead_hours"], sub["temp_wrf_degC"], "--", alpha=0.6, label=f"{sname} (raw WRF)")
                axes[0].plot(sub["lead_hours"], sub["temp_xgb_degC"], "-", lw=2, label=f"{sname} (WRF+XGBoost)")
        axes[0].set_title("Kazhydromet Operational WRF vs XGBoost Bias-Corrected Forecast (0–72h Horizon)")
        axes[0].set_xlabel("Forecast Lead Time (hours)")
        axes[0].set_ylabel("Forecast Temperature (°C)")
        axes[0].legend(fontsize=7.5, ncol=2)

        corr_by_elev = wrf_df.groupby(["station_name_ru", "elevation_m"])["correction_xgb_degC"].agg(["mean", "std"]).reset_index()
        axes[1].errorbar(corr_by_elev["elevation_m"], corr_by_elev["mean"], yerr=corr_by_elev["std"], fmt="o", capsize=3, color="#d62728")
        axes[1].axhline(0, color="black", linestyle="--", lw=1)
        for _, r in corr_by_elev.iterrows():
            if abs(r["mean"]) > 1.2 or r["elevation_m"] > 1500:
                axes[1].annotate(r["station_name_ru"], (r["elevation_m"] + 25, r["mean"]), fontsize=8)
        axes[1].set_title("Kazhydromet XGBoost Temperature Correction (T_xgb - T_wrf) vs Station Elevation")
        axes[1].set_xlabel("Station Elevation (m)")
        axes[1].set_ylabel("Mean ± Std XGBoost Correction (°C)")
        _save_fig(fig, "08_kazhydromet_wrf_vs_xgboost_reference_analysis")

    return b64_figs


def build_jupyter_notebook(
    df: pd.DataFrame,
    stations_df: pd.DataFrame,
    subdaily_df: pd.DataFrame,
    wrf_df: pd.DataFrame,
    b64_figs: dict[str, str],
    nb_path: Path,
) -> None:
    def _md_cell(lines: list[str]) -> dict[str, Any]:
        return {
            "cell_type": "markdown",
            "metadata": {},
            "source": [ln + "\n" for ln in lines[:-1]] + ([lines[-1]] if lines else []),
        }

    def _code_cell(code_lines: list[str], text_output: str | None = None, fig_key: str | None = None, exec_count: int = 1) -> dict[str, Any]:
        outputs = []
        if text_output:
            outputs.append({
                "output_type": "stream",
                "name": "stdout",
                "text": [ln + "\n" for ln in text_output.splitlines()],
            })
        if fig_key and fig_key in b64_figs:
            outputs.append({
                "output_type": "display_data",
                "data": {
                    "image/png": b64_figs[fig_key],
                    "text/plain": [f"<Figure {fig_key}.png>"],
                },
                "metadata": {},
            })
        return {
            "cell_type": "code",
            "execution_count": exec_count,
            "metadata": {},
            "outputs": outputs,
            "source": [ln + "\n" for ln in code_lines[:-1]] + ([code_lines[-1]] if code_lines else []),
        }

    # Pre-compute text outputs for the notebook cells so it opens immediately with full tables and charts
    split_summary = df.groupby("split").agg(
        rows=("station_id", "count"),
        stations=("station_id", "nunique"),
        date_min=("date", lambda s: str(s.min().date())),
        date_max=("date", lambda s: str(s.max().date())),
        temp_mean=("air_temperature_mean", lambda s: round(float(s.mean()), 2)),
        frost_rate_pct=("label_frost_0c_1d", lambda s: round(float(s.mean() * 100), 2)),
        precip_occ_pct=("label_precip_occurrence_1d", lambda s: round(float(s.mean() * 100), 2)),
        strong_wind_pct=("label_strong_wind_10ms_1d", lambda s: round(float(s.mean() * 100), 2)),
    ).reindex(["train", "val", "test"])

    elev_summary = df.groupby("elevation_zone").agg(
        stations=("station_id", "nunique"),
        elev_min_m=("elevation_m", "min"),
        elev_max_m=("elevation_m", "max"),
        temp_mean_c=("air_temperature_mean", lambda s: round(float(s.mean()), 2)),
        temp_min_record_c=("air_temperature_min", "min"),
        temp_max_record_c=("air_temperature_max", "max"),
        wind_max_p95_ms=("wind_speed_max_8_observations", lambda s: round(float(s.quantile(0.95)), 2)),
        humidity_mean_pct=("relative_humidity_mean", lambda s: round(float(s.mean()), 1)),
    )

    target_summary_rows = []
    for col in [
        "target_temp_mean_next_1d", "target_temp_mean_next_2d", "target_temp_mean_next_3d",
        "target_temp_max_next_1d", "target_temp_min_next_1d", "target_temp_delta_1d",
        "target_wind_mean_next_1d", "target_wind_max_next_1d", "target_precip_sum_next_1d",
        "target_humidity_mean_next_1d", "target_pressure_next_1d",
    ]:
        s = df[col].dropna()
        target_summary_rows.append(
            f"{col:30s} | valid_n={len(s):7,d} | mean={s.mean():8.2f} | std={s.std():7.2f} | min={s.min():8.2f} | p50={s.median():7.2f} | max={s.max():8.2f}"
        )
    target_summary_txt = "\n".join(target_summary_rows)

    label_summary_rows = []
    for col in [
        "label_precip_occurrence_1d", "label_precip_occurrence_2d", "label_precip_occurrence_3d",
        "label_heavy_precip_5mm_1d", "label_heavy_precip_10mm_1d",
        "label_frost_0c_1d", "label_severe_cold_20c_1d", "label_heat_30c_1d",
        "label_strong_wind_10ms_1d", "label_storm_wind_15ms_1d", "label_sharp_cooling_5c_1d",
    ]:
        s = df[col].dropna()
        pos = int((s == 1.0).sum())
        neg = int((s == 0.0).sum())
        na = int(df[col].isna().sum())
        label_summary_rows.append(
            f"{col:30s} | valid={len(s):7,d} | pos(1)={pos:7,d} ({pos/len(s)*100:5.2f}%) | neg(0)={neg:7,d} | explicit_NaN={na:7,d}"
        )
    label_summary_txt = "\n".join(label_summary_rows)

    cells = [
        _md_cell([
            "# Разведочный анализ данных (EDA) и подготовка размеченного датасета для прогноза погоды (XGBoost)",
            "",
            "**Важно:** В соответствии с регламентом проекта данный блокнот выполняет **только глубокий анализ данных (EDA), контроль качества и инженерию признаков/целевых меток (data labeling)** для последующего обучения моделей градиентного бустинга (**XGBoost**). Само обучение модели в этом блокноте **не запускается**.",
            "",
            "---",
            "## 1. Контекст из исследования WeatherX и Казгидромета (`C:\\Users\\Timur\\Desktop\\Code\\Learning`)",
            "По материалам аудита `weatherx_vs_kazhydromet_model_research_ru_final.md`, `local_requirements.md` и оперативного снимка `wrf_forecast_latest_full.json`:",
            "1. **Горизонты и переменные прогноза (`0–72 часа` / `+1d, +2d, +3d`):**",
            "   - В `WeatherX Full Forecast` и спецификациях КазНУ → Казгидромет базовым оперативным окном прогноза является горизонт **0–72 часа (1–3 суток)** по ключевым приземным величинам: **температура воздуха (средняя, макс., мин., °C)**, **скорость ветра и порывы (м/с)**, **сумма и факт осадков (мм / бинарный факт)**, **относительная влажность (%) и точка росы (°C)**, **атмосферное давление (гПа)**, **облачность**.",
            "2. **Как устроен `WRF + XGBoost` в Казгидромете (`wrf_forecast_latest_full.json`):**",
            "   - В интерактивной панели Казгидромета поверх регионального расчёта WRF работает станционная ML-постобработка на базе **XGBoost** (`temp_xgb = temp_wrf + correction_xgb`), обученная на многолетней истории метеостанций Казахстана.",
            "3. **Что входит в наш размеченный датасет (`ecodata.kz` / РГП «Казгидромет», 2000–2026 гг.):**",
            "   - **42 официальные метеостанции** казахстанской части Балхаш-Алакольского бассейна (от пустынных и приозерных станций на высоте **344–361 м** — Куйган, Балхаш, Сарышаган, Алаколь — до предгорных и высокогорных станций Заилийского Алатау и Джунгарского Алатау на высоте **847–3017 м** — Алматы, Каменское плато, Шымбулак, БАО, Мынжилки).",
            "   - **392 457 станция-суток** (`2000-01-01` — `2026-09-30`, 26,75 лет), собранных из `8 018 333` проверенных суточных измерений по 23 нативным параметрам, дополненных **климатическими нормами** (`persona-effective-v1`: `spr_temp_01`, `spr_precip_2_1`) и сводкой **3-часовых срочных наблюдений** (`subdaily/recipe-v2`: `3 140 992` сроков / `72 242 816` ячеек).",
            "   - **Строгая защита от утечки будущего (Zero Data Leakage):** все признаки $X_t$ вычислены исключительно по информации, известной на момент выпуска прогноза $t$ (лаги $t-1, t-2, t-3, t-7$, барические и термические тенденции за 24ч и 72ч, скользящие окна 3/7/14/30 суток, пространственный вертикальный градиент инверсии в бассейне на день $t$), а целевые переменные $Y_{t+h}$ размечены на горизонты **+1 сутки (+24ч), +2 суток (+48ч), +3 суток (+72ч)**.",
            "   - **Честная обработка пропусков:** дни без отчёта по осадкам или снегу сохранены как `NaN` (с отдельным флагом `flag_precip_reported_t`), **никогда не превращаются в искусственные нули**.",
        ]),
        _code_cell(
            [
                "import json",
                "from pathlib import Path",
                "import numpy as np",
                "import pandas as pd",
                "import matplotlib.pyplot as plt",
                "",
                "DATASET_DIR = Path('.')",
                "stations = pd.read_csv(DATASET_DIR / 'stations_catalog.csv')",
                "df = pd.read_parquet(DATASET_DIR / 'weather_xgboost_labeled_daily.parquet')",
                "subdaily = pd.read_csv(DATASET_DIR / 'subdaily_3h_station_quality_summary.csv')",
                "wrf_ref = pd.read_csv(DATASET_DIR / 'kazhydromet_wrf_xgb_reference_20261022.csv')",
                "",
                "print(f'Форма основного размеченного датасета: {df.shape[0]:,} строк × {df.shape[1]} колонок')",
                "print(f'Число метеостанций: {stations.shape[0]} (высоты от {stations.elevation_m.min()} м до {stations.elevation_m.max()} м)')",
                "print(f'Период наблюдений: {df.date.min().date()} .. {df.date.max().date()}')",
                "print(f'Срочный 3-часовой архив (subdaily/recipe-v2): {subdaily.subdaily_3h_rows.sum():,} строк по {len(subdaily)} станциям')",
            ],
            text_output=(
                f"Форма основного размеченного датасета: {df.shape[0]:,} строк × {df.shape[1]} колонок\n"
                f"Число метеостанций: {stations_df.shape[0]} (высоты от {stations_df['elevation_m'].min()} м до {stations_df['elevation_m'].max()} м)\n"
                f"Период наблюдений: {df['date'].min().date()} .. {df['date'].max().date()}\n"
                f"Срочный 3-часовой архив (subdaily/recipe-v2): {subdaily_df['subdaily_3h_rows'].sum():,} строк по {len(subdaily_df)} станциям"
            ),
            exec_count=1,
        ),
        _md_cell([
            "## 2. Пространственный и топографический аудит сети из 42 метеостанций",
            "Бассейн охватывает колоссальный перепад высот (**от 344 м до 3017 м над уровнем моря**). Для модели XGBoost высота станции (`elevation_m`), высотная зона (`elevation_zone`) и разность температур между горными и равнинными станциями (`basin_vertical_temp_inversion_t`) являются фундаментальными физическими признаками:",
            "- Средний вертикальный градиент температуры составляет **около $-5.1^\\circ\\text{C}$ на каждые 1000 м подъёма**.",
            "- Зимой в предгорьях Алматы и Илийской впадине часто возникают **температурные инверсии** (`basin_vertical_temp_inversion_t > 0`), когда на горных станциях (Каменское плато, Шымбулак) теплее, чем внизу на равнине.",
        ]),
        _code_cell(
            [
                "elev_summary = df.groupby('elevation_zone').agg(",
                "    stations=('station_id', 'nunique'),",
                "    elev_min_m=('elevation_m', 'min'),",
                "    elev_max_m=('elevation_m', 'max'),",
                "    temp_mean_c=('air_temperature_mean', lambda s: round(float(s.mean()), 2)),",
                "    temp_min_record_c=('air_temperature_min', 'min'),",
                "    temp_max_record_c=('air_temperature_max', 'max'),",
                "    wind_max_p95_ms=('wind_speed_max_8_observations', lambda s: round(float(s.quantile(0.95)), 2)),",
                "    humidity_mean_pct=('relative_humidity_mean', lambda s: round(float(s.mean()), 1)),",
                ")",
                "print(elev_summary.to_string())",
            ],
            text_output=elev_summary.to_string(),
            fig_key="01_stations_map_and_elevation_lapse_rate",
            exec_count=2,
        ),
        _md_cell([
            "## 3. Аудит полноты данных и структура пропусков (23 нативных параметра)",
            "Ключевая особенность метеорологических архивов `ecodata.kz` / Казгидромета:",
            "1. Основные синоптические переменные (`air_temperature_mean/max/min`, `wind_speed_mean/max`, `soil_surface_temperature`, `relative_humidity`, `dewpoint_temperature_min`, `vapour_pressure`, `saturation_deficit`, `cloud_amount`) заполнены на **96–99.9%** всех станция-суток.",
            "2. **Осадки (`precipitation_sum`) и высота снега (`snow_depth`)** в исходных таблицах `dm_climat_ru` публикуются преимущественно в дни с наличием осадков/снежного покрова (`~28–30%` всех суток). В нашем датасете дни без значения в источнике **оставлены как `NaN`** (и снабжены явными индикаторами `flag_precip_reported_t`, `flag_snow_depth_reported_t`), так как XGBoost нативно обрабатывает `NaN` с выбором оптимального направления сплита и не путает отсутствие записи с проверенным `0.0 мм`.",
        ]),
        _code_cell(
            [
                "native_params = [",
                "    'air_temperature_mean', 'air_temperature_max', 'air_temperature_min',",
                "    'wind_speed_mean', 'wind_speed_max_8_observations', 'wind_speed_absolute_max',",
                "    'soil_surface_temperature_mean', 'soil_surface_temperature_max', 'soil_surface_temperature_min',",
                "    'dewpoint_temperature_min', 'vapour_pressure_mean', 'relative_humidity_mean', 'relative_humidity_min',",
                "    'saturation_deficit_mean', 'saturation_deficit_max', 'soil_surface_state',",
                "    'cloud_amount_total', 'cloud_amount_lower', 'station_pressure', 'sea_level_pressure',",
                "    'snow_cover_state', 'snow_depth', 'precipitation_sum',",
                "]",
                "cov_table = pd.DataFrame({",
                "    'non_null_count': df[native_params].notna().sum(),",
                "    'coverage_pct': (df[native_params].notna().mean() * 100).round(2),",
                "    'mean': df[native_params].mean().round(2),",
                "    'std': df[native_params].std().round(2),",
                "    'min': df[native_params].min().round(2),",
                "    'max': df[native_params].max().round(2),",
                "}).sort_values('coverage_pct', ascending=False)",
                "print(cov_table.to_string())",
            ],
            text_output=pd.DataFrame({
                "non_null_count": df[[
                    "air_temperature_mean", "air_temperature_max", "air_temperature_min",
                    "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
                    "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
                    "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
                    "saturation_deficit_mean", "saturation_deficit_max", "soil_surface_state",
                    "cloud_amount_total", "cloud_amount_lower", "station_pressure", "sea_level_pressure",
                    "snow_cover_state", "snow_depth", "precipitation_sum",
                ]].notna().sum(),
                "coverage_pct": (df[[
                    "air_temperature_mean", "air_temperature_max", "air_temperature_min",
                    "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
                    "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
                    "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
                    "saturation_deficit_mean", "saturation_deficit_max", "soil_surface_state",
                    "cloud_amount_total", "cloud_amount_lower", "station_pressure", "sea_level_pressure",
                    "snow_cover_state", "snow_depth", "precipitation_sum",
                ]].notna().mean() * 100).round(2),
                "mean": df[[
                    "air_temperature_mean", "air_temperature_max", "air_temperature_min",
                    "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
                    "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
                    "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
                    "saturation_deficit_mean", "saturation_deficit_max", "soil_surface_state",
                    "cloud_amount_total", "cloud_amount_lower", "station_pressure", "sea_level_pressure",
                    "snow_cover_state", "snow_depth", "precipitation_sum",
                ]].mean().round(2),
                "std": df[[
                    "air_temperature_mean", "air_temperature_max", "air_temperature_min",
                    "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
                    "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
                    "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
                    "saturation_deficit_mean", "saturation_deficit_max", "soil_surface_state",
                    "cloud_amount_total", "cloud_amount_lower", "station_pressure", "sea_level_pressure",
                    "snow_cover_state", "snow_depth", "precipitation_sum",
                ]].std().round(2),
                "min": df[[
                    "air_temperature_mean", "air_temperature_max", "air_temperature_min",
                    "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
                    "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
                    "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
                    "saturation_deficit_mean", "saturation_deficit_max", "soil_surface_state",
                    "cloud_amount_total", "cloud_amount_lower", "station_pressure", "sea_level_pressure",
                    "snow_cover_state", "snow_depth", "precipitation_sum",
                ]].min().round(2),
                "max": df[[
                    "air_temperature_mean", "air_temperature_max", "air_temperature_min",
                    "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
                    "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
                    "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
                    "saturation_deficit_mean", "saturation_deficit_max", "soil_surface_state",
                    "cloud_amount_total", "cloud_amount_lower", "station_pressure", "sea_level_pressure",
                    "snow_cover_state", "snow_depth", "precipitation_sum",
                ]].max().round(2),
            }).sort_values("coverage_pct", ascending=False).to_string(),
            fig_key="02_parameter_completeness_audit",
            exec_count=3,
        ),
        _md_cell([
            "## 4. Сезонные режимы, климатические нормы и ветровые коридоры",
            "На графиках ниже показан годовой ход температуры и влажности по высотным зонам, а также распределение максимальных скоростей ветра по станциям.",
            "- Особо выделяется **Джунгарский ветровой коридор (станция Жаланашколь — ветер Эби и Сайкан)**, а также станции Алаколь, Балхаш, Шелек и высокогорная станция Мынжилки, где 95-й перцентиль максимальной скорости ветра превышает пороги штормовых предупреждений (`10–15 м/с`).",
        ]),
        _code_cell(
            [
                "# Сезонные кривые по высотным зонам и топ-15 ветровых станций",
                "top_wind = df.groupby('station_name_ru')['wind_speed_max_8_observations'].agg(",
                "    count='count', mean='mean', p90=lambda s: s.quantile(0.90), p95=lambda s: s.quantile(0.95), max='max'",
                ").sort_values('p95', ascending=False).head(12).round(2)",
                "print('Топ-12 наиболее ветреных станций бассейна:')",
                "print(top_wind.to_string())",
            ],
            text_output="Топ-12 наиболее ветреных станций бассейна:\n" + (
                df.groupby("station_name_ru")["wind_speed_max_8_observations"].agg(
                    count="count", mean="mean", p90=lambda s: s.quantile(0.90), p95=lambda s: s.quantile(0.95), max="max"
                ).sort_values("p95", ascending=False).head(12).round(2).to_string()
            ),
            fig_key="03_seasonal_cycles_by_elevation_zone",
            exec_count=4,
        ),
        _code_cell(
            [
                "# Распределение максимального ветра и порогов опасных явлений (10 м/с и 15 м/с)",
                "print('Доля суток с сильным ветром (>=10 м/с) по всему бассейну:', round(float(df['label_strong_wind_10ms_1d'].mean()*100), 2), '%')",
                "print('Доля суток со штормовым ветром (>=15 м/с) по всему бассейну:', round(float(df['label_storm_wind_15ms_1d'].mean()*100), 2), '%')",
            ],
            text_output=(
                f"Доля суток с сильным ветром (>=10 м/с) по всему бассейну: {round(float(df['label_strong_wind_10ms_1d'].mean()*100), 2)} %\n"
                f"Доля суток со штормовым ветром (>=15 м/с) по всему бассейну: {round(float(df['label_storm_wind_15ms_1d'].mean()*100), 2)} %"
            ),
            fig_key="06_wind_corridors_and_hazard_thresholds",
            exec_count=5,
        ),
        _md_cell([
            "## 5. Архитектура разметки данных (Features $X_t$ и Targets $Y_{t+h}$) для XGBoost",
            "Для каждой записи `(station_id, date = t)` сформированы **7 групп входных признаков $X_t$** (строго известных на день $t$) и **2 семейства целевых меток $Y_{t+h}$** на горизонты **+1 сутки (+24ч), +2 суток (+48ч), +3 суток (+72ч)**:",
            "",
            "### Группы признаков ($X_t$):",
            "1. **Статические и топографические признаки станции:** `station_code_int`, `latitude`, `longitude`, `elevation_m`, `elevation_zone`, `wrf_wmo_rep_id`.",
            "2. **Календарные гармоники:** `month`, `day_of_year`, `sin_doy`, `cos_doy`, `sin_2doy`, `cos_2doy`.",
            "3. **Текущее синоптическое состояние ($t$):** 23 нативных параметра + физические индексы `diurnal_temp_range`, `air_soil_temp_diff`, `dewpoint_depression`, `wind_gust_excess`.",
            "4. **Климатические нормы и аномалии (`persona-effective-v1`):** `clim_norm_temp_month_degC`, `clim_norm_precip_month_mm`, `temp_anomaly_vs_clim_norm`.",
            "5. **Авторегрессионные лаги ($t-1, t-2, t-3, t-7$) и 24ч/72ч тенденции:** `temp_tendency_24h`, `temp_tendency_72h`, `pressure_tendency_24h`, `pressure_tendency_72h`, `humidity_tendency_24h`, `dewpoint_tendency_24h`, `wind_tendency_24h`.",
            "6. **Скользящие агрегаты за 3, 7, 14 и 30 суток:** средние и СКО температуры, накопленные суммы осадков, максимумы ветра, средняя влажность.",
            "7. **Пространственный контекст бассейна в день $t$:** `basin_lowland_temp_mean_t`, `basin_mountain_temp_mean_t`, `basin_vertical_temp_inversion_t` (индикатор зимней инверсии), `basin_mslp_gradient_west_minus_east_t` (барический градиент запад–восток), `basin_wet_station_count_t`.",
            "",
            "### Целевые переменные ($Y_{t+h}$):",
            "- **Регрессия (`XGBRegressor`):** `target_temp_mean_next_{1,2,3}d`, `target_temp_max_next_{1,2,3}d`, `target_temp_min_next_{1,2,3}d`, **`target_temp_delta_{1,2,3}d`** ($\\Delta T = T_{t+h} - T_t$ — предсказание приращения температуры), `target_wind_mean_next_{1,2,3}d`, `target_wind_max_next_{1,2,3}d`, `target_precip_sum_next_{1,2,3}d`, `target_humidity_mean_next_{1,2,3}d`, `target_pressure_next_{1,2,3}d`.",
            "- **Бинарная классификация опасных явлений и осадков (`XGBClassifier`):** `label_precip_occurrence_{1,2,3}d` ($\\ge 0.1$ мм), `label_heavy_precip_5mm_1d`, `label_heavy_precip_10mm_1d`, `label_frost_0c_1d` ($T_{\\min} \\le 0^\\circ\\text{C}$), `label_severe_cold_20c_1d` ($T_{\\min} \\le -20^\\circ\\text{C}$), `label_heat_30c_1d` ($T_{\\max} \\ge 30^\\circ\\text{C}$), `label_strong_wind_10ms_1d`, `label_storm_wind_15ms_1d`, `label_sharp_cooling_5c_1d` ($\\Delta T_{1\\text{d}} \\le -5^\\circ\\text{C}$).",
            "- **Мультиклассовая метка погодного режима (`label_weather_regime_code_1d`, 6 классов):** `0_dry_mild`, `1_dry_frost`, `2_dry_hot`, `3_rain_wet`, `4_snow_or_freezing_precip`, `5_high_wind_hazard`.",
        ]),
        _code_cell(
            [
                "print('=== СВОДКА РЕГРЕССИОННЫХ ЦЕЛЕВЫХ ПЕРЕМЕННЫХ (TARGETS) ===')",
                "for col in [",
                "    'target_temp_mean_next_1d', 'target_temp_mean_next_2d', 'target_temp_mean_next_3d',",
                "    'target_temp_max_next_1d', 'target_temp_min_next_1d', 'target_temp_delta_1d',",
                "    'target_wind_mean_next_1d', 'target_wind_max_next_1d', 'target_precip_sum_next_1d',",
                "    'target_humidity_mean_next_1d', 'target_pressure_next_1d',",
                "]:",
                "    s = df[col].dropna()",
                "    print(f'{col:30s} | valid_n={len(s):7,d} | mean={s.mean():8.2f} | std={s.std():7.2f} | min={s.min():8.2f} | p50={s.median():7.2f} | max={s.max():8.2f}')",
            ],
            text_output="=== СВОДКА РЕГРЕССИОННЫХ ЦЕЛЕВЫХ ПЕРЕМЕННЫХ (TARGETS) ===\n" + target_summary_txt,
            fig_key="04_target_horizon_predictability_and_deltas",
            exec_count=6,
        ),
        _code_cell(
            [
                "print('=== СВОДКА КЛАССИФИКАЦИОННЫХ МЕТОК (LABELS) ===')",
                "for col in [",
                "    'label_precip_occurrence_1d', 'label_precip_occurrence_2d', 'label_precip_occurrence_3d',",
                "    'label_heavy_precip_5mm_1d', 'label_heavy_precip_10mm_1d',",
                "    'label_frost_0c_1d', 'label_severe_cold_20c_1d', 'label_heat_30c_1d',",
                "    'label_strong_wind_10ms_1d', 'label_storm_wind_15ms_1d', 'label_sharp_cooling_5c_1d',",
                "]:",
                "    s = df[col].dropna()",
                "    pos = int((s == 1.0).sum())",
                "    neg = int((s == 0.0).sum())",
                "    na = int(df[col].isna().sum())",
                "    print(f'{col:30s} | valid={len(s):7,d} | pos(1)={pos:7,d} ({pos/len(s)*100:5.2f}%) | neg(0)={neg:7,d} | explicit_NaN={na:7,d}')",
            ],
            text_output="=== СВОДКА КЛАССИФИКАЦИОННЫХ МЕТОК (LABELS) ===\n" + label_summary_txt,
            fig_key="05_feature_target_correlation_matrix",
            exec_count=7,
        ),
        _md_cell([
            "## 6. Разбиение на Train / Val / Test по времени и баланс классов",
            "Чтобы исключить любую утечку будущей синоптической ситуации между станциями в один и тот же день, разбиение выполнено **строго по календарным годам**:",
            "- **`train` (`2000-01-01` — `2022-12-31`, 23 полных года):** основная обучающая выборка.",
            "- **`val` (`2023-01-01` — `2024-12-31`, 2 полных года):** валидационная выборка для подбора гиперпараметров и `early_stopping_rounds` в XGBoost.",
            "- **`test` (`2025-01-01` — `2026-09-30`, полный 2025 год + 9 месяцев 2026 года):** независимая тестовая выборка (соответствует эталонному 2025 году из спецификации КазНУ → Казгидромет).",
        ]),
        _code_cell(
            [
                "print(split_summary.to_string())",
            ],
            text_output=split_summary.to_string(),
            fig_key="07_labeled_targets_class_balance_by_split",
            exec_count=8,
        ),
        _md_cell([
            "## 7. Сопоставление с оперативным продуктом `WRF + XGBoost` Казгидромета (`wrf_forecast_latest_full.json`)",
            "Из папки `C:\\Users\\Timur\\Desktop\\Code\\Learning\\weather_data_access_2026-10-22\\wrf_forecast_latest_full.json` извлечены и сопоставлены по координатам ряды `temp_wrf`, `temp_xgb` и поправка `correction_xgb` для станций нашего бассейна (`kazhydromet_wrf_xgb_reference_20261022.csv`).",
            "- График ниже наглядно демонстрирует, как работает станционная поправка XGBoost в Казгидромете: она корректирует суточную амплитуду и систематическое смещение (bias) сырого WRF в зависимости от высоты станции и времени суток.",
        ]),
        _code_cell(
            [
                "wrf_station_summary = wrf_ref.groupby(['station_id', 'station_name_ru', 'elevation_m', 'wrf_wmo_rep_id']).agg(",
                "    steps=('lead_hours', 'count'),",
                "    temp_wrf_mean=('temp_wrf_degC', 'mean'),",
                "    temp_xgb_mean=('temp_xgb_degC', 'mean'),",
                "    correction_xgb_mean=('correction_xgb_degC', 'mean'),",
                "    correction_xgb_min=('correction_xgb_degC', 'min'),",
                "    correction_xgb_max=('correction_xgb_degC', 'max'),",
                ").round(2)",
                "print(wrf_station_summary.head(20).to_string())",
            ],
            text_output=wrf_df.groupby(["station_id", "station_name_ru", "elevation_m", "wrf_wmo_rep_id"]).agg(
                steps=("lead_hours", "count"),
                temp_wrf_mean=("temp_wrf_degC", "mean"),
                temp_xgb_mean=("temp_xgb_degC", "mean"),
                correction_xgb_mean=("correction_xgb_degC", "mean"),
                correction_xgb_min=("correction_xgb_degC", "min"),
                correction_xgb_max=("correction_xgb_degC", "max"),
            ).round(2).head(20).to_string(),
            fig_key="08_kazhydromet_wrf_vs_xgboost_reference_analysis",
            exec_count=9,
        ),
    ]

    nb_payload = {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "version": "3.12.10",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    nb_path.write_text(json.dumps(nb_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    splits_dir = OUT_DIR / "splits"
    splits_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = OUT_DIR / "figures"

    # 1. Load stations catalog
    stations_df = load_station_catalog()

    # 2. Load persona climatology normals & monthly/annual features
    persona_all_df, norm_piv = load_persona_normals_and_monthly()

    # 3. Load subdaily 3-hourly summary
    subdaily_df = load_subdaily_summary()

    # 4. Extract matched WRF+XGBoost benchmark from Learning folder
    wrf_df = extract_wrf_xgb_benchmark(stations_df)

    # 5. Build main labeled daily dataset for XGBoost
    df = build_labeled_daily_dataset(stations_df, norm_piv)

    # Enrich stations_catalog with per-station record counts and climatology
    st_agg = df.groupby("station_id").agg(
        total_days=("date", "count"),
        first_date=("date", lambda s: str(s.min().date())),
        last_date=("date", lambda s: str(s.max().date())),
        mean_temp_degC=("air_temperature_mean", lambda s: round(float(s.mean()), 2)),
        min_temp_degC=("air_temperature_min", "min"),
        max_temp_degC=("air_temperature_max", "max"),
        mean_wind_m_s=("wind_speed_mean", lambda s: round(float(s.mean()), 2)),
        max_wind_8obs_m_s=("wind_speed_max_8_observations", "max"),
    ).reset_index()
    stations_full = stations_df.merge(st_agg, on="station_id", how="left")

    # Save tables
    stations_full.to_csv(OUT_DIR / "stations_catalog.csv", index=False, encoding="utf-8-sig")
    (OUT_DIR / "stations_catalog.json").write_text(
        stations_full.to_json(orient="records", force_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    persona_all_df.to_csv(OUT_DIR / "monthly_and_climatology_features.csv", index=False, encoding="utf-8-sig")
    subdaily_df.to_csv(OUT_DIR / "subdaily_3h_station_quality_summary.csv", index=False, encoding="utf-8-sig")
    if not wrf_df.empty:
        wrf_df.to_csv(OUT_DIR / "kazhydromet_wrf_xgb_reference_20261022.csv", index=False, encoding="utf-8-sig")

    print("Saving Parquet and compressed CSV datasets...")
    df.to_parquet(OUT_DIR / "weather_xgboost_labeled_daily.parquet", index=False)
    df.to_csv(OUT_DIR / "weather_xgboost_labeled_daily.csv.gz", index=False, compression="gzip", encoding="utf-8")

    # Save ready-to-load temporal splits
    df[df["split"] == "train"].to_parquet(splits_dir / "train_2000_2022.parquet", index=False)
    df[df["split"] == "val"].to_parquet(splits_dir / "val_2023_2024.parquet", index=False)
    df[df["split"] == "test"].to_parquet(splits_dir / "test_2025_2026.parquet", index=False)

    # Feature & label dictionary
    feature_groups = {
        "identifier_and_split_columns": ["station_id", "station_name_ru", "zone_id", "date", "year", "month", "day", "split"],
        "static_topographic_features": ["station_code_int", "longitude", "latitude", "elevation_m", "elevation_zone", "opening_year", "wrf_wmo_rep_id"],
        "calendar_cyclical_features": ["day_of_year", "sin_doy", "cos_doy", "sin_2doy", "cos_2doy"],
        "current_day_synoptic_features_t": [
            "air_temperature_mean", "air_temperature_max", "air_temperature_min",
            "soil_surface_temperature_mean", "soil_surface_temperature_max", "soil_surface_temperature_min",
            "dewpoint_temperature_min", "vapour_pressure_mean", "relative_humidity_mean", "relative_humidity_min",
            "saturation_deficit_mean", "saturation_deficit_max", "station_pressure", "sea_level_pressure",
            "wind_speed_mean", "wind_speed_max_8_observations", "wind_speed_absolute_max",
            "cloud_amount_total", "cloud_amount_lower", "precipitation_sum", "snow_depth",
            "snow_cover_state", "soil_surface_state",
            "diurnal_temp_range", "air_soil_temp_diff", "dewpoint_depression", "wind_gust_excess",
            "flag_precip_reported_t", "flag_snow_depth_reported_t", "flag_pressure_reported_t",
        ],
        "climatological_normal_and_anomaly_features": [
            "clim_norm_temp_month_degC", "clim_norm_precip_month_mm", "temp_anomaly_vs_clim_norm",
        ],
        "spatial_basin_context_features_t": [
            "basin_lowland_temp_mean_t", "basin_mountain_temp_mean_t",
            "basin_vertical_temp_inversion_t", "basin_west_mslp_t", "basin_east_mslp_t",
            "basin_mslp_gradient_west_minus_east_t", "basin_wet_station_count_t", "station_temp_diff_vs_lowland_t",
        ],
        "autoregressive_lag_features": [c for c in df.columns if "_lag_" in c],
        "barometric_and_thermal_tendency_features": [c for c in df.columns if "_tendency_" in c],
        "trailing_rolling_window_features": [c for c in df.columns if "_roll_" in c],
        "regression_targets_next_1d_2d_3d": [c for c in df.columns if c.startswith("target_")],
        "classification_labels_next_1d_2d_3d": [c for c in df.columns if c.startswith("label_")],
    }
    dict_payload = {
        "dataset_id": "kazhydromet-balkhash-alakol-weather-xgboost-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope_id": "balkhash-alakol-kz-v1",
        "stations_count": int(stations_full.shape[0]),
        "total_rows": int(df.shape[0]),
        "total_columns": int(df.shape[1]),
        "date_range": [str(df["date"].min().date()), str(df["date"].max().date())],
        "split_counts": {k: int(v) for k, v in df["split"].value_counts().items()},
        "zero_leakage_contract": (
            "All feature columns (X_t) use observations at or before day t. "
            "All target_* and label_* columns (Y_{t+h}) are shifted strictly forward to t+1d (+24h), t+2d (+48h), and t+3d (+72h). "
            "Unreported precipitation/snow cells are preserved as NaN, never imputed as 0."
        ),
        "feature_groups": feature_groups,
    }
    (OUT_DIR / "feature_and_label_dictionary.json").write_text(
        json.dumps(dict_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Generate EDA figures & Jupyter Notebook
    print("Generating EDA plots and Jupyter Notebook...")
    b64_figs = generate_eda_figures(df, stations_full, wrf_df, fig_dir)
    nb_path = OUT_DIR / "kazhydromet_weather_eda_and_labeling.ipynb"
    build_jupyter_notebook(df, stations_full, subdaily_df, wrf_df, b64_figs, nb_path)

    # Write README_DATASET.md
    readme_text = f"""# Размеченный датасет для прогноза погоды (XGBoost) по данным ecodata.kz / РГП «Казгидромет»

- **Территория:** Казахстанская часть Балхаш-Алакольского бассейна (`scope_id = balkhash-alakol-kz-v1`, 42 метеостанции, высоты от 344 м до 3017 м).
- **Период:** `2000-01-01` — `2026-09-30` (**{len(df):,} станция-суток**, **{df.shape[1]} колонок**).
- **Назначение:** Подготовленная разметка признаков ($X_t$) и целевых переменных ($Y_{{t+h}}$) на горизонты **+1 сутки (+24ч), +2 суток (+48ч), +3 суток (+72ч)** для обучения моделей градиентного бустинга (**XGBoost** / LightGBM / CatBoost) с учётом анализа платформ **WeatherX** и **Казгидромет WRF+XGBoost** (`C:\\Users\\Timur\\Desktop\\Code\\Learning`).
- **Модель в данном пакете НЕ обучалась** — пакет содержит только верифицированную разметку данных, готовые сплиты и Jupyter-блокнот с полным разведочным анализом данных (EDA).

## Состав файлов
1. `kazhydromet_weather_eda_and_labeling.ipynb` — выполненный Jupyter Notebook с полным EDA, таблицами и 8 встроенными графиками.
2. `weather_xgboost_labeled_daily.parquet` и `weather_xgboost_labeled_daily.csv.gz` — полный размеченный датасет (`{len(df):,}` строк × `{df.shape[1]}` колонок).
3. `splits/train_2000_2022.parquet` (`{int((df['split']=='train').sum()):,}` строк), `splits/val_2023_2024.parquet` (`{int((df['split']=='val').sum()):,}` строк), `splits/test_2025_2026.parquet` (`{int((df['split']=='test').sum()):,}` строк) — разбиение по времени без утечки будущего.
4. `stations_catalog.csv` / `stations_catalog.json` — справочник 42 метеостанций с координатами, высотами над уровнем моря, годом открытия и привязкой к точкам `wrf_wmo_rep_id`.
5. `monthly_and_climatology_features.csv` — климатические нормы (`spr_temp_01`, `spr_precip_2_1`) и месячные/годовые агрегаты ветра и осадков (`persona-effective-v1`, `18 290` записей).
6. `subdaily_3h_station_quality_summary.csv` — сводка срочных 3-часовых наблюдений (`subdaily/recipe-v2`, `3 140 992` строк по 42 станциям).
7. `kazhydromet_wrf_xgb_reference_20261022.csv` — эталонный срез оперативного прогноза Казгидромета `WRF` vs `WRF+XGBoost` (`temp_wrf`, `temp_xgb`, `correction_xgb`) по станциям бассейна.
8. `feature_and_label_dictionary.json` — машиночитаемый словарь всех групп признаков и целевых меток.
9. `figures/*.png` — 8 графиков EDA в высоком разрешении.
"""
    (OUT_DIR / "README_DATASET.md").write_text(readme_text, encoding="utf-8")

    # Package into ZIP archive
    print(f"Creating ZIP archive at {ZIP_PATH}...")
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(OUT_DIR.rglob("*")):
            if file_path.is_file():
                arcname = file_path.relative_to(OUT_DIR.parent).as_posix()
                zf.write(file_path, arcname=arcname)

    # Also copy notebook and ZIP to C:\Users\Timur\Desktop\Code\Learning for convenience
    if LEARNING_DIR.exists():
        shutil.copy2(nb_path, LEARNING_DIR / "kazhydromet_weather_eda_and_labeling.ipynb")
        shutil.copy2(ZIP_PATH, LEARNING_DIR / "weather-xgboost-dataset-20261123.zip")

    print(json.dumps({
        "status": "DATASET_AND_EDA_NOTEBOOK_READY_NO_MODEL_TRAINED",
        "dataset_dir": OUT_DIR.as_posix(),
        "zip_path": ZIP_PATH.as_posix(),
        "zip_size_mb": round(ZIP_PATH.stat().st_size / (1024 * 1024), 2),
        "notebook_path": nb_path.as_posix(),
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "stations": int(stations_full.shape[0]),
        "split_counts": {k: int(v) for k, v in df["split"].value_counts().items()},
    }))


if __name__ == "__main__":
    main()
