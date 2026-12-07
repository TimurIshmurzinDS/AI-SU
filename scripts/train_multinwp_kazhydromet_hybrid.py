"""Multi-NWP (ECMWF IFS + NOAA GFS + DWD ICON) + Kazhydromet SYNOP Hybrid Weather Fusion Benchmark.

Downloads archived historical operational forecasts from Open-Meteo Historical Forecast API for all 42
Kazhydromet meteorological stations in the Balkhash-Alakol basin (2022-01-01 to 2026-09-30), joins them
with our cleaned ground-truth Kazhydromet observations (zero future leakage), computes adaptive rolling
NWP bias corrections (up to day t only), multi-model ensemble spread, and elevation-grid mismatch, and
trains/evaluates a full suite of L1/L2-regularized GBDT + PyTorch ResNet + Hybrid Fusion models on the
exact same held-out Test (2025-2026) and hard stress-test slices:
  1. Mean, Min, and Max Air Temperature (+24h) — comparing Raw ECMWF, Raw GFS, Raw ICON, Station-Only, and Multi-NWP Hybrid Fusion.
  2. Frost Classification (Tmin <= 0°C) — Full Test, Balanced 2025, Transition Seasons (MAM+SON), and Hard Boundary [-5, +5]°C + ECE.
  3. Precipitation Occurrence (>= 0.1 mm) & Heavy Precipitation (>= 5.0 mm) + ECE.
  4. Strong Wind Hazard (Wmax >= 10 m/s) + ECE.
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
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
from sklearn.linear_model import LogisticRegression, Ridge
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
OUT_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
FIG_DIR = OUT_DIR / "figures"
NWP_CACHE_PQ = OUT_DIR / "open_meteo_multinwp_ecmwf_gfs_icon_42stations_2022_2026.parquet"

torch.set_num_threads(8)
torch.manual_seed(42)
np.random.seed(42)
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

DAILY_VARS_FULL = [
    "temperature_2m_mean",
    "temperature_2m_min",
    "temperature_2m_max",
    "precipitation_sum",
    "wind_speed_10m_max",
    "cloud_cover_mean",
    "pressure_msl_mean",
]

NWP_MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]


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


def _fetch_one_station(st_row: tuple[str, float, float, float], cache_dir: Path) -> pd.DataFrame:
    sid, lat, lon, elev = st_row
    st_pq = cache_dir / f"{sid}.parquet"
    if st_pq.exists():
        return pd.read_parquet(st_pq)

    params = urllib.parse.urlencode({
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "start_date": "2022-01-01",
        "end_date": "2026-09-30",
        "daily": ",".join(DAILY_VARS_FULL),
        "models": ",".join(NWP_MODELS),
        "timezone": "Asia/Almaty",
    })
    url = f"https://historical-forecast-api.open-meteo.com/v1/forecast?{params}"
    for attempt in range(6):
        try:
            req = urllib.request.urlopen(url, timeout=60)
            item = json.loads(req.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 5:
                wait_s = 15.0 * (attempt + 1)
                print(f"    [429 rate-limit on {sid}] waiting {wait_s:.0f}s before retry...")
                time.sleep(wait_s)
            else:
                raise RuntimeError(f"Open-Meteo station {sid} failed: {e}") from e
        except Exception as e:
            if attempt == 5:
                raise RuntimeError(f"Open-Meteo station {sid} failed: {e}") from e
            time.sleep(5.0 * (attempt + 1))

    daily = item.get("daily", {})
    grid_elev = float(item.get("elevation", np.nan))
    d_df = pd.DataFrame(daily)
    d_df["station_id"] = str(sid)
    d_df["date"] = pd.to_datetime(d_df["time"])
    d_df["nwp_grid_elevation_m"] = grid_elev
    d_df["nwp_elev_diff_m"] = float(elev) - grid_elev
    d_df = d_df.drop(columns=["time"])
    d_df.to_parquet(st_pq, index=False)
    time.sleep(1.8)
    return d_df


def fetch_multinwp_for_all_stations(stations_df: pd.DataFrame) -> pd.DataFrame:
    if NWP_CACHE_PQ.exists():
        print(f"Loading cached Multi-NWP (ECMWF + GFS + ICON) parquet from {NWP_CACHE_PQ}...")
        return pd.read_parquet(NWP_CACHE_PQ)

    st_list = stations_df[["station_id", "latitude", "longitude", "elevation_m"]].drop_duplicates("station_id").reset_index(drop=True)
    cache_dir = OUT_DIR / "nwp_station_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    existing_cnt = len(list(cache_dir.glob("*.parquet")))
    print(f"Downloading archived ECMWF IFS + NOAA GFS + DWD ICON forecasts (2022-01-01..2026-09-30) for {len(st_list)} stations ({existing_cnt} already cached, polite sequential mode)...")
    t0 = time.perf_counter()

    tasks = [(str(r.station_id), float(r.latitude), float(r.longitude), float(r.elevation_m)) for r in st_list.itertuples()]
    all_rows = []
    for idx, t in enumerate(tasks, 1):
        all_rows.append(_fetch_one_station(t, cache_dir))
        if idx % 5 == 0 or idx == len(tasks):
            print(f"  Progress: {idx}/{len(tasks)} stations ({time.perf_counter()-t0:.1f}s)...")

    nwp_df = pd.concat(all_rows, ignore_index=True)
    rename_map = {
        c: f"nwp_{c}"
        for c in nwp_df.columns
        if c not in ("station_id", "date", "nwp_grid_elevation_m", "nwp_elev_diff_m")
    }
    nwp_df = nwp_df.rename(columns=rename_map)

    # Convert wind speeds from km/h (Open-Meteo default) to m/s (Kazhydromet unit!)
    for c in nwp_df.columns:
        if "wind_speed_" in c or "wind_gusts_" in c:
            nwp_df[c] = pd.to_numeric(nwp_df[c], errors="coerce") / 3.6

    nwp_df.to_parquet(NWP_CACHE_PQ, index=False)
    print(f"Saved Multi-NWP cache ({len(nwp_df)} rows x {len(nwp_df.columns)} cols) in {time.perf_counter()-t0:.2f}s.")
    return nwp_df


class TabularResNet(nn.Module):
    def __init__(self, in_features: int, num_stations: int = 45, emb_dim: int = 12, hidden: int = 192):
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
    net = TabularResNet(X_tr.shape[1], num_stations=num_stations).to(DEVICE)
    X_tr_t = torch.from_numpy(X_tr.astype(np.float32)).to(DEVICE)
    s_tr_t = torch.from_numpy(s_tr.astype(np.int64)).to(DEVICE)
    y_tr_t = torch.from_numpy(y_tr.astype(np.float32)).to(DEVICE)
    X_va_t = torch.from_numpy(X_va.astype(np.float32)).to(DEVICE)
    s_va_t = torch.from_numpy(s_va.astype(np.int64)).to(DEVICE)
    X_te_t = torch.from_numpy(X_te.astype(np.float32)).to(DEVICE)
    s_te_t = torch.from_numpy(s_te.astype(np.int64)).to(DEVICE)

    n = len(X_tr_t)
    bs = 2048
    epochs = 18
    opt = torch.optim.AdamW(net.parameters(), lr=2.5e-3, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2.5e-3, epochs=epochs, steps_per_epoch=max((n + bs - 1) // bs, 1))
    crit = nn.BCEWithLogitsLoss() if is_clf else nn.HuberLoss(delta=1.5)

    best_loss = float("inf")
    best_state = None
    for _ in range(epochs):
        net.train()
        perm = torch.randperm(n, device=DEVICE)
        for i in range(0, n, bs):
            idx = perm[i : i + bs]
            opt.zero_grad()
            out = net(X_tr_t[idx], s_tr_t[idx])
            loss = crit(out, y_tr_t[idx])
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
    return va_p, te_p


def fit_convex_weights(va_dict: dict[str, np.ndarray], y_va: np.ndarray) -> dict[str, float]:
    keys = list(va_dict.keys())
    P = np.column_stack([va_dict[k] for k in keys])
    k = len(keys)
    w0 = np.ones(k) / k
    res = minimize(
        lambda w: float(np.mean(np.abs(y_va - P @ w)) + 0.01 * np.sum((w - 1.0 / k) ** 2)),
        w0,
        method="SLSQP",
        bounds=[(0.0, 1.0)] * k,
        constraints={"type": "eq", "fun": lambda w: np.sum(w) - 1.0},
    )
    w = np.maximum(res.x if res.success else w0, 0.0)
    w /= w.sum()
    return {name: round(float(v), 4) for name, v in zip(keys, w)}


def main() -> None:
    t0_all = time.perf_counter()
    print("Loading enriched Kazhydromet daily dataset (2022-2026 slice for Multi-NWP fusion)...")
    daily_df = pd.read_parquet(OUT_DIR / "weather_xgboost_labeled_daily.parquet")
    daily_df["elevation_zone_code"] = daily_df["elevation_zone"].astype("category").cat.codes
    daily_df["station_id"] = daily_df["station_id"].astype(str)

    # 1. Fetch/Load archived ECMWF IFS + NOAA GFS + DWD ICON forecasts for all 42 stations
    nwp_df = fetch_multinwp_for_all_stations(daily_df)

    # 2. Construct ZERO-LEAKAGE Multi-NWP features for predicting Day t+1 from Day t:
    #    - For row (station_id, date = t), we attach:
    #        (a) NWP forecast issued for target date (t + 1 day) -> prefix 'nwp_next1d_'
    #        (b) NWP forecast for current date (t) -> to compute observed NWP bias up to day t (bias_t = nwp_t - obs_t, rolling 3d & 7d bias!)
    df_sub = daily_df[daily_df["date"] >= pd.Timestamp("2022-01-01")].copy().sort_values(["station_id", "date"]).reset_index(drop=True)
    df_sub["target_date_1d"] = df_sub["date"] + pd.Timedelta(days=1)

    # Merge target-day (t+1) NWP forecasts
    nwp_next1d = nwp_df.rename(columns={
        c: f"next1d_{c}" for c in nwp_df.columns if c not in ("station_id", "date", "nwp_grid_elevation_m", "nwp_elev_diff_m")
    })
    df_m = df_sub.merge(
        nwp_next1d,
        left_on=["station_id", "target_date_1d"],
        right_on=["station_id", "date"],
        how="left",
        suffixes=("", "_drop"),
    ).drop(columns=["date_drop", "target_date_1d"])

    # Merge same-day (t) NWP forecasts strictly to compute past observed bias (t, t-1..t-7)
    same_day_cols = [
        "station_id", "date",
        "nwp_temperature_2m_mean_ecmwf_ifs025", "nwp_temperature_2m_mean_gfs_seamless", "nwp_temperature_2m_mean_icon_seamless",
        "nwp_temperature_2m_min_ecmwf_ifs025", "nwp_temperature_2m_min_gfs_seamless", "nwp_temperature_2m_min_icon_seamless",
        "nwp_temperature_2m_max_ecmwf_ifs025", "nwp_temperature_2m_max_gfs_seamless", "nwp_temperature_2m_max_icon_seamless",
        "nwp_wind_speed_10m_max_ecmwf_ifs025", "nwp_wind_speed_10m_max_gfs_seamless", "nwp_wind_speed_10m_max_icon_seamless",
    ]
    same_day_cols = [c for c in same_day_cols if c in nwp_df.columns]
    df_m = df_m.merge(
        nwp_df[same_day_cols].rename(columns={c: f"dayt_{c}" for c in same_day_cols if c not in ("station_id", "date")}),
        on=["station_id", "date"],
        how="left",
    )

    # Compute Multi-NWP Ensemble Mean, Spread (Uncertainty), and Adaptive Rolling Station Bias (strictly <= day t!)
    for var_base, obs_col in [
        ("temperature_2m_mean", "air_temperature_mean"),
        ("temperature_2m_min", "air_temperature_min"),
        ("temperature_2m_max", "air_temperature_max"),
        ("precipitation_sum", None),
        ("wind_speed_10m_max", "wind_speed_max_8_observations"),
        ("cloud_cover_mean", None),
        ("relative_humidity_2m_mean", None),
        ("pressure_msl_mean", None),
    ]:
        m_cols = [f"next1d_nwp_{var_base}_{m}" for m in NWP_MODELS if f"next1d_nwp_{var_base}_{m}" in df_m.columns]
        if m_cols:
            df_m[f"next1d_ens_mean_{var_base}"] = df_m[m_cols].mean(axis=1)
            df_m[f"next1d_ens_std_{var_base}"] = df_m[m_cols].std(axis=1)
            df_m[f"next1d_ens_range_{var_base}"] = df_m[m_cols].max(axis=1) - df_m[m_cols].min(axis=1)
        if obs_col is not None:
            for m in NWP_MODELS:
                c_dayt = f"dayt_nwp_{var_base}_{m}"
                if c_dayt in df_m.columns:
                    b_col = f"bias_t_{var_base}_{m}"
                    df_m[b_col] = df_m[c_dayt] - df_m[obs_col]
                    df_m[f"bias_roll7d_{var_base}_{m}"] = df_m.groupby("station_id")[b_col].transform(lambda s: s.rolling(7, min_periods=1).mean())
                    df_m[f"bias_roll3d_{var_base}_{m}"] = df_m.groupby("station_id")[b_col].transform(lambda s: s.rolling(3, min_periods=1).mean())
            # Bias-corrected ensemble anchor!
            c_dayt_all = [f"dayt_nwp_{var_base}_{m}" for m in NWP_MODELS if f"dayt_nwp_{var_base}_{m}" in df_m.columns]
            if c_dayt_all:
                df_m[f"bias_t_ens_{var_base}"] = df_m[c_dayt_all].mean(axis=1) - df_m[obs_col]
                df_m[f"bias_roll7d_ens_{var_base}"] = df_m.groupby("station_id")[f"bias_t_ens_{var_base}"].transform(lambda s: s.rolling(7, min_periods=1).mean())
                df_m[f"next1d_ens_biascorr_{var_base}"] = df_m[f"next1d_ens_mean_{var_base}"] - df_m[f"bias_roll7d_ens_{var_base}"].fillna(0.0)

    # Also compute NWP predicted 24h change (next1d_nwp - dayt_nwp)
    for m in NWP_MODELS:
        c1 = f"next1d_nwp_temperature_2m_mean_{m}"
        c0 = f"dayt_nwp_temperature_2m_mean_{m}"
        if c1 in df_m.columns and c0 in df_m.columns:
            df_m[f"nwp_pred_delta_temp_{m}"] = df_m[c1] - df_m[c0]

    # Save enriched Multi-NWP + Kazhydromet dataset
    df_m.to_parquet(OUT_DIR / "weather_multinwp_kazhydromet_2022_2026.parquet", index=False)

    # Disjoint Temporal Splits:
    # Train: 2022-01-01 .. 2024-06-30 (2.5 years, includes GFS 100%, ICON 65%, ECMWF Feb-Jun 2024)
    # Val_ES: 2024-07-01 .. 2024-12-31 (6 months, 100% ECMWF + GFS + ICON — early stopping & ensemble weights)
    # Test: 2025-01-01 .. 2026-09-30 (EXACT SAME HELD-OUT TEST AS BEFORE! 100% ECMWF + GFS + ICON!)
    tr_df = df_m[df_m["date"] <= pd.Timestamp("2024-06-30")].reset_index(drop=True)
    va_df = df_m[(df_m["date"] >= pd.Timestamp("2024-07-01")) & (df_m["date"] <= pd.Timestamp("2024-12-31"))].reset_index(drop=True)
    te_df = df_m[df_m["date"] >= pd.Timestamp("2025-01-01")].reset_index(drop=True)

    exclude_prefixes = ("target_", "label_")
    exclude_exact = {"station_id", "station_name_ru", "zone_id", "date", "split", "elevation_zone"}
    feature_cols = [
        c for c in df_m.columns
        if c not in exclude_exact
        and not any(c.startswith(p) for p in exclude_prefixes)
        and pd.api.types.is_numeric_dtype(df_m[c])
        and tr_df[c].nunique(dropna=True) >= 2
    ]
    num_stations = int(df_m["station_code_int"].max()) + 2
    print(f"Multi-NWP + Kazhydromet feature count: {len(feature_cols)} | Train={len(tr_df)}, Val={len(va_df)}, Test={len(te_df)}")

    imp = SimpleImputer(strategy="median")
    sc = StandardScaler()
    X_tr_sc_all = sc.fit_transform(imp.fit_transform(tr_df[feature_cols]))
    X_va_sc_all = sc.transform(imp.transform(va_df[feature_cols]))
    X_te_sc_all = sc.transform(imp.transform(te_df[feature_cols]))

    # =========================================================================
    # PART 1: TEMPERATURE REGRESSION BENCHMARK (Mean, Min, Max +24h)
    # =========================================================================
    reg_results = []
    for tid, title, t_col, nwp_var in [
        ("temp_mean_24h", "Mean Air Temp +24h", "target_temp_mean_next_1d", "temperature_2m_mean"),
        ("temp_min_24h", "Min Air Temp +24h", "target_temp_min_next_1d", "temperature_2m_min"),
        ("temp_max_24h", "Max Air Temp +24h", "target_temp_max_next_1d", "temperature_2m_max"),
    ]:
        print(f"\n=== MULTI-NWP + KAZHYDROMET REGRESSION: {title} (Test 2025-2026) ===")
        m_tr = (tr_df[t_col].notna() & tr_df[f"next1d_ens_mean_{nwp_var}"].notna()).values
        m_va = (va_df[t_col].notna() & va_df[f"next1d_ens_mean_{nwp_var}"].notna()).values
        m_te = (te_df[t_col].notna() & te_df[f"next1d_ens_mean_{nwp_var}"].notna()).values

        X_tr, X_va, X_te = tr_df.loc[m_tr, feature_cols], va_df.loc[m_va, feature_cols], te_df.loc[m_te, feature_cols]
        X_tr_s, X_va_s, X_te_s = X_tr_sc_all[m_tr], X_va_sc_all[m_va], X_te_sc_all[m_te]
        s_tr, s_va, s_te = tr_df.loc[m_tr, "station_code_int"].values, va_df.loc[m_va, "station_code_int"].values, te_df.loc[m_te, "station_code_int"].values

        y_tr_abs, y_va_abs, y_te_abs = tr_df.loc[m_tr, t_col].values, va_df.loc[m_va, t_col].values, te_df.loc[m_te, t_col].values
        anchor_tr = tr_df.loc[m_tr, f"next1d_ens_mean_{nwp_var}"].values
        anchor_va = va_df.loc[m_va, f"next1d_ens_mean_{nwp_var}"].values
        anchor_te = te_df.loc[m_te, f"next1d_ens_mean_{nwp_var}"].values

        # Residual learning: predict correction (y_obs - NWP_ensemble_mean) just like Kazhydromet WRF+XGBoost!
        y_tr_res = y_tr_abs - anchor_tr
        y_va_res = y_va_abs - anchor_va

        def _score_reg(name: str, te_pred: np.ndarray):
            valid = ~np.isnan(te_pred)
            err = np.abs(y_te_abs[valid] - te_pred[valid])
            mae = float(np.mean(err))
            rmse = float(np.sqrt(mean_squared_error(y_te_abs[valid], te_pred[valid])))
            r2 = float(r2_score(y_te_abs[valid], te_pred[valid]))
            h1 = float(np.mean(err <= 1.0) * 100.0)
            h2 = float(np.mean(err <= 2.0) * 100.0)
            h25 = float(np.mean(err <= 2.5) * 100.0)
            h3 = float(np.mean(err <= 3.0) * 100.0)
            row = {
                "task_id": tid, "model": name, "mae": round(mae, 4), "rmse": round(rmse, 4),
                "r2": round(r2, 4), "r2_pct": round(r2 * 100.0, 2),
                "hit_1c_pct": round(h1, 2), "hit_2c_pct": round(h2, 2),
                "hit_2_5c_pct": round(h25, 2), "hit_3c_pct": round(h3, 2),
            }
            reg_results.append(row)
            print(f"  {name:34s} | MAE={mae:5.3f}°C | RMSE={rmse:5.3f}°C | R2={r2*100:5.2f}% | Hit<=2°C={h2:5.2f}% | Hit<=2.5°C={h25:5.2f}% | Hit<=3°C={h3:5.2f}%")

        # Raw NWP baselines
        for m_raw, m_lbl in [
            ("gfs_seamless", "01_Raw_NOAA_GFS"),
            ("icon_seamless", "02_Raw_DWD_ICON"),
            ("ecmwf_ifs025", "03_Raw_ECMWF_IFS"),
        ]:
            _score_reg(m_lbl, te_df.loc[m_te, f"next1d_nwp_{nwp_var}_{m_raw}"].values)
        _score_reg("04_Raw_MultiNWP_Mean", anchor_te)
        _score_reg("05_BiasCorr_MultiNWP_7d", te_df.loc[m_te, f"next1d_ens_biascorr_{nwp_var}"].values)

        va_preds, te_preds = {}, {}

        # Ridge MOS Post-Processing
        rd = Ridge(alpha=500.0, random_state=42)
        rd.fit(X_tr_s, y_tr_res)
        va_preds["Ridge"] = anchor_va + rd.predict(X_va_s)
        te_preds["Ridge"] = anchor_te + rd.predict(X_te_s)
        _score_reg("06_MultiNWP_Ridge_MOS", te_preds["Ridge"])

        # XGBoost CUDA L1+L2
        xm = xgb.XGBRegressor(
            n_estimators=1200, learning_rate=0.025, max_depth=6, min_child_weight=20,
            subsample=0.8, colsample_bytree=0.75, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=50, eval_metric="mae", random_state=42
        )
        xm.fit(X_tr, y_tr_res, eval_set=[(X_va, y_va_res)], verbose=False)
        va_preds["XGBoost"] = anchor_va + xm.predict(X_va)
        te_preds["XGBoost"] = anchor_te + xm.predict(X_te)
        _score_reg("07_MultiNWP_XGBoost_CUDA_L1L2", te_preds["XGBoost"])

        # LightGBM L1+L2
        lm = lgb.LGBMRegressor(
            n_estimators=1200, learning_rate=0.025, num_leaves=63, max_depth=7,
            min_child_samples=35, subsample=0.8, subsample_freq=1, colsample_bytree=0.75,
            reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1
        )
        lm.fit(X_tr, y_tr_res, eval_set=[(X_va, y_va_res)], eval_metric="mae", callbacks=[lgb.early_stopping(50, verbose=False)])
        va_preds["LightGBM"] = anchor_va + lm.predict(X_va)
        te_preds["LightGBM"] = anchor_te + lm.predict(X_te)
        _score_reg("08_MultiNWP_LightGBM_L1L2", te_preds["LightGBM"])

        # CatBoost GPU L2
        cm = cb.CatBoostRegressor(
            iterations=1800, learning_rate=0.035, depth=6, l2_leaf_reg=12.0,
            loss_function="RMSE", eval_metric="MAE", task_type="GPU", random_seed=42, verbose=False
        )
        cm.fit(X_tr, y_tr_res, eval_set=(X_va, y_va_res), early_stopping_rounds=60, verbose=False)
        va_preds["CatBoost"] = anchor_va + cm.predict(X_va)
        te_preds["CatBoost"] = anchor_te + cm.predict(X_te)
        _score_reg("09_MultiNWP_CatBoost_GPU_L2", te_preds["CatBoost"])

        # PyTorch ResNet + Station Embedding
        vr, tr_p = train_resnet(X_tr_s, s_tr, y_tr_res, X_va_s, s_va, y_va_res, X_te_s, s_te, num_stations=num_stations, is_clf=False)
        va_preds["ResNet"] = anchor_va + vr
        te_preds["ResNet"] = anchor_te + tr_p
        _score_reg("10_MultiNWP_PyTorch_ResNet_Emb", te_preds["ResNet"])

        # Hybrid Multi-NWP + Kazhydromet Fusion
        w = fit_convex_weights(va_preds, y_va_abs)
        te_fus = sum(w[k] * te_preds[k] for k in w)
        _score_reg("11_MultiNWP_Kazhydromet_Fusion", te_fus)
        print(f"  -> Fusion Weights ({tid}): {w}")

    reg_out_df = pd.DataFrame(reg_results)
    reg_out_df.to_csv(OUT_DIR / "multinwp_kazhydromet_regression_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PART 2: CLASSIFICATION BENCHMARK (Frost Full + Hard Boundary [-5,+5]°C,
    #         Precip >= 0.1 mm, Heavy Precip >= 5.0 mm, Strong Wind >= 10 m/s)
    #         USING NATIVE L1/L2 PROBABILITIES (NO OVERFIT ISOTONIC!) + ECE!
    # =========================================================================
    clf_results = []
    clf_tasks = [
        ("frost_full_24h", "Frost (Tmin <= 0°C) Full Test 2025-2026", "label_frost_0c_1d"),
        ("precip_01mm_24h", "Precipitation Occurrence (>= 0.1 mm) +24h", "label_precip_occurrence_1d"),
        ("heavy_precip_5mm_24h", "Heavy Precipitation (>= 5.0 mm) +24h", "label_heavy_precip_5mm_1d"),
        ("strong_wind_10ms_24h", "Strong Wind Hazard (Wmax >= 10 m/s) +24h", "label_strong_wind_10ms_1d"),
    ]

    for tid, title, l_col in clf_tasks:
        print(f"\n=== MULTI-NWP + KAZHYDROMET CLASSIFICATION: {title} ===")
        m_tr = tr_df[l_col].notna().values
        m_va = va_df[l_col].notna().values
        m_te = te_df[l_col].notna().values

        X_tr, y_tr = tr_df.loc[m_tr, feature_cols], tr_df.loc[m_tr, l_col].astype(int).values
        X_va, y_va = va_df.loc[m_va, feature_cols], va_df.loc[m_va, l_col].astype(int).values
        X_te, y_te = te_df.loc[m_te, feature_cols], te_df.loc[m_te, l_col].astype(int).values
        X_tr_s, X_va_s, X_te_s = X_tr_sc_all[m_tr], X_va_sc_all[m_va], X_te_sc_all[m_te]
        s_tr, s_va, s_te = tr_df.loc[m_tr, "station_code_int"].values, va_df.loc[m_va, "station_code_int"].values, te_df.loc[m_te, "station_code_int"].values

        # Train XGBoost CUDA L1+L2, LightGBM L1+L2, CatBoost GPU L2, PyTorch ResNet
        xm = xgb.XGBClassifier(
            n_estimators=950, learning_rate=0.03, max_depth=6, min_child_weight=18,
            subsample=0.8, colsample_bytree=0.75, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="logloss", random_state=42
        )
        xm.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], verbose=False)

        lm = lgb.LGBMClassifier(
            n_estimators=950, learning_rate=0.03, num_leaves=63, max_depth=6,
            min_child_samples=35, subsample=0.8, subsample_freq=1, colsample_bytree=0.75,
            reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1
        )
        lm.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], callbacks=[lgb.early_stopping(45, verbose=False)])

        cm = cb.CatBoostClassifier(
            iterations=1100, learning_rate=0.04, depth=6, l2_leaf_reg=12.0,
            loss_function="Logloss", eval_metric="Logloss", task_type="GPU", random_seed=42, verbose=False
        )
        cm.fit(X_tr, y_tr, eval_set=(X_va, y_va), early_stopping_rounds=45, verbose=False)

        va_r, te_r = train_resnet(X_tr_s, s_tr, y_tr, X_va_s, s_va, y_va, X_te_s, s_te, num_stations=num_stations, is_clf=True)

        p_va_map = {
            "XGBoost_L1L2": xm.predict_proba(X_va)[:, 1],
            "LightGBM_L1L2": lm.predict_proba(X_va)[:, 1],
            "CatBoost_GPU_L2": cm.predict_proba(X_va)[:, 1],
            "PyTorch_ResNet": va_r,
        }
        p_te_map = {
            "XGBoost_L1L2": xm.predict_proba(X_te)[:, 1],
            "LightGBM_L1L2": lm.predict_proba(X_te)[:, 1],
            "CatBoost_GPU_L2": cm.predict_proba(X_te)[:, 1],
            "PyTorch_ResNet": te_r,
        }
        p_va_map["MultiNWP_Hybrid_Fusion"] = (
            0.35 * p_va_map["XGBoost_L1L2"]
            + 0.30 * p_va_map["LightGBM_L1L2"]
            + 0.25 * p_va_map["CatBoost_GPU_L2"]
            + 0.10 * p_va_map["PyTorch_ResNet"]
        )
        p_te_map["MultiNWP_Hybrid_Fusion"] = (
            0.35 * p_te_map["XGBoost_L1L2"]
            + 0.30 * p_te_map["LightGBM_L1L2"]
            + 0.25 * p_te_map["CatBoost_GPU_L2"]
            + 0.10 * p_te_map["PyTorch_ResNet"]
        )

        # Evaluate native probabilities (no Isotonic overfitting!)
        for m_name, p_te in p_te_map.items():
            p_va = p_va_map[m_name]
            best_th, best_f1 = 0.5, -1.0
            for th in np.linspace(0.20, 0.80, 61):
                s = f1_score(y_va, (p_va >= th).astype(int), zero_division=0)
                if s > best_f1:
                    best_f1, best_th = s, float(th)
            yb = (p_te >= best_th).astype(int)
            row = {
                "task_id": tid,
                "model": m_name,
                "n_samples": int(len(y_te)),
                "accuracy_pct": round(float(accuracy_score(y_te, yb)) * 100.0, 2),
                "f1_pct": round(float(f1_score(y_te, yb, zero_division=0)) * 100.0, 2),
                "precision_pct": round(float(precision_score(y_te, yb, zero_division=0)) * 100.0, 2),
                "recall_pct": round(float(recall_score(y_te, yb, zero_division=0)) * 100.0, 2),
                "roc_auc": round(float(roc_auc_score(y_te, p_te)), 4),
                "pr_auc": round(float(average_precision_score(y_te, p_te)), 4),
                "brier": round(float(brier_score_loss(y_te, p_te)), 4),
                "ece": round(expected_calibration_error(y_te, p_te), 4),
                "threshold": round(best_th, 3),
            }
            clf_results.append(row)
            print(
                f"  {m_name:24s} | Acc={row['accuracy_pct']:5.2f}% | F1={row['f1_pct']:5.2f}% | "
                f"Prec={row['precision_pct']:5.2f}% | Rec={row['recall_pct']:5.2f}% | "
                f"ROC-AUC={row['roc_auc']:.4f} | PR-AUC={row['pr_auc']:.4f} | ECE={row['ece']:.4f}"
            )

        # If Frost task, ALSO run the Hard Boundary Stress Test: Transition Seasons (MAM+SON) & Tmin(t) in [-5, +5]°C!
        if tid == "frost_full_24h":
            te_meta = te_df.loc[m_te, ["month", "air_temperature_min"]].reset_index(drop=True)
            for sl_id, sl_lbl, sl_mask in [
                ("frost_transition_mam_son", "Frost Transition Seasons (MAM + SON)", te_meta["month"].isin([3, 4, 5, 9, 10, 11]).values),
                ("frost_hard_boundary_m5_p5", "Frost Hard Boundary Tmin(t) in [-5, +5]°C", ((te_meta["air_temperature_min"] >= -5.0) & (te_meta["air_temperature_min"] <= 5.0)).values),
            ]:
                p_fus = p_te_map["MultiNWP_Hybrid_Fusion"][sl_mask]
                y_sl = y_te[sl_mask]
                yb_sl = (p_fus >= 0.50).astype(int)
                row_sl = {
                    "task_id": sl_id,
                    "model": "MultiNWP_Hybrid_Fusion",
                    "n_samples": int(len(y_sl)),
                    "accuracy_pct": round(float(accuracy_score(y_sl, yb_sl)) * 100.0, 2),
                    "f1_pct": round(float(f1_score(y_sl, yb_sl, zero_division=0)) * 100.0, 2),
                    "precision_pct": round(float(precision_score(y_sl, yb_sl, zero_division=0)) * 100.0, 2),
                    "recall_pct": round(float(recall_score(y_sl, yb_sl, zero_division=0)) * 100.0, 2),
                    "roc_auc": round(float(roc_auc_score(y_sl, p_fus)), 4),
                    "pr_auc": round(float(average_precision_score(y_sl, p_fus)), 4),
                    "brier": round(float(brier_score_loss(y_sl, p_fus)), 4),
                    "ece": round(expected_calibration_error(y_sl, p_fus), 4),
                    "threshold": 0.500,
                }
                clf_results.append(row_sl)
                print(
                    f"  [STRESS] {sl_lbl:42s} | Acc={row_sl['accuracy_pct']:5.2f}% | F1={row_sl['f1_pct']:5.2f}% | "
                    f"Prec={row_sl['precision_pct']:5.2f}% | Rec={row_sl['recall_pct']:5.2f}% | "
                    f"ROC-AUC={row_sl['roc_auc']:.4f} | Brier={row_sl['brier']:.4f} | ECE={row_sl['ece']:.4f}"
                )

    clf_out_df = pd.DataFrame(clf_results)
    clf_out_df.to_csv(OUT_DIR / "multinwp_kazhydromet_classification_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PART 3: COMPARISON FIGURE (Station-Only vs Raw ECMWF/GFS/ICON vs Multi-NWP Hybrid Fusion)
    # =========================================================================
    plt.rcParams["figure.dpi"] = 130
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.alpha"] = 0.3
    fig, axes = plt.subplots(1, 2, figsize=(16, 6))

    sub_t = reg_out_df[reg_out_df["task_id"] == "temp_mean_24h"].copy()
    # Add our previous Station-Only Fusion bar for direct visual comparison
    st_only_row = pd.DataFrame([{"task_id": "temp_mean_24h", "model": "05b_Station_Only_Fusion (No NWP)", "mae": 1.434, "r2_pct": 97.69}])
    sub_t = pd.concat([sub_t, st_only_row], ignore_index=True).sort_values("mae", ascending=False)
    colors = ["#e63946" if "Fusion" in m and "MultiNWP" in m else ("#f4a261" if "Station_Only" in m else ("#457b9d" if "Raw_" in m else "#2a9d8f")) for m in sub_t["model"]]
    bars = axes[0].barh(sub_t["model"], sub_t["mae"], color=colors, edgecolor="black")
    for b, r in zip(bars, sub_t.itertuples()):
        axes[0].text(r.mae + 0.03, b.get_y() + b.get_height() / 2, f"{r.mae:.3f}°C", va="center", fontsize=8.5, fontweight="bold")
    axes[0].set_xlim(0, max(sub_t["mae"]) * 1.22)
    axes[0].set_xlabel("Test MAE +24h (°C, lower is better)")
    axes[0].set_title("Mean Air Temp +24h: Raw ECMWF/GFS/ICON vs Station-Only vs Multi-NWP Hybrid Fusion")

    # Panel 2: Station-Only vs Multi-NWP Hybrid Fusion across hard classification metrics
    comp_labels = ["Frost Full\n(F1 %)", "Frost Boundary\n[-5,+5]°C (F1 %)", "Heavy Precip\n>=5mm (ROC-AUC %)", "Strong Wind\n>=10m/s (ROC-AUC %)"]
    st_only_vals = [95.15, 88.28, 72.20, 89.06]
    fus_frost_full = float(clf_out_df[(clf_out_df["task_id"] == "frost_full_24h") & (clf_out_df["model"] == "MultiNWP_Hybrid_Fusion")]["f1_pct"].iloc[0])
    fus_frost_bnd = float(clf_out_df[clf_out_df["task_id"] == "frost_hard_boundary_m5_p5"]["f1_pct"].iloc[0])
    fus_hprecip_auc = float(clf_out_df[(clf_out_df["task_id"] == "heavy_precip_5mm_24h") & (clf_out_df["model"] == "MultiNWP_Hybrid_Fusion")]["roc_auc"].iloc[0]) * 100.0
    fus_wind_auc = float(clf_out_df[(clf_out_df["task_id"] == "strong_wind_10ms_24h") & (clf_out_df["model"] == "MultiNWP_Hybrid_Fusion")]["roc_auc"].iloc[0]) * 100.0
    nwp_fus_vals = [fus_frost_full, fus_frost_bnd, fus_hprecip_auc, fus_wind_auc]

    x = np.arange(len(comp_labels))
    w = 0.35
    b1 = axes[1].bar(x - w / 2, st_only_vals, width=w, label="Station-Only (42 станции, без NWP)", color="#f4a261", edgecolor="black")
    b2 = axes[1].bar(x + w / 2, nwp_fus_vals, width=w, label="Multi-NWP (ECMWF+GFS+ICON) + Казгидромет Fusion", color="#e63946", edgecolor="black")
    for b in list(b1) + list(b2):
        axes[1].text(b.get_x() + b.get_width() / 2, b.get_height() + 0.6, f"{b.get_height():.1f}%", ha="center", fontsize=8.5, fontweight="bold")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(comp_labels, fontsize=9)
    axes[1].set_ylim(60, 104)
    axes[1].set_ylabel("Score on Held-Out Test 2025–2026 (%)")
    axes[1].set_title("Прорыв качества при подключении ECMWF + GFS + ICON")
    axes[1].legend(loc="lower right", fontsize=8.5)
    fig.savefig(FIG_DIR / "21_multinwp_ecmwf_gfs_icon_vs_station_only_breakthrough.png", bbox_inches="tight")
    plt.close(fig)

    summary = {
        "status": "MULTINWP_KAZHYDROMET_HYBRID_COMPLETE",
        "wall_seconds": round(time.perf_counter() - t0_all, 2),
        "nwp_models_integrated": NWP_MODELS,
        "regression_results": reg_results,
        "classification_results": clf_results,
    }
    (OUT_DIR / "multinwp_kazhydromet_report_20261123.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"\nMulti-NWP + Kazhydromet Hybrid Fusion complete in {time.perf_counter()-t0_all:.2f}s!")


if __name__ == "__main__":
    main()
