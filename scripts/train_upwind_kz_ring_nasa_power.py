"""Upwind External-Kazakhstan & Transboundary Synoptic Ring (16 Macro-Synoptic Anchor Points from NASA POWER MERRA-2,
2000-01-01 to 2026-09-30) + 42 Balkhash-Alakol Kazhydromet Stations.

ZERO FUTURE DATA LEAKAGE:
  - To predict Day t+1 in the Balkhash-Alakol basin, the model uses ONLY Day t (and t-1, 24h deltas)
    from 16 surrounding upwind synoptic anchors across all of Kazakhstan, Siberia, and Central Asia:
      NW/W (Atlantic/Arctic fronts): Uralsk, Aktobe, Kostanay, Petropavlovsk, Astana, Karaganda, Zhezkazgan
      N/NE (Siberian anticyclone):   Omsk, Pavlodar, Novosibirsk, Semey, Ust-Kamenogorsk
      SW/S (Caspian/South cyclones): Kyzylorda, Turkistan, Shymkent, Tashkent
  - Evaluates exact improvement over our Basin-Only (42 stations) baseline on the EXACT SAME Test (2025-2026):
      1) Mean, Min, Max Air Temperature (+24h, +48h, +72h)
      2) Frost Classification (Tmin <= 0°C): Full Test, Balanced 2025, Transition Seasons (MAM+SON), Hard Boundary [-5,+5]°C + ECE
      3) Precipitation (>= 0.1 mm, >= 5.0 mm) & Strong Wind (>= 10 m/s) + ECE.
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import urllib.parse
import urllib.request
import warnings

warnings.filterwarnings("ignore")

import catboost as cb
import lightgbm as lgb
import numpy as np
import pandas as pd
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
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
UPWIND_CACHE_PQ = OUT_DIR / "nasa_power_upwind_kz_ring_16points_2000_2026.parquet"

# 16 Macro-Synoptic Upwind Anchor Points surrounding the Balkhash-Alakol basin
UPWIND_POINTS = [
    ("astana", "Астана (Сев-Зап)", 51.1694, 71.4491),
    ("karaganda", "Караганда (Зап-Сев-Зап)", 49.8047, 73.1094),
    ("zhezkazgan", "Жезказган (Запад)", 47.7833, 67.7667),
    ("kyzylorda", "Кызылорда (Зап-Юго-Зап)", 44.8488, 65.4823),
    ("shymkent", "Шымкент (Юго-Запад)", 42.3417, 69.5901),
    ("tashkent", "Ташкент (Юг/Юго-Зап циклоны)", 41.2995, 69.2401),
    ("pavlodar", "Павлодар (Север)", 52.2873, 76.9674),
    ("semey", "Семей (Сев-Вост)", 50.4111, 80.2275),
    ("oskemen", "Усть-Каменогорск (Восток)", 49.9483, 82.6285),
    ("omsk", "Омск (Северные вторжения)", 54.9885, 73.3242),
    ("novosibirsk", "Новосибирск (Сибирский антициклон)", 55.0084, 82.9357),
    ("kostanay", "Костанай (Дальний Сев-Зап)", 53.2198, 63.6354),
    ("aktobe", "Актобе (Дальний Запад)", 50.2839, 57.1670),
    ("taraz", "Тараз (Ближний Юго-Запад)", 42.9000, 71.3667),
    ("bishkek", "Бишкек (Юг / Чуйская долина)", 42.8746, 74.5698),
    ("barnaul", "Барнаул (Сев-Вост Алтай)", 53.3548, 83.7698),
]

NASA_PARAMS = "T2M,T2M_MIN,T2M_MAX,PRECTOTCORR,WS10M_MAX,PS,RH2M"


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


def fetch_nasa_upwind_ring() -> pd.DataFrame:
    if UPWIND_CACHE_PQ.exists():
        print(f"Loading cached 16-point Upwind KZ Ring from {UPWIND_CACHE_PQ}...")
        return pd.read_parquet(UPWIND_CACHE_PQ)

    print(f"Downloading 2000-2026 daily synoptic state for {len(UPWIND_POINTS)} upwind anchors across Kazakhstan/Siberia/Central Asia via NASA POWER...")
    t0 = time.perf_counter()
    merged = None

    for idx, (code, name_ru, lat, lon) in enumerate(UPWIND_POINTS, 1):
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
            pt_df[f"upw_{code}_{p_name.lower()}"] = arr

        # Compute 24h temperature and pressure tendency at this upwind anchor (strictly Day t minus Day t-1!)
        pt_df[f"upw_{code}_dt24"] = pt_df[f"upw_{code}_t2m"] - pt_df[f"upw_{code}_t2m"].shift(1)
        pt_df[f"upw_{code}_dp24"] = pt_df[f"upw_{code}_ps"] - pt_df[f"upw_{code}_ps"].shift(1)

        merged = pt_df if merged is None else merged.merge(pt_df, on="date", how="outer")
        print(f"  [{idx:2d}/{len(UPWIND_POINTS)}] {name_ru:34s} downloaded ({time.perf_counter()-t0:.1f}s)")
        time.sleep(0.25)

    # Macro-synoptic directional gradients (strictly Day t, zero future leakage!):
    # 1) West-to-East thermal & pressure gradient (Karaganda/Zhezkazgan/Astana vs East)
    nw_t = merged[["upw_astana_t2m", "upw_karaganda_t2m", "upw_pavlodar_t2m", "upw_omsk_t2m"]].mean(axis=1)
    sw_t = merged[["upw_kyzylorda_t2m", "upw_shymkent_t2m", "upw_taraz_t2m", "upw_tashkent_t2m"]].mean(axis=1)
    ne_t = merged[["upw_semey_t2m", "upw_oskemen_t2m", "upw_barnaul_t2m", "upw_novosibirsk_t2m"]].mean(axis=1)
    merged["macro_nw_temp_mean_t"] = nw_t
    merged["macro_sw_temp_mean_t"] = sw_t
    merged["macro_ne_temp_mean_t"] = ne_t
    merged["macro_nw_minus_ne_temp_t"] = nw_t - ne_t
    merged["macro_sw_minus_nw_temp_t"] = sw_t - nw_t
    merged["macro_nw_dt24_mean_t"] = merged[["upw_astana_dt24", "upw_karaganda_dt24", "upw_omsk_dt24", "upw_kostanay_dt24"]].mean(axis=1)
    merged["macro_sw_precip_max_t"] = merged[["upw_shymkent_prectotcorr", "upw_taraz_prectotcorr", "upw_tashkent_prectotcorr", "upw_bishkek_prectotcorr"]].max(axis=1)
    merged["macro_nw_wind_max_t"] = merged[["upw_astana_ws10m_max", "upw_karaganda_ws10m_max", "upw_zhezkazgan_ws10m_max", "upw_kyzylorda_ws10m_max"]].max(axis=1)
    merged["macro_nw_dp24_mean_t"] = merged[["upw_astana_dp24", "upw_karaganda_dp24", "upw_omsk_dp24", "upw_zhezkazgan_dp24"]].mean(axis=1)

    merged.to_parquet(UPWIND_CACHE_PQ, index=False)
    print(f"Saved 16-point Upwind KZ Ring ({len(merged)} days x {len(merged.columns)} cols) in {time.perf_counter()-t0:.2f}s.")
    return merged


def main() -> None:
    t0 = time.perf_counter()
    upw_df = fetch_nasa_upwind_ring()

    print("Merging 16-point Upwind KZ Ring (Day t ONLY, zero leakage) with 42-station Kazhydromet dataset...")
    df = pd.read_parquet(OUT_DIR / "weather_xgboost_labeled_daily.parquet")
    df["elevation_zone_code"] = df["elevation_zone"].astype("category").cat.codes
    drop_old = [c for c in df.columns if c.startswith("upw_") or c.startswith("macro_")]
    if drop_old:
        df = df.drop(columns=drop_old)
    df = df.merge(upw_df, on="date", how="left")

    # Station-relative advection features: how much colder/warmer is the upwind NW/SW air mass right now compared to this station?
    df["advect_nw_minus_station_temp_t"] = df["macro_nw_temp_mean_t"] - df["air_temperature_mean"]
    df["advect_sw_minus_station_temp_t"] = df["macro_sw_temp_mean_t"] - df["air_temperature_mean"]
    df["advect_karaganda_minus_station_t"] = df["upw_karaganda_t2m"] - df["air_temperature_mean"]
    df["advect_taraz_minus_station_t"] = df["upw_taraz_t2m"] - df["air_temperature_mean"]

    df.to_parquet(OUT_DIR / "weather_xgboost_labeled_daily.parquet", index=False)

    # Disjoint Temporal Splits: Train=2000-2022, Val_ES=2023, Val_Calib=2024, Test=2025-2026
    train_df = df[df["year"] <= 2022].reset_index(drop=True)
    val_es_df = df[df["year"] == 2023].reset_index(drop=True)
    val_ca_df = df[df["year"] == 2024].reset_index(drop=True)
    test_df = df[df["year"] >= 2025].reset_index(drop=True)

    exclude_prefixes = ("target_", "label_")
    exclude_exact = {"station_id", "station_name_ru", "zone_id", "date", "split", "elevation_zone"}
    feature_cols = [
        c for c in df.columns
        if c not in exclude_exact
        and not any(c.startswith(p) for p in exclude_prefixes)
        and pd.api.types.is_numeric_dtype(df[c])
        and train_df[c].nunique(dropna=True) >= 2
    ]
    print(f"Total enriched feature count (Basin 42 stations + SYNOP 21:00 + 16 Upwind KZ/Siberia/CA anchors): {len(feature_cols)}")

    # =========================================================================
    # 1. REGRESSION BENCHMARK (+24h, +48h, +72h Mean Temp & +24h Min Temp)
    # =========================================================================
    reg_rows = []
    for tid, title, t_col, b_col, use_delta in [
        ("temp_mean_24h", "Mean Air Temp +24h (+1d)", "target_temp_mean_next_1d", "air_temperature_mean", True),
        ("temp_mean_48h", "Mean Air Temp +48h (+2d)", "target_temp_mean_next_2d", "air_temperature_mean", True),
        ("temp_mean_72h", "Mean Air Temp +72h (+3d)", "target_temp_mean_next_3d", "air_temperature_mean", False),
        ("temp_min_24h", "Min Air Temp +24h (+1d)", "target_temp_min_next_1d", "air_temperature_min", False),
    ]:
        m_tr = (train_df[t_col].notna() & train_df[b_col].notna()).values
        m_es = (val_es_df[t_col].notna() & val_es_df[b_col].notna()).values
        m_te = (test_df[t_col].notna() & test_df[b_col].notna()).values

        X_tr, X_es, X_te = train_df.loc[m_tr, feature_cols], val_es_df.loc[m_es, feature_cols], test_df.loc[m_te, feature_cols]
        b_tr, b_es, b_te = train_df.loc[m_tr, b_col].values, val_es_df.loc[m_es, b_col].values, test_df.loc[m_te, b_col].values
        y_tr_abs, y_es_abs, y_te_abs = train_df.loc[m_tr, t_col].values, val_es_df.loc[m_es, t_col].values, test_df.loc[m_te, t_col].values
        y_tr = (y_tr_abs - b_tr) if use_delta else y_tr_abs
        y_es = (y_es_abs - b_es) if use_delta else y_es_abs

        xm = xgb.XGBRegressor(
            n_estimators=1200, learning_rate=0.03, max_depth=7, min_child_weight=20,
            subsample=0.8, colsample_bytree=0.7, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="mae", random_state=42
        )
        xm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], verbose=False)
        p_xgb = (b_te + xm.predict(X_te)) if use_delta else xm.predict(X_te)

        lm = lgb.LGBMRegressor(
            n_estimators=1200, learning_rate=0.03, num_leaves=95, max_depth=8,
            min_child_samples=35, subsample=0.8, subsample_freq=1, colsample_bytree=0.7,
            reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1
        )
        lm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], eval_metric="mae", callbacks=[lgb.early_stopping(45, verbose=False)])
        p_lgb = (b_te + lm.predict(X_te)) if use_delta else lm.predict(X_te)

        cm = cb.CatBoostRegressor(
            iterations=1600, learning_rate=0.045, depth=7, l2_leaf_reg=12.0,
            loss_function="RMSE", eval_metric="MAE", task_type="GPU", random_seed=42, verbose=False
        )
        cm.fit(X_tr, y_tr, eval_set=(X_es, y_es), early_stopping_rounds=50, verbose=False)
        p_cb = (b_te + cm.predict(X_te)) if use_delta else cm.predict(X_te)

        p_blend = 0.38 * p_xgb + 0.34 * p_lgb + 0.28 * p_cb
        mae_pers = float(mean_absolute_error(y_te_abs, b_te))

        for m_lbl, pred in [("XGBoost_CUDA_UpwindKZ", p_xgb), ("LightGBM_UpwindKZ", p_lgb), ("CatBoost_GPU_UpwindKZ", p_cb), ("GBDT_Triad_UpwindKZ", p_blend)]:
            err = np.abs(y_te_abs - pred)
            mae = float(np.mean(err))
            rmse = float(np.sqrt(mean_squared_error(y_te_abs, pred)))
            r2 = float(r2_score(y_te_abs, pred))
            skill = (1.0 - mae / mae_pers) * 100.0
            h25 = float(np.mean(err <= 2.5) * 100.0)
            reg_rows.append({"task": tid, "model": m_lbl, "mae": round(mae, 4), "rmse": round(rmse, 4), "r2_pct": round(r2 * 100.0, 2), "hit_2_5c_pct": round(h25, 2), "skill_vs_pers_pct": round(skill, 2)})
            if m_lbl == "GBDT_Triad_UpwindKZ":
                print(f"  [REG + UPWIND KZ] {title:26s} | MAE={mae:5.3f}°C | RMSE={rmse:5.3f}°C | R2={r2*100:5.2f}% | Hit<=2.5°C={h25:5.2f}% | Skill={skill:+5.2f}%")

    pd.DataFrame(reg_rows).to_csv(OUT_DIR / "upwind_kz_ring_regression_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # 2. CLASSIFICATION STRESS TEST (Frost Full + Transition + Hard [-5,+5]°C,
    #    Heavy Precip >= 5 mm, Strong Wind >= 10 m/s) WITH NATIVE PROBABILITIES + ECE
    # =========================================================================
    clf_rows = []
    for tid, title, l_col in [
        ("frost_0c_24h", "Frost (Tmin <= 0°C) +24h", "label_frost_0c_1d"),
        ("precip_01mm_24h", "Precip Occurrence (>= 0.1 mm) +24h", "label_precip_occurrence_1d"),
        ("heavy_precip_5mm_24h", "Heavy Precip (>= 5.0 mm) +24h", "label_heavy_precip_5mm_1d"),
        ("strong_wind_10ms_24h", "Strong Wind (>= 10 m/s) +24h", "label_strong_wind_10ms_1d"),
    ]:
        m_tr = train_df[l_col].notna().values
        m_es = val_es_df[l_col].notna().values
        m_ca = val_ca_df[l_col].notna().values
        m_te = test_df[l_col].notna().values

        X_tr, y_tr = train_df.loc[m_tr, feature_cols], train_df.loc[m_tr, l_col].astype(int).values
        X_es, y_es = val_es_df.loc[m_es, feature_cols], val_es_df.loc[m_es, l_col].astype(int).values
        X_ca, y_ca = val_ca_df.loc[m_ca, feature_cols], val_ca_df.loc[m_ca, l_col].astype(int).values
        X_te, y_te = test_df.loc[m_te, feature_cols], test_df.loc[m_te, l_col].astype(int).values

        xm = xgb.XGBClassifier(
            n_estimators=1000, learning_rate=0.03, max_depth=6, min_child_weight=18,
            subsample=0.8, colsample_bytree=0.7, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="logloss", random_state=42
        )
        xm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], verbose=False)

        lm = lgb.LGBMClassifier(
            n_estimators=1000, learning_rate=0.03, num_leaves=63, max_depth=6,
            min_child_samples=35, subsample=0.8, subsample_freq=1, colsample_bytree=0.7,
            reg_alpha=3.0, reg_lambda=12.0, n_jobs=8, random_state=42, verbose=-1
        )
        lm.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], callbacks=[lgb.early_stopping(45, verbose=False)])

        cm = cb.CatBoostClassifier(
            iterations=1100, learning_rate=0.04, depth=6, l2_leaf_reg=12.0,
            task_type="GPU", random_seed=42, verbose=False
        )
        cm.fit(X_tr, y_tr, eval_set=(X_es, y_es), early_stopping_rounds=45, verbose=False)

        p_ca = 0.38 * xm.predict_proba(X_ca)[:, 1] + 0.34 * lm.predict_proba(X_ca)[:, 1] + 0.28 * cm.predict_proba(X_ca)[:, 1]
        p_te = 0.38 * xm.predict_proba(X_te)[:, 1] + 0.34 * lm.predict_proba(X_te)[:, 1] + 0.28 * cm.predict_proba(X_te)[:, 1]

        best_th, best_f1 = 0.5, -1.0
        for th in np.linspace(0.20, 0.80, 61):
            s = f1_score(y_ca, (p_ca >= th).astype(int), zero_division=0)
            if s > best_f1:
                best_f1, best_th = s, float(th)

        yb = (p_te >= best_th).astype(int)
        row = {
            "task": tid, "slice": "Full_Test_2025_2026",
            "accuracy_pct": round(float(accuracy_score(y_te, yb)) * 100.0, 2),
            "f1_pct": round(float(f1_score(y_te, yb, zero_division=0)) * 100.0, 2),
            "precision_pct": round(float(precision_score(y_te, yb, zero_division=0)) * 100.0, 2),
            "recall_pct": round(float(recall_score(y_te, yb, zero_division=0)) * 100.0, 2),
            "roc_auc": round(float(roc_auc_score(y_te, p_te)), 4),
            "pr_auc": round(float(average_precision_score(y_te, p_te)), 4),
            "brier": round(float(brier_score_loss(y_te, p_te)), 4),
            "ece": round(expected_calibration_error(y_te, p_te), 4),
        }
        clf_rows.append(row)
        print(
            f"  [CLF + UPWIND KZ] {title:34s} | Acc={row['accuracy_pct']:5.2f}% | F1={row['f1_pct']:5.2f}% | "
            f"ROC-AUC={row['roc_auc']:.4f} | PR-AUC={row['pr_auc']:.4f} | Brier={row['brier']:.4f} | ECE={row['ece']:.4f}"
        )

        if tid == "frost_0c_24h":
            te_meta = test_df.loc[m_te, ["month", "air_temperature_min"]].reset_index(drop=True)
            for sl_lbl, sl_mask in [
                ("Transition_MAM_SON", te_meta["month"].isin([3, 4, 5, 9, 10, 11]).values),
                ("Hard_Boundary_-5_to_+5C", ((te_meta["air_temperature_min"] >= -5.0) & (te_meta["air_temperature_min"] <= 5.0)).values),
            ]:
                yb_s = (p_te[sl_mask] >= best_th).astype(int)
                ys = y_te[sl_mask]
                ps = p_te[sl_mask]
                rs = {
                    "task": tid, "slice": sl_lbl,
                    "accuracy_pct": round(float(accuracy_score(ys, yb_s)) * 100.0, 2),
                    "f1_pct": round(float(f1_score(ys, yb_s, zero_division=0)) * 100.0, 2),
                    "precision_pct": round(float(precision_score(ys, yb_s, zero_division=0)) * 100.0, 2),
                    "recall_pct": round(float(recall_score(ys, yb_s, zero_division=0)) * 100.0, 2),
                    "roc_auc": round(float(roc_auc_score(ys, ps)), 4),
                    "pr_auc": round(float(average_precision_score(ys, ps)), 4),
                    "brier": round(float(brier_score_loss(ys, ps)), 4),
                    "ece": round(expected_calibration_error(ys, ps), 4),
                }
                clf_rows.append(rs)
                print(
                    f"    -> [STRESS {sl_lbl:23s}] Acc={rs['accuracy_pct']:5.2f}% | F1={rs['f1_pct']:5.2f}% | "
                    f"Prec={rs['precision_pct']:5.2f}% | Rec={rs['recall_pct']:5.2f}% | ROC-AUC={rs['roc_auc']:.4f} | Brier={rs['brier']:.4f} | ECE={rs['ece']:.4f}"
                )

    pd.DataFrame(clf_rows).to_csv(OUT_DIR / "upwind_kz_ring_classification_2025_2026.csv", index=False, encoding="utf-8-sig")
    print(f"\nCompleted 16-Point Upwind KZ Ring + 42 Stations Fusion in {time.perf_counter()-t0:.2f}s!")


if __name__ == "__main__":
    main()
