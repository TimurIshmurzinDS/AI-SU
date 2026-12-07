"""Hierarchical Global + 5 Regional Climate Experts (Mixture-of-Experts, MoE) Benchmark
on the All-Kazakhstan Dataset (139 stations, 1,046,925 rows, 2000-2026).

Compares on strictly held-out Test (2025-2026) with disjoint Val_ES (2023) & Val_Calib (2024):
  1. Global_Only (Single All-KZ L1/L2 model)
  2. Regional_Expert_Only (5 dedicated climate-cluster models)
  3. Global_plus_Regional_MoE (Optimal Val_Calib-weighted blend alpha_r * Global + (1 - alpha_r) * Regional_Expert
     + region-specific optimal classification thresholds tau*_r)

Across 5 Kazakhstan Climate Macro-Regions:
  - 1_West_Caspian (Atyrau, Mangystau, WKO, Aktobe)
  - 2_North_Central_Steppe (Kostanay, NKO, Akmola/Astana, Karaganda, Pavlodar)
  - 3_East_Altai (East Kazakhstan / Abai / Semey)
  - 4_South_Arid (Kyzylorda, Turkistan/Shymkent, Zhambyl/Taraz)
  - 5_SouthEast_Mountains_Basin (Almaty, Zhetysu, Balkhash-Alakol Basin)
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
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
OUT_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
MODELS_DIR = OUT_DIR / "models"


def assign_macro_region(row: pd.Series) -> str:
    reg = str(row["region_ru"])
    lon = float(row["longitude"])
    lat = float(row["latitude"])
    if int(row["in_balkhash_alakol_basin"]) == 1 or "Алмат" in reg or "Жетысу" in reg or "Балхаш" in reg:
        return "5_Юго-Восток_и_Горы"
    if any(k in reg for k in ("Атырау", "Мангистау", "Западно", "Актюб")) or lon < 61.5:
        return "1_Запад_и_Прикаспий"
    if any(k in reg for k in ("Восточно", "Абай")) or (lon >= 79.0 and lat >= 48.0):
        return "3_Восток_и_Алтай"
    if any(k in reg for k in ("Кызылорд", "Туркест", "Шымкент", "Жамбыл", "Байконур")) or lat < 46.5:
        return "4_Юг_и_Пустыни"
    return "2_Север_и_Центр_Степь"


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


def main() -> None:
    t0 = time.perf_counter()
    print("Loading All-Kazakhstan dataset and pre-trained Global models...")
    df = pd.read_parquet(OUT_DIR / "all_kz_weather_labeled_daily.parquet")
    schema = json.loads((MODELS_DIR / "all_kz_feature_schema.json").read_text(encoding="utf-8"))
    feature_cols = schema["feature_cols"]

    # Map every station to one of 5 physical climate macro-regions
    st_map = df[["station_id", "region_ru", "latitude", "longitude", "in_balkhash_alakol_basin"]].drop_duplicates("station_id")
    st_map["macro_region"] = st_map.apply(assign_macro_region, axis=1)
    df = df.merge(st_map[["station_id", "macro_region"]], on="station_id", how="left")

    macro_regions = sorted(df["macro_region"].unique())
    print("5 Climate Macro-Regions station counts:", st_map["macro_region"].value_counts().sort_index().to_dict())

    tr_df = df[df["year"] <= 2022].reset_index(drop=True)
    es_df = df[df["year"] == 2023].reset_index(drop=True)
    ca_df = df[df["year"] == 2024].reset_index(drop=True)
    te_df = df[df["year"] >= 2025].reset_index(drop=True)

    # =========================================================================
    # TASK 1: TEMPERATURE +24h — GLOBAL vs REGIONAL EXPERTS vs GLOBAL+REGIONAL MoE
    # =========================================================================
    print("\n=== TASK 1: MEAN AIR TEMP +24h — GLOBAL vs 5 REGIONAL EXPERTS vs MoE ===")
    xgb_glob_t = xgb.XGBRegressor()
    xgb_glob_t.load_model(MODELS_DIR / "xgb_all_kz_tavg_24h.json")

    m_tr = (tr_df["target_tavg_next_1d"].notna() & tr_df["tavg"].notna()).values
    m_es = (es_df["target_tavg_next_1d"].notna() & es_df["tavg"].notna()).values
    m_ca = (ca_df["target_tavg_next_1d"].notna() & ca_df["tavg"].notna()).values
    m_te = (te_df["target_tavg_next_1d"].notna() & te_df["tavg"].notna()).values

    tr_t, es_t, ca_t, te_t = tr_df.loc[m_tr].copy(), es_df.loc[m_es].copy(), ca_df.loc[m_ca].copy(), te_df.loc[m_te].copy()

    # Global predictions on Calib (2024) and Test (2025-2026)
    ca_t["pred_global"] = ca_t["tavg"].values + xgb_glob_t.predict(ca_t[feature_cols])
    te_t["pred_global"] = te_t["tavg"].values + xgb_glob_t.predict(te_t[feature_cols])
    te_t["pred_reg_only"] = np.nan
    te_t["pred_moe"] = np.nan

    reg_temp_rows = []
    for mr in macro_regions:
        tr_r = tr_t[tr_t["macro_region"] == mr]
        es_r = es_t[es_t["macro_region"] == mr]
        ca_r = ca_t[ca_t["macro_region"] == mr]
        te_r_mask = (te_t["macro_region"] == mr).values
        te_r = te_t.loc[te_r_mask]

        # Train Regional Expert on this macro-region ONLY (delta target)
        m_reg = xgb.XGBRegressor(
            n_estimators=1000, learning_rate=0.03, max_depth=6, min_child_weight=20,
            subsample=0.8, colsample_bytree=0.75, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=45, eval_metric="mae", random_state=42
        )
        m_reg.fit(
            tr_r[feature_cols], (tr_r["target_tavg_next_1d"] - tr_r["tavg"]).values,
            eval_set=[(es_r[feature_cols], (es_r["target_tavg_next_1d"] - es_r["tavg"]).values)],
            verbose=False,
        )
        m_reg.save_model(MODELS_DIR / f"xgb_moe_tavg_{mr}.json")

        p_ca_reg = ca_r["tavg"].values + m_reg.predict(ca_r[feature_cols])
        p_te_reg = te_r["tavg"].values + m_reg.predict(te_r[feature_cols])

        # Also train a Residual Adapter: predicts (y_true - pred_global) strictly for this macro-region!
        tr_r_glob = tr_r["tavg"].values + xgb_glob_t.predict(tr_r[feature_cols])
        es_r_glob = es_r["tavg"].values + xgb_glob_t.predict(es_r[feature_cols])
        m_res = xgb.XGBRegressor(
            n_estimators=400, learning_rate=0.025, max_depth=4, min_child_weight=35,
            subsample=0.8, colsample_bytree=0.7, reg_alpha=5.0, reg_lambda=25.0,
            tree_method="hist", device="cuda", early_stopping_rounds=30, eval_metric="mae", random_state=42
        )
        m_res.fit(
            tr_r[feature_cols], (tr_r["target_tavg_next_1d"].values - tr_r_glob),
            eval_set=[(es_r[feature_cols], (es_r["target_tavg_next_1d"].values - es_r_glob))],
            verbose=False,
        )
        p_ca_res = ca_r["pred_global"].values + m_res.predict(ca_r[feature_cols])
        p_te_res = te_r["pred_global"].values + m_res.predict(te_r[feature_cols])

        # Find optimal MoE convex blend on disjoint Val_Calib (2024)
        best_w, best_mae = (1.0, 0.0, 0.0), float("inf")
        y_ca_r = ca_r["target_tavg_next_1d"].values
        p_ca_g = ca_r["pred_global"].values
        for w_g in np.linspace(0.0, 1.0, 11):
            for w_r in np.linspace(0.0, 1.0 - w_g, 11):
                w_res = max(0.0, 1.0 - w_g - w_r)
                p_b = w_g * p_ca_g + w_r * p_ca_reg + w_res * p_ca_res
                s = float(mean_absolute_error(y_ca_r, p_b))
                if s < best_mae:
                    best_mae = s
                    best_w = (round(float(w_g), 2), round(float(w_r), 2), round(float(w_res), 2))

        p_te_moe = best_w[0] * te_r["pred_global"].values + best_w[1] * p_te_reg + best_w[2] * p_te_res
        te_t.loc[te_r_mask, "pred_reg_only"] = p_te_reg
        te_t.loc[te_r_mask, "pred_moe"] = p_te_moe

        y_te_r = te_r["target_tavg_next_1d"].values
        mae_g = float(mean_absolute_error(y_te_r, te_r["pred_global"].values))
        mae_r = float(mean_absolute_error(y_te_r, p_te_reg))
        mae_m = float(mean_absolute_error(y_te_r, p_te_moe))
        hit_m = float(np.mean(np.abs(y_te_r - p_te_moe) <= 2.5) * 100.0)
        reg_temp_rows.append({
            "macro_region": mr, "n_test": int(len(y_te_r)),
            "global_mae": round(mae_g, 4), "regional_only_mae": round(mae_r, 4), "moe_mae": round(mae_m, 4),
            "delta_vs_global": round(mae_m - mae_g, 4), "moe_hit_2_5c_pct": round(hit_m, 2),
            "weights_glob_reg_res": str(best_w),
        })
        print(f"  {mr:24s} | Global={mae_g:.3f}°C | RegionalOnly={mae_r:.3f}°C | MoE={mae_m:.3f}°C (Δ={mae_m-mae_g:+.3f}°C, Hit±2.5={hit_m:.1f}%) | w={best_w}")

    # Overall All-KZ MoE summary
    y_all = te_t["target_tavg_next_1d"].values
    mae_all_g = float(mean_absolute_error(y_all, te_t["pred_global"].values))
    mae_all_r = float(mean_absolute_error(y_all, te_t["pred_reg_only"].values))
    mae_all_m = float(mean_absolute_error(y_all, te_t["pred_moe"].values))
    print(f"  >>> ALL-KZ TOTAL (N={len(y_all)}) | Global={mae_all_g:.4f}°C | RegionalOnly={mae_all_r:.4f}°C | MoE={mae_all_m:.4f}°C (Δ={mae_all_m-mae_all_g:+.4f}°C)")

    pd.DataFrame(reg_temp_rows).to_csv(OUT_DIR / "moe_regional_temperature_comparison_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # TASK 2 & 3: PRECIPITATION (>= 0.1 mm) & FROST (Tmin <= 0°C) WITH REGIONAL MoE + PER-REGION THRESHOLDS
    # =========================================================================
    clf_moe_rows = []
    for tid, l_col, model_file in [
        ("precip_01mm_24h", "label_precip_01mm_1d", "xgb_all_kz_clf_precip_01mm_24h.json"),
        ("frost_0c_24h", "label_frost_0c_1d", "xgb_all_kz_clf_frost_0c_24h.json"),
    ]:
        print(f"\n=== TASK CLF ({tid}): GLOBAL vs 5 REGIONAL EXPERTS vs MoE (WITH PER-REGION THRESHOLDS) ===")
        xgb_g = xgb.XGBClassifier()
        xgb_g.load_model(MODELS_DIR / model_file)

        m_tr = tr_df[l_col].notna().values
        m_es = es_df[l_col].notna().values
        m_ca = ca_df[l_col].notna().values
        m_te = te_df[l_col].notna().values

        tr_c, es_c, ca_c, te_c = tr_df.loc[m_tr].copy(), es_df.loc[m_es].copy(), ca_df.loc[m_ca].copy(), te_df.loc[m_te].copy()
        ca_c["p_global"] = xgb_g.predict_proba(ca_c[feature_cols])[:, 1]
        te_c["p_global"] = xgb_g.predict_proba(te_c[feature_cols])[:, 1]

        # Global single threshold on 2024
        y_ca_all = ca_c[l_col].astype(int).values
        g_th, g_f1 = 0.5, -1.0
        for th in np.linspace(0.20, 0.75, 56):
            s = f1_score(y_ca_all, (ca_c["p_global"].values >= th).astype(int), zero_division=0)
            if s > g_f1:
                g_f1, g_th = s, float(th)

        te_c["p_moe"] = np.nan
        te_c["yb_moe"] = 0

        for mr in macro_regions:
            tr_r = tr_c[tr_c["macro_region"] == mr]
            es_r = es_c[es_c["macro_region"] == mr]
            ca_r = ca_c[ca_c["macro_region"] == mr]
            te_r_mask = (te_c["macro_region"] == mr).values
            te_r = te_c.loc[te_r_mask]
            if len(tr_r) < 500 or len(es_r) < 100 or len(te_r) < 100:
                te_c.loc[te_r_mask, "p_moe"] = te_r["p_global"].values
                te_c.loc[te_r_mask, "yb_moe"] = (te_r["p_global"].values >= g_th).astype(int)
                continue

            m_reg = xgb.XGBClassifier(
                n_estimators=850, learning_rate=0.03, max_depth=5, min_child_weight=25,
                subsample=0.8, colsample_bytree=0.75, reg_alpha=3.0, reg_lambda=15.0,
                tree_method="hist", device="cuda", early_stopping_rounds=40, eval_metric="logloss", random_state=42
            )
            m_reg.fit(tr_r[feature_cols], tr_r[l_col].astype(int).values, eval_set=[(es_r[feature_cols], es_r[l_col].astype(int).values)], verbose=False)
            p_ca_reg = m_reg.predict_proba(ca_r[feature_cols])[:, 1]
            p_te_reg = m_reg.predict_proba(te_r[feature_cols])[:, 1]

            # Find optimal blend alpha and region-specific threshold on Val_Calib (2024)
            y_ca_r = ca_r[l_col].astype(int).values
            best_a, best_brier = 0.5, float("inf")
            for a in np.linspace(0.0, 1.0, 11):
                p_b = a * ca_r["p_global"].values + (1.0 - a) * p_ca_reg
                bs = float(brier_score_loss(y_ca_r, p_b))
                if bs < best_brier:
                    best_brier, best_a = bs, float(a)

            p_ca_moe = best_a * ca_r["p_global"].values + (1.0 - best_a) * p_ca_reg
            p_te_moe = best_a * te_r["p_global"].values + (1.0 - best_a) * p_te_reg

            r_th, r_f1 = 0.5, -1.0
            for th in np.linspace(0.20, 0.75, 56):
                s = f1_score(y_ca_r, (p_ca_moe >= th).astype(int), zero_division=0)
                if s > r_f1:
                    r_f1, r_th = s, float(th)

            te_c.loc[te_r_mask, "p_moe"] = p_te_moe
            te_c.loc[te_r_mask, "yb_moe"] = (p_te_moe >= r_th).astype(int)

            y_te_r = te_r[l_col].astype(int).values
            f1_g = f1_score(y_te_r, (te_r["p_global"].values >= g_th).astype(int), zero_division=0) * 100.0
            f1_m = f1_score(y_te_r, (p_te_moe >= r_th).astype(int), zero_division=0) * 100.0
            acc_g = accuracy_score(y_te_r, (te_r["p_global"].values >= g_th).astype(int)) * 100.0
            acc_m = accuracy_score(y_te_r, (p_te_moe >= r_th).astype(int)) * 100.0
            auc_g = roc_auc_score(y_te_r, te_r["p_global"].values)
            auc_m = roc_auc_score(y_te_r, p_te_moe)
            clf_moe_rows.append({
                "task_id": tid, "macro_region": mr, "n_test": int(len(y_te_r)),
                "pos_rate_pct": round(float(y_te_r.mean()) * 100.0, 1),
                "global_acc_pct": round(acc_g, 2), "moe_acc_pct": round(acc_m, 2),
                "global_f1_pct": round(f1_g, 2), "moe_f1_pct": round(f1_m, 2),
                "delta_f1_pct": round(f1_m - f1_g, 2),
                "global_auc": round(auc_g, 4), "moe_auc": round(auc_m, 4),
                "alpha_global": round(best_a, 2), "region_threshold": round(r_th, 3),
            })
            print(
                f"  {mr:24s} (pos={y_te_r.mean()*100:4.1f}%) | Global F1={f1_g:5.2f}% (AUC={auc_g:.4f}) -> "
                f"MoE F1={f1_m:5.2f}% (Δ={f1_m-f1_g:+5.2f}%, Acc={acc_m:5.2f}%, AUC={auc_m:.4f}) | α={best_a:.1f}, τ*={r_th:.2f}"
            )

        y_te_all = te_c[l_col].astype(int).values
        g_all_f1 = f1_score(y_te_all, (te_c["p_global"].values >= g_th).astype(int)) * 100.0
        m_all_f1 = f1_score(y_te_all, te_c["yb_moe"].values) * 100.0
        g_all_acc = accuracy_score(y_te_all, (te_c["p_global"].values >= g_th).astype(int)) * 100.0
        m_all_acc = accuracy_score(y_te_all, te_c["yb_moe"].values) * 100.0
        g_all_auc = roc_auc_score(y_te_all, te_c["p_global"].values)
        m_all_auc = roc_auc_score(y_te_all, te_c["p_moe"].values)
        m_ece = expected_calibration_error(y_te_all, te_c["p_moe"].values)
        print(
            f"  >>> ALL-KZ TOTAL ({tid}) | Global: Acc={g_all_acc:.2f}%, F1={g_all_f1:.2f}%, AUC={g_all_auc:.4f} -> "
            f"MoE: Acc={m_all_acc:.2f}%, F1={m_all_f1:.2f}% (Δ={m_all_f1-g_all_f1:+.2f}%), AUC={m_all_auc:.4f}, ECE={m_ece:.4f}"
        )

    pd.DataFrame(clf_moe_rows).to_csv(OUT_DIR / "moe_regional_classification_comparison_2025_2026.csv", index=False, encoding="utf-8-sig")
    print(f"\nGlobal + 5 Regional Climate Experts (MoE) complete in {time.perf_counter()-t0:.2f}s!")


if __name__ == "__main__":
    main()
