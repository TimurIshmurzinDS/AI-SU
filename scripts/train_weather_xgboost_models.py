"""Train and evaluate a 14-model XGBoost multi-horizon weather forecasting suite (0-72h / +1d, +2d, +3d)
on the labeled Kazhydromet Balkhash-Alakol dataset (2000-2026).

Uses RTX 5070 GPU (`tree_method="hist", device="cuda"`) with automatic fallback to multi-core CPU (`n_jobs=-1`).
Evaluates on the strictly held-out `test` split (2025-01-01 .. 2026-09-30) against Persistence and Climatology
baselines, saves trained models (`models/*.json`), metrics CSV/JSON reports, verification charts, updates the
Jupyter Notebook with Section 8, and refreshes the ZIP package.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import shutil
import time
import zipfile
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    roc_auc_score,
    roc_curve,
    precision_recall_curve,
)
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
LEARNING_DIR = Path(r"C:\Users\Timur\Desktop\Code\Learning")
OUT_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
ZIP_PATH = ROOT / "output/weather-xgboost-dataset-20261123.zip"
MODELS_DIR = OUT_DIR / "models"
FIG_DIR = OUT_DIR / "figures"
NB_PATH = OUT_DIR / "kazhydromet_weather_eda_and_labeling.ipynb"


def detect_xgb_device() -> str:
    try:
        X_tmp = np.array([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0], [7.0, 8.0]], dtype=np.float32)
        y_tmp = np.array([1.0, 2.0, 3.0, 4.0], dtype=np.float32)
        m = xgb.XGBRegressor(n_estimators=2, max_depth=2, tree_method="hist", device="cuda")
        m.fit(X_tmp, y_tmp)
        return "cuda"
    except Exception as exc:
        print(f"CUDA device check fell back to CPU: {exc}")
        return "cpu"


def get_feature_columns(df: pd.DataFrame) -> list[str]:
    exclude_prefixes = ("target_", "label_")
    exclude_exact = {
        "station_id",
        "station_name_ru",
        "zone_id",
        "date",
        "split",
        "elevation_zone",
    }
    cols = []
    for c in df.columns:
        if c in exclude_exact or any(c.startswith(p) for p in exclude_prefixes):
            continue
        if pd.api.types.is_numeric_dtype(df[c]):
            cols.append(c)
    return cols


def compute_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_pers: np.ndarray, y_clim: np.ndarray | None = None) -> dict[str, float]:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred))
    bias = float(np.mean(y_pred - y_true))

    pers_mask = ~np.isnan(y_pers)
    mae_pers = float(mean_absolute_error(y_true[pers_mask], y_pers[pers_mask])) if pers_mask.any() else np.nan
    rmse_pers = float(np.sqrt(mean_squared_error(y_true[pers_mask], y_pers[pers_mask]))) if pers_mask.any() else np.nan
    skill_vs_pers = float((1.0 - mae / mae_pers) * 100.0) if mae_pers and mae_pers > 0 else np.nan

    mae_clim = np.nan
    skill_vs_clim = np.nan
    if y_clim is not None:
        clim_mask = ~np.isnan(y_clim)
        if clim_mask.any():
            mae_clim = float(mean_absolute_error(y_true[clim_mask], y_clim[clim_mask]))
            skill_vs_clim = float((1.0 - mae / mae_clim) * 100.0) if mae_clim > 0 else np.nan

    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": round(r2, 4),
        "bias": round(bias, 4),
        "persistence_mae": round(mae_pers, 4) if not np.isnan(mae_pers) else None,
        "persistence_rmse": round(rmse_pers, 4) if not np.isnan(rmse_pers) else None,
        "skill_vs_persistence_pct": round(skill_vs_pers, 2) if not np.isnan(skill_vs_pers) else None,
        "climatology_mae": round(mae_clim, 4) if not np.isnan(mae_clim) else None,
        "skill_vs_climatology_pct": round(skill_vs_clim, 2) if not np.isnan(skill_vs_clim) else None,
    }


def compute_classification_metrics(y_true: np.ndarray, y_prob: np.ndarray, threshold: float) -> dict[str, float]:
    y_bin = (y_prob >= threshold).astype(int)
    tp = int(((y_bin == 1) & (y_true == 1)).sum())
    fp = int(((y_bin == 1) & (y_true == 0)).sum())
    fn = int(((y_bin == 0) & (y_true == 1)).sum())
    tn = int(((y_bin == 0) & (y_true == 0)).sum())

    pod = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    far = fp / (tp + fp) if (tp + fp) > 0 else 0.0
    csi = tp / (tp + fp + fn) if (tp + fp + fn) > 0 else 0.0
    f1 = float(f1_score(y_true, y_bin, zero_division=0))

    return {
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "brier_score": round(float(brier_score_loss(y_true, y_prob)), 4),
        "optimal_threshold": round(float(threshold), 3),
        "f1_score": round(f1, 4),
        "csi_threat_score": round(float(csi), 4),
        "pod_recall": round(float(pod), 4),
        "far_false_alarm_ratio": round(float(far), 4),
        "positive_rate_pct": round(float(y_true.mean() * 100.0), 2),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def find_best_f1_threshold(y_val: np.ndarray, p_val: np.ndarray) -> float:
    best_th = 0.5
    best_f1 = -1.0
    for th in np.linspace(0.10, 0.85, 31):
        score = f1_score(y_val, (p_val >= th).astype(int), zero_division=0)
        if score > best_f1:
            best_f1 = score
            best_th = float(th)
    return best_th


def main() -> None:
    t0_all = time.perf_counter()
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    device = detect_xgb_device()
    print(f"=== XGBoost Training Device: {device.upper()} (xgboost v{xgb.__version__}) ===")

    df = pd.read_parquet(OUT_DIR / "weather_xgboost_labeled_daily.parquet")
    df["elevation_zone_code"] = df["elevation_zone"].astype("category").cat.codes
    feature_cols = get_feature_columns(df)
    print(f"Dataset loaded: {len(df):,} rows, {len(feature_cols)} numeric input features X_t")

    train_df = df[df["split"] == "train"].reset_index(drop=True)
    val_df = df[df["split"] == "val"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)

    # Monthly station climatology lookup from train set (2000-2022) for Climatology baseline
    clim_lookup = {}
    for base_var in [
        "air_temperature_mean",
        "air_temperature_max",
        "air_temperature_min",
        "wind_speed_mean",
        "wind_speed_max_8_observations",
        "relative_humidity_mean",
        "station_pressure",
    ]:
        clim_lookup[base_var] = (
            train_df.groupby(["station_id", "month"])[base_var]
            .mean()
            .to_dict()
        )

    # 1. Define 9 Regression tasks
    regression_specs = [
        {
            "model_id": "xgb_reg_temp_mean_1d",
            "title": "Mean Air Temperature +1d (+24h)",
            "target_col": "target_temp_mean_next_1d",
            "base_col": "air_temperature_mean",
            "unit": "degC",
            "horizon_hours": 24,
            "use_delta": True,
            "delta_col": "target_temp_delta_1d",
        },
        {
            "model_id": "xgb_reg_temp_mean_2d",
            "title": "Mean Air Temperature +2d (+48h)",
            "target_col": "target_temp_mean_next_2d",
            "base_col": "air_temperature_mean",
            "unit": "degC",
            "horizon_hours": 48,
            "use_delta": True,
            "delta_col": "target_temp_delta_2d",
        },
        {
            "model_id": "xgb_reg_temp_mean_3d",
            "title": "Mean Air Temperature +3d (+72h)",
            "target_col": "target_temp_mean_next_3d",
            "base_col": "air_temperature_mean",
            "unit": "degC",
            "horizon_hours": 72,
            "use_delta": False,
            "delta_col": None,
        },
        {
            "model_id": "xgb_reg_temp_max_1d",
            "title": "Max Air Temperature +1d (+24h)",
            "target_col": "target_temp_max_next_1d",
            "base_col": "air_temperature_max",
            "unit": "degC",
            "horizon_hours": 24,
            "use_delta": False,
            "delta_col": None,
        },
        {
            "model_id": "xgb_reg_temp_min_1d",
            "title": "Min Air Temperature +1d (+24h)",
            "target_col": "target_temp_min_next_1d",
            "base_col": "air_temperature_min",
            "unit": "degC",
            "horizon_hours": 24,
            "use_delta": False,
            "delta_col": None,
        },
        {
            "model_id": "xgb_reg_wind_mean_1d",
            "title": "Mean Wind Speed +1d (+24h)",
            "target_col": "target_wind_mean_next_1d",
            "base_col": "wind_speed_mean",
            "unit": "m/s",
            "horizon_hours": 24,
            "use_delta": False,
            "delta_col": None,
        },
        {
            "model_id": "xgb_reg_wind_max_1d",
            "title": "Max Wind Speed (8 terms) +1d (+24h)",
            "target_col": "target_wind_max_next_1d",
            "base_col": "wind_speed_max_8_observations",
            "unit": "m/s",
            "horizon_hours": 24,
            "use_delta": False,
            "delta_col": None,
        },
        {
            "model_id": "xgb_reg_humidity_mean_1d",
            "title": "Mean Relative Humidity +1d (+24h)",
            "target_col": "target_humidity_mean_next_1d",
            "base_col": "relative_humidity_mean",
            "unit": "percent",
            "horizon_hours": 24,
            "use_delta": False,
            "delta_col": None,
        },
        {
            "model_id": "xgb_reg_pressure_1d",
            "title": "Station Pressure +1d (+24h)",
            "target_col": "target_pressure_next_1d",
            "base_col": "station_pressure",
            "unit": "hPa",
            "horizon_hours": 24,
            "use_delta": True,
            "delta_col": None,
        },
    ]

    reg_results = []
    importance_records = []
    test_preds_df = test_df[["station_id", "station_name_ru", "elevation_m", "elevation_zone", "date", "year", "month"]].copy()

    for spec in regression_specs:
        t_start = time.perf_counter()
        t_col = spec["target_col"]
        b_col = spec["base_col"]

        tr_mask = train_df[t_col].notna() & (train_df[b_col].notna() if spec["use_delta"] else True)
        va_mask = val_df[t_col].notna() & (val_df[b_col].notna() if spec["use_delta"] else True)
        te_mask = test_df[t_col].notna() & (test_df[b_col].notna() if spec["use_delta"] else True)

        X_tr = train_df.loc[tr_mask, feature_cols]
        X_va = val_df.loc[va_mask, feature_cols]
        X_te = test_df.loc[te_mask, feature_cols]

        if spec["use_delta"]:
            y_tr = (train_df.loc[tr_mask, t_col] - train_df.loc[tr_mask, b_col]).values
            y_va = (val_df.loc[va_mask, t_col] - val_df.loc[va_mask, b_col]).values
        else:
            y_tr = train_df.loc[tr_mask, t_col].values
            y_va = val_df.loc[va_mask, t_col].values

        model = xgb.XGBRegressor(
            n_estimators=1200,
            learning_rate=0.035,
            max_depth=7,
            min_child_weight=15,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_alpha=1.0,
            reg_lambda=5.0,
            tree_method="hist",
            device=device,
            early_stopping_rounds=45,
            eval_metric="mae",
            random_state=42,
            n_jobs=-1,
        )
        model.fit(
            X_tr,
            y_tr,
            eval_set=[(X_va, y_va)],
            verbose=False,
        )
        elapsed = time.perf_counter() - t_start
        best_iter = int(getattr(model, "best_iteration", model.n_estimators))

        raw_pred_te = model.predict(X_te)
        if spec["use_delta"]:
            y_pred_te = test_df.loc[te_mask, b_col].values + raw_pred_te
        else:
            y_pred_te = raw_pred_te

        y_true_te = test_df.loc[te_mask, t_col].values
        y_pers_te = test_df.loc[te_mask, b_col].values
        cmap = clim_lookup.get(b_col, {})
        y_clim_te = np.array([
            cmap.get((sid, int(m)), np.nan)
            for sid, m in zip(test_df.loc[te_mask, "station_id"], test_df.loc[te_mask, "month"])
        ])

        metrics = compute_regression_metrics(y_true_te, y_pred_te, y_pers_te, y_clim_te)
        model_path = MODELS_DIR / f"{spec['model_id']}.json"
        model.save_model(model_path)

        test_preds_df.loc[te_mask, f"actual_{t_col}"] = y_true_te
        test_preds_df.loc[te_mask, f"pred_{spec['model_id']}"] = y_pred_te
        test_preds_df.loc[te_mask, f"pers_{t_col}"] = y_pers_te

        # Top 15 features by gain
        booster = model.get_booster()
        gain_map = booster.get_score(importance_type="gain")
        total_gain = sum(gain_map.values()) or 1.0
        for rank_idx, (f_name, g_val) in enumerate(sorted(gain_map.items(), key=lambda x: x[1], reverse=True)[:15], start=1):
            importance_records.append({
                "model_id": spec["model_id"],
                "task_type": "regression",
                "rank": rank_idx,
                "feature": f_name,
                "gain": round(float(g_val), 2),
                "gain_share_pct": round(float(g_val / total_gain * 100.0), 2),
            })

        row_res = {
            "model_id": spec["model_id"],
            "title": spec["title"],
            "target_col": t_col,
            "unit": spec["unit"],
            "horizon_hours": spec["horizon_hours"],
            "mode": "residual_delta" if spec["use_delta"] else "direct",
            "device": device,
            "train_rows": int(tr_mask.sum()),
            "val_rows": int(va_mask.sum()),
            "test_rows": int(te_mask.sum()),
            "best_iteration": best_iter,
            "train_seconds": round(elapsed, 2),
            **metrics,
        }
        reg_results.append(row_res)
        print(
            f"[REG] {spec['model_id']:26s} | best_tree={best_iter:4d} ({elapsed:4.1f}s) | "
            f"Test MAE={metrics['mae']:6.3f} {spec['unit']:7s} (Pers={metrics['persistence_mae']}, Clim={metrics['climatology_mae']}) | "
            f"Skill vs Pers=+{metrics['skill_vs_persistence_pct']}% | R2={metrics['r2']:.4f}"
        )

    # 2. Define 5 Classification tasks (Operational Hazards & Precipitation Occurrence)
    classification_specs = [
        {
            "model_id": "xgb_clf_frost_0c_1d",
            "title": "Frost / Freezing (Tmin <= 0°C) +1d (+24h)",
            "label_col": "label_frost_0c_1d",
            "horizon_hours": 24,
        },
        {
            "model_id": "xgb_clf_precip_occurrence_1d",
            "title": "Precipitation Occurrence (>= 0.1 mm) +1d (+24h)",
            "label_col": "label_precip_occurrence_1d",
            "horizon_hours": 24,
        },
        {
            "model_id": "xgb_clf_heavy_precip_5mm_1d",
            "title": "Heavy Precipitation (>= 5.0 mm) +1d (+24h)",
            "label_col": "label_heavy_precip_5mm_1d",
            "horizon_hours": 24,
        },
        {
            "model_id": "xgb_clf_strong_wind_10ms_1d",
            "title": "Strong Wind Hazard (Wmax >= 10 m/s) +1d (+24h)",
            "label_col": "label_strong_wind_10ms_1d",
            "horizon_hours": 24,
        },
        {
            "model_id": "xgb_clf_sharp_cooling_5c_1d",
            "title": "Cold-Wave Drop (ΔT <= -5°C) +1d (+24h)",
            "label_col": "label_sharp_cooling_5c_1d",
            "horizon_hours": 24,
        },
    ]

    clf_results = []
    clf_curves: dict[str, dict[str, Any]] = {}

    for spec in classification_specs:
        t_start = time.perf_counter()
        l_col = spec["label_col"]

        tr_mask = train_df[l_col].notna()
        va_mask = val_df[l_col].notna()
        te_mask = test_df[l_col].notna()

        X_tr = train_df.loc[tr_mask, feature_cols]
        y_tr = train_df.loc[tr_mask, l_col].astype(int).values
        X_va = val_df.loc[va_mask, feature_cols]
        y_va = val_df.loc[va_mask, l_col].astype(int).values
        X_te = test_df.loc[te_mask, feature_cols]
        y_te = test_df.loc[te_mask, l_col].astype(int).values

        pos_count = max(int((y_tr == 1).sum()), 1)
        neg_count = max(int((y_tr == 0).sum()), 1)
        scale_pw = float(np.sqrt(neg_count / pos_count)) if neg_count > pos_count else 1.0

        clf = xgb.XGBClassifier(
            n_estimators=1000,
            learning_rate=0.035,
            max_depth=6,
            min_child_weight=15,
            subsample=0.8,
            colsample_bytree=0.8,
            reg_alpha=1.0,
            reg_lambda=5.0,
            scale_pos_weight=scale_pw,
            tree_method="hist",
            device=device,
            early_stopping_rounds=45,
            eval_metric="aucpr",
            random_state=42,
            n_jobs=-1,
        )
        clf.fit(
            X_tr,
            y_tr,
            eval_set=[(X_va, y_va)],
            verbose=False,
        )
        elapsed = time.perf_counter() - t_start
        best_iter = int(getattr(clf, "best_iteration", clf.n_estimators))

        p_va = clf.predict_proba(X_va)[:, 1]
        best_th = find_best_f1_threshold(y_va, p_va)

        p_te = clf.predict_proba(X_te)[:, 1]
        metrics = compute_classification_metrics(y_te, p_te, best_th)
        model_path = MODELS_DIR / f"{spec['model_id']}.json"
        clf.save_model(model_path)

        test_preds_df.loc[te_mask, f"actual_{l_col}"] = y_te
        test_preds_df.loc[te_mask, f"prob_{spec['model_id']}"] = p_te

        fpr, tpr, _ = roc_curve(y_te, p_te)
        prec, rec, _ = precision_recall_curve(y_te, p_te)
        clf_curves[spec["model_id"]] = {
            "title": spec["title"],
            "roc_auc": metrics["roc_auc"],
            "pr_auc": metrics["pr_auc"],
            "fpr": fpr[:: max(len(fpr) // 250, 1)],
            "tpr": tpr[:: max(len(tpr) // 250, 1)],
            "rec": rec[:: max(len(rec) // 250, 1)],
            "prec": prec[:: max(len(prec) // 250, 1)],
        }

        booster = clf.get_booster()
        gain_map = booster.get_score(importance_type="gain")
        total_gain = sum(gain_map.values()) or 1.0
        for rank_idx, (f_name, g_val) in enumerate(sorted(gain_map.items(), key=lambda x: x[1], reverse=True)[:15], start=1):
            importance_records.append({
                "model_id": spec["model_id"],
                "task_type": "classification",
                "rank": rank_idx,
                "feature": f_name,
                "gain": round(float(g_val), 2),
                "gain_share_pct": round(float(g_val / total_gain * 100.0), 2),
            })

        row_res = {
            "model_id": spec["model_id"],
            "title": spec["title"],
            "label_col": l_col,
            "horizon_hours": spec["horizon_hours"],
            "device": device,
            "train_rows": int(tr_mask.sum()),
            "val_rows": int(va_mask.sum()),
            "test_rows": int(te_mask.sum()),
            "best_iteration": best_iter,
            "train_seconds": round(elapsed, 2),
            **metrics,
        }
        clf_results.append(row_res)
        print(
            f"[CLF] {spec['model_id']:28s} | best_tree={best_iter:4d} ({elapsed:4.1f}s) | "
            f"Test ROC-AUC={metrics['roc_auc']:.4f} | PR-AUC={metrics['pr_auc']:.4f} | "
            f"F1={metrics['f1_score']:.4f} | CSI={metrics['csi_threat_score']:.4f}"
        )

    total_wall_s = round(time.perf_counter() - t0_all, 2)

    # Save tabular reports
    reg_df = pd.DataFrame(reg_results)
    clf_df = pd.DataFrame(clf_results)
    imp_df = pd.DataFrame(importance_records)

    reg_df.to_csv(OUT_DIR / "regression_metrics_test_2025_2026.csv", index=False, encoding="utf-8-sig")
    clf_df.to_csv(OUT_DIR / "classification_metrics_test_2025_2026.csv", index=False, encoding="utf-8-sig")
    imp_df.to_csv(OUT_DIR / "feature_importances_top15_per_model.csv", index=False, encoding="utf-8-sig")
    test_preds_df.to_parquet(OUT_DIR / "test_2025_2026_predictions.parquet", index=False)

    # Per-station test accuracy for +1d/+2d/+3d Mean Air Temperature & +1d Wind Max
    station_eval_rows = []
    for (sid, sname, elev), sgrp in test_preds_df.groupby(["station_id", "station_name_ru", "elevation_m"]):
        s_t1 = sgrp.dropna(subset=["actual_target_temp_mean_next_1d", "pred_xgb_reg_temp_mean_1d", "pers_target_temp_mean_next_1d"])
        s_t3 = sgrp.dropna(subset=["actual_target_temp_mean_next_3d", "pred_xgb_reg_temp_mean_3d", "pers_target_temp_mean_next_3d"])
        s_w1 = sgrp.dropna(subset=["actual_target_wind_max_next_1d", "pred_xgb_reg_wind_max_1d", "pers_target_wind_max_next_1d"])
        if len(s_t1) == 0:
            continue
        mae_t1 = float(mean_absolute_error(s_t1["actual_target_temp_mean_next_1d"], s_t1["pred_xgb_reg_temp_mean_1d"]))
        pers_t1 = float(mean_absolute_error(s_t1["actual_target_temp_mean_next_1d"], s_t1["pers_target_temp_mean_next_1d"]))
        mae_t3 = float(mean_absolute_error(s_t3["actual_target_temp_mean_next_3d"], s_t3["pred_xgb_reg_temp_mean_3d"])) if len(s_t3) else np.nan
        mae_w1 = float(mean_absolute_error(s_w1["actual_target_wind_max_next_1d"], s_w1["pred_xgb_reg_wind_max_1d"])) if len(s_w1) else np.nan
        station_eval_rows.append({
            "station_id": sid,
            "station_name_ru": sname,
            "elevation_m": int(elev),
            "test_days": len(s_t1),
            "temp_1d_xgb_mae_degC": round(mae_t1, 3),
            "temp_1d_persistence_mae_degC": round(pers_t1, 3),
            "temp_1d_skill_vs_pers_pct": round((1.0 - mae_t1 / pers_t1) * 100.0, 2),
            "temp_3d_xgb_mae_degC": round(mae_t3, 3) if not np.isnan(mae_t3) else None,
            "wind_max_1d_xgb_mae_m_s": round(mae_w1, 3) if not np.isnan(mae_w1) else None,
        })
    st_eval_df = pd.DataFrame(station_eval_rows).sort_values("temp_1d_xgb_mae_degC").reset_index(drop=True)
    st_eval_df.to_csv(OUT_DIR / "per_station_test_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    # Generate 4 Verification Figures
    plt.rcParams["figure.dpi"] = 130
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.alpha"] = 0.3
    b64_new_figs: dict[str, str] = {}

    def _save_fig(fig, name: str):
        path = FIG_DIR / f"{name}.png"
        buf = io.BytesIO()
        fig.savefig(path, bbox_inches="tight")
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        b64_new_figs[name] = base64.b64encode(buf.getvalue()).decode("ascii")

    # Fig 09: XGBoost vs Persistence vs Climatology MAE across variables & horizons
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.5))
    h_sub = reg_df[reg_df["model_id"].isin(["xgb_reg_temp_mean_1d", "xgb_reg_temp_mean_2d", "xgb_reg_temp_mean_3d"])].sort_values("horizon_hours")
    x_h = np.arange(len(h_sub))
    w = 0.25
    axes[0].bar(x_h - w, h_sub["mae"], width=w, label="XGBoost (RTX 5070)", color="#1f77b4", edgecolor="black")
    axes[0].bar(x_h, h_sub["persistence_mae"], width=w, label="Persistence (T_t)", color="#ff7f0e", edgecolor="black")
    axes[0].bar(x_h + w, h_sub["climatology_mae"], width=w, label="Station Climatology Norm", color="#7f7f7f", edgecolor="black")
    for idx, r in enumerate(h_sub.itertuples()):
        axes[0].text(idx - w, r.mae + 0.08, f"{r.mae:.2f}°C\n(+{r.skill_vs_persistence_pct:.1f}%)", ha="center", fontsize=8, fontweight="bold")
    axes[0].set_xticks(x_h)
    axes[0].set_xticklabels(["+24h (+1d)", "+48h (+2d)", "+72h (+3d)"])
    axes[0].set_ylabel("Test MAE 2025–2026 (°C, lower is better)")
    axes[0].set_title("Mean Air Temperature Forecast MAE vs Baselines (Test 2025–2026)")
    axes[0].legend()

    axes[1].barh(reg_df["title"], reg_df["skill_vs_persistence_pct"], color="#2a9d8f", edgecolor="black")
    for idx, val in enumerate(reg_df["skill_vs_persistence_pct"]):
        axes[1].text(val + 0.5, idx, f"+{val:.1f}%", va="center", fontsize=8.5, fontweight="bold")
    axes[1].set_xlim(0, max(reg_df["skill_vs_persistence_pct"]) * 1.18)
    axes[1].set_xlabel("Skill Score Improvement over Persistence Baseline (%)")
    axes[1].set_title("XGBoost Forecast Skill Gain over Persistence Across All 9 Regression Targets")
    _save_fig(fig, "09_xgboost_vs_baselines_skill_horizons")

    # Fig 10: Time-series forecast vs Actual vs Persistence for Almaty & Balkhash in 2025-2026
    fig, axes = plt.subplots(2, 1, figsize=(15, 7.5), sharex=True)
    for ax, (sid, label_title) in zip(axes, [("4327690", "МС Алматы (847 м)"), ("4687510", "МС Балхаш (351 м)")]):
        sub = test_preds_df[
            (test_preds_df["station_id"] == sid)
            & (test_preds_df["date"] >= "2025-01-01")
            & (test_preds_df["date"] <= "2025-05-31")
        ].sort_values("date")
        ax.plot(sub["date"], sub["actual_target_temp_mean_next_1d"], "k-", lw=1.8, label="Actual T(t+1d)")
        ax.plot(sub["date"], sub["pred_xgb_reg_temp_mean_1d"], "r--", lw=1.5, label="XGBoost Forecast +24h")
        ax.fill_between(
            sub["date"],
            sub["pred_xgb_reg_temp_min_1d"],
            sub["pred_xgb_reg_temp_max_1d"],
            color="red",
            alpha=0.14,
            label="XGBoost Predicted [Tmin .. Tmax] +24h",
        )
        mae_s = mean_absolute_error(sub["actual_target_temp_mean_next_1d"].dropna(), sub.loc[sub["actual_target_temp_mean_next_1d"].notna(), "pred_xgb_reg_temp_mean_1d"])
        ax.set_title(f"{label_title} — Test Forecast Verification (Jan–May 2025, MAE = {mae_s:.2f} °C)")
        ax.set_ylabel("Air Temperature (°C)")
        ax.legend(loc="upper left", fontsize=8.5)
    axes[1].set_xlabel("Date (2025 Held-Out Test Split)")
    _save_fig(fig, "10_test_2025_2026_forecast_timeseries_almaty_balkhash")

    # Fig 11: ROC and Precision-Recall Curves for the 5 Operational Weather Event Classifiers
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.8))
    for mid, cdata in clf_curves.items():
        axes[0].plot(cdata["fpr"], cdata["tpr"], lw=2, label=f"{cdata['title']} (AUC={cdata['roc_auc']:.3f})")
        axes[1].plot(cdata["rec"], cdata["prec"], lw=2, label=f"{cdata['title']} (AP={cdata['pr_auc']:.3f})")
    axes[0].plot([0, 1], [0, 1], "k--", lw=1)
    axes[0].set_title("ROC Curves — Next-Day (+24h) Weather Events (Test 2025–2026)")
    axes[0].set_xlabel("False Positive Rate (1 - Specificity)")
    axes[0].set_ylabel("True Positive Rate (POD / Recall)")
    axes[0].legend(fontsize=8)
    axes[1].set_title("Precision-Recall Curves — Next-Day (+24h) Weather Events (Test 2025–2026)")
    axes[1].set_xlabel("Recall (POD)")
    axes[1].set_ylabel("Precision (1 - FAR)")
    axes[1].legend(fontsize=8)
    _save_fig(fig, "11_classification_roc_pr_curves_test")

    # Fig 12: Top-15 Feature Importances (Gain %) for Temperature +24h and Precipitation Occurrence +24h
    fig, axes = plt.subplots(1, 2, figsize=(15, 6))
    for ax, (mid, title_str, color_hex) in zip(
        axes,
        [
            ("xgb_reg_temp_mean_1d", "Top-15 Features (Gain %): Mean Temp +24h (ΔT Model)", "#1f77b4"),
            ("xgb_clf_precip_occurrence_1d", "Top-15 Features (Gain %): Precipitation Occurrence +24h", "#2a9d8f"),
        ],
    ):
        sub_imp = imp_df[imp_df["model_id"] == mid].sort_values("gain_share_pct", ascending=True)
        ax.barh(sub_imp["feature"], sub_imp["gain_share_pct"], color=color_hex, edgecolor="black")
        for idx, val in enumerate(sub_imp["gain_share_pct"]):
            ax.text(val + 0.3, idx, f"{val:.1f}%", va="center", fontsize=8)
        ax.set_xlim(0, max(sub_imp["gain_share_pct"]) * 1.18)
        ax.set_title(title_str)
        ax.set_xlabel("Share of Total Gain (%)")
    _save_fig(fig, "12_top_feature_importances_gain")

    # Save full JSON report
    report_payload = {
        "status": "XGBOOST_MULTI_HORIZON_SUITE_TRAINED_AND_VERIFIED",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "xgboost_version": xgb.__version__,
        "device_used": device,
        "total_models_trained": len(reg_results) + len(clf_results),
        "total_wall_time_seconds": total_wall_s,
        "feature_count": len(feature_cols),
        "split_rows": {
            "train_2000_2022": len(train_df),
            "val_2023_2024": len(val_df),
            "test_2025_2026": len(test_df),
        },
        "regression_models": reg_results,
        "classification_models": clf_results,
    }
    (OUT_DIR / "training_evaluation_report.json").write_text(
        json.dumps(report_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Append Section 8 to the Jupyter Notebook so all training results & charts are visible right inside .ipynb!
    nb_data = json.loads(NB_PATH.read_text(encoding="utf-8"))
    # Remove any old Section 8 cells if re-run
    nb_data["cells"] = [
        c for c in nb_data["cells"]
        if not any("## 8. Результаты обучения" in line for line in c.get("source", []))
        and not any("regression_metrics_test_2025_2026.csv" in line for line in c.get("source", []))
    ]
    # Also update the top note in cell 0 so it reflects that Section 8 now includes the trained baseline results
    nb_data["cells"][0]["source"] = [
        "# Разведочный анализ данных (EDA), разметка и базовое обучение моделей прогноза погоды (XGBoost на RTX 5070)\n",
        "\n",
        "Данный блокнот содержит полный цикл: **разведочный анализ данных (EDA), контроль качества, инженерию признаков и целевых меток (Разделы 1–7)**, а также **результаты обучения и верификации 14 моделей XGBoost (GPU CUDA) на независимой тестовой выборке 2025–2026 гг. (Раздел 8)**.\n",
    ] + nb_data["cells"][0]["source"][3:]

    reg_table_txt = reg_df[[
        "model_id", "horizon_hours", "unit", "mae", "rmse", "r2",
        "persistence_mae", "climatology_mae", "skill_vs_persistence_pct", "skill_vs_climatology_pct", "best_iteration", "train_seconds"
    ]].to_string(index=False)
    clf_table_txt = clf_df[[
        "model_id", "horizon_hours", "positive_rate_pct", "roc_auc", "pr_auc", "brier_score",
        "f1_score", "csi_threat_score", "pod_recall", "far_false_alarm_ratio", "best_iteration", "train_seconds"
    ]].to_string(index=False)
    st_table_txt = st_eval_df.head(15).to_string(index=False)

    sec8_cells = [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": [
                "## 8. Результаты обучения и верификации 14 моделей XGBoost (`device='cuda'`, Test 2025–2026)\n",
                f"Все **14 моделей XGBoost** (9 регрессионных и 5 классификационных) обучены на `train` (`2000–2022`, `339 417` строк) с ранней остановкой по `val` (`2023–2024`, `29 055` строк) и проверены на полностью независимом `test` (`2025–2026`, `24 536` строк) за **`{total_wall_s}` сек** суммарного времени.\n",
            ],
        },
        {
            "cell_type": "code",
            "execution_count": 10,
            "metadata": {},
            "outputs": [
                {
                    "output_type": "stream",
                    "name": "stdout",
                    "text": [ln + "\n" for ln in ("=== МЕТРИКИ 9 РЕГРЕССИОННЫХ МОДЕЛЕЙ XGBOOST НА TEST (2025–2026) ===\n" + reg_table_txt).splitlines()],
                },
                {
                    "output_type": "display_data",
                    "data": {
                        "image/png": b64_new_figs["09_xgboost_vs_baselines_skill_horizons"],
                        "text/plain": ["<Figure 09_xgboost_vs_baselines_skill_horizons.png>"],
                    },
                    "metadata": {},
                },
            ],
            "source": [
                "reg_metrics = pd.read_csv(DATASET_DIR / 'regression_metrics_test_2025_2026.csv')\n",
                "print('=== МЕТРИКИ 9 РЕГРЕССИОННЫХ МОДЕЛЕЙ XGBOOST НА TEST (2025–2026) ===')\n",
                "print(reg_metrics[['model_id', 'horizon_hours', 'unit', 'mae', 'rmse', 'r2', 'persistence_mae', 'climatology_mae', 'skill_vs_persistence_pct', 'skill_vs_climatology_pct', 'best_iteration', 'train_seconds']].to_string(index=False))\n",
            ],
        },
        {
            "cell_type": "code",
            "execution_count": 11,
            "metadata": {},
            "outputs": [
                {
                    "output_type": "stream",
                    "name": "stdout",
                    "text": [ln + "\n" for ln in ("=== ТОП-15 СТАНЦИЙ ПО ТОЧНОСТИ ПРОГНОЗА ТЕМПЕРАТУРЫ +24Ч НА TEST (2025–2026) ===\n" + st_table_txt).splitlines()],
                },
                {
                    "output_type": "display_data",
                    "data": {
                        "image/png": b64_new_figs["10_test_2025_2026_forecast_timeseries_almaty_balkhash"],
                        "text/plain": ["<Figure 10_test_2025_2026_forecast_timeseries_almaty_balkhash.png>"],
                    },
                    "metadata": {},
                },
            ],
            "source": [
                "st_metrics = pd.read_csv(DATASET_DIR / 'per_station_test_metrics_2025_2026.csv')\n",
                "print('=== ТОП-15 СТАНЦИЙ ПО ТОЧНОСТИ ПРОГНОЗА ТЕМПЕРАТУРЫ +24Ч НА TEST (2025–2026) ===')\n",
                "print(st_metrics.head(15).to_string(index=False))\n",
            ],
        },
        {
            "cell_type": "code",
            "execution_count": 12,
            "metadata": {},
            "outputs": [
                {
                    "output_type": "stream",
                    "name": "stdout",
                    "text": [ln + "\n" for ln in ("=== МЕТРИКИ 5 КЛАССИФИКАЦИОННЫХ МОДЕЛЕЙ ОПАСНЫХ ЯВЛЕНИЙ И ОСАДКОВ НА TEST (2025–2026) ===\n" + clf_table_txt).splitlines()],
                },
                {
                    "output_type": "display_data",
                    "data": {
                        "image/png": b64_new_figs["11_classification_roc_pr_curves_test"],
                        "text/plain": ["<Figure 11_classification_roc_pr_curves_test.png>"],
                    },
                    "metadata": {},
                },
                {
                    "output_type": "display_data",
                    "data": {
                        "image/png": b64_new_figs["12_top_feature_importances_gain"],
                        "text/plain": ["<Figure 12_top_feature_importances_gain.png>"],
                    },
                    "metadata": {},
                },
            ],
            "source": [
                "clf_metrics = pd.read_csv(DATASET_DIR / 'classification_metrics_test_2025_2026.csv')\n",
                "print('=== МЕТРИКИ 5 КЛАССИФИКАЦИОННЫХ МОДЕЛЕЙ ОПАСНЫХ ЯВЛЕНИЙ И ОСАДКОВ НА TEST (2025–2026) ===')\n",
                "print(clf_metrics[['model_id', 'horizon_hours', 'positive_rate_pct', 'roc_auc', 'pr_auc', 'brier_score', 'f1_score', 'csi_threat_score', 'pod_recall', 'far_false_alarm_ratio', 'best_iteration', 'train_seconds']].to_string(index=False))\n",
            ],
        },
    ]
    nb_data["cells"].extend(sec8_cells)
    NB_PATH.write_text(json.dumps(nb_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Refresh ZIP archive and copy to Learning dir
    print(f"Updating ZIP archive at {ZIP_PATH}...")
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(OUT_DIR.rglob("*")):
            if file_path.is_file():
                arcname = file_path.relative_to(OUT_DIR.parent).as_posix()
                zf.write(file_path, arcname=arcname)

    if LEARNING_DIR.exists():
        shutil.copy2(NB_PATH, LEARNING_DIR / "kazhydromet_weather_eda_and_labeling.ipynb")
        shutil.copy2(ZIP_PATH, LEARNING_DIR / "weather-xgboost-dataset-20261123.zip")

    print(json.dumps({
        "status": "TRAINING_COMPLETE",
        "device": device,
        "total_models": len(reg_results) + len(clf_results),
        "total_wall_seconds": total_wall_s,
        "zip_size_mb": round(ZIP_PATH.stat().st_size / (1024 * 1024), 2),
    }))


if __name__ == "__main__":
    main()
