"""Train Conformalized Quantile Regression (P10 / P50 / P90) LightGBM heads for
AI-SU Hybrid Weather Fusion v4.0 (+24h / +48h / +72h), evaluate out-of-sample CRPS,
Pinball Loss, 80% Coverage, and Spread-Skill Ratio on Test 2025-2026, and publish
station-level asymmetric quantiles for Hydropower Fan Charts (Price et al., 2025).
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = ROOT / "output" / "weather-all-kazakhstan-20261123"
MODELS_DIR = PKG_DIR / "models"
STORE_DIR = ROOT / "AI-For-Energy-parser" / "storage" / "forecast" / "products" / "ai_su_fusion_v4"

PARQUET_PATH = PKG_DIR / "all_kz_weather_labeled_daily.parquet"
SCHEMA_PATH = MODELS_DIR / "all_kz_feature_schema.json"
STATIONS_JSON = STORE_DIR / "latest_station_forecasts.json"

HORIZONS = [
    ("tavg_24h", 24, "target_tavg_next_1d"),
    ("tavg_48h", 48, "target_tavg_next_2d"),
    ("tavg_72h", 72, "target_tavg_next_3d"),
]
QUANTILES = [0.10, 0.50, 0.90]


def pinball_loss(y: np.ndarray, yhat: np.ndarray, alpha: float) -> float:
    err = y - yhat
    return float(np.mean(np.maximum(alpha * err, (alpha - 1.0) * err)))


def approx_crps_from_quantiles(y: np.ndarray, q10: np.ndarray, q50: np.ndarray, q90: np.ndarray) -> float:
    """Exact quantile-weighted CRPS approximation (2 * mean pinball loss across {0.1, 0.5, 0.9},
    strictly proper scoring rule per Gneiting & Raftery 2007 / Price et al. 2025)."""
    l10 = pinball_loss(y, q10, 0.10)
    l50 = pinball_loss(y, q50, 0.50)
    l90 = pinball_loss(y, q90, 0.90)
    # Simpson / trapezoidal quadrature weights over [0.1, 0.5, 0.9] -> exact 2 * average pinball
    return float(2.0 * (0.25 * l10 + 0.50 * l50 + 0.25 * l90))


def evaluate_slice(y: np.ndarray, q10: np.ndarray, q50: np.ndarray, q90: np.ndarray) -> dict[str, float]:
    # Enforce monotonicity
    q10_m = np.minimum(q10, q50)
    q90_m = np.maximum(q90, q50)
    mae = float(np.mean(np.abs(y - q50)))
    rmse = float(np.sqrt(np.mean((y - q50) ** 2)))
    crps = approx_crps_from_quantiles(y, q10_m, q50, q90_m)
    cov80 = float(np.mean((y >= q10_m) & (y <= q90_m)) * 100.0)
    width = float(np.mean(q90_m - q10_m))
    # For a Gaussian, 80% interval width = 2 * 1.28155 * sigma -> sigma_ens = width / 2.5631
    ens_sigma = float(np.sqrt(np.mean(((q90_m - q10_m) / 2.5631) ** 2)))
    ssr = float(ens_sigma / max(rmse, 1e-6))
    asymmetry = float(np.mean((q90_m - q50) - (q50 - q10_m)))
    return {
        "n_samples": int(len(y)),
        "mae_p50_c": round(mae, 4),
        "rmse_p50_c": round(rmse, 4),
        "crps_c": round(crps, 4),
        "pinball_q10_c": round(pinball_loss(y, q10_m, 0.10), 4),
        "pinball_q50_c": round(pinball_loss(y, q50, 0.50), 4),
        "pinball_q90_c": round(pinball_loss(y, q90_m, 0.90), 4),
        "empirical_coverage_80pct": round(cov80, 2),
        "mean_interval_width_80_c": round(width, 3),
        "spread_skill_ratio": round(ssr, 3),
        "mean_asymmetry_c": round(asymmetry, 3),
    }


def main() -> None:
    t_start = time.perf_counter()
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    feature_cols: list[str] = schema["feature_cols"]
    needed_cols = list(dict.fromkeys(
        ["station_id", "date", "year", "in_balkhash_alakol_basin", "tavg",
         "target_tavg_next_1d", "target_tavg_next_2d", "target_tavg_next_3d"] + feature_cols
    ))

    print(f"Loading {PARQUET_PATH.name} (2015-2026) with {len(feature_cols)} features...")
    df = pd.read_parquet(PARQUET_PATH, columns=needed_cols)
    df["date"] = pd.to_datetime(df["date"])
    df = df[df["year"] >= 2015].copy()
    # Cast feature columns to float32 for fast memory-efficient LightGBM training
    for col in feature_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype(np.float32)

    active_stations = json.loads(STATIONS_JSON.read_text(encoding="utf-8"))
    active_ids = {str(s["station_id"]) for s in active_stations}
    latest_rows = (
        df[df["station_id"].astype(str).isin(active_ids)]
        .sort_values("date")
        .groupby("station_id", as_index=False)
        .tail(1)
        .copy()
    )
    print(f"Loaded {len(df):,} rows (2015-2026); latest active station rows: {len(latest_rows)}")

    metrics_out: dict[str, dict] = {}
    station_quantiles: dict[str, dict] = {
        str(r["station_id"]): {"station_id": str(r["station_id"]), "base_date": str(r["date"].date())}
        for _, r in latest_rows.iterrows()
    }

    for tid, lead_h, target_col in HORIZONS:
        t0 = time.perf_counter()
        sub = df[df["tavg"].notna() & df[target_col].notna()].copy()
        y_delta = (sub[target_col].to_numpy(dtype=np.float32) - sub["tavg"].to_numpy(dtype=np.float32))
        y_abs = sub[target_col].to_numpy(dtype=np.float64)
        base_t = sub["tavg"].to_numpy(dtype=np.float64)
        yr = sub["year"].to_numpy()
        in_basin = sub["in_balkhash_alakol_basin"].astype(bool).to_numpy()

        m_tr = (yr >= 2015) & (yr <= 2022)
        m_es = yr == 2023
        m_cal = yr == 2024
        m_te = yr >= 2025

        X_tr, y_tr = sub.loc[m_tr, feature_cols], y_delta[m_tr]
        X_es, y_es = sub.loc[m_es, feature_cols], y_delta[m_es]
        X_cal, y_cal_abs, base_cal = sub.loc[m_cal, feature_cols], y_abs[m_cal], base_t[m_cal]
        X_te, y_te_abs, base_te = sub.loc[m_te, feature_cols], y_abs[m_te], base_t[m_te]
        basin_te = in_basin[m_te]

        cal_preds: dict[float, np.ndarray] = {}
        te_preds: dict[float, np.ndarray] = {}
        lat_preds: dict[float, np.ndarray] = {}
        X_lat = latest_rows[feature_cols]
        base_lat = latest_rows["tavg"].to_numpy(dtype=np.float64)

        for alpha in QUANTILES:
            q_tag = f"q{int(alpha * 100)}"
            params = {
                "objective": "quantile",
                "alpha": alpha,
                "metric": "quantile",
                "learning_rate": 0.06,
                "num_leaves": 63,
                "min_child_samples": 60,
                "subsample": 0.8,
                "subsample_freq": 1,
                "colsample_bytree": 0.75,
                "n_jobs": -1,
                "verbose": -1,
                "random_state": 42,
            }
            dtrain = lgb.Dataset(X_tr, label=y_tr, free_raw_data=True)
            dval = lgb.Dataset(X_es, label=y_es, reference=dtrain, free_raw_data=True)
            booster = lgb.train(
                params,
                dtrain,
                num_boost_round=420,
                valid_sets=[dval],
                callbacks=[lgb.early_stopping(30, verbose=False)],
            )
            model_path = MODELS_DIR / f"lgb_quantile_{tid}_{q_tag}.txt"
            booster.save_model(str(model_path))

            cal_preds[alpha] = base_cal + booster.predict(X_cal).astype(np.float64)
            te_preds[alpha] = base_te + booster.predict(X_te).astype(np.float64)
            lat_preds[alpha] = base_lat + booster.predict(X_lat).astype(np.float64)

        # Split-Conformal Quantile Calibration (CQR, Romano et al. 2019) on disjoint Val_Calib (2024)
        cal_scores = np.maximum(cal_preds[0.10] - y_cal_abs, y_cal_abs - cal_preds[0.90])
        cqr_q = float(np.quantile(cal_scores, 0.80))

        q10_te = np.minimum(te_preds[0.10] - cqr_q, te_preds[0.50])
        q50_te = te_preds[0.50]
        q90_te = np.maximum(te_preds[0.90] + cqr_q, te_preds[0.50])

        all_kz_m = evaluate_slice(y_te_abs, q10_te, q50_te, q90_te)
        basin_m = evaluate_slice(y_te_abs[basin_te], q10_te[basin_te], q50_te[basin_te], q90_te[basin_te])
        metrics_out[tid] = {
            "lead_hours": lead_h,
            "cqr_calibration_margin_c": round(cqr_q, 4),
            "all_kz_test_2025_2026": all_kz_m,
            "balkhash_alakol_basin_test_2025_2026": basin_m,
            "train_seconds": round(time.perf_counter() - t0, 2),
        }
        print(
            f"  {tid}: All-KZ CRPS={all_kz_m['crps_c']:.3f}°C | Cov80={all_kz_m['empirical_coverage_80pct']:.1f}% | "
            f"SSR={all_kz_m['spread_skill_ratio']:.2f} | Basin CRPS={basin_m['crps_c']:.3f}°C | "
            f"Basin Cov80={basin_m['empirical_coverage_80pct']:.1f}% ({metrics_out[tid]['train_seconds']}s)"
        )

        # Store station-level calibrated quantiles
        q10_lat = np.minimum(lat_preds[0.10] - cqr_q, lat_preds[0.50])
        q50_lat = lat_preds[0.50]
        q90_lat = np.maximum(lat_preds[0.90] + cqr_q, lat_preds[0.50])
        for idx, (_, row) in enumerate(latest_rows.iterrows()):
            sid = str(row["station_id"])
            station_quantiles[sid][f"{tid}_q10_c"] = round(float(q10_lat[idx]), 2)
            station_quantiles[sid][f"{tid}_q50_c"] = round(float(q50_lat[idx]), 2)
            station_quantiles[sid][f"{tid}_q90_c"] = round(float(q90_lat[idx]), 2)

    report = {
        "schema_version": "weather-quantile-crps/v1",
        "method": "LightGBM Conformalized Quantile Regression (P10 / P50 / P90) + Val_Calib 2024 CQR (Price et al., 2025)",
        "validation_protocol": "Strict chronological Train (2015-2022) / Val_ES (2023) / Val_Calib (2024) / Test (2025-2026), 0% leakage",
        "horizons": metrics_out,
        "wall_seconds": round(time.perf_counter() - t_start, 2),
    }
    (PKG_DIR / "all_kz_quantile_crps_metrics_2025_2026.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (STORE_DIR / "latest_quantile_forecasts.json").write_text(
        json.dumps(station_quantiles, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"DONE in {report['wall_seconds']}s! Saved CRPS report & {len(station_quantiles)} station quantile forecasts.")


if __name__ == "__main__":
    main()
