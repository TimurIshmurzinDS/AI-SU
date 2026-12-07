"""AI-SU Full Weather Spectrum Suite v4.0 ULTIMATE (All-Kazakhstan, 139 Stations, 311 Features).
Trains and strictly validates ALL remaining physically grounded meteorological targets (+24h)
on strictly unseen Test (2025-2026) with disjoint Val_ES (2023) & Val_Calib (2024), 0% leakage:

PART A — Continuous Weather Variables (Regression +24h, XGBoost CUDA + CatBoost GPU Blend):
  1. wspd_24h       : Mean Wind Speed (m/s)
  2. pres_24h       : Sea-Level / Station Atmospheric Pressure (hPa)
  3. rhum_24h       : Relative Humidity (%)
  4. dwpt_24h       : Dew Point Temperature (°C)
  5. prcp_mm_24h    : Daily Precipitation Amount (mm, log1p-trained)

PART B — Sky State / Cloudiness (3-Class Multiclass +24h from WMO coco):
  6. sky_state_3c   : Ясно (coco 1-2) / Облачно (coco 3-4) / Осадки или туман (coco >= 5)

PART C — Severe & Practical Weather Hazards (Binary Classification +24h, L1/L2 Native Calibrated):
  7. heat_30c       : Жара (Tmax >= +30°C)
  8. heat_35c       : Сильная жара (Tmax >= +35°C)
  9. cold_m20c      : Сильный мороз (Tmin <= -20°C)
 10. cold_m25c      : Экстремальный мороз (Tmin <= -25°C)
 11. fog_24h        : Туман (WMO coco == 5)
 12. icing_wet_24h  : Гололёд / Переход через 0°C с осадками (Tmin<=0<Tmax & prcp>=0.1)
 13. blizzard_24h   : Метель / Буран (Tavg<=0 & prcp>=0.5 & Wmax>=10 m/s)
 14. gale_15ms_24h  : Штормовой ветер (Wmax >= 15 m/s)
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import warnings

import catboost as cb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
import xgboost as xgb

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
MODELS_DIR = OUT_DIR / "models"
FIG_DIR = OUT_DIR / "figures"


def expected_calibration_error(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 15) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    for i in range(n_bins):
        m = (y_prob >= bins[i]) & (y_prob <= bins[i + 1] if i == n_bins - 1 else y_prob < bins[i + 1])
        if m.sum() > 0:
            ece += (m.sum() / n) * abs(float(y_true[m].mean()) - float(y_prob[m].mean()))
    return float(ece)


def build_next_day_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Strictly calendar-checked t+1 shifts inside each station (zero leakage)."""
    df = df.sort_values(["station_id", "date"]).reset_index(drop=True)
    g = df.groupby("station_id", sort=False)
    d_fwd1 = (g["date"].shift(-1) - df["date"]).dt.days

    def fwd1(col: str) -> np.ndarray:
        return np.where(d_fwd1 == 1, g[col].shift(-1).values, np.nan)

    df["target_pres_next_1d"] = fwd1("pres")
    df["target_rhum_next_1d"] = fwd1("ev_rhum_late")
    df["target_dwpt_next_1d"] = fwd1("ev_dwpt_late")
    df["target_coco_next_1d"] = fwd1("ev_coco_late")

    # 3-class Sky State from observed WMO coco on Day t+1
    c1 = df["target_coco_next_1d"].values
    sky = np.full(len(df), np.nan, dtype=float)
    sky[(c1 >= 1) & (c1 <= 2)] = 0.0   # Ясно / Малооблачно
    sky[(c1 >= 3) & (c1 <= 4)] = 1.0   # Облачно / Пасмурно
    sky[c1 >= 5] = 2.0                 # Туман или Осадки
    df["label_sky_state_3c_1d"] = sky

    # Severe & practical binary hazards (strictly observed Day t+1; NaN if inputs missing)
    tmax1 = df["target_tmax_next_1d"].values
    tmin1 = df["target_tmin_next_1d"].values
    tavg1 = df["target_tavg_next_1d"].values
    prcp1 = df["target_prcp_next_1d"].values
    wmax1 = df["target_wmax_unified_1d"].values

    df["label_heat_30c_1d"] = np.where(~np.isnan(tmax1), (tmax1 >= 30.0).astype(float), np.nan)
    df["label_heat_35c_1d"] = np.where(~np.isnan(tmax1), (tmax1 >= 35.0).astype(float), np.nan)
    df["label_cold_m20c_1d"] = np.where(~np.isnan(tmin1), (tmin1 <= -20.0).astype(float), np.nan)
    df["label_cold_m25c_1d"] = np.where(~np.isnan(tmin1), (tmin1 <= -25.0).astype(float), np.nan)
    df["label_fog_1d"] = np.where(~np.isnan(c1), (c1 == 5).astype(float), np.nan)

    valid_ice = (~np.isnan(tmin1)) & (~np.isnan(tmax1)) & (~np.isnan(prcp1))
    df["label_icing_wet_1d"] = np.where(valid_ice, ((tmin1 <= 0.0) & (tmax1 > 0.0) & (prcp1 >= 0.1)).astype(float), np.nan)

    valid_bliz = (~np.isnan(tavg1)) & (~np.isnan(prcp1)) & (~np.isnan(wmax1))
    df["label_blizzard_1d"] = np.where(valid_bliz, ((tavg1 <= 0.0) & (prcp1 >= 0.5) & (wmax1 >= 10.0)).astype(float), np.nan)

    df["label_gale_15ms_1d"] = np.where(~np.isnan(wmax1), (wmax1 >= 15.0).astype(float), np.nan)
    return df


def main() -> None:
    t0 = time.perf_counter()
    print("Loading All-KZ v4.0 ULTIMATE dataset & feature schema...")
    df = pd.read_parquet(OUT_DIR / "all_kz_weather_labeled_daily.parquet")
    schema = json.loads((MODELS_DIR / "all_kz_feature_schema.json").read_text(encoding="utf-8"))
    feature_cols = schema["feature_cols"]

    df = build_next_day_targets(df)
    tr_df = df[df["year"] <= 2022].reset_index(drop=True)
    es_df = df[df["year"] == 2023].reset_index(drop=True)
    ca_df = df[df["year"] == 2024].reset_index(drop=True)
    te_df = df[df["year"] >= 2025].reset_index(drop=True)

    # =========================================================================
    # PART A: 5 CONTINUOUS WEATHER VARIABLES (REGRESSION +24h)
    # =========================================================================
    reg_specs = [
        ("wspd_24h", "Средняя скорость ветра +24ч", "м/с", "target_wspd_next_1d", "wspd", False, False, 1.5),
        ("pres_24h", "Атмосферное давление +24ч", "гПа", "target_pres_next_1d", "pres", True, False, 4.0),
        ("rhum_24h", "Относительная влажность +24ч", "%", "target_rhum_next_1d", "ev_rhum_late", False, False, 10.0),
        ("dwpt_24h", "Точка росы +24ч", "°C", "target_dwpt_next_1d", "ev_dwpt_late", True, False, 2.5),
        ("prcp_mm_24h", "Сумма осадков +24ч", "мм", "target_prcp_next_1d", "prcp", False, True, 2.0),
    ]
    reg_rows = []
    print("\n================ PART A: CONTINUOUS WEATHER REGRESSION (+24h) ================")
    for tid, title_ru, unit, t_col, b_col, use_delta, use_log1p, hit_tol in reg_specs:
        t_m = time.perf_counter()
        m_tr = (tr_df[t_col].notna() & tr_df[b_col].notna()).values
        m_es = (es_df[t_col].notna() & es_df[b_col].notna()).values
        m_ca = (ca_df[t_col].notna() & ca_df[b_col].notna()).values
        m_te = (te_df[t_col].notna() & te_df[b_col].notna()).values

        X_tr, X_es, X_ca, X_te = tr_df.loc[m_tr, feature_cols], es_df.loc[m_es, feature_cols], ca_df.loc[m_ca, feature_cols], te_df.loc[m_te, feature_cols]
        b_tr, b_es, b_ca, b_te = tr_df.loc[m_tr, b_col].values, es_df.loc[m_es, b_col].values, ca_df.loc[m_ca, b_col].values, te_df.loc[m_te, b_col].values
        y_tr_abs, y_es_abs, y_ca_abs, y_te_abs = tr_df.loc[m_tr, t_col].values, es_df.loc[m_es, t_col].values, ca_df.loc[m_ca, t_col].values, te_df.loc[m_te, t_col].values

        if use_log1p:
            y_tr_t = np.log1p(np.clip(y_tr_abs, 0.0, None))
            y_es_t = np.log1p(np.clip(y_es_abs, 0.0, None))
        elif use_delta:
            y_tr_t = y_tr_abs - b_tr
            y_es_t = y_es_abs - b_es
        else:
            y_tr_t = y_tr_abs
            y_es_t = y_es_abs

        xm = xgb.XGBRegressor(
            n_estimators=1000, learning_rate=0.04, max_depth=7, min_child_weight=25,
            subsample=0.8, colsample_bytree=0.7, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=40, eval_metric="mae", random_state=42,
        )
        xm.fit(X_tr, y_tr_t, eval_set=[(X_es, y_es_t)], verbose=False)
        xm.save_model(MODELS_DIR / f"xgb_spectrum_{tid}.json")

        cm_reg = cb.CatBoostRegressor(
            iterations=1100, learning_rate=0.05, depth=7, l2_leaf_reg=12.0,
            loss_function="RMSE", task_type="GPU", random_seed=42, verbose=False,
        )
        cm_reg.fit(X_tr, y_tr_t, eval_set=(X_es, y_es_t), early_stopping_rounds=40, verbose=False)
        cm_reg.save_model(str(MODELS_DIR / f"cb_spectrum_{tid}.cbm"))

        def inv_tr(pred_raw, base_arr):
            if use_log1p:
                return np.clip(np.expm1(pred_raw), 0.0, None)
            if use_delta:
                return base_arr + pred_raw
            if tid == "rhum_24h":
                return np.clip(pred_raw, 0.0, 100.0)
            if tid == "wspd_24h":
                return np.clip(pred_raw, 0.0, None)
            return pred_raw

        ca_x, te_x = inv_tr(xm.predict(X_ca), b_ca), inv_tr(xm.predict(X_te), b_te)
        ca_c, te_c = inv_tr(cm_reg.predict(X_ca), b_ca), inv_tr(cm_reg.predict(X_te), b_te)

        # Tune blend weight strictly on Val_Calib 2024
        best_a, best_ca_mae = 0.5, float("inf")
        for a in np.linspace(0.0, 1.0, 21):
            m_val = mean_absolute_error(y_ca_abs, a * ca_x + (1.0 - a) * ca_c)
            if m_val < best_ca_mae:
                best_ca_mae, best_a = m_val, float(a)

        pred_te = best_a * te_x + (1.0 - best_a) * te_c
        mae = float(mean_absolute_error(y_te_abs, pred_te))
        rmse = float(np.sqrt(mean_squared_error(y_te_abs, pred_te)))
        r2 = float(r2_score(y_te_abs, pred_te)) * 100.0
        mae_pers = float(mean_absolute_error(y_te_abs, b_te))
        skill = (1.0 - mae / mae_pers) * 100.0
        hit = float(np.mean(np.abs(y_te_abs - pred_te) <= hit_tol) * 100.0)
        corr = float(np.corrcoef(y_te_abs, pred_te)[0, 1])

        row = {
            "task_id": tid, "title_ru": title_ru, "unit": unit, "n_test": int(len(y_te_abs)),
            "mae": round(mae, 3), "rmse": round(rmse, 3), "r2_pct": round(r2, 2), "pearson_r": round(corr, 4),
            "pers_mae": round(mae_pers, 3), "skill_vs_pers_pct": round(skill, 2),
            "hit_tol": f"±{hit_tol} {unit}", "hit_rate_pct": round(hit, 2),
            "xgb_weight": round(best_a, 2), "train_s": round(time.perf_counter() - t_m, 1),
        }
        reg_rows.append(row)
        print(
            f"  {title_ru:30s} (N={row['n_test']:6d}) | MAE={mae:6.3f} {unit} (Pers={mae_pers:6.3f}, Skill={skill:+5.2f}%) | "
            f"RMSE={rmse:6.3f} | R2={r2:5.2f}% | r={corr:.3f} | Hit({row['hit_tol']})={hit:5.2f}% | {row['train_s']}s"
        )

    reg_df = pd.DataFrame(reg_rows)
    reg_df.to_csv(OUT_DIR / "all_kz_full_spectrum_regression_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PART B: SKY STATE / CLOUDINESS (3-CLASS MULTICLASS +24h FROM WMO COCO)
    # =========================================================================
    print("\n================ PART B: SKY STATE / CLOUDINESS 3-CLASS (+24h) ================")
    t_m = time.perf_counter()
    sky_names = ["Ясно / Малообл.", "Облачно / Пасм.", "Осадки / Туман"]
    m_tr = tr_df["label_sky_state_3c_1d"].notna().values
    m_es = es_df["label_sky_state_3c_1d"].notna().values
    m_ca = ca_df["label_sky_state_3c_1d"].notna().values
    m_te = te_df["label_sky_state_3c_1d"].notna().values

    X_tr, y_tr = tr_df.loc[m_tr, feature_cols], tr_df.loc[m_tr, "label_sky_state_3c_1d"].astype(int).values
    X_es, y_es = es_df.loc[m_es, feature_cols], es_df.loc[m_es, "label_sky_state_3c_1d"].astype(int).values
    X_ca, y_ca = ca_df.loc[m_ca, feature_cols], ca_df.loc[m_ca, "label_sky_state_3c_1d"].astype(int).values
    X_te, y_te = te_df.loc[m_te, feature_cols], te_df.loc[m_te, "label_sky_state_3c_1d"].astype(int).values

    xs = xgb.XGBClassifier(
        objective="multi:softprob", num_class=3, n_estimators=900, learning_rate=0.04,
        max_depth=6, min_child_weight=25, subsample=0.8, colsample_bytree=0.7,
        reg_alpha=3.0, reg_lambda=12.0, tree_method="hist", device="cuda",
        early_stopping_rounds=40, eval_metric="mlogloss", random_state=42,
    )
    xs.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], verbose=False)
    xs.save_model(MODELS_DIR / "xgb_spectrum_sky_state_3c.json")

    cs = cb.CatBoostClassifier(
        loss_function="MultiClass", iterations=1000, learning_rate=0.05, depth=6,
        l2_leaf_reg=12.0, task_type="GPU", random_seed=42, verbose=False,
    )
    cs.fit(X_tr, y_tr, eval_set=(X_es, y_es), early_stopping_rounds=40, verbose=False)
    cs.save_model(str(MODELS_DIR / "cb_spectrum_sky_state_3c.cbm"))

    p_ca_s = 0.55 * xs.predict_proba(X_ca) + 0.45 * cs.predict_proba(X_ca)
    p_te_s = 0.55 * xs.predict_proba(X_te) + 0.45 * cs.predict_proba(X_te)
    yp_s = p_te_s.argmax(axis=1)
    sky_acc = accuracy_score(y_te, yp_s) * 100.0
    sky_wf1 = f1_score(y_te, yp_s, average="weighted") * 100.0
    sky_mf1 = f1_score(y_te, yp_s, average="macro") * 100.0
    sky_auc = roc_auc_score(y_te, p_te_s, multi_class="ovr", average="macro")
    # Also Clear vs Cloudy+Wet binary discrimination
    clear_auc = roc_auc_score((y_te == 0).astype(int), p_te_s[:, 0])
    clear_acc = accuracy_score((y_te == 0).astype(int), (p_te_s[:, 0] >= 0.5).astype(int)) * 100.0
    print(
        f"  Sky State 3-Class (N={len(y_te):6d}) | Acc={sky_acc:.2f}% | Weighted-F1={sky_wf1:.2f}% | "
        f"Macro OvR AUC={sky_auc:.4f} | Ясно vs Облачно/Осадки: Acc={clear_acc:.2f}%, AUC={clear_auc:.4f} | {time.perf_counter()-t_m:.1f}s"
    )
    sky_rows = []
    for ci, cname in enumerate(sky_names):
        yb = (y_te == ci).astype(int)
        sky_rows.append({
            "class_id": ci, "class_ru": cname, "n_support": int(yb.sum()),
            "share_pct": round(float(yb.mean()) * 100, 2),
            "roc_auc_ovr": round(float(roc_auc_score(yb, p_te_s[:, ci])), 4),
            "f1_pct": round(float(f1_score(yb, (yp_s == ci).astype(int), zero_division=0)) * 100, 2),
            "ece": round(expected_calibration_error(yb, p_te_s[:, ci]), 4),
        })
    pd.DataFrame(sky_rows).to_csv(OUT_DIR / "all_kz_sky_state_3class_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PART C: 8 SEVERE & PRACTICAL WEATHER HAZARDS (BINARY CLASSIFICATION +24h)
    # =========================================================================
    haz_specs = [
        ("heat_30c", "Жара (Tmax ≥ +30°C)", "label_heat_30c_1d"),
        ("heat_35c", "Сильная жара (Tmax ≥ +35°C)", "label_heat_35c_1d"),
        ("cold_m20c", "Сильный мороз (Tmin ≤ −20°C)", "label_cold_m20c_1d"),
        ("cold_m25c", "Экстр. мороз (Tmin ≤ −25°C)", "label_cold_m25c_1d"),
        ("fog_24h", "Туман (WMO Fog)", "label_fog_1d"),
        ("icing_wet_24h", "Гололёд / Мокрый переход 0°C", "label_icing_wet_1d"),
        ("blizzard_24h", "Метель / Буран (Снег+Ветер≥10)", "label_blizzard_1d"),
        ("gale_15ms_24h", "Штормовой ветер (≥ 15 м/с)", "label_gale_15ms_1d"),
    ]
    haz_rows = []
    print("\n================ PART C: 8 SEVERE & PRACTICAL WEATHER HAZARDS (+24h) ================")
    for tid, title_ru, l_col in haz_specs:
        t_m = time.perf_counter()
        m_tr = tr_df[l_col].notna().values
        m_es = es_df[l_col].notna().values
        m_ca = ca_df[l_col].notna().values
        m_te = te_df[l_col].notna().values

        X_tr, y_tr = tr_df.loc[m_tr, feature_cols], tr_df.loc[m_tr, l_col].astype(int).values
        X_es, y_es = es_df.loc[m_es, feature_cols], es_df.loc[m_es, l_col].astype(int).values
        X_ca, y_ca = ca_df.loc[m_ca, feature_cols], ca_df.loc[m_ca, l_col].astype(int).values
        X_te, y_te = te_df.loc[m_te, feature_cols], te_df.loc[m_te, l_col].astype(int).values

        xh = xgb.XGBClassifier(
            n_estimators=900, learning_rate=0.04, max_depth=6, min_child_weight=25,
            subsample=0.8, colsample_bytree=0.7, reg_alpha=3.0, reg_lambda=12.0,
            tree_method="hist", device="cuda", early_stopping_rounds=40, eval_metric="logloss", random_state=42,
        )
        xh.fit(X_tr, y_tr, eval_set=[(X_es, y_es)], verbose=False)
        xh.save_model(MODELS_DIR / f"xgb_spectrum_{tid}.json")

        ch = cb.CatBoostClassifier(
            iterations=1000, learning_rate=0.05, depth=6, l2_leaf_reg=12.0,
            task_type="GPU", random_seed=42, verbose=False,
        )
        ch.fit(X_tr, y_tr, eval_set=(X_es, y_es), early_stopping_rounds=40, verbose=False)
        ch.save_model(str(MODELS_DIR / f"cb_spectrum_{tid}.cbm"))

        p_ca = 0.55 * xh.predict_proba(X_ca)[:, 1] + 0.45 * ch.predict_proba(X_ca)[:, 1]
        p_te = 0.55 * xh.predict_proba(X_te)[:, 1] + 0.45 * ch.predict_proba(X_te)[:, 1]

        # Optimal threshold strictly on Val_Calib 2024
        best_th, best_f1 = 0.5, -1.0
        for th in np.linspace(0.08, 0.75, 68):
            s = f1_score(y_ca, (p_ca >= th).astype(int), zero_division=0)
            if s > best_f1:
                best_f1, best_th = s, float(th)

        yb = (p_te >= best_th).astype(int)
        row = {
            "task_id": tid, "title_ru": title_ru, "n_test": int(len(y_te)),
            "n_pos_test": int(y_te.sum()), "pos_rate_pct": round(float(y_te.mean()) * 100.0, 2),
            "accuracy_pct": round(float(accuracy_score(y_te, yb)) * 100.0, 2),
            "f1_pct": round(float(f1_score(y_te, yb, zero_division=0)) * 100.0, 2),
            "precision_pct": round(float(precision_score(y_te, yb, zero_division=0)) * 100.0, 2),
            "recall_pct": round(float(recall_score(y_te, yb, zero_division=0)) * 100.0, 2),
            "roc_auc": round(float(roc_auc_score(y_te, p_te)), 4),
            "pr_auc": round(float(average_precision_score(y_te, p_te)), 4),
            "brier": round(float(brier_score_loss(y_te, p_te)), 4),
            "ece": round(expected_calibration_error(y_te, p_te), 4),
            "threshold": round(best_th, 3),
            "train_s": round(time.perf_counter() - t_m, 1),
        }
        haz_rows.append(row)
        print(
            f"  {title_ru:32s} | Pos={row['n_pos_test']:5d} ({row['pos_rate_pct']:5.2f}%) | "
            f"Acc={row['accuracy_pct']:5.2f}% | F1={row['f1_pct']:5.2f}% (P={row['precision_pct']:5.1f}/R={row['recall_pct']:5.1f}) | "
            f"ROC-AUC={row['roc_auc']:.4f} | Brier={row['brier']:.4f} | ECE={row['ece']:.4f} | {row['train_s']}s"
        )

    haz_df = pd.DataFrame(haz_rows)
    haz_df.to_csv(OUT_DIR / "all_kz_full_spectrum_hazards_2025_2026.csv", index=False, encoding="utf-8-sig")

    # =========================================================================
    # PUBLICATION-GRADE 2-PANEL FIGURE: 17_full_weather_spectrum_kazakhstan.png
    # =========================================================================
    # Combine core v4.0 hazards + 8 new hazards for the full 12-phenomenon chart!
    core_clf = pd.read_csv(OUT_DIR / "all_kz_classification_metrics_2025_2026.csv")
    core_map = [
        ("Заморозки (Tmin ≤ 0°C)", core_clf[(core_clf["task_id"] == "frost_0c_24h") & (core_clf["slice"] == "All_KZ_Full_Test")].iloc[0]),
        ("Осадки (≥ 0.1 мм)", core_clf[core_clf["task_id"] == "precip_01mm_24h"].iloc[0]),
        ("Сильные осадки (≥ 5 мм)", core_clf[core_clf["task_id"] == "heavy_precip_5mm_24h"].iloc[0]),
        ("Сильный ветер (≥ 10 м/с)", core_clf[core_clf["task_id"] == "strong_wind_10ms_24h"].iloc[0]),
    ]
    all_haz_plot = []
    for lbl, r in core_map:
        all_haz_plot.append({"label": lbl, "roc_auc": float(r["roc_auc"]), "acc": float(r["accuracy_pct"]), "f1": float(r["f1_pct"]), "ece": float(r["ece"])})
    for r in haz_df.itertuples():
        all_haz_plot.append({"label": r.title_ru, "roc_auc": float(r.roc_auc), "acc": float(r.accuracy_pct), "f1": float(r.f1_pct), "ece": float(r.ece)})
    all_haz_plot.append({"label": "Ясно vs Облачно (WMO)", "roc_auc": float(clear_auc), "acc": float(clear_acc), "f1": float(sky_wf1), "ece": float(sky_rows[0]["ece"])})
    hp_df = pd.DataFrame(all_haz_plot).sort_values("roc_auc", ascending=True)

    # Combine core temperature + 5 new continuous variables for Left panel (Skill vs Persistence + R²)
    core_reg = pd.read_csv(OUT_DIR / "all_kz_regression_metrics_2025_2026.csv")
    cr_fus = core_reg[core_reg["model"] == "AI_SU_AllKZ_Fusion"].set_index("task_id")
    cont_plot = [
        {"label": "Ср. темп. Tavg +24ч (°C)", "skill": float(cr_fus.loc["tavg_24h", "skill_vs_persistence_pct"]), "r2": float(cr_fus.loc["tavg_24h", "all_kz_r2_pct"]), "mae_str": f"{cr_fus.loc['tavg_24h','all_kz_mae']:.2f}°C"},
        {"label": "Мин. темп. Tmin +24ч (°C)", "skill": float(cr_fus.loc["tmin_24h", "skill_vs_persistence_pct"]), "r2": float(cr_fus.loc["tmin_24h", "all_kz_r2_pct"]), "mae_str": f"{cr_fus.loc['tmin_24h','all_kz_mae']:.2f}°C"},
        {"label": "Макс. темп. Tmax +24ч (°C)", "skill": float(cr_fus.loc["tmax_24h", "skill_vs_persistence_pct"]), "r2": float(cr_fus.loc["tmax_24h", "all_kz_r2_pct"]), "mae_str": f"{cr_fus.loc['tmax_24h','all_kz_mae']:.2f}°C"},
    ]
    for r in reg_df.itertuples():
        cont_plot.append({"label": f"{r.title_ru} ({r.unit})", "skill": float(r.skill_vs_pers_pct), "r2": max(float(r.r2_pct), 0.0), "mae_str": f"{r.mae:.2f} {r.unit}"})
    cp_df = pd.DataFrame(cont_plot).sort_values("skill", ascending=True)

    fig, axes = plt.subplots(1, 2, figsize=(17.0, 6.8), dpi=160)
    fig.patch.set_facecolor("white")

    # Left: All 8 Continuous Meteorological Elements (+24h Skill vs Persistence & MAE)
    ax = axes[0]
    y_pos = np.arange(len(cp_df))
    colors_c = ["#2A9D8F" if s >= 35 else ("#3B82F6" if s >= 25 else "#F59E0B") for s in cp_df["skill"]]
    ax.barh(y_pos, cp_df["skill"], color=colors_c, edgecolor="#1E293B", linewidth=0.7, height=0.65)
    for i, r in enumerate(cp_df.itertuples()):
        ax.text(r.skill + 0.8, i, f"+{r.skill:.1f}%  |  MAE={r.mae_str}  (R²={r.r2:.1f}%)", va="center", fontsize=8.4, fontweight="bold", color="#1D3557")
    ax.set_yticks(y_pos)
    ax.set_yticklabels(cp_df["label"], fontsize=9.0, fontweight="bold")
    ax.set_xlim(0, max(cp_df["skill"].max() + 26, 65))
    ax.set_xlabel("Преимущество над инерцией Skill vs Persistence (%)", fontsize=9.5, fontweight="bold")
    ax.set_title("Полный спектр непрерывных метеовеличин (+24ч)\n8 величин по всему Казахстану (139 ст., Тест 2025–2026)", fontsize=10.5, fontweight="bold", color="#1D3557")
    ax.grid(axis="x", linestyle="--", alpha=0.45)

    # Right: All 13 Weather Phenomena & Hazards (ROC-AUC + Accuracy)
    ax2 = axes[1]
    y_pos2 = np.arange(len(hp_df))
    colors_h = ["#0F766E" if a >= 0.95 else ("#2563EB" if a >= 0.88 else "#7C3AED") for a in hp_df["roc_auc"]]
    ax2.barh(y_pos2, hp_df["roc_auc"], color=colors_h, edgecolor="#1E293B", linewidth=0.7, height=0.68)
    for i, r in enumerate(hp_df.itertuples()):
        ax2.text(r.roc_auc + 0.008, i, f"AUC={r.roc_auc:.3f}  |  Acc={r.acc:.1f}%  (ECE={r.ece:.3f})", va="center", fontsize=8.0, fontweight="bold", color="#1D3557")
    ax2.set_yticks(y_pos2)
    ax2.set_yticklabels(hp_df["label"], fontsize=8.8, fontweight="bold")
    ax2.set_xlim(0.70, 1.18)
    ax2.axvline(0.85, color="#94A3B8", linestyle=":", linewidth=1.1)
    ax2.axvline(0.95, color="#0F766E", linestyle=":", linewidth=1.1)
    ax2.set_xlabel("ROC-AUC на строго независимом Тесте 2025–2026", fontsize=9.5, fontweight="bold")
    ax2.set_title("Полный спектр погодных явлений и штормов (+24ч)\n13 явлений: от заморозков и жары до метели, тумана и гололёда", fontsize=10.5, fontweight="bold", color="#1D3557")
    ax2.grid(axis="x", linestyle="--", alpha=0.45)

    plt.tight_layout()
    fig_path = FIG_DIR / "17_full_weather_spectrum_kazakhstan.png"
    plt.savefig(fig_path, dpi=160, bbox_inches="tight")
    plt.close(fig)

    print(f"\nSaved figure: {fig_path}")
    print(f"AI-SU FULL WEATHER SPECTRUM SUITE COMPLETE in {time.perf_counter()-t0:.1f}s!")


if __name__ == "__main__":
    main()
