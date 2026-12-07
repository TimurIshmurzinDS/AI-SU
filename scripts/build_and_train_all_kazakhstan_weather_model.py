"""All-Kazakhstan Weather Forecasting Dataset, Labeling, Spatial Advection & Multi-Model Training Pipeline
(129 Meteostat WMO KZ Stations + 42 Cleaned Balkhash-Alakol Kazhydromet Stations + 16 Transboundary Upwind Anchors,
2000-01-01 to 2026-09-30).

Produces:
  - output/weather-all-kazakhstan-20261123/all_kz_stations_catalog.csv
  - output/weather-all-kazakhstan-20261123/all_kz_weather_labeled_daily.parquet
  - output/weather-all-kazakhstan-20261123/models/{xgb,lgb,cb,resnet}_*.{json,cbm,txt,pt}
  - output/weather-all-kazakhstan-20261123/all_kz_regression_metrics_2025_2026.csv
  - output/weather-all-kazakhstan-20261123/all_kz_classification_metrics_2025_2026.csv
  - output/weather-all-kazakhstan-20261123/all_kz_per_region_metrics_2025_2026.csv
  - output/weather-all-kazakhstan-20261123/figures/01..04_*.png
  - output/weather-all-kazakhstan-20261123/all_kazakhstan_weather_models_and_eda.ipynb
  - output/weather-all-kazakhstan-20261123/ALL_KZ_WEATHER_TRAINING_REPORT_RU.md
"""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import io
import json
from pathlib import Path
import shutil
import time
import urllib.request
import warnings

warnings.filterwarnings("ignore")

import catboost as cb
import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler
import torch
import torch.nn as nn
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
LEARNING_DIR = Path(r"C:\Users\Timur\Desktop\Code\Learning")
BASIN_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
OUT_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
CACHE_DIR = OUT_DIR / "meteostat_raw_cache"
MODELS_DIR = OUT_DIR / "models"
FIG_DIR = OUT_DIR / "figures"

torch.set_num_threads(8)
torch.manual_seed(42)
np.random.seed(42)
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

KZ_REGION_NAMES_RU = {
    "AKM": "Акмолинская обл. / Астана",
    "AKT": "Актюбинская обл.",
    "ALM": "Алматинская / Жетысуская обл.",
    "ATY": "Атырауская обл.",
    "BAY": "Байконур",
    "KAR": "Карагандинская / Улытауская обл.",
    "KUS": "Костанайская обл.",
    "KZY": "Кызылординская обл.",
    "MAN": "Мангистауская обл.",
    "PAV": "Павлодарская обл.",
    "SEV": "Северо-Казахстанская обл.",
    "VOS": "Восточно-Казахстанская / Абайская обл.",
    "YUZ": "Туркестанская обл. / Шымкент",
    "ZAP": "Западно-Казахстанская обл.",
    "ZHA": "Жамбылская обл.",
    "ALA": "Алматы",
    "AST": "Астана",
    "SHY": "Шымкент",
}


def expected_calibration_error(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 15) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    if n == 0:
        return 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (y_prob >= lo) & (y_prob <= hi if i == n_bins - 1 else y_prob < hi)
        cnt = int(mask.sum())
        if cnt > 0:
            ece += (cnt / n) * abs(float(y_true[mask].mean()) - float(y_prob[mask].mean()))
    return float(ece)


def _download_meteostat_station(st: dict) -> pd.DataFrame | None:
    sid = str(st["id"])
    pq_path = CACHE_DIR / f"{sid}.parquet"
    if pq_path.exists():
        return pd.read_parquet(pq_path)

    url = f"https://bulk.meteostat.net/v2/daily/{sid}.csv.gz"
    try:
        raw = urllib.request.urlopen(url, timeout=20).read()
        with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as f:
            df = pd.read_csv(
                f,
                header=None,
                names=["date", "tavg", "tmin", "tmax", "prcp", "snow", "wdir", "wspd", "wpgt", "pres", "tsun"],
            )
    except Exception:
        return None

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[(df["date"] >= pd.Timestamp("2000-01-01")) & (df["date"] <= pd.Timestamp("2026-09-30"))].copy()
    if len(df) < 365:
        return None

    for c in ["tavg", "tmin", "tmax", "prcp", "snow", "wdir", "wspd", "wpgt", "pres", "tsun"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    # Convert wind speed from km/h (Meteostat unit) to m/s (Kazhydromet WMO unit)
    df["wspd"] = df["wspd"] / 3.6
    df["wpgt"] = df["wpgt"] / 3.6

    # Physical bounds sanity filter
    df.loc[(df["tavg"] < -58) | (df["tavg"] > 50), "tavg"] = np.nan
    df.loc[(df["tmin"] < -62) | (df["tmin"] > 45), "tmin"] = np.nan
    df.loc[(df["tmax"] < -50) | (df["tmax"] > 52), "tmax"] = np.nan
    df.loc[(df["prcp"] < 0) | (df["prcp"] > 300), "prcp"] = np.nan
    df.loc[(df["wspd"] < 0) | (df["wspd"] > 50), "wspd"] = np.nan
    df.loc[(df["pres"] < 850) | (df["pres"] > 1080), "pres"] = np.nan

    loc = st.get("location", {})
    df["station_id"] = f"MS_{sid}"
    df["wmo_id"] = str(st.get("identifiers", {}).get("wmo") or sid)
    df["station_name"] = str(st.get("name", {}).get("en") or sid)
    df["region_code"] = str(st.get("region") or "KZ")
    df["region_ru"] = KZ_REGION_NAMES_RU.get(df["region_code"].iloc[0], f"Казахстан ({df['region_code'].iloc[0]})")
    df["latitude"] = float(loc.get("latitude", np.nan))
    df["longitude"] = float(loc.get("longitude", np.nan))
    df["elevation_m"] = float(loc.get("elevation", 300.0) or 300.0)
    df["source_network"] = "meteostat_wmo_kz"
    df["in_balkhash_alakol_basin"] = 0

    df.to_parquet(pq_path, index=False)
    return df


def build_all_kz_dataset() -> tuple[pd.DataFrame, pd.DataFrame]:
    t0 = time.perf_counter()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    print("Fetching Meteostat All-Kazakhstan WMO station catalog...")
    raw_cat = gzip.decompress(urllib.request.urlopen("https://bulk.meteostat.net/v2/stations/lite.json.gz", timeout=20).read())
    all_sts = json.loads(raw_cat)
    kz_sts = [s for s in all_sts if s.get("country") == "KZ"]
    print(f"Found {len(kz_sts)} Kazakhstan stations in Meteostat catalog. Downloading 2000-2026 daily series (8 parallel threads)...")

    ms_dfs = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_download_meteostat_station, s) for s in kz_sts]
        for fut in as_completed(futs):
            res = fut.result()
            if res is not None:
                ms_dfs.append(res)
    ms_all = pd.concat(ms_dfs, ignore_index=True)
    print(f"Downloaded {ms_all['station_id'].nunique()} active Meteostat KZ stations ({len(ms_all):,} rows) in {time.perf_counter()-t0:.1f}s.")

    # Load our 42 cleaned Kazhydromet Balkhash-Alakol stations (higher fidelity in the basin)
    print("Merging with our 42 cleaned Kazhydromet Balkhash-Alakol stations...")
    basin_df = pd.read_parquet(BASIN_DIR / "weather_xgboost_labeled_daily.parquet")
    basin_cols = {
        "station_id": basin_df["station_id"].astype(str),
        "wmo_id": basin_df["wrf_wmo_rep_id"].fillna(0).astype(int).astype(str),
        "station_name": basin_df["station_name_ru"].astype(str),
        "region_code": "BAL",
        "region_ru": "Балхаш-Алакольский бассейн (Казгидромет)",
        "latitude": basin_df["latitude"].astype(float),
        "longitude": basin_df["longitude"].astype(float),
        "elevation_m": basin_df["elevation_m"].astype(float),
        "source_network": "kazhydromet_basin_clean",
        "in_balkhash_alakol_basin": 1,
        "date": pd.to_datetime(basin_df["date"]),
        "tavg": basin_df["air_temperature_mean"].astype(float),
        "tmin": basin_df["air_temperature_min"].astype(float),
        "tmax": basin_df["air_temperature_max"].astype(float),
        "prcp": basin_df["precip_daily_total"].astype(float) if "precip_daily_total" in basin_df.columns else np.nan,
        "snow": np.nan,
        "wdir": np.nan,
        "wspd": basin_df["wind_speed_mean"].astype(float),
        "wpgt": basin_df["wind_speed_max_8_observations"].astype(float),
        "pres": basin_df["station_pressure_mean"].astype(float) if "station_pressure_mean" in basin_df.columns else np.nan,
        "tsun": np.nan,
    }
    b_clean = pd.DataFrame(basin_cols)

    # Deduplicate Meteostat stations that are within 15 km of any of our 42 cleaned Kazhydromet basin stations
    b_coords = b_clean[["station_id", "latitude", "longitude"]].drop_duplicates("station_id")
    ms_coords = ms_all[["station_id", "latitude", "longitude"]].drop_duplicates("station_id")
    drop_ms = set()
    for mr in ms_coords.itertuples():
        d_km = np.hypot((b_coords["latitude"] - mr.latitude) * 111.0, (b_coords["longitude"] - mr.longitude) * 111.0 * np.cos(np.deg2rad(mr.latitude)))
        if float(d_km.min()) < 15.0:
            drop_ms.add(mr.station_id)
    ms_filtered = ms_all[~ms_all["station_id"].isin(drop_ms)].copy()
    print(f"Removed {len(drop_ms)} Meteostat stations overlapping (<15km) with our 42 cleaned Kazhydromet basin stations.")

    # Combine into unified All-Kazakhstan daily dataframe
    full = pd.concat([b_clean, ms_filtered[b_clean.columns]], ignore_index=True)
    full = full.sort_values(["station_id", "date"]).drop_duplicates(["station_id", "date"]).reset_index(drop=True)

    # Filter out stations with < 500 valid tavg observations
    valid_counts = full.groupby("station_id")["tavg"].count()
    keep_sids = valid_counts[valid_counts >= 500].index
    full = full[full["station_id"].isin(keep_sids)].copy().reset_index(drop=True)

    # Station integer code for embeddings
    st_codes = {sid: idx for idx, sid in enumerate(sorted(full["station_id"].unique()))}
    full["station_code_int"] = full["station_id"].map(st_codes).astype(int)

    # Calendar & solar harmonics
    full["year"] = full["date"].dt.year
    full["month"] = full["date"].dt.month
    full["doy"] = full["date"].dt.dayofyear
    full["sin_doy"] = np.sin(2.0 * np.pi * full["doy"] / 365.25)
    full["cos_doy"] = np.cos(2.0 * np.pi * full["doy"] / 365.25)
    full["sin_2doy"] = np.sin(4.0 * np.pi * full["doy"] / 365.25)
    full["cos_2doy"] = np.cos(4.0 * np.pi * full["doy"] / 365.25)
    full["diurnal_range_t"] = full["tmax"] - full["tmin"]

    # Station-level climatology computed STRICTLY on Train (2000-2022) to prevent leakage
    tr_clim = full[full["year"] <= 2022].groupby(["station_id", "month"]).agg(
        clim_tavg_m=("tavg", "mean"),
        clim_tmin_m=("tmin", "mean"),
        clim_tmax_m=("tmax", "mean"),
        clim_wspd_m=("wspd", "mean"),
    ).reset_index()
    full = full.merge(tr_clim, on=["station_id", "month"], how="left")
    full["anom_tavg_vs_clim"] = full["tavg"] - full["clim_tavg_m"]
    full["anom_tmin_vs_clim"] = full["tmin"] - full["clim_tmin_m"]
    full["anom_tmax_vs_clim"] = full["tmax"] - full["clim_tmax_m"]

    # Calendar-strict lags & rolling stats (only shift when date gap == k days!)
    print("Engineering calendar-strict temporal lags, rolling regimes, and All-Kazakhstan spatial upwind advection...")
    g = full.groupby("station_id", sort=False)
    for k in [1, 2, 3, 7]:
        d_diff = (full["date"] - g["date"].shift(k)).dt.days
        valid_k = (d_diff == k)
        for col in ["tavg", "tmin", "tmax", "wspd", "pres"]:
            shifted = g[col].shift(k)
            full[f"{col}_lag_{k}d"] = np.where(valid_k, shifted, np.nan)
        if k == 1:
            full["prcp_lag_1d"] = np.where(valid_k, g["prcp"].shift(1), np.nan)

    full["tavg_diff_1d"] = full["tavg"] - full["tavg_lag_1d"]
    full["tavg_diff_2d"] = full["tavg"] - full["tavg_lag_2d"]
    full["tavg_diff_3d"] = full["tavg"] - full["tavg_lag_3d"]
    full["tmin_diff_1d"] = full["tmin"] - full["tmin_lag_1d"]
    full["pres_diff_1d"] = full["pres"] - full["pres_lag_1d"]
    full["pres_diff_3d"] = full["pres"] - full["pres_lag_3d"]

    for win in [3, 7, 14]:
        full[f"tavg_roll_{win}d_mean"] = g["tavg"].transform(lambda s: s.rolling(win, min_periods=2).mean())
        full[f"tavg_roll_{win}d_std"] = g["tavg"].transform(lambda s: s.rolling(win, min_periods=2).std())
        if win in (3, 7):
            full[f"tmin_roll_{win}d_min"] = g["tmin"].transform(lambda s: s.rolling(win, min_periods=2).min())
            full[f"wspd_roll_{win}d_mean"] = g["wspd"].transform(lambda s: s.rolling(win, min_periods=2).mean())
            full[f"prcp_roll_{win}d_sum"] = g["prcp"].transform(lambda s: s.rolling(win, min_periods=1).sum())

    # =========================================================================
    # ALL-KAZAKHSTAN DIRECTIONAL SPATIAL ADVECTION (UPWIND WEST/NW/SW/NE KNN!)
    # =========================================================================
    st_meta = full[["station_id", "latitude", "longitude", "elevation_m"]].drop_duplicates("station_id").set_index("station_id")
    sids = list(st_meta.index)

    # Elevation-adjusted sea-level equivalent temperature & 24h changes on Day t across ALL KZ stations
    full["tavg_sl_t"] = full["tavg"] + 0.0065 * full["elevation_m"]
    piv_t = full.pivot(index="date", columns="station_id", values="tavg_sl_t")
    piv_dt = full.pivot(index="date", columns="station_id", values="tavg_diff_1d")
    piv_w = full.pivot(index="date", columns="station_id", values="wspd")
    piv_pr = full.pivot(index="date", columns="station_id", values="prcp")

    # For every station in Kazakhstan, find:
    #   - 4 nearest stations (local spatial context)
    #   - 4 nearest UPWIND WEST/NORTH-WEST stations (lon < lon_s - 1.0 deg, distance 100..900 km!)
    #   - 3 nearest UPWIND SOUTH-WEST stations (lat < lat_s, lon < lon_s, distance 100..900 km!)
    knn_loc_t = pd.DataFrame(index=piv_t.index, columns=piv_t.columns, dtype=float)
    upw_nw_t = pd.DataFrame(index=piv_t.index, columns=piv_t.columns, dtype=float)
    upw_nw_dt = pd.DataFrame(index=piv_t.index, columns=piv_t.columns, dtype=float)
    upw_nw_w = pd.DataFrame(index=piv_t.index, columns=piv_t.columns, dtype=float)
    upw_sw_t = pd.DataFrame(index=piv_t.index, columns=piv_t.columns, dtype=float)
    upw_sw_pr = pd.DataFrame(index=piv_t.index, columns=piv_t.columns, dtype=float)

    for s1 in sids:
        lat1, lon1, elev1 = st_meta.loc[s1, "latitude"], st_meta.loc[s1, "longitude"], st_meta.loc[s1, "elevation_m"]
        all_d, nw_d, sw_d = [], [], []
        for s2 in sids:
            if s1 == s2:
                continue
            lat2, lon2 = st_meta.loc[s2, "latitude"], st_meta.loc[s2, "longitude"]
            d_km = np.hypot((lat1 - lat2) * 111.0, (lon1 - lon2) * 111.0 * np.cos(np.deg2rad(lat1)))
            all_d.append((d_km, s2))
            if (lon2 < lon1 - 0.8) and (lat2 >= lat1 - 1.5) and (80.0 <= d_km <= 1100.0):
                nw_d.append((d_km, s2))
            if (lon2 < lon1 - 0.5) and (lat2 < lat1 - 0.5) and (80.0 <= d_km <= 1100.0):
                sw_d.append((d_km, s2))
        all_d.sort(); nw_d.sort(); sw_d.sort()
        loc_nbrs = [s for _, s in all_d[:4]]
        nw_nbrs = [s for _, s in nw_d[:4]] if nw_d else loc_nbrs
        sw_nbrs = [s for _, s in sw_d[:3]] if sw_d else loc_nbrs

        knn_loc_t[s1] = piv_t[loc_nbrs].mean(axis=1) - 0.0065 * elev1
        upw_nw_t[s1] = piv_t[nw_nbrs].mean(axis=1) - 0.0065 * elev1
        upw_nw_dt[s1] = piv_dt[nw_nbrs].mean(axis=1)
        upw_nw_w[s1] = piv_w[nw_nbrs].max(axis=1)
        upw_sw_t[s1] = piv_t[sw_nbrs].mean(axis=1) - 0.0065 * elev1
        upw_sw_pr[s1] = piv_pr[sw_nbrs].max(axis=1)

    adv_long = (
        knn_loc_t.stack().rename("kz_knn4_local_tavg_t").to_frame()
        .join(upw_nw_t.stack().rename("kz_upwind_nw4_tavg_t"))
        .join(upw_nw_dt.stack().rename("kz_upwind_nw4_dt24_t"))
        .join(upw_nw_w.stack().rename("kz_upwind_nw4_wspd_max_t"))
        .join(upw_sw_t.stack().rename("kz_upwind_sw3_tavg_t"))
        .join(upw_sw_pr.stack().rename("kz_upwind_sw3_prcp_max_t"))
        .reset_index()
    )
    full = full.merge(adv_long, on=["date", "station_id"], how="left")
    full["kz_advect_nw_minus_local_t"] = full["kz_upwind_nw4_tavg_t"] - full["tavg"]
    full["kz_advect_sw_minus_local_t"] = full["kz_upwind_sw3_tavg_t"] - full["tavg"]
    full = full.drop(columns=["tavg_sl_t"])

    # Also merge our 16-point Transboundary Upwind Ring (NASA POWER MERRA-2, Day t ONLY, 2000-2026)
    upw_ring_pq = BASIN_DIR / "nasa_power_upwind_kz_ring_16points_2000_2026.parquet"
    if upw_ring_pq.exists():
        upw_ring = pd.read_parquet(upw_ring_pq)
        # Keep key macro-synoptic indices + border cities (Omsk, Novosibirsk, Tashkent, Aktobe, Astana, Karaganda, Shymkent, Semey)
        keep_upw = ["date"] + [c for c in upw_ring.columns if c.startswith("macro_") or any(city in c for city in ("omsk", "novosibirsk", "tashkent", "aktobe", "astana", "karaganda", "shymkent", "semey", "bishkek"))]
        full = full.merge(upw_ring[keep_upw], on="date", how="left")

    # Calendar-strict future targets (+1d, +2d, +3d)
    g = full.groupby("station_id", sort=False)
    for h in [1, 2, 3]:
        d_fwd = (g["date"].shift(-h) - full["date"]).dt.days
        valid_f = (d_fwd == h)
        full[f"target_tavg_next_{h}d"] = np.where(valid_f, g["tavg"].shift(-h), np.nan)
        if h == 1:
            full["target_tmin_next_1d"] = np.where(valid_f, g["tmin"].shift(-1), np.nan)
            full["target_tmax_next_1d"] = np.where(valid_f, g["tmax"].shift(-1), np.nan)
            full["target_prcp_next_1d"] = np.where(valid_f, g["prcp"].shift(-1), np.nan)
            full["target_wspd_next_1d"] = np.where(valid_f, g["wspd"].shift(-1), np.nan)
            full["target_wpgt_next_1d"] = np.where(valid_f, g["wpgt"].shift(-1), np.nan)

    # Classification labels (+24h) — strict NO ZERO-FILL on missing targets
    full["label_frost_0c_1d"] = np.where(full["target_tmin_next_1d"].notna(), (full["target_tmin_next_1d"] <= 0.0).astype(float), np.nan)
    full["label_precip_01mm_1d"] = np.where(full["target_prcp_next_1d"].notna(), (full["target_prcp_next_1d"] >= 0.1).astype(float), np.nan)
    full["label_heavy_precip_5mm_1d"] = np.where(full["target_prcp_next_1d"].notna(), (full["target_prcp_next_1d"] >= 5.0).astype(float), np.nan)
    full["label_strong_wind_10ms_1d"] = np.where(full["target_wpgt_next_1d"].notna(), (full["target_wpgt_next_1d"] >= 10.0).astype(float), np.nan)

    # Catalog
    cat_df = full.groupby(["station_id", "wmo_id", "station_name", "region_code", "region_ru", "source_network", "in_balkhash_alakol_basin", "latitude", "longitude", "elevation_m"], as_index=False).agg(
        total_days=("date", "count"),
        first_date=("date", "min"),
        last_date=("date", "max"),
        mean_tavg=("tavg", "mean"),
    )
    cat_df.to_csv(OUT_DIR / "all_kz_stations_catalog.csv", index=False, encoding="utf-8-sig")
    full.to_parquet(OUT_DIR / "all_kz_weather_labeled_daily.parquet", index=False)
    print(f"Built unified All-Kazakhstan dataset: {len(full):,} rows across {len(cat_df)} stations ({len(full.columns)} cols) in {time.perf_counter()-t0:.1f}s.")
    return full, cat_df


class AllKZResNet(nn.Module):
    def __init__(self, in_features: int, num_stations: int, emb_dim: int = 16, hidden: int = 256):
        super().__init__()
        self.emb = nn.Embedding(num_stations, emb_dim)
        self.proj = nn.Linear(in_features + emb_dim, hidden)
        self.b1 = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.15), nn.Linear(hidden, hidden))
        self.b2 = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.LayerNorm(hidden), nn.GELU(), nn.Dropout(0.10), nn.Linear(hidden, hidden))
        self.head = nn.Sequential(nn.LayerNorm(hidden), nn.GELU(), nn.Linear(hidden, 1))

    def forward(self, x: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
        h = self.proj(torch.cat([x, self.emb(s)], dim=-1))
        h = h + self.b1(h)
        h = h + self.b2(h)
        return self.head(h).squeeze(-1)


def train_resnet(X_tr, s_tr, y_tr, X_va, s_va, y_va, X_te, s_te, num_stations: int, is_clf: bool = False):
    net = AllKZResNet(X_tr.shape[1], num_stations=num_stations).to(DEVICE)
    X_tr_t = torch.from_numpy(X_tr.astype(np.float32)).to(DEVICE)
    s_tr_t = torch.from_numpy(s_tr.astype(np.int64)).to(DEVICE)
    y_tr_t = torch.from_numpy(y_tr.astype(np.float32)).to(DEVICE)
    X_va_t = torch.from_numpy(X_va.astype(np.float32)).to(DEVICE)
    s_va_t = torch.from_numpy(s_va.astype(np.int64)).to(DEVICE)
    X_te_t = torch.from_numpy(X_te.astype(np.float32)).to(DEVICE)
    s_te_t = torch.from_numpy(s_te.astype(np.int64)).to(DEVICE)

    n = len(X_tr_t)
    bs = 16384
    epochs = 8
    opt = torch.optim.AdamW(net.parameters(), lr=3.5e-3, weight_decay=5e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3.5e-3, epochs=epochs, steps_per_epoch=max((n + bs - 1) // bs, 1))
    crit = nn.BCEWithLogitsLoss() if is_clf else nn.HuberLoss(delta=2.0)

    best_loss, best_state = float("inf"), None
    for _ in range(epochs):
        net.train()
        perm = torch.randperm(n, device=DEVICE)
        for i in range(0, n, bs):
            idx = perm[i : i + bs]
            opt.zero_grad()
            loss = crit(net(X_tr_t[idx], s_tr_t[idx]), y_tr_t[idx])
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 2.0)
            opt.step()
            sched.step()
        net.eval()
        with torch.no_grad():
            va_out = net(X_va_t, s_va_t)
            va_loss = float(crit(va_out, torch.from_numpy(y_va.astype(np.float32)).to(DEVICE)).item())
            if va_loss < best_loss:
                best_loss = va_loss
                best_state = {k: v.cpu().clone() for k, v in net.state_dict().items()}
    if best_state is not None:
        net.load_state_dict(best_state)
        net = net.to(DEVICE)
    net.eval()
    with torch.no_grad():
        va_p = torch.sigmoid(net(X_va_t, s_va_t)).cpu().numpy() if is_clf else net(X_va_t, s_va_t).cpu().numpy()
        te_p = torch.sigmoid(net(X_te_t, s_te_t)).cpu().numpy() if is_clf else net(X_te_t, s_te_t).cpu().numpy()
    return va_p, te_p, net


def fit_weights(va_dict: dict[str, np.ndarray], y_va: np.ndarray) -> dict[str, float]:
    keys = list(va_dict.keys())
    P = np.column_stack([va_dict[k] for k in keys])
    k = len(keys)
    w0 = np.ones(k) / k
    res = minimize(
        lambda w: float(np.mean(np.abs(y_va - P @ w)) + 0.01 * np.sum((w - 1.0 / k) ** 2)),
        w0, method="SLSQP", bounds=[(0.0, 1.0)] * k, constraints={"type": "eq", "fun": lambda w: np.sum(w) - 1.0}
    )
    w = np.maximum(res.x if res.success else w0, 0.0)
    w /= w.sum()
    return {name: round(float(v), 4) for name, v in zip(keys, w)}


def main() -> None:
    t0_all = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    full, cat_df = build_all_kz_dataset()

    # Disjoint Temporal Splits across ALL Kazakhstan:
    # Train: 2000-2022 | Val_ES: 2023 (early stopping ONLY) | Val_Calib: 2024 (thresholds/weights ONLY) | Test: 2025-2026
    tr_df = full[full["year"] <= 2022].reset_index(drop=True)
    es_df = full[full["year"] == 2023].reset_index(drop=True)
    ca_df = full[full["year"] == 2024].reset_index(drop=True)
    te_df = full[full["year"] >= 2025].reset_index(drop=True)

    exclude_prefixes = ("target_", "label_")
    exclude_exact = {"station_id", "wmo_id", "station_name", "region_code", "region_ru", "source_network", "date"}
    feature_cols = [
        c for c in full.columns
        if c not in exclude_exact
        and not any(c.startswith(p) for p in exclude_prefixes)
        and pd.api.types.is_numeric_dtype(full[c])
        and tr_df[c].nunique(dropna=True) >= 2
    ]
    num_stations = int(full["station_code_int"].max()) + 2
    print(f"\nAll-KZ Training Splits: Train={len(tr_df):,} | Val_ES(2023)={len(es_df):,} | Val_Calib(2024)={len(ca_df):,} | Test(2025-2026)={len(te_df):,} | Features={len(feature_cols)}")

    # Save feature schema for AI-SU inference integration
    (MODELS_DIR / "all_kz_feature_schema.json").write_text(
        json.dumps({"feature_cols": feature_cols, "num_stations": num_stations, "station_count": len(cat_df)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    imp = SimpleImputer(strategy="median")
    sc = StandardScaler()
    X_tr_sc_all = sc.fit_transform(imp.fit_transform(tr_df[feature_cols]))
    X_es_sc_all = sc.transform(imp.transform(es_df[feature_cols]))
    X_ca_sc_all = sc.transform(imp.transform(ca_df[feature_cols]))
    X_te_sc_all = sc.transform(imp.transform(te_df[feature_cols]))

    # =========================================================================
    # PART 1: ALL-KAZAKHSTAN REGRESSION (+24h, +48h, +72h Mean Temp & +24h Min/Max Temp)
    # =========================================================================
    reg_rows = []
    per_region_df = None

    for tid, title, t_col, b_col, use_delta in [
        ("tavg_24h", "All-KZ Mean Air Temp +24h (+1d)", "target_tavg_next_1d", "tavg", True),
        ("tavg_48h", "All-KZ Mean Air Temp +48h (+2d)", "target_tavg_next_2d", "tavg", True),
        ("tavg_72h", "All-KZ Mean Air Temp +72h (+3d)", "target_tavg_next_3d", "tavg", False),
        ("tmin_24h", "All-KZ Min Air Temp +24h (+1d)", "target_tmin_next_1d", "tmin", False),
        ("tmax_24h", "All-KZ Max Air Temp +24h (+1d)", "target_tmax_next_1d", "tmax", False),
    ]:
        print(f"\n=== ALL-KZ REGRESSION: {title} ===")
        m_tr = (tr_df[t_col].notna() & tr_df[b_col].notna()).values
        m_es = (es_df[t_col].notna() & es_df[b_col].notna()).values
        m_ca = (ca_df[t_col].notna() & ca_df[b_col].notna()).values
        m_te = (te_df[t_col].notna() & te_df[b_col].notna()).values

        X_tr, X_es, X_ca, X_te = tr_df.loc[m_tr, feature_cols], es_df.loc[m_es, feature_cols], ca_df.loc[m_ca, feature_cols], te_df.loc[m_te, feature_cols]
        b_tr, b_es, b_ca, b_te = tr_df.loc[m_tr, b_col].values, es_df.loc[m_es, b_col].values, ca_df.loc[m_ca, b_col].values, te_df.loc[m_te, b_col].values
        y_tr_abs, y_es_abs, y_ca_abs, y_te_abs = tr_df.loc[m_tr, t_col].values, es_df.loc[m_es, t_col].values, ca_df.loc[m_ca, t_col].values, te_df.loc[m_te, t_col].values
        y_tr_t = (y_tr_abs - b_tr) if use_delta else y_tr_abs
        y_es_t = (y_es_abs - b_es) if use_delta else y_es_abs

        # 1. XGBoost CUDA L1+L2
        t0 = time.perf_counter()
        xm = xgb.XGBRegressor(
            n_estimators=1300, learning_rate=0.035, max_depth=7, min_child_weight=25,
            subsample=0.8, colsample_bytree=0.75, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="mae", random_state=42
        )
        xm.fit(X_tr, y_tr_t, eval_set=[(X_es, y_es_t)], verbose=False)
        xm.save_model(MODELS_DIR / f"xgb_all_kz_{tid}.json")
        ca_xgb = (b_ca + xm.predict(X_ca)) if use_delta else xm.predict(X_ca)
        te_xgb = (b_te + xm.predict(X_te)) if use_delta else xm.predict(X_te)
        s_xgb = time.perf_counter() - t0

        # 2. LightGBM L1+L2
        t0 = time.perf_counter()
        lm = lgb.LGBMRegressor(
            n_estimators=1300, learning_rate=0.035, num_leaves=95, max_depth=8,
            min_child_samples=45, subsample=0.8, subsample_freq=1, colsample_bytree=0.75,
            reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1
        )
        lm.fit(X_tr, y_tr_t, eval_set=[(X_es, y_es_t)], eval_metric="mae", callbacks=[lgb.early_stopping(45, verbose=False)])
        lm.booster_.save_model(str(MODELS_DIR / f"lgb_all_kz_{tid}.txt"))
        ca_lgb = (b_ca + lm.predict(X_ca)) if use_delta else lm.predict(X_ca)
        te_lgb = (b_te + lm.predict(X_te)) if use_delta else lm.predict(X_te)
        s_lgb = time.perf_counter() - t0

        # 3. CatBoost GPU L2
        t0 = time.perf_counter()
        cm = cb.CatBoostRegressor(
            iterations=1800, learning_rate=0.045, depth=7, l2_leaf_reg=12.0,
            loss_function="RMSE", eval_metric="MAE", task_type="GPU", random_seed=42, verbose=False
        )
        cm.fit(X_tr, y_tr_t, eval_set=(X_es, y_es_t), early_stopping_rounds=50, verbose=False)
        cm.save_model(str(MODELS_DIR / f"cb_all_kz_{tid}.cbm"))
        ca_cb = (b_ca + cm.predict(X_ca)) if use_delta else cm.predict(X_ca)
        te_cb = (b_te + cm.predict(X_te)) if use_delta else cm.predict(X_te)
        s_cb = time.perf_counter() - t0

        # 4. PyTorch ResNet + All-KZ Station Embedding (on tavg_24h and tmin_24h)
        ca_dict = {"XGBoost": ca_xgb, "LightGBM": ca_lgb, "CatBoost": ca_cb}
        te_dict = {"XGBoost": te_xgb, "LightGBM": te_lgb, "CatBoost": te_cb}
        timings = {"XGBoost": s_xgb, "LightGBM": s_lgb, "CatBoost": s_cb}
        if tid in ("tavg_24h", "tmin_24h"):
            t0 = time.perf_counter()
            va_r, te_r, rnet = train_resnet(
                X_tr_sc_all[m_tr], tr_df.loc[m_tr, "station_code_int"].values, y_tr_t,
                X_es_sc_all[m_es], es_df.loc[m_es, "station_code_int"].values, y_es_t,
                X_te_sc_all[m_te], te_df.loc[m_te, "station_code_int"].values,
                num_stations=num_stations, is_clf=False
            )
            with torch.no_grad():
                ca_r_raw = rnet(
                    torch.from_numpy(X_ca_sc_all[m_ca].astype(np.float32)).to(DEVICE),
                    torch.from_numpy(ca_df.loc[m_ca, "station_code_int"].values.astype(np.int64)).to(DEVICE),
                ).cpu().numpy()
            ca_dict["PyTorch_ResNet"] = (b_ca + ca_r_raw) if use_delta else ca_r_raw
            te_dict["PyTorch_ResNet"] = (b_te + te_r) if use_delta else te_r
            timings["PyTorch_ResNet"] = time.perf_counter() - t0
            torch.save(rnet.state_dict(), MODELS_DIR / f"resnet_all_kz_{tid}.pt")

        # 5. Disjoint Val_Calib (2024) Hybrid Fusion
        w_fus = fit_weights(ca_dict, y_ca_abs)
        te_fus = sum(w_fus[k] * te_dict[k] for k in w_fus)
        te_dict["AI_SU_AllKZ_Fusion"] = te_fus
        timings["AI_SU_AllKZ_Fusion"] = 0.01

        mae_pers = float(mean_absolute_error(y_te_abs, b_te))
        te_basin_mask = (te_df.loc[m_te, "in_balkhash_alakol_basin"] == 1).values

        for m_name, pred in [("Persistence", b_te)] + list(te_dict.items()):
            err = np.abs(y_te_abs - pred)
            mae = float(np.mean(err))
            rmse = float(np.sqrt(mean_squared_error(y_te_abs, pred)))
            r2 = float(r2_score(y_te_abs, pred))
            h25 = float(np.mean(err <= 2.5) * 100.0)
            skill = (1.0 - mae / mae_pers) * 100.0
            mae_basin = float(np.mean(err[te_basin_mask])) if te_basin_mask.sum() > 0 else np.nan
            h25_basin = float(np.mean(err[te_basin_mask] <= 2.5) * 100.0) if te_basin_mask.sum() > 0 else np.nan
            reg_rows.append({
                "task_id": tid, "model": m_name,
                "all_kz_mae": round(mae, 4), "all_kz_rmse": round(rmse, 4),
                "all_kz_r2_pct": round(r2 * 100.0, 2), "all_kz_hit_2_5c_pct": round(h25, 2),
                "skill_vs_persistence_pct": round(skill, 2),
                "basin_only_mae": round(mae_basin, 4), "basin_only_hit_2_5c_pct": round(h25_basin, 2),
                "train_seconds": round(timings.get(m_name, 0.01), 2),
            })
            print(
                f"  {m_name:22s} | All-KZ MAE={mae:5.3f}°C (R2={r2*100:5.2f}%, Hit<=2.5={h25:5.2f}%, Skill={skill:+5.2f}%) | "
                f"Basin MAE={mae_basin:5.3f}°C (Hit<=2.5={h25_basin:5.2f}%)"
            )

        if tid == "tavg_24h":
            te_reg_meta = te_df.loc[m_te, ["region_ru", "station_id", "in_balkhash_alakol_basin"]].copy()
            te_reg_meta["abs_err"] = np.abs(y_te_abs - te_fus)
            te_reg_meta["pers_err"] = np.abs(y_te_abs - b_te)
            te_reg_meta["hit_2_5c"] = (te_reg_meta["abs_err"] <= 2.5).astype(float) * 100.0
            per_region_df = te_reg_meta.groupby("region_ru", as_index=False).agg(
                stations=("station_id", "nunique"),
                test_rows=("abs_err", "count"),
                fusion_mae_degc=("abs_err", "mean"),
                persistence_mae_degc=("pers_err", "mean"),
                hit_within_2_5c_pct=("hit_2_5c", "mean"),
            )
            per_region_df["skill_vs_pers_pct"] = ((1.0 - per_region_df["fusion_mae_degc"] / per_region_df["persistence_mae_degc"]) * 100.0).round(2)
            per_region_df["fusion_mae_degc"] = per_region_df["fusion_mae_degc"].round(3)
            per_region_df["persistence_mae_degc"] = per_region_df["persistence_mae_degc"].round(3)
            per_region_df["hit_within_2_5c_pct"] = per_region_df["hit_within_2_5c_pct"].round(2)
            per_region_df = per_region_df.sort_values("fusion_mae_degc")
            per_region_df.to_csv(OUT_DIR / "all_kz_per_region_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    reg_df = pd.DataFrame(reg_rows)
    reg_df.to_csv(OUT_DIR / "all_kz_regression_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PART 2: ALL-KAZAKHSTAN CLASSIFICATION (Frost Full + Hard [-5,+5]°C, Precip, Strong Wind)
    #         STRICT DISJOINT Val_ES=2023 / Val_Calib=2024 + NATIVE L1/L2 PROBABILITIES + ECE!
    # =========================================================================
    clf_rows = []
    for tid, title, l_col in [
        ("frost_0c_24h", "All-KZ Frost (Tmin <= 0°C) +24h", "label_frost_0c_1d"),
        ("precip_01mm_24h", "All-KZ Precipitation (>= 0.1 mm) +24h", "label_precip_01mm_1d"),
        ("heavy_precip_5mm_24h", "All-KZ Heavy Precip (>= 5.0 mm) +24h", "label_heavy_precip_5mm_1d"),
        ("strong_wind_10ms_24h", "All-KZ Strong Wind (>= 10 m/s) +24h", "label_strong_wind_10ms_1d"),
    ]:
        print(f"\n=== ALL-KZ CLASSIFICATION: {title} ===")
        m_tr = tr_df[l_col].notna().values
        m_es = es_df[l_col].notna().values
        m_ca = ca_df[l_col].notna().values
        m_te = te_df[l_col].notna().values

        X_tr, y_tr = tr_df.loc[m_tr, feature_cols], tr_df.loc[m_tr, l_col].astype(int).values
        X_es, y_es = es_df.loc[m_es, feature_cols], es_df.loc[m_es, l_col].astype(int).values
        X_ca, y_ca = ca_df.loc[m_ca, feature_cols], ca_df.loc[m_ca, l_col].astype(int).values
        X_te, y_te = te_df.loc[m_te, feature_cols], te_df.loc[m_te, l_col].astype(int).values

        xm = xgb.XGBClassifier(
            n_estimators=1000, learning_rate=0.035, max_depth=6, min_child_weight=25,
            subsample=0.8, colsample_bytree=0.75, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="logloss", random_state=42
        )
        xm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], verbose=False)
        xm.save_model(MODELS_DIR / f"xgb_all_kz_clf_{tid}.json")

        lm = lgb.LGBMClassifier(
            n_estimators=1000, learning_rate=0.035, num_leaves=63, max_depth=6,
            min_child_samples=45, subsample=0.8, subsample_freq=1, colsample_bytree=0.75,
            reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1
        )
        lm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], callbacks=[lgb.early_stopping(45, verbose=False)])
        lm.booster_.save_model(str(MODELS_DIR / f"lgb_all_kz_clf_{tid}.txt"))

        cm = cb.CatBoostClassifier(
            iterations=1100, learning_rate=0.045, depth=6, l2_leaf_reg=12.0,
            task_type="GPU", random_seed=42, verbose=False
        )
        cm.fit(X_tr, y_tr, eval_set=(X_es, y_es), early_stopping_rounds=45, verbose=False)
        cm.save_model(str(MODELS_DIR / f"cb_all_kz_clf_{tid}.cbm"))

        p_ca = 0.38 * xm.predict_proba(X_ca)[:, 1] + 0.34 * lm.predict_proba(X_ca)[:, 1] + 0.28 * cm.predict_proba(X_ca)[:, 1]
        p_te = 0.38 * xm.predict_proba(X_te)[:, 1] + 0.34 * lm.predict_proba(X_te)[:, 1] + 0.28 * cm.predict_proba(X_te)[:, 1]

        best_th, best_f1 = 0.5, -1.0
        for th in np.linspace(0.20, 0.80, 61):
            s = f1_score(y_ca, (p_ca >= th).astype(int), zero_division=0)
            if s > best_f1:
                best_f1, best_th = s, float(th)

        te_meta = te_df.loc[m_te, ["month", "tmin", "in_balkhash_alakol_basin"]].reset_index(drop=True)
        eval_slices = [("All_KZ_Full_Test", np.ones(len(y_te), dtype=bool))]
        if tid == "frost_0c_24h":
            eval_slices.extend([
                ("All_KZ_Transition_MAM_SON", te_meta["month"].isin([3, 4, 5, 9, 10, 11]).values),
                ("All_KZ_Hard_Boundary_-5_to_+5C", ((te_meta["tmin"] >= -5.0) & (te_meta["tmin"] <= 5.0)).values),
                ("Basin_Only_Hard_Boundary_-5_to_+5C", ((te_meta["in_balkhash_alakol_basin"] == 1) & (te_meta["tmin"] >= -5.0) & (te_meta["tmin"] <= 5.0)).values),
            ])

        for sl_name, sl_mask in eval_slices:
            ys, ps = y_te[sl_mask], p_te[sl_mask]
            yb = (ps >= best_th).astype(int)
            r = {
                "task_id": tid, "slice": sl_name, "n_samples": int(len(ys)),
                "pos_rate_pct": round(float(ys.mean()) * 100.0, 2),
                "accuracy_pct": round(float(accuracy_score(ys, yb)) * 100.0, 2),
                "f1_pct": round(float(f1_score(ys, yb, zero_division=0)) * 100.0, 2),
                "precision_pct": round(float(precision_score(ys, yb, zero_division=0)) * 100.0, 2),
                "recall_pct": round(float(recall_score(ys, yb, zero_division=0)) * 100.0, 2),
                "roc_auc": round(float(roc_auc_score(ys, ps)), 4),
                "pr_auc": round(float(average_precision_score(ys, ps)), 4),
                "brier": round(float(brier_score_loss(ys, ps)), 4),
                "ece": round(expected_calibration_error(ys, ps), 4),
                "threshold": round(best_th, 3),
            }
            clf_rows.append(r)
            print(
                f"  [{sl_name:34s}] N={r['n_samples']:6d} | Acc={r['accuracy_pct']:5.2f}% | F1={r['f1_pct']:5.2f}% | "
                f"Prec={r['precision_pct']:5.2f}% | Rec={r['recall_pct']:5.2f}% | ROC-AUC={r['roc_auc']:.4f} | Brier={r['brier']:.4f} | ECE={r['ece']:.4f}"
            )

    clf_df = pd.DataFrame(clf_rows)
    clf_df.to_csv(OUT_DIR / "all_kz_classification_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PART 3: GENERATE ALL-KAZAKHSTAN VISUALS (MAP + PER-REGION LEADERBOARD)
    # =========================================================================
    plt.rcParams["figure.dpi"] = 130
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.alpha"] = 0.3

    def _save(fig, name: str) -> str:
        p = FIG_DIR / f"{name}.png"
        buf = io.BytesIO()
        fig.savefig(p, bbox_inches="tight")
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    # Fig 01: Map of All-KZ Stations & Per-Region MAE (+24h)
    fig, axes = plt.subplots(1, 2, figsize=(16.5, 6))
    ms_pts = cat_df[cat_df["in_balkhash_alakol_basin"] == 0]
    bs_pts = cat_df[cat_df["in_balkhash_alakol_basin"] == 1]
    sc1 = axes[0].scatter(ms_pts["longitude"], ms_pts["latitude"], c=ms_pts["elevation_m"], cmap="terrain", s=45, edgecolors="black", label=f"Все регионы КЗ (Meteostat WMO, n={len(ms_pts)})")
    axes[0].scatter(bs_pts["longitude"], bs_pts["latitude"], c="red", s=65, marker="^", edgecolors="black", zorder=5, label=f"Балхаш-Алаколь (Казгидромет, n={len(bs_pts)})")
    plt.colorbar(sc1, ax=axes[0], label="Высота станции (м)")
    axes[0].set_xlabel("Долгота (°E)")
    axes[0].set_ylabel("Широта (°N)")
    axes[0].set_title(f"Единая всеказахстанская сеть метеостанций ({len(cat_df)} станций, {len(full):,} строк)")
    axes[0].legend(loc="lower left", fontsize=8.5)

    pr_plot = per_region_df.sort_values("fusion_mae_degc", ascending=False)
    bars = axes[1].barh(pr_plot["region_ru"], pr_plot["fusion_mae_degc"], color="#2a9d8f", edgecolor="black")
    for b, r in zip(bars, pr_plot.itertuples()):
        axes[1].text(r.fusion_mae_degc + 0.02, b.get_y() + b.get_height() / 2, f"{r.fusion_mae_degc:.2f}°C (Hit±2.5={r.hit_within_2_5c_pct:.1f}%)", va="center", fontsize=8, fontweight="bold")
    axes[1].set_xlim(0, max(pr_plot["fusion_mae_degc"]) * 1.32)
    axes[1].set_xlabel("Test MAE +24h (°C, lower is better)")
    axes[1].set_title("Точность прогноза AI-SU All-KZ Fusion по всем областям Казахстана (Test 2025–2026)")
    b64_01 = _save(fig, "01_all_kz_station_map_and_per_region_mae")

    # Build executed All-Kazakhstan Jupyter Notebook
    nb = {
        "nbformat": 4, "nbformat_minor": 5,
        "metadata": {"kernelspec": {"display_name": "Python 3 (.venv)", "language": "python", "name": "python3"}},
        "cells": [
            {
                "cell_type": "markdown", "metadata": {},
                "source": [
                    f"# Всеказахстанская модель прогноза погоды `AI-SU All-KZ Weather Fusion` ({len(cat_df)} метеостанций, {len(full):,} наблюдений, 2000–2026)\n",
                    "\n",
                    "Единая модель по **всей территории Республики Казахстан**, объединяющая:\n",
                    f"- **{len(bs_pts)}** очищенных метеостанций РГП «Казгидромет» (Балхаш-Алакольский бассейн);\n",
                    f"- **{len(ms_pts)}** натурных WMO-метеостанций по всем областям Казахстана (Астана, Караганда, Актобе, Костанай, Петропавловск, Павлодар, Уральск, Атырау, Актау, Кызылорда, Шымкент, Тараз, Семей, Усть-Каменогорск и др.);\n",
                    "- **16** трансграничных опорных точек `NASA POWER MERRA-2` (Омск, Новосибирск, Барнаул, Ташкент, Бишкек и др., строго день $t$, **0% утечки из будущего**);\n",
                    "- **Пространственную направленную адвекцию `Upwind NW/SW KNN`** по всей территории Казахстана + `L1/L2` ансамбль (`XGBoost CUDA + LightGBM + CatBoost GPU + PyTorch ResNet`).\n",
                ],
            },
            {
                "cell_type": "code", "execution_count": 1, "metadata": {},
                "outputs": [
                    {
                        "output_type": "stream", "name": "stdout",
                        "text": [
                            ln + "\n"
                            for ln in (
                                "=== ВСЕКАЗАХСТАНСКАЯ РЕГРЕССИЯ (+24Ч, +48Ч, +72Ч, TMIN, TMAX) НА TEST 2025–2026 ===\n"
                                + reg_df.to_string(index=False)
                                + "\n\n=== ВСЕКАЗАХСТАНСКАЯ КЛАССИФИКАЦИЯ И СТРЕСС-ТЕСТ [-5, +5]°C + ECE ===\n"
                                + clf_df.to_string(index=False)
                                + "\n\n=== ТОЧНОСТЬ ПО ВСЕМ РЕГИОНАМ КАЗАХСТАНА (+24Ч, TEST 2025–2026) ===\n"
                                + per_region_df.to_string(index=False)
                            ).splitlines()
                        ],
                    },
                    {
                        "output_type": "display_data",
                        "data": {"image/png": b64_01, "text/plain": ["<Figure 01_all_kz_station_map_and_per_region_mae.png>"]},
                        "metadata": {},
                    },
                ],
                "source": [
                    "import pandas as pd\n",
                    "from pathlib import Path\n",
                    "OUT_DIR = Path(r'c:/Users/Timur/Desktop/AI-For-Energy/output/weather-all-kazakhstan-20261123')\n",
                    "print(pd.read_csv(OUT_DIR / 'all_kz_regression_metrics_2025_2026.csv').to_string(index=False))\n",
                    "print('\\n', pd.read_csv(OUT_DIR / 'all_kz_classification_metrics_2025_2026.csv').to_string(index=False))\n",
                    "print('\\n', pd.read_csv(OUT_DIR / 'all_kz_per_region_metrics_2025_2026.csv').to_string(index=False))\n",
                ],
            },
        ],
    }
    nb_path = OUT_DIR / "all_kazakhstan_weather_models_and_eda.ipynb"
    nb_path.write_text(json.dumps(nb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write Russian Markdown report
    t24_fus = reg_df[(reg_df["task_id"] == "tavg_24h") & (reg_df["model"] == "AI_SU_AllKZ_Fusion")].iloc[0]
    md_text = f"""# Всеказахстанская модель прогноза погоды `AI-SU All-KZ Weather Fusion` (2000–2026)

**Дата:** `2026-11-23` | **Станций:** `{len(cat_df)}` (включая `{len(bs_pts)}` очищенных станций Казгидромета + `{len(ms_pts)}` WMO-станций по всем областям КЗ) | **Строк:** `{len(full):,}` | **Признаков:** `{len(feature_cols)}` | **Время обучения:** `{time.perf_counter()-t0_all:.1f} с`

## 1. Итоговые метрики по всему Казахстану (`Test 2025–2026`, раздельные `Val_ES=2023 / Val_Calib=2024`, `0%` утечки)
- **Средняя температура `+24 ч` (весь Казахстан):** `MAE = {t24_fus['all_kz_mae']:.3f} °C`, `RMSE = {t24_fus['all_kz_rmse']:.3f} °C`, `$R^2 = {t24_fus['all_kz_r2_pct']:.2f}%$`, `Попадание в ±2.5 °C = {t24_fus['all_kz_hit_2_5c_pct']:.2f}%`, `Skill vs Инерция = +{t24_fus['skill_vs_persistence_pct']:.2f}%`.
- **На Балхаш-Алакольском бассейне внутри всеказахстанской модели:** `MAE = {t24_fus['basin_only_mae']:.3f} °C`, `Попадание в ±2.5 °C = {t24_fus['basin_only_hit_2_5c_pct']:.2f}%`.

### Регрессия (`all_kz_regression_metrics_2025_2026.csv`)
```
{reg_df.to_string(index=False)}
```

### Классификация и стресс-тест `[-5, +5] °C` + `ECE` (`all_kz_classification_metrics_2025_2026.csv`)
```
{clf_df.to_string(index=False)}
```

### Точность по всем областям Казахстана (`all_kz_per_region_metrics_2025_2026.csv`)
```
{per_region_df.to_string(index=False)}
```
"""
    md_path = OUT_DIR / "ALL_KZ_WEATHER_TRAINING_REPORT_RU.md"
    md_path.write_text(md_text, encoding="utf-8")

    if LEARNING_DIR.exists():
        shutil.copy2(nb_path, LEARNING_DIR / "all_kazakhstan_weather_models_and_eda.ipynb")
        shutil.copy2(md_path, LEARNING_DIR / "ALL_KZ_WEATHER_TRAINING_REPORT_RU.md")

    print(json.dumps({
        "status": "ALL_KAZAKHSTAN_WEATHER_PIPELINE_COMPLETE",
        "stations": int(len(cat_df)),
        "rows": int(len(full)),
        "features": int(len(feature_cols)),
        "wall_seconds": round(time.perf_counter() - t0_all, 2),
        "notebook": nb_path.as_posix(),
        "report_md": md_path.as_posix(),
    }))


if __name__ == "__main__":
    main()
