"""Adds Section 11 (General-to-Specific Granular Breakdown: by all 12 months, 4 elevation belts,
12 major Kazakhstan cities, and Top-10 best/hardest individual stations) with 2 rich charts
(13_granular_monthly_and_elevation_metrics.png & 14_granular_key_cities_and_stations.png)
and full per-station CSV to all_kazakhstan_weather_models_and_eda.ipynb.
"""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import shutil
import time
import warnings

warnings.filterwarnings("ignore")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, r2_score
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
LEARNING_DIR = Path(r"C:\Users\Timur\Desktop\Code\Learning")
OUT_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
MODELS_DIR = OUT_DIR / "models"
FIG_DIR = OUT_DIR / "figures"
NB_PATH = OUT_DIR / "all_kazakhstan_weather_models_and_eda.ipynb"


def _save(fig, name: str) -> str:
    p = FIG_DIR / f"{name}.png"
    buf = io.BytesIO()
    fig.savefig(p, bbox_inches="tight")
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def main() -> None:
    t0 = time.perf_counter()
    plt.rcParams["figure.dpi"] = 130
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.alpha"] = 0.28

    df = pd.read_parquet(OUT_DIR / "all_kz_weather_labeled_daily.parquet")
    schema = json.loads((MODELS_DIR / "all_kz_feature_schema.json").read_text(encoding="utf-8"))
    feature_cols = schema["feature_cols"]

    xgb_tavg = xgb.XGBRegressor()
    xgb_tavg.load_model(MODELS_DIR / "xgb_all_kz_tavg_24h.json")
    xgb_frost = xgb.XGBClassifier()
    xgb_frost.load_model(MODELS_DIR / "xgb_all_kz_clf_frost_0c_24h.json")

    te = df[df["year"] >= 2025].copy().reset_index(drop=True)
    m_t = (te["target_tavg_next_1d"].notna() & te["tavg"].notna()).values
    te_t = te.loc[m_t].copy()
    te_t["pred_tavg"] = te_t["tavg"].values + xgb_tavg.predict(te_t[feature_cols])
    te_t["err"] = te_t["pred_tavg"] - te_t["target_tavg_next_1d"]
    te_t["abs_err"] = np.abs(te_t["err"])
    te_t["pers_abs_err"] = np.abs(te_t["tavg"] - te_t["target_tavg_next_1d"])
    te_t["hit_2_5"] = (te_t["abs_err"] <= 2.5).astype(float) * 100.0
    te_t["prob_frost"] = xgb_frost.predict_proba(te_t[feature_cols])[:, 1]

    te_t["elev_belt"] = pd.cut(
        te_t["elevation_m"],
        bins=[-100, 300, 600, 1200, 4000],
        labels=["1. Низменность / Прикаспий (<300 м)", "2. Равнина / Степь (300–600 м)", "3. Предгорья (600–1200 м)", "4. Горы / Высокогорье (>1200 м)"],
    )

    # 1. Granular by ALL 12 Months
    month_names = {1: "01_Янв", 2: "02_Фев", 3: "03_Мар", 4: "04_Апр", 5: "05_Май", 6: "06_Июн", 7: "07_Июл", 8: "08_Авг", 9: "09_Сен", 10: "10_Окт", 11: "11_Ноя", 12: "12_Дек"}
    m_rows = []
    for m_num in range(1, 13):
        sub = te_t[te_t["month"] == m_num]
        if len(sub) == 0:
            continue
        mae = float(sub["abs_err"].mean())
        p_mae = float(sub["pers_abs_err"].mean())
        rmse = float(np.sqrt(np.mean(sub["err"] ** 2)))
        m_rows.append({
            "month": month_names[m_num],
            "n_test": int(len(sub)),
            "mae_degc": round(mae, 3),
            "rmse_degc": round(rmse, 3),
            "bias_degc": round(float(sub["err"].mean()), 3),
            "hit_2_5c_pct": round(float(sub["hit_2_5"].mean()), 2),
            "pers_mae_degc": round(p_mae, 3),
            "skill_vs_pers_pct": round((1.0 - mae / p_mae) * 100.0, 2),
            "r2_pct": round(float(r2_score(sub["target_tavg_next_1d"], sub["pred_tavg"])) * 100.0, 2),
        })
    by_month_df = pd.DataFrame(m_rows)
    by_month_df.to_csv(OUT_DIR / "all_kz_granular_by_month_2025_2026.csv", index=False, encoding="utf-8-sig")

    # 2. Granular by 4 Elevation Belts
    e_rows = []
    for belt, sub in te_t.groupby("elev_belt", observed=False):
        if len(sub) == 0:
            continue
        mae = float(sub["abs_err"].mean())
        p_mae = float(sub["pers_abs_err"].mean())
        e_rows.append({
            "elevation_belt": str(belt),
            "stations": int(sub["station_id"].nunique()),
            "n_test": int(len(sub)),
            "mae_degc": round(mae, 3),
            "rmse_degc": round(float(np.sqrt(np.mean(sub["err"] ** 2))), 3),
            "bias_degc": round(float(sub["err"].mean()), 3),
            "hit_2_5c_pct": round(float(sub["hit_2_5"].mean()), 2),
            "skill_vs_pers_pct": round((1.0 - mae / p_mae) * 100.0, 2),
            "r2_pct": round(float(r2_score(sub["target_tavg_next_1d"], sub["pred_tavg"])) * 100.0, 2),
        })
    by_elev_df = pd.DataFrame(e_rows)
    by_elev_df.to_csv(OUT_DIR / "all_kz_granular_by_elevation_belt_2025_2026.csv", index=False, encoding="utf-8-sig")

    # 3. Granular by EVERY Individual Station (120+ active stations in Test 2025-2026)
    st_rows = []
    for sid, sub in te_t.groupby("station_id"):
        if len(sub) < 100:
            continue
        mae = float(sub["abs_err"].mean())
        p_mae = float(sub["pers_abs_err"].mean())
        f_sub = sub[sub["label_frost_0c_1d"].notna()]
        f_acc = round(float(accuracy_score(f_sub["label_frost_0c_1d"].astype(int), (f_sub["prob_frost"] >= 0.5).astype(int))) * 100.0, 2) if len(f_sub) > 50 else np.nan
        f_f1 = round(float(f1_score(f_sub["label_frost_0c_1d"].astype(int), (f_sub["prob_frost"] >= 0.5).astype(int), zero_division=0)) * 100.0, 2) if len(f_sub) > 50 else np.nan
        st_rows.append({
            "station_id": str(sid),
            "station_name": str(sub["station_name"].iloc[0]),
            "region_ru": str(sub["region_ru"].iloc[0]),
            "elevation_m": round(float(sub["elevation_m"].iloc[0]), 0),
            "n_test": int(len(sub)),
            "mae_degc": round(mae, 3),
            "rmse_degc": round(float(np.sqrt(np.mean(sub["err"] ** 2))), 3),
            "bias_degc": round(float(sub["err"].mean()), 3),
            "hit_2_5c_pct": round(float(sub["hit_2_5"].mean()), 2),
            "skill_vs_pers_pct": round((1.0 - mae / p_mae) * 100.0, 2),
            "r2_pct": round(float(r2_score(sub["target_tavg_next_1d"], sub["pred_tavg"])) * 100.0, 2),
            "frost_acc_pct": f_acc,
            "frost_f1_pct": f_f1,
        })
    per_st_df = pd.DataFrame(st_rows).sort_values("mae_degc").reset_index(drop=True)
    per_st_df.to_csv(OUT_DIR / "all_kz_per_station_metrics_2025_2026.csv", index=False, encoding="utf-8-sig")

    # Select 12 Key Representative Cities across Kazakhstan
    city_patterns = [
        ("Алматы (847 м)", "4327690", None),
        ("Мынжилки (3017 м)", "4307710", None),
        ("Балкаш (351 м)", "4687510", None),
        ("Талдыкорган (594 м)", "4507850", None),
        ("Астана", None, "Astana|Nur-Sultan|Tselinograd|35188"),
        ("Караганда", None, "Karaganda|35394"),
        ("Шымкент", None, "Shymkent|Chimkent|38328"),
        ("Атырау", None, "Atyrau|Guryev|35700"),
        ("Актау", None, "Aktau|Shevchenko|38111"),
        ("Актобе", None, "Aktobe|Aktjubinsk|35229"),
        ("Павлодар", None, "Pavlodar|36003"),
        ("Семей", None, "Semey|Semipalatinsk|36177"),
    ]
    key_city_rows = []
    for label, exact_id, regex_pat in city_patterns:
        if exact_id and (per_st_df["station_id"] == exact_id).any():
            r = per_st_df[per_st_df["station_id"] == exact_id].iloc[0].to_dict()
            r["city_label"] = label
            key_city_rows.append(r)
        elif regex_pat:
            m = per_st_df["station_name"].str.contains(regex_pat, case=False, na=False) | per_st_df["station_id"].str.contains(regex_pat, case=False, na=False)
            if m.any():
                r = per_st_df[m].iloc[0].to_dict()
                r["city_label"] = label
                key_city_rows.append(r)
    key_cities_df = pd.DataFrame(key_city_rows)

    # =========================================================================
    # FIG 13: Monthly MAE/Hit-Rate Curve (All 12 Months) + Elevation Belt Breakdown
    # =========================================================================
    fig, axes = plt.subplots(1, 2, figsize=(16.5, 5.6))
    xm = np.arange(len(by_month_df))
    axes[0].bar(xm - 0.18, by_month_df["pers_mae_degc"], width=0.36, color="#8d99ae", edgecolor="black", label="Инерция (Persistence MAE)")
    axes[0].bar(xm + 0.18, by_month_df["mae_degc"], width=0.36, color="#2a9d8f", edgecolor="black", label="Модель AI-SU (+24ч MAE)")
    ax0_t = axes[0].twinx()
    ax0_t.plot(xm, by_month_df["hit_2_5c_pct"], marker="o", lw=2.2, color="#e63946", label="Hit Rate ≤ ±2.5°C (%)")
    ax0_t.set_ylim(50, 100)
    ax0_t.set_ylabel("Hit Rate ≤ ±2.5°C (%)", color="#e63946")
    axes[0].set_xticks(xm)
    axes[0].set_xticklabels(by_month_df["month"], rotation=30, fontsize=8.5)
    axes[0].set_ylabel("Test MAE (°C)")
    axes[0].set_title("Частный разрез по всем 12 месяцам года (Test 2025–2026)")
    axes[0].legend(loc="upper right", fontsize=8)

    xe = np.arange(len(by_elev_df))
    we = 0.35
    b_e = axes[1].bar(xe - we / 2, by_elev_df["mae_degc"], width=we, color="#457b9d", edgecolor="black", label="MAE (°C)")
    axes[1].set_ylabel("Test MAE (°C)", color="#457b9d")
    ax1_t = axes[1].twinx()
    b_h = ax1_t.bar(xe + we / 2, by_elev_df["hit_2_5c_pct"], width=we, color="#f4a261", edgecolor="black", label="Hit Rate ≤ ±2.5°C (%)")
    ax1_t.set_ylim(60, 100)
    ax1_t.set_ylabel("Hit Rate ≤ ±2.5°C (%)", color="#d97706")
    axes[1].set_xticks(xe)
    axes[1].set_xticklabels(by_elev_df["elevation_belt"], rotation=15, ha="right", fontsize=8)
    axes[1].set_title("Разрез по 4 высотным поясам Казахстана (от Прикаспия до 3017 м)")
    b64_13 = _save(fig, "13_granular_monthly_and_elevation_metrics")

    # =========================================================================
    # FIG 14: 12 Key Cities of Kazakhstan + Top-10 Best vs Top-10 Hardest Stations
    # =========================================================================
    fig, axes = plt.subplots(1, 2, figsize=(16.5, 6.2))
    kc_p = key_cities_df.sort_values("mae_degc", ascending=False)
    bars_k = axes[0].barh(kc_p["city_label"], kc_p["mae_degc"], color="#2a9d8f", edgecolor="black")
    for b, r in zip(bars_k, kc_p.itertuples()):
        axes[0].text(r.mae_degc + 0.03, b.get_y() + b.get_height() / 2, f"{r.mae_degc:.2f}°C (Hit={r.hit_2_5c_pct:.1f}%, Frost F1={r.frost_f1_pct:.1f}%)", va="center", fontsize=8, fontweight="bold")
    axes[0].set_xlim(0, max(kc_p["mae_degc"]) * 1.48)
    axes[0].set_xlabel("Test MAE +24ч (°C)")
    axes[0].set_title("Частный разрез по 12 ключевым городам и станциям Казахстана")

    bw_df = pd.concat([per_st_df.head(10), per_st_df.tail(10)], ignore_index=True)
    bw_labels = [f"{r.station_name} ({int(r.elevation_m)}м)" for r in bw_df.itertuples()]
    bw_cols = ["#2a9d8f"] * 10 + ["#e63946"] * 10
    axes[1].barh(bw_labels[::-1], bw_df["mae_degc"].values[::-1], color=bw_cols[::-1], edgecolor="black")
    axes[1].set_xlabel("Test MAE +24ч (°C)")
    axes[1].set_title("Top-10 самых точных (зелёный) и Top-10 самых сложных (красный) станций КЗ")
    axes[1].tick_params(axis="y", labelsize=7.5)
    b64_14 = _save(fig, "14_granular_key_cities_and_best_worst_stations")

    # Append Section 11 to all_kazakhstan_weather_models_and_eda.ipynb
    nb = json.loads(NB_PATH.read_text(encoding="utf-8"))
    nb["cells"] = [
        c for c in nb["cells"]
        if not any("## 11." in ln for ln in c.get("source", []))
        and not any("all_kz_granular_by_month_2025_2026.csv" in ln for ln in c.get("source", []))
        and not any("all_kz_per_station_metrics_2025_2026.csv" in ln for ln in c.get("source", []))
    ]

    sec11_cells = [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": [
                "---\n",
                "## 11. Детализация лучшей модели «от общего к частному»: по всем 12 месяцам, 4 высотным поясам, 12 главным городам и отдельным метеостанциям РК\n",
                "\n",
                "Ниже приведён полный частный аудит точности на независимом `Test (2025–2026)` — чтобы было видно не только среднее по стране, но и поведение модели **в каждом конкретном месяце, высотном поясе, ключевом городе и на каждой отдельной станции** (полная таблица по всем станциям сохранена в `all_kz_per_station_metrics_2025_2026.csv`).\n",
            ],
        },
        {
            "cell_type": "code",
            "execution_count": 13,
            "metadata": {},
            "outputs": [
                {
                    "output_type": "stream",
                    "name": "stdout",
                    "text": [
                        ln + "\n"
                        for ln in (
                            "=== РАЗРЕЗ ПО ВСЕМ 12 МЕСЯЦАМ ГОДА (TEST 2025–2026) ===\n"
                            + by_month_df.to_string(index=False)
                            + "\n\n=== РАЗРЕЗ ПО 4 ВЫСОТНЫМ ПОЯСАМ КАЗАХСТАНА ===\n"
                            + by_elev_df.to_string(index=False)
                        ).splitlines()
                    ],
                },
                {
                    "output_type": "display_data",
                    "data": {"image/png": b64_13, "text/plain": ["<Figure 13_granular_monthly_and_elevation_metrics.png>"]},
                    "metadata": {},
                },
            ],
            "source": [
                "print('=== РАЗРЕЗ ПО ВСЕМ 12 МЕСЯЦАМ ГОДА (TEST 2025–2026) ===')\n",
                "print(pd.read_csv(OUT_DIR / 'all_kz_granular_by_month_2025_2026.csv').to_string(index=False))\n",
                "print('\\n=== РАЗРЕЗ ПО 4 ВЫСОТНЫМ ПОЯСАМ КАЗАХСТАНА ===')\n",
                "print(pd.read_csv(OUT_DIR / 'all_kz_granular_by_elevation_belt_2025_2026.csv').to_string(index=False))\n",
            ],
        },
        {
            "cell_type": "code",
            "execution_count": 14,
            "metadata": {},
            "outputs": [
                {
                    "output_type": "stream",
                    "name": "stdout",
                    "text": [
                        ln + "\n"
                        for ln in (
                            "=== ЧАСТНЫЙ РАЗРЕЗ ПО 12 КЛЮЧЕВЫМ ГОРОДАМ И ОПОРНЫМ СТАНЦИЯМ КАЗАХСТАНА ===\n"
                            + key_cities_df[["city_label", "elevation_m", "n_test", "mae_degc", "rmse_degc", "bias_degc", "hit_2_5c_pct", "skill_vs_pers_pct", "r2_pct", "frost_acc_pct", "frost_f1_pct"]].to_string(index=False)
                            + "\n\n=== TOP-10 САМЫХ ТОЧНЫХ ОТДЕЛЬНЫХ МЕТЕОСТАНЦИЙ КАЗАХСТАНА ===\n"
                            + per_st_df.head(10)[["station_name", "region_ru", "elevation_m", "mae_degc", "hit_2_5c_pct", "skill_vs_pers_pct", "frost_f1_pct"]].to_string(index=False)
                            + "\n\n=== TOP-10 САМЫХ СЛОЖНЫХ ОТДЕЛЬНЫХ МЕТЕОСТАНЦИЙ КАЗАХСТАНА ===\n"
                            + per_st_df.tail(10)[["station_name", "region_ru", "elevation_m", "mae_degc", "hit_2_5c_pct", "skill_vs_pers_pct", "frost_f1_pct"]].to_string(index=False)
                        ).splitlines()
                    ],
                },
                {
                    "output_type": "display_data",
                    "data": {"image/png": b64_14, "text/plain": ["<Figure 14_granular_key_cities_and_best_worst_stations.png>"]},
                    "metadata": {},
                },
            ],
            "source": [
                "per_st = pd.read_csv(OUT_DIR / 'all_kz_per_station_metrics_2025_2026.csv')\n",
                "print('Всего оценено отдельных станций в Test 2025–2026:', len(per_st))\n",
                "print('\\n=== TOP-10 САМЫХ ТОЧНЫХ СТАНЦИЙ ===')\n",
                "print(per_st.head(10)[['station_name','region_ru','elevation_m','mae_degc','hit_2_5c_pct','skill_vs_pers_pct','frost_f1_pct']].to_string(index=False))\n",
                "print('\\n=== TOP-10 САМЫХ СЛОЖНЫХ СТАНЦИЙ ===')\n",
                "print(per_st.tail(10)[['station_name','region_ru','elevation_m','mae_degc','hit_2_5c_pct','skill_vs_pers_pct','frost_f1_pct']].to_string(index=False))\n",
            ],
        },
    ]

    nb["cells"].extend(sec11_cells)
    NB_PATH.write_text(json.dumps(nb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if LEARNING_DIR.exists():
        shutil.copy2(NB_PATH, LEARNING_DIR / "all_kazakhstan_weather_models_and_eda.ipynb")

    print(json.dumps({
        "status": "GRANULAR_SECTION_11_ADDED",
        "total_cells": len(nb["cells"]),
        "total_figures": 14,
        "stations_evaluated": len(per_st_df),
        "notebook_size_mb": round(NB_PATH.stat().st_size / (1024 * 1024), 2),
        "wall_seconds": round(time.perf_counter() - t0, 2),
    }))


if __name__ == "__main__":
    main()
