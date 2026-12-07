"""AI-SU All-KZ Weather Fusion v3.0: Adding the 10-Point Transboundary NW/W/Ural/Volga Radar
(Samara, Saratov, Astrakhan, Orenburg, Ufa, Chelyabinsk, Yekaterinburg, Kurgan, Tyumen, Makhachkala —
2000-01-01 to 2026-09-30 via NASA POWER MERRA-2, ZERO future data leakage) + clean region mapping +
upgraded All-KZ Global + 5 Regional Experts (MoE) + PyTorch ResNet ensemble.

Solves the northern/western border blindness for Kostanay, NKO, Astana, Pavlodar, WKO, Aktobe, and Atyrau!
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import time
import urllib.parse
import urllib.request
import warnings

warnings.filterwarnings("ignore")

import catboost as cb
import lightgbm as lgb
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
OUT_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
MODELS_DIR = OUT_DIR / "models"
RADAR_CACHE_PQ = OUT_DIR / "nasa_power_nw_ural_volga_radar_10pts_2000_2026.parquet"

torch.set_num_threads(8)
torch.manual_seed(42)
np.random.seed(42)
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# 10 Transboundary Upwind Radar Points West & North-West of Kazakhstan's Border
NW_RADAR_POINTS = [
    ("samara", "Самара (Поволжье)", 53.1959, 50.1002),
    ("saratov", "Саратов (Запад)", 51.5336, 46.0343),
    ("astrakhan", "Астрахань (Сев. Каспий)", 46.3497, 48.0408),
    ("makhachkala", "Махачкала (Зап. Каспий)", 42.9849, 47.5047),
    ("orenburg", "Оренбург (Юж. Урал)", 51.7682, 55.0969),
    ("ufa", "Уфа (Предуралье)", 54.7388, 55.9721),
    ("chelyabinsk", "Челябинск (Урал / Костанай)", 55.1644, 61.4368),
    ("yekaterinburg", "Екатеринбург (Ср. Урал)", 56.8389, 60.6057),
    ("kurgan", "Курган (Сев. граница КЗ)", 55.4410, 65.3411),
    ("tyumen", "Тюмень (Зап. Сибирь / СКО)", 57.1522, 65.5272),
]

NASA_PARAMS = "T2M,T2M_MIN,T2M_MAX,PRECTOTCORR,WS10M_MAX,PS,RH2M"

CLEAN_REGION_FIX = {
    "Казахстан (QS)": "Костанайская обл.",
    "Казахстан (PA)": "Павлодарская обл.",
    "Казахстан (AS)": "Акмолинская обл. / Астана",
    "Казахстан (AM)": "Акмолинская обл. / Астана",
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


def fetch_nw_ural_volga_radar() -> pd.DataFrame:
    if RADAR_CACHE_PQ.exists():
        print(f"Loading cached 10-point NW/Ural/Volga Radar from {RADAR_CACHE_PQ}...")
        return pd.read_parquet(RADAR_CACHE_PQ)

    print(f"Downloading 2000-2026 daily synoptic state for {len(NW_RADAR_POINTS)} transboundary NW/Ural/Volga radar anchors via NASA POWER...")
    t0 = time.perf_counter()
    merged = None

    for idx, (code, name_ru, lat, lon) in enumerate(NW_RADAR_POINTS, 1):
        params = urllib.parse.urlencode({
            "parameters": NASA_PARAMS,
            "community": "RE",
            "longitude": f"{lon:.4f}",
            "latitude": f"{lat:.4f}",
            "start": "20000101",
            "end": "20260930",
            "format": "JSON",
        })
        url = f"https://power.larc.nasa.gov/api/temporal/daily/point?{params}"
        for attempt in range(4):
            try:
                req = urllib.request.urlopen(url, timeout=45)
                payload = json.loads(req.read().decode("utf-8"))
                break
            except Exception as e:
                if attempt == 3:
                    raise RuntimeError(f"NASA POWER {code} failed: {e}") from e
                time.sleep(2.0 * (attempt + 1))

        pdata = payload["properties"]["parameter"]
        dates = sorted(pdata["T2M"].keys())
        pt_df = pd.DataFrame({"date": pd.to_datetime(dates, format="%Y%m%d")})
        for p_name in ["T2M", "T2M_MIN", "T2M_MAX", "PRECTOTCORR", "WS10M_MAX", "PS", "RH2M"]:
            vals = [pdata[p_name].get(d, -999.0) for d in dates]
            arr = np.array(vals, dtype=float)
            arr[arr <= -900.0] = np.nan
            pt_df[f"rad_{code}_{p_name.lower()}"] = arr

        pt_df[f"rad_{code}_dt24"] = pt_df[f"rad_{code}_t2m"] - pt_df[f"rad_{code}_t2m"].shift(1)
        pt_df[f"rad_{code}_dp24"] = pt_df[f"rad_{code}_ps"] - pt_df[f"rad_{code}_ps"].shift(1)

        merged = pt_df if merged is None else merged.merge(pt_df, on="date", how="outer")
        print(f"  [{idx:2d}/{len(NW_RADAR_POINTS)}] {name_ru:30s} downloaded ({time.perf_counter()-t0:.1f}s)")
        time.sleep(0.25)

    # Macro-regional transboundary indices (strictly Day t, zero leakage!)
    merged["radar_ural_temp_mean_t"] = merged[["rad_chelyabinsk_t2m", "rad_yekaterinburg_t2m", "rad_kurgan_t2m", "rad_tyumen_t2m"]].mean(axis=1)
    merged["radar_ural_dt24_mean_t"] = merged[["rad_chelyabinsk_dt24", "rad_yekaterinburg_dt24", "rad_kurgan_dt24", "rad_tyumen_dt24"]].mean(axis=1)
    merged["radar_ural_dp24_mean_t"] = merged[["rad_chelyabinsk_dp24", "rad_yekaterinburg_dp24", "rad_kurgan_dp24", "rad_tyumen_dp24"]].mean(axis=1)
    merged["radar_ural_precip_max_t"] = merged[["rad_chelyabinsk_prectotcorr", "rad_yekaterinburg_prectotcorr", "rad_kurgan_prectotcorr", "rad_tyumen_prectotcorr"]].max(axis=1)

    merged["radar_volga_temp_mean_t"] = merged[["rad_samara_t2m", "rad_saratov_t2m", "rad_orenburg_t2m", "rad_ufa_t2m"]].mean(axis=1)
    merged["radar_volga_dt24_mean_t"] = merged[["rad_samara_dt24", "rad_saratov_dt24", "rad_orenburg_dt24", "rad_ufa_dt24"]].mean(axis=1)
    merged["radar_volga_dp24_mean_t"] = merged[["rad_samara_dp24", "rad_saratov_dp24", "rad_orenburg_dp24", "rad_ufa_dp24"]].mean(axis=1)
    merged["radar_volga_precip_max_t"] = merged[["rad_samara_prectotcorr", "rad_saratov_prectotcorr", "rad_orenburg_prectotcorr", "rad_ufa_prectotcorr"]].max(axis=1)

    merged["radar_caspian_temp_mean_t"] = merged[["rad_astrakhan_t2m", "rad_makhachkala_t2m"]].mean(axis=1)
    merged["radar_caspian_precip_max_t"] = merged[["rad_astrakhan_prectotcorr", "rad_makhachkala_prectotcorr"]].max(axis=1)

    merged.to_parquet(RADAR_CACHE_PQ, index=False)
    print(f"Saved 10-point NW/Ural/Volga Radar ({len(merged)} days x {len(merged.columns)} cols) in {time.perf_counter()-t0:.2f}s.")
    return merged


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


def train_resnet(X_tr, s_tr, y_tr, X_es, s_es, y_es, X_ca, s_ca, X_te, s_te, num_stations: int):
    net = AllKZResNet(X_tr.shape[1], num_stations=num_stations).to(DEVICE)
    X_tr_t = torch.from_numpy(X_tr.astype(np.float32)).to(DEVICE)
    s_tr_t = torch.from_numpy(s_tr.astype(np.int64)).to(DEVICE)
    y_tr_t = torch.from_numpy(y_tr.astype(np.float32)).to(DEVICE)
    X_es_t = torch.from_numpy(X_es.astype(np.float32)).to(DEVICE)
    s_es_t = torch.from_numpy(s_es.astype(np.int64)).to(DEVICE)
    y_es_t = torch.from_numpy(y_es.astype(np.float32)).to(DEVICE)
    X_ca_t = torch.from_numpy(X_ca.astype(np.float32)).to(DEVICE)
    s_ca_t = torch.from_numpy(s_ca.astype(np.int64)).to(DEVICE)
    X_te_t = torch.from_numpy(X_te.astype(np.float32)).to(DEVICE)
    s_te_t = torch.from_numpy(s_te.astype(np.int64)).to(DEVICE)

    n, bs, epochs = len(X_tr_t), 16384, 9
    opt = torch.optim.AdamW(net.parameters(), lr=3.5e-3, weight_decay=5e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3.5e-3, epochs=epochs, steps_per_epoch=max((n + bs - 1) // bs, 1))
    crit = nn.HuberLoss(delta=2.0)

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
            va_loss = float(crit(net(X_es_t, s_es_t), y_es_t).item())
            if va_loss < best_loss:
                best_loss = va_loss
                best_state = {k: v.cpu().clone() for k, v in net.state_dict().items()}
    if best_state is not None:
        net.load_state_dict(best_state)
        net = net.to(DEVICE)
    net.eval()
    with torch.no_grad():
        ca_p = net(X_ca_t, s_ca_t).cpu().numpy()
        te_p = net(X_te_t, s_te_t).cpu().numpy()
    return ca_p, te_p, net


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
    t0 = time.perf_counter()
    rad_df = fetch_nw_ural_volga_radar()

    print("Merging 10-point NW/Ural/Volga Radar (Day t ONLY) into All-KZ dataset & cleaning region names...")
    df = pd.read_parquet(OUT_DIR / "all_kz_weather_labeled_daily.parquet")
    df["region_ru"] = df["region_ru"].replace(CLEAN_REGION_FIX)
    drop_old = [c for c in df.columns if c.startswith("rad_") or c.startswith("radar_")]
    if drop_old:
        df = df.drop(columns=drop_old)
    df = df.merge(rad_df, on="date", how="left")

    # Station-relative advection from Ural, Volga, and Caspian (Day t ONLY, zero leakage!)
    df["advect_ural_minus_station_t"] = df["radar_ural_temp_mean_t"] - df["tavg"]
    df["advect_volga_minus_station_t"] = df["radar_volga_temp_mean_t"] - df["tavg"]
    df["advect_caspian_minus_station_t"] = df["radar_caspian_temp_mean_t"] - df["tavg"]
    df.to_parquet(OUT_DIR / "all_kz_weather_labeled_daily.parquet", index=False)

    # Also clean station catalog region names
    cat = pd.read_csv(OUT_DIR / "all_kz_stations_catalog.csv")
    cat["region_ru"] = cat["region_ru"].replace(CLEAN_REGION_FIX)
    cat.to_csv(OUT_DIR / "all_kz_stations_catalog.csv", index=False, encoding="utf-8-sig")

    tr_df = df[df["year"] <= 2022].reset_index(drop=True)
    es_df = df[df["year"] == 2023].reset_index(drop=True)
    ca_df = df[df["year"] == 2024].reset_index(drop=True)
    te_df = df[df["year"] >= 2025].reset_index(drop=True)

    exclude_prefixes = ("target_", "label_")
    exclude_exact = {"station_id", "wmo_id", "station_name", "region_code", "region_ru", "source_network", "date"}
    feature_cols = [
        c for c in df.columns
        if c not in exclude_exact
        and not any(c.startswith(p) for p in exclude_prefixes)
        and pd.api.types.is_numeric_dtype(df[c])
        and tr_df[c].nunique(dropna=True) >= 2
    ]
    num_stations = int(df["station_code_int"].max()) + 2
    print(f"Upgraded All-KZ v3.0 feature count: {len(feature_cols)} (added 10-point NW/Ural/Volga transboundary radar!)")
    (MODELS_DIR / "all_kz_feature_schema.json").write_text(
        json.dumps({"feature_cols": feature_cols, "num_stations": num_stations, "station_count": len(cat)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    imp = SimpleImputer(strategy="median")
    sc = StandardScaler()
    X_tr_sc_all = sc.fit_transform(imp.fit_transform(tr_df[feature_cols]))
    X_es_sc_all = sc.transform(imp.transform(es_df[feature_cols]))
    X_ca_sc_all = sc.transform(imp.transform(ca_df[feature_cols]))
    X_te_sc_all = sc.transform(imp.transform(te_df[feature_cols]))

    # =========================================================================
    # RETRAIN ALL-KZ REGRESSION v3.0 (+24h, +48h, +72h, Tmin, Tmax)
    # =========================================================================
    reg_rows = []
    per_region_df = None
    for tid, title, t_col, b_col, use_delta in [
        ("tavg_24h", "All-KZ v3.0 Mean Air Temp +24h (+1d)", "target_tavg_next_1d", "tavg", True),
        ("tavg_48h", "All-KZ v3.0 Mean Air Temp +48h (+2d)", "target_tavg_next_2d", "tavg", True),
        ("tavg_72h", "All-KZ v3.0 Mean Air Temp +72h (+3d)", "target_tavg_next_3d", "tavg", False),
        ("tmin_24h", "All-KZ v3.0 Min Air Temp +24h (+1d)", "target_tmin_next_1d", "tmin", False),
        ("tmax_24h", "All-KZ v3.0 Max Air Temp +24h (+1d)", "target_tmax_next_1d", "tmax", False),
    ]:
        print(f"\n=== {title} ===")
        m_tr = (tr_df[t_col].notna() & tr_df[b_col].notna()).values
        m_es = (es_df[t_col].notna() & es_df[b_col].notna()).values
        m_ca = (ca_df[t_col].notna() & ca_df[b_col].notna()).values
        m_te = (te_df[t_col].notna() & te_df[b_col].notna()).values

        X_tr, X_es, X_ca, X_te = tr_df.loc[m_tr, feature_cols], es_df.loc[m_es, feature_cols], ca_df.loc[m_ca, feature_cols], te_df.loc[m_te, feature_cols]
        b_tr, b_es, b_ca, b_te = tr_df.loc[m_tr, b_col].values, es_df.loc[m_es, b_col].values, ca_df.loc[m_ca, b_col].values, te_df.loc[m_te, b_col].values
        y_tr_abs, y_es_abs, y_ca_abs, y_te_abs = tr_df.loc[m_tr, t_col].values, es_df.loc[m_es, t_col].values, ca_df.loc[m_ca, t_col].values, te_df.loc[m_te, t_col].values
        y_tr_t = (y_tr_abs - b_tr) if use_delta else y_tr_abs
        y_es_t = (y_es_abs - b_es) if use_delta else y_es_abs

        t0_m = time.perf_counter()
        xm = xgb.XGBRegressor(
            n_estimators=1400, learning_rate=0.035, max_depth=7, min_child_weight=25,
            subsample=0.8, colsample_bytree=0.72, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="mae", random_state=42
        )
        xm.fit(X_tr, y_tr_t, eval_set=[(X_es, y_es_t)], verbose=False)
        xm.save_model(MODELS_DIR / f"xgb_all_kz_{tid}.json")
        ca_xgb = (b_ca + xm.predict(X_ca)) if use_delta else xm.predict(X_ca)
        te_xgb = (b_te + xm.predict(X_te)) if use_delta else xm.predict(X_te)
        s_xgb = time.perf_counter() - t0_m

        t0_m = time.perf_counter()
        lm = lgb.LGBMRegressor(
            n_estimators=1400, learning_rate=0.035, num_leaves=95, max_depth=8,
            min_child_samples=45, subsample=0.8, subsample_freq=1, colsample_bytree=0.72,
            reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1
        )
        lm.fit(X_tr, y_tr_t, eval_set=[(X_es, y_es_t)], eval_metric="mae", callbacks=[lgb.early_stopping(45, verbose=False)])
        lm.booster_.save_model(str(MODELS_DIR / f"lgb_all_kz_{tid}.txt"))
        ca_lgb = (b_ca + lm.predict(X_ca)) if use_delta else lm.predict(X_ca)
        te_lgb = (b_te + lm.predict(X_te)) if use_delta else lm.predict(X_te)
        s_lgb = time.perf_counter() - t0_m

        t0_m = time.perf_counter()
        cm = cb.CatBoostRegressor(
            iterations=1800, learning_rate=0.045, depth=7, l2_leaf_reg=12.0,
            loss_function="RMSE", eval_metric="MAE", task_type="GPU", random_seed=42, verbose=False
        )
        cm.fit(X_tr, y_tr_t, eval_set=(X_es, y_es_t), early_stopping_rounds=50, verbose=False)
        cm.save_model(str(MODELS_DIR / f"cb_all_kz_{tid}.cbm"))
        ca_cb = (b_ca + cm.predict(X_ca)) if use_delta else cm.predict(X_ca)
        te_cb = (b_te + cm.predict(X_te)) if use_delta else cm.predict(X_te)
        s_cb = time.perf_counter() - t0_m

        ca_dict = {"XGBoost": ca_xgb, "LightGBM": ca_lgb, "CatBoost": ca_cb}
        te_dict = {"XGBoost": te_xgb, "LightGBM": te_lgb, "CatBoost": te_cb}
        timings = {"XGBoost": s_xgb, "LightGBM": s_lgb, "CatBoost": s_cb}

        if tid in ("tavg_24h", "tmin_24h", "tavg_48h"):
            t0_m = time.perf_counter()
            ca_r, te_r, rnet = train_resnet(
                X_tr_sc_all[m_tr], tr_df.loc[m_tr, "station_code_int"].values, y_tr_t,
                X_es_sc_all[m_es], es_df.loc[m_es, "station_code_int"].values, y_es_t,
                X_ca_sc_all[m_ca], ca_df.loc[m_ca, "station_code_int"].values,
                X_te_sc_all[m_te], te_df.loc[m_te, "station_code_int"].values,
                num_stations=num_stations,
            )
            ca_dict["PyTorch_ResNet"] = (b_ca + ca_r) if use_delta else ca_r
            te_dict["PyTorch_ResNet"] = (b_te + te_r) if use_delta else te_r
            timings["PyTorch_ResNet"] = time.perf_counter() - t0_m
            torch.save(rnet.state_dict(), MODELS_DIR / f"resnet_all_kz_{tid}.pt")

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
            if m_name in ("Persistence", "PyTorch_ResNet", "AI_SU_AllKZ_Fusion"):
                print(
                    f"  {m_name:22s} | All-KZ MAE={mae:5.3f}°C (R2={r2*100:5.2f}%, Hit<=2.5={h25:5.2f}%, Skill={skill:+5.2f}%) | "
                    f"Basin MAE={mae_basin:5.3f}°C"
                )

        if tid == "tavg_24h":
            te_reg_meta = te_df.loc[m_te, ["region_ru", "station_id"]].copy()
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
            print("\n=== UPDATED PER-REGION METRICS (WITH 10-POINT NW/URAL/VOLGA RADAR) ===")
            print(per_region_df.to_string(index=False))

    pd.DataFrame(reg_rows).to_csv(OUT_DIR / "all_kz_regression_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # RETRAIN ALL-KZ CLASSIFICATION v3.0 (Frost, Precip >=0.1 / >=5.0, Strong Wind)
    # =========================================================================
    clf_rows = []
    for tid, title, l_col in [
        ("frost_0c_24h", "All-KZ v3.0 Frost (Tmin <= 0°C) +24h", "label_frost_0c_1d"),
        ("precip_01mm_24h", "All-KZ v3.0 Precipitation (>= 0.1 mm) +24h", "label_precip_01mm_1d"),
        ("heavy_precip_5mm_24h", "All-KZ v3.0 Heavy Precip (>= 5.0 mm) +24h", "label_heavy_precip_5mm_1d"),
        ("strong_wind_10ms_24h", "All-KZ v3.0 Strong Wind (>= 10 m/s) +24h", "label_strong_wind_10ms_1d"),
    ]:
        print(f"\n=== {title} ===")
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
            subsample=0.8, colsample_bytree=0.72, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="logloss", random_state=42
        )
        xm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], verbose=False)
        xm.save_model(MODELS_DIR / f"xgb_all_kz_clf_{tid}.json")

        lm = lgb.LGBMClassifier(
            n_estimators=1000, learning_rate=0.035, num_leaves=63, max_depth=6,
            min_child_samples=45, subsample=0.8, subsample_freq=1, colsample_bytree=0.72,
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
                f"  [{sl_name:34s}] Acc={r['accuracy_pct']:5.2f}% | F1={r['f1_pct']:5.2f}% | "
                f"ROC-AUC={r['roc_auc']:.4f} | Brier={r['brier']:.4f} | ECE={r['ece']:.4f}"
            )

    pd.DataFrame(clf_rows).to_csv(OUT_DIR / "all_kz_classification_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    # Automatically refresh MoE, Rich All-KZ Notebook, Section 11 Granular, Best Model Card, and Word/PDF Report!
    print("\nRefreshing MoE, Rich Notebook, Granular Section 11, and Final Word/PDF Reports...")
    for script_name in [
        "scripts/train_global_regional_moe_all_kz.py",
        "scripts/build_rich_all_kz_notebook.py",
        "scripts/add_granular_general_to_specific_section.py",
        "scripts/insert_best_model_card.py",
        "scripts/generate_weather_word_report.py",
    ]:
        subprocess.run([str(ROOT / ".venv/Scripts/python.exe"), str(ROOT / script_name)], check=True)

    print(f"\nALL-KAZAKHSTAN v3.0 TRANSBOUNDARY RADAR + MoE + NOTEBOOK + WORD/PDF COMPLETE in {time.perf_counter()-t0:.1f}s!")


if __name__ == "__main__":
    main()
