"""Generates all 13 unified, publication-grade Russian figures (300 DPI) for the formal
GOST 7.32 / IEEE Std 1016 Technical Design Document of AI-SU Hybrid Weather Fusion v4.0.

Strict visual standards:
  - White background, thin subtle grid, clean typography, calm corporate palette (Navy/Teal/Slate/Amber/Brick).
  - Strictly Russian titles, axes, and annotations; zero exclamation marks, zero marketing hype,
    zero synthetic +1h/+2h horizons, zero label overlap.
  - Production architecture diagram shows strictly serialized production artifacts only.
"""
from __future__ import annotations

import json
from pathlib import Path
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ALL_KZ_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
BASIN_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
FIG_OUT = ALL_KZ_DIR / "figures_gost"
FIG_OUT.mkdir(parents=True, exist_ok=True)

# Unified calm academic palette
NAVY = "#1B365D"
TEAL = "#0F766E"
STEEL = "#3B6EA5"
SLATE = "#64748B"
AMBER = "#B45309"
BRICK = "#991B1B"
LIGHT_BG = "#F8FAFC"
GRID_COL = "#E2E8F0"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9.0,
    "axes.titlesize": 10.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 9.0,
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "grid.color": GRID_COL,
    "grid.linewidth": 0.6,
    "grid.alpha": 0.9,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "xtick.labelsize": 8.2,
    "ytick.labelsize": 8.2,
    "legend.fontsize": 8.2,
    "legend.frameon": True,
    "legend.facecolor": "white",
    "legend.edgecolor": "#CBD5E1",
})

FEATURE_RU_SHORT = {
    "ev_temp_late": "Вечерняя температура (21–23 ч)",
    "tavg": "Среднесуточная температура дня t",
    "kz_ev_advect_temp_late_diff": "Вечерняя СЗ-адвекция (ΔT)",
    "kz_ev_upwind_nw4_temp_late": "Вечерняя T на СЗ-станциях РК",
    "ev_cooling_noon_to_late": "Охлаждение день → вечер",
    "ev_cooling_eve_to_late": "Охлаждение 18 ч → 23 ч",
    "ev_temp_eve": "Температура вечером (18 ч)",
    "ev_temp_noon": "Температура днём (15 ч)",
    "ev_dp_noon_to_late": "Тенденция давления (день → вечер)",
    "ev_dp_morn_to_late": "Тенденция давления (утро → вечер)",
    "ev_dp_eve_to_late": "Тенденция давления (18 ч → 23 ч)",
    "ev_rhum_late": "Вечерняя влажность (21–23 ч)",
    "ev_dew_dep_late": "Дефицит точки росы (вечер)",
    "ev_dew_dep_mean_t": "Средний дефицит точки росы",
    "ev_dwpt_late": "Вечерняя точка росы",
    "ev_cloudy_frac_t": "Доля облачных часов дня t",
    "ev_wet_coco_frac_t": "Доля часов с осадками (WMO)",
    "ev_wet_prcp_hrs_t": "Число влажных часов дня t",
    "ev_is_wet_late": "Признак осадков вечером",
    "ev_wspd_late": "Скорость ветра вечером",
    "ev_wv_mean_t": "Меридиональный ветер (С–Ю)",
    "ev_wu_mean_t": "Зональный ветер (З–В)",
    "kz_advect_nw_minus_local_t": "Суточная СЗ-адвекция (ΔT)",
    "kz_upwind_nw4_dt24_t": "Суточный ΔT на СЗ-станциях РК",
    "kz_ev_upwind_nw4_dp_noon_late": "Падение давления на СЗ РК",
    "kz_ev_upwind_nw4_wet_frac": "Доля осадков на СЗ РК (вечер)",
    "kz_ev_upwind_nw4_rhum_late": "Влажность на СЗ РК (вечер)",
    "kz_knn4_local_tavg_t": "Локальный фон T (4 соседей)",
    "anom_tavg_vs_clim": "Аномалия T к месячной норме",
    "anom_tmin_vs_clim": "Аномалия Tmin к месячной норме",
    "diurnal_range_t": "Суточная амплитуда (Tmax−Tmin)",
    "tavg_diff_1d": "Изменение T за сутки (ΔT1d)",
    "tavg_diff_2d": "Изменение T за 2 сут (ΔT2d)",
    "tmax": "Макс. температура дня t",
    "tmin": "Мин. температура дня t",
    "prcp": "Осадки дня t (мм)",
    "prcp_roll_3d_sum": "Сумма осадков за 3 сут",
    "prcp_roll_7d_sum": "Сумма осадков за 7 сут",
    "advect_ural_minus_station_t": "Градиент T: Урал − станция",
    "advect_volga_minus_station_t": "Градиент T: Поволжье − станция",
    "kz_advect_sw_minus_local_t": "Суточная ЮЗ-адвекция (ΔT)",
    "kz_upwind_sw3_prcp_max_t": "Макс. осадки на ЮЗ РК (день t)",
    "rad_yekaterinburg_ps": "Давление: Екатеринбург (радар)",
    "rad_makhachkala_ps": "Давление: Махачкала (радар)",
    "rad_saratov_ps": "Давление: Саратов (радар)",
    "rad_samara_ps": "Давление: Самара (радар)",
    "ev_temp_morn": "Температура утром (05–10 ч)",
    "ev_pres_mean_t": "Среднее давление дня t (веч.)",
    "ev_pres_late": "Давление вечером (21–23 ч)",
    "ev_pres_eve": "Давление в 18 ч (день t)",
    "ev_coco_late": "Код погоды WMO (вечер)",
    "longitude": "Долгота станции",
    "radar_ural_dp24_mean_t": "Барический градиент Урала",
    "radar_volga_dp24_mean_t": "Барический градиент Поволжья",
    "macro_nw_dp24_mean_t": "Макроиндекс ΔP (СЗ-сектор)",
    "macro_nw_dt24_mean_t": "Макроиндекс ΔT (СЗ-сектор)",
    "elevation_m": "Высота станции над у. м.",
    "latitude": "Широта станции",
    "cos_doy": "Гармоника сезона cos(doy)",
    "sin_doy": "Гармоника сезона sin(doy)",
}


def feat_label(col: str) -> str:
    if col in FEATURE_RU_SHORT:
        return FEATURE_RU_SHORT[col]
    return col


def style_ax(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_axisbelow(True)


def draw_box(ax, x, y, w, h, title, body_lines, edge=NAVY, fill="#FFFFFF", title_bg=NAVY, fontsize=7.6):
    rect = mpatches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.015",
                                   linewidth=1.1, edgecolor=edge, facecolor=fill, zorder=3)
    ax.add_patch(rect)
    th = min(0.055, h * 0.28)
    hdr = mpatches.FancyBboxPatch((x, y + h - th), w, th, boxstyle="round,pad=0.012,rounding_size=0.012",
                                  linewidth=0.0, facecolor=title_bg, zorder=4)
    ax.add_patch(hdr)
    ax.text(x + w / 2, y + h - th / 2, title, ha="center", va="center", color="white",
            fontsize=fontsize + 0.4, fontweight="bold", zorder=5)
    ax.text(x + 0.012, y + h - th - 0.018, "\n".join(body_lines), ha="left", va="top",
            color="#1E293B", fontsize=fontsize, linespacing=1.32, zorder=5)


def fig_01_system_context() -> None:
    fig, ax = plt.subplots(figsize=(10.5, 4.4), dpi=300)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.96, "Контур интеграции подсистемы Hybrid Weather Fusion v4.0 в гидроэнергетический расчёт",
            ha="center", va="top", fontsize=11, fontweight="bold", color=NAVY)

    draw_box(ax, 0.02, 0.14, 0.28, 0.72, "Стадия 1. Метеодрайвер (v4.0)", [
        "Вход: вектор X_t (311 признаков)",
        "Охват: 139 ст. РК + 26 внешн. узлов",
        "Ансамбль: XGB + LGB + CB + ResNet",
        "",
        "24 выходных параметра (+24..+72 ч):",
        "• Температура (Tavg, Tmin, Tmax)",
        "• Осадки (мм) и 4 фазы (Дождь/Снег)",
        "• Влажность (RH), точка росы (Td)",
        "• Ветер (Wspd), давление (Pres)",
        "• Облачность и 12 рисков (11/12 ≤ 0.02)",
    ], edge=NAVY, fill="#F8FAFC", title_bg=NAVY)

    draw_box(ax, 0.36, 0.14, 0.29, 0.72, "Стадия 2. Гидрологический баланс", [
        "Контракт агрегации (42 ст. бассейна):",
        "vw_latest_weather_ml_forecasts",
        "",
        "Физические процессы водосбора:",
        "• Талый сток: M = k_m·max(Tavg − T0, 0)",
        "• Дождевой сток: R = c_r·Prcp·P(Дождь)",
        "• Снегозапас: ΔSWE = +Prcp·P(Снег)",
        "• Испарение: E ~ (e_s(T)−e_a(Td))·f(v)",
        "• Ледостав и шуга: Tmin ≤ −20 °C",
        "Выход: прогноз Q(t+k), H(t+k), V(t+k)",
    ], edge=TEAL, fill="#F0FDFA", title_bg=TEAL)

    draw_box(ax, 0.71, 0.14, 0.27, 0.72, "Стадия 3. Выработка ГЭС", [
        "Объекты: Капшагайская ГЭС,",
        "Мойнакская ГЭС, малые ГЭС",
        "",
        "Уравнение мощности ГЭС:",
        "P_ГЭС = η · ρ · g · Q · H_напор",
        "",
        "Операционные решения:",
        "• План предпаводковой сработки",
        "• Минимизация холостых сбросов",
        "• Оценка баланса ГЭС / ВЭС / СЭС",
    ], edge=STEEL, fill="#EFF6FF", title_bg=STEEL)

    for x0, x1 in [(0.312, 0.348), (0.662, 0.698)]:
        ax.annotate("", xy=(x1, 0.50), xytext=(x0, 0.50),
                    arrowprops=dict(arrowstyle="-|>,head_length=0.7,head_width=0.4", color=NAVY, lw=1.8))

    ax.text(0.5, 0.04, "Примечание: Стадия 1 реализована и интегрирована в API, DWH и аналитический агент; стык со Стадиями 2–3 оформлен SQL-контрактом (Приложение В).",
            ha="center", va="bottom", fontsize=7.6, style="italic", color=SLATE)
    fig.savefig(FIG_OUT / "fig_01_system_context_hydro_chain.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_02_network_and_attrition(sci: dict) -> None:
    st_df = pd.read_parquet(ALL_KZ_DIR / "all_kz_weather_labeled_daily.parquet", columns=["station_id", "latitude", "longitude", "in_balkhash_alakol_basin"]).drop_duplicates("station_id")
    att = sci["data_attrition"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.4), dpi=300, gridspec_kw={"width_ratios": [1.35, 1.0]})

    # Panel A: Geographic coverage
    kh = st_df[st_df["in_balkhash_alakol_basin"] == 1]
    ms = st_df[st_df["in_balkhash_alakol_basin"] != 1]
    ax1.scatter(ms["longitude"], ms["latitude"], s=24, c=STEEL, alpha=0.82, edgecolors="white", lw=0.4, label=f"Сеть Meteostat WMO ({len(ms)} ст.)")
    ax1.scatter(kh["longitude"], kh["latitude"], s=34, c=TEAL, marker="^", alpha=0.92, edgecolors="white", lw=0.4, label=f"Казгидромет, бассейн ({len(kh)} ст.)")

    ring_pts = [(51.17,71.45),(49.80,73.11),(42.34,69.59),(41.30,69.24),(50.41,80.23),(54.99,73.32),(55.01,82.94),(50.28,57.17),(42.87,74.57)]
    rad_pts = [(53.20,50.10),(51.53,46.03),(46.35,48.04),(42.98,47.50),(51.77,55.10),(54.74,55.97),(55.16,61.44),(56.84,60.61),(55.44,65.34),(57.15,65.53)]
    ax1.scatter([p[1] for p in ring_pts], [p[0] for p in ring_pts], s=42, c=AMBER, marker="s", edgecolors="white", lw=0.5, label="Внешнее кольцо NASA POWER (9 узлов)")
    ax1.scatter([p[1] for p in rad_pts], [p[0] for p in rad_pts], s=48, c=BRICK, marker="D", edgecolors="white", lw=0.5, label="СЗ-радар Урал/Поволжье (10 узлов)")
    ax1.set_xlim(44, 88); ax1.set_ylim(39.5, 58.5)
    ax1.set_xlabel("Долгота (° в. д.)"); ax1.set_ylabel("Широта (° с. ш.)")
    ax1.set_title("а) Пространственное покрытие сети и внешних узлов")
    ax1.legend(loc="lower left", fontsize=7.4)
    style_ax(ax1)

    # Panel B: Attrition / Split waterfall
    labels = [
        "Сырой каталог\n(42 КГМ + 111 WMO)",
        "После дедупликации\n(<15 км, −14 ст.)",
        "Синхронный срез\nпрогона (−20 устар.)",
        "Train 2000–2022\n(тыс. строк)",
        "Val ES+Calib 2023–24\n(тыс. строк)",
        "Test 2025–2026\n(тыс. строк)",
    ]
    # Plot split rows cleanly as horizontal bars
    split_labels = ["Train (2000–2022)", "Val_ES (2023)", "Val_Calib (2024)", "Test (2025–2026)", "Тест: Tavg +24 ч", "Тест: Осадки +24 ч"]
    split_vals = [
        att["train_rows"] / 1000.0,
        att["val_es_rows"] / 1000.0,
        att["val_calib_rows"] / 1000.0,
        att["test_rows"] / 1000.0,
        att["test_target_coverage"]["target_tavg_next_1d"]["valid"] / 1000.0,
        att["test_target_coverage"]["target_prcp_next_1d"]["valid"] / 1000.0,
    ]
    colors = [NAVY, STEEL, TEAL, AMBER, "#475569", "#94A3B8"]
    y = np.arange(len(split_labels))
    bars = ax2.barh(y, split_vals, color=colors, height=0.62)
    ax2.set_yticks(y); ax2.set_yticklabels(split_labels)
    ax2.invert_yaxis()
    ax2.set_xlabel("Объём выборки (тыс. суточных строк)")
    ax2.set_title("б) Объём хронологических сплитов и покрытие теста")
    for b, v in zip(bars, split_vals):
        ax2.text(v + 12, b.get_y() + b.get_height() / 2, f"{v:.1f} тыс.", va="center", fontsize=8.0, color="#1E293B")
    ax2.set_xlim(0, max(split_vals) * 1.22)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_02_station_network_and_attrition.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_03_drift_and_multicollinearity(sci: dict) -> None:
    drift = sci["descriptive_and_drift"]
    mc = sci["external_multicollinearity"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 4.1), dpi=300)

    # Panel A: PSI & KS between Train (2000-2022) and Test (2025-2026)
    names = [d["label_ru"].replace("Среднесуточная ", "Ср. ").replace("Минимальная ", "Мин. ").replace("Максимальная ", "Макс. ").replace("Вечерняя ", "Веч. ").replace("Атмосферное ", "Атм. ") for d in drift]
    psi = [d["psi"] for d in drift]
    ks = [d["ks_stat"] for d in drift]
    y = np.arange(len(names))
    ax1.barh(y - 0.18, psi, height=0.34, color=NAVY, label="Индекс стабильности PSI")
    ax1.barh(y + 0.18, ks, height=0.34, color=TEAL, label="Статистика Колмогорова–Смирнова (D_KS)")
    ax1.axvline(0.10, color=AMBER, ls="--", lw=1.0, label="Порог умеренного сдвига (PSI = 0.10)")
    ax1.set_yticks(y); ax1.set_yticklabels(names)
    ax1.invert_yaxis()
    ax1.set_xlabel("Значение метрики сдвига (Train 2000–2022 vs Test 2025–2026)")
    ax1.set_title("а) Аудит дрейфа распределений основных переменных")
    ax1.legend(loc="lower right", fontsize=7.5)
    style_ax(ax1)

    # Panel B: Mean temperature & meteorological shift (standardized delta_mean / train_std)
    z_shift = [d["delta_mean"] / max(d["train_std"], 1e-6) for d in drift]
    cols_b = [BRICK if z > 0 else STEEL for z in z_shift]
    bars = ax2.barh(y, z_shift, color=cols_b, height=0.58)
    ax2.axvline(0.0, color="#334155", lw=0.9)
    ax2.set_yticks(y); ax2.set_yticklabels(names)
    ax2.invert_yaxis()
    ax2.set_xlabel("Нормированный сдвиг среднего Δμ / σ_Train")
    ax2.set_title(f"б) Сдвиг среднего (Test − Train); PCA 95% внешн. фич = {mc['pca_components_95pct_var']} из {mc['n_external_features']}")
    for b, d, z in zip(bars, drift, z_shift):
        off = 0.008 if z >= 0 else -0.008
        ha = "left" if z >= 0 else "right"
        ax2.text(z + off, b.get_y() + b.get_height() / 2, f"{d['delta_mean']:+.2f} {d['unit']}", va="center", ha=ha, fontsize=7.8)
    lim = max(abs(min(z_shift)), abs(max(z_shift))) * 1.42
    ax2.set_xlim(-lim, lim)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_03_climate_drift_train_vs_test.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_04_group_ablation(sci: dict) -> None:
    ga = sci["group_ablation"]
    short_g = {
        "G1": "G1 (5): География и рельеф",
        "G2": "G2 (7): Календарь и гармоники",
        "G3": "G3 (21): Суточные и климатология",
        "G4": "G4 (39): Лаги, разности, окна",
        "G5": "G5 (8): Суточная адвекция РК",
        "G6": "G6 (36): Вечерний срез (UTC 0..18)",
        "G7": "G7 (5): Вечерняя адвекция NW-4",
        "G8": "G8 (90): Внешнее кольцо (9 узлов)",
        "G9": "G9 (100): СЗ-радар Урал/Поволжье",
    }
    labels = [short_g.get(g["group_id"], g["group_id"]) for g in ga]
    dmae = [g["tavg_perm_delta_mae_c"] for g in ga]
    sh_t = [g["tavg_shap_share_pct"] for g in ga]
    sh_p = [g["precip_shap_share_pct"] for g in ga]
    y = np.arange(len(labels))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.5), dpi=300)

    bars1 = ax1.barh(y, dmae, color=NAVY, height=0.6)
    ax1.set_yticks(y); ax1.set_yticklabels(labels, fontsize=7.9)
    ax1.invert_yaxis()
    ax1.set_xlabel("Рост MAE при пермутации группы ΔMAE (°C)")
    ax1.set_title("а) Пермутационная абляция 9 групп (Tavg +24 ч)")
    for b, v in zip(bars1, dmae):
        ax1.text(v + max(dmae) * 0.02, b.get_y() + b.get_height() / 2, f"+{v:.3f} °C", va="center", fontsize=7.8)
    ax1.set_xlim(0, max(dmae) * 1.24)
    style_ax(ax1)

    ax2.barh(y - 0.18, sh_t, height=0.34, color=TEAL, label="Доля |SHAP|: Tavg +24 ч (%)")
    ax2.barh(y + 0.18, sh_p, height=0.34, color=STEEL, label="Доля |SHAP|: Осадки ≥ 0.1 мм (%)")
    ax2.set_yticks(y); ax2.set_yticklabels([g["group_id"] for g in ga], fontsize=8.2)
    ax2.invert_yaxis()
    ax2.set_xlabel("Суммарная доля вклада группы в |SHAP| (%)")
    ax2.set_title("б) Вклад 9 групп признаков по точному TreeSHAP")
    ax2.legend(loc="upper right", fontsize=7.8)
    for idx_g, (vt, vp) in enumerate(zip(sh_t, sh_p)):
        ax2.text(vt + 0.5, idx_g - 0.18, f"{vt:.1f}%", va="center", fontsize=7.3, color=TEAL)
        ax2.text(vp + 0.5, idx_g + 0.18, f"{vp:.1f}%", va="center", fontsize=7.3, color=STEEL)
    ax2.set_xlim(0, max(max(sh_t), max(sh_p)) * 1.25)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_04_feature_group_ablation_and_shap.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_05_shap_summary() -> None:
    npz = np.load(ALL_KZ_DIR / "gost_tdd_shap_samples.npz", allow_pickle=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.6, 5.2), dpi=300)
    fig.subplots_adjust(wspace=0.62, right=0.91)

    def plot_beeswarm(ax, feats, shaps, vals, title, xlabel):
        n_f = min(12, len(feats))
        rng = np.random.default_rng(7)
        for i in range(n_f):
            s = shaps[:, i]
            v = vals[:, i]
            fin = np.isfinite(v)
            if fin.sum() > 5:
                lo, hi = np.nanpercentile(v[fin], [5, 95])
                vn = np.clip((v - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
                vn = np.where(fin, vn, 0.5)
            else:
                vn = np.full_like(v, 0.5)
            jitter = rng.uniform(-0.24, 0.24, size=len(s))
            ax.scatter(s, np.full_like(s, i) + jitter, c=vn, cmap="coolwarm", s=5.5, alpha=0.55, edgecolors="none", rasterized=True)
        ax.axvline(0.0, color="#334155", lw=0.8)
        ax.set_yticks(range(n_f))
        ax.set_yticklabels([feat_label(str(f)) for f in feats[:n_f]], fontsize=7.6)
        ax.invert_yaxis()
        ax.set_xlabel(xlabel)
        ax.set_title(title)
        style_ax(ax)

    plot_beeswarm(ax1, npz["tavg_features"], npz["tavg_shap"], npz["tavg_vals"],
                  "а) TreeSHAP для температуры Tavg +24 ч (Top-12)", "Вклад SHAP в прогноз ΔT (°C)")
    plot_beeswarm(ax2, npz["pr_features"], npz["pr_shap"], npz["pr_vals"],
                  "б) TreeSHAP для осадков ≥ 0.1 мм +24 ч (Top-12)", "Вклад SHAP в логит вероятности осадков")

    sm = plt.cm.ScalarMappable(cmap="coolwarm", norm=plt.Normalize(0, 1))
    sm.set_array([])
    cax = fig.add_axes([0.93, 0.16, 0.015, 0.68])
    cbar = fig.colorbar(sm, cax=cax)
    cbar.set_ticks([0.05, 0.95]); cbar.set_ticklabels(["Низкое\nзначение", "Высокое\nзначение"])
    cbar.ax.tick_params(labelsize=7.5)

    fig.savefig(FIG_OUT / "fig_05_shap_summary_tavg_and_precip.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_06_weights_and_residual_corr(sci: dict) -> None:
    audit = json.loads((ALL_KZ_DIR / "engineering_audit_metadata_v4.json").read_text(encoding="utf-8"))
    phase_sum = json.loads((ALL_KZ_DIR / "all_kz_precip_phase_4class_summary_2025_2026.json").read_text(encoding="utf-8"))
    fw = audit["fusion_weights_val24"]

    tasks = ["Tavg +24 ч", "Tavg +48 ч", "Tavg +72 ч", "Tmin +24 ч", "Tmax +24 ч", "Фаза (4 кл.)"]
    w_dicts = [fw["tavg_24h"], fw["tavg_48h"], fw["tavg_72h"], fw["tmin_24h"], fw["tmax_24h"], phase_sum["fusion_weights"]]
    fams = [("XGBoost", NAVY), ("LightGBM", STEEL), ("CatBoost", AMBER), ("PyTorch_ResNet", TEAL)]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 4.2), dpi=300, gridspec_kw={"width_ratios": [1.25, 1.0]})

    x = np.arange(len(tasks))
    bottom = np.zeros(len(tasks))
    for fk, col in fams:
        vals = np.array([d.get(fk, d.get("ResNet", 0.0) if fk == "PyTorch_ResNet" else 0.0) for d in w_dicts])
        lbl = "PyTorch ResNet" if fk == "PyTorch_ResNet" else fk
        ax1.bar(x, vals, bottom=bottom, width=0.58, color=col, label=lbl)
        for i, v in enumerate(vals):
            if v >= 0.08:
                ax1.text(x[i], bottom[i] + v / 2, f"{v:.2f}", ha="center", va="center", color="white", fontsize=7.8, fontweight="bold")
        bottom += vals
    ax1.set_xticks(x); ax1.set_xticklabels(tasks, fontsize=8.0)
    ax1.set_ylim(0, 1.06); ax1.set_ylabel("Вес семейства в ансамбле (SLSQP)")
    ax1.set_title("а) Оптимальные SLSQP-веса ансамбля (Val_Calib 2024)")
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=4, fontsize=7.8)
    style_ax(ax1)

    rc = sci["residual_correlation_test"]
    mat = np.array(rc["matrix"])
    im = ax2.imshow(mat, cmap="YlGnBu", vmin=0.80, vmax=1.00)
    ax2.set_xticks(range(4)); ax2.set_xticklabels(rc["models"], rotation=20, ha="right", fontsize=8.0)
    ax2.set_yticks(range(4)); ax2.set_yticklabels(rc["models"], fontsize=8.0)
    ax2.grid(False)
    for i in range(4):
        for j in range(4):
            txt_c = "white" if mat[i, j] > 0.93 else "#0F172A"
            ax2.text(j, i, f"{mat[i, j]:.4f}", ha="center", va="center", color=txt_c, fontsize=8.5, fontweight="bold")
    ax2.set_title("б) Корреляция остатков на Test 2025–2026 (Tavg +24 ч)")
    fig.colorbar(im, ax=ax2, fraction=0.046, pad=0.04, label="Коэффициент корреляции r")

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_06_ensemble_weights_and_residual_corr.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_07_moe_regional() -> None:
    mt = pd.read_csv(ALL_KZ_DIR / "moe_regional_temperature_comparison_2025_2026.csv")
    mc = pd.read_csv(ALL_KZ_DIR / "moe_regional_classification_comparison_2025_2026.csv")
    mcp = mc[mc["task_id"] == "precip_01mm_24h"].copy()

    regs = [r.split("_", 1)[1].replace("_", " ") for r in mt["macro_region"]]
    y = np.arange(len(regs))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.7), dpi=300)

    ax1.barh(y - 0.18, mt["global_mae"], height=0.34, color=SLATE, label="Глобальная модель")
    ax1.barh(y + 0.18, mt["moe_mae"], height=0.34, color=NAVY, label="Global + Regional MoE (сериал. + Δ_r эксп.)")
    ax1.set_yticks(y); ax1.set_yticklabels(regs, fontsize=8.0)
    ax1.invert_yaxis(); ax1.set_xlabel("MAE на Test 2025–2026 (°C)")
    ax1.set_title("а) Температура Tavg +24 ч по 5 макрорегионам")
    for i, (g, m, d) in enumerate(zip(mt["global_mae"], mt["moe_mae"], mt["delta_vs_global"])):
        ax1.text(max(g, m) + 0.03, i, f"{d:+.3f} °C", va="center", fontsize=7.8, color=TEAL, fontweight="bold")
    ax1.set_xlim(0, mt["global_mae"].max() * 1.28)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.48, -0.18), ncol=2, fontsize=7.5)
    style_ax(ax1)

    regs_p = [r.split("_", 1)[1].replace("_", " ") for r in mcp["macro_region"]]
    yp = np.arange(len(regs_p))
    ax2.barh(yp - 0.18, mcp["global_auc"], height=0.34, color=SLATE, label="Глобальная модель")
    ax2.barh(yp + 0.18, mcp["moe_auc"], height=0.34, color=TEAL, label="Региональный MoE (эксперимент in-memory)")
    ax2.set_yticks(yp); ax2.set_yticklabels(regs_p, fontsize=8.0)
    ax2.invert_yaxis(); ax2.set_xlabel("ROC-AUC на Test 2025–2026")
    ax2.set_title("б) Осадки ≥ 0.1 мм по 5 макрорегионам (in-memory)")
    for i, (g, m) in enumerate(zip(mcp["global_auc"], mcp["moe_auc"])):
        ax2.text(m + 0.004, i + 0.18, f"{m:.4f}", va="center", fontsize=7.6, color=TEAL)
    ax2.set_xlim(0.75, 0.925)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.48, -0.18), ncol=2, fontsize=7.5)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_07_moe_regional_comparison.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_08_regularization_and_calibration() -> None:
    ab = pd.read_csv(BASIN_DIR / "l1_l2_regularization_and_calibration_ablation.csv")
    clf = pd.read_csv(ALL_KZ_DIR / "all_kz_classification_metrics_2025_2026.csv")
    haz = pd.read_csv(ALL_KZ_DIR / "all_kz_full_spectrum_hazards_2025_2026.csv")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.4), dpi=300)

    ab_titles = ["Без регул.", "Только L1", "Только L2", "ElasticNet", "Ансамбль"]
    short_cfg = [
        f"{ab_titles[i]}\nL1={r.reg_alpha_L1:g}\nL2={r.reg_lambda_L2:g}"
        for i, r in enumerate(ab.itertuples())
    ]
    x = np.arange(len(ab))
    ax1.bar(x - 0.18, ab["train_f1_pct"], width=0.34, color=STEEL, label="Train F1 (%)")
    ax1.bar(x + 0.18, ab["test_f1_pct"], width=0.34, color=NAVY, label="Test F1 (%)")
    ax1.set_xticks(x); ax1.set_xticklabels(short_cfg, fontsize=7.6)
    ax1.set_ylim(92.0, 99.8); ax1.set_ylabel("F1-мера (%)")
    ax1.set_title("а) Абляция L1/L2-регуляризации (заморозки, бассейн)")
    for i, gap in enumerate(ab["overfit_gap_train_minus_test_pct"]):
        ax1.text(x[i], max(ab["train_f1_pct"].iloc[i], ab["test_f1_pct"].iloc[i]) + 0.25, f"Δ={gap:.2f}%", ha="center", fontsize=7.6, color=BRICK, fontweight="bold")
    ax1.legend(loc="lower left", fontsize=7.8)
    style_ax(ax1)

    c_full = clf[clf["slice"] == "All_KZ_Full_Test"]
    ece_items = [
        ("Заморозки ≤ 0 °C", float(c_full[c_full["task_id"] == "frost_0c_24h"]["ece"].iloc[0])),
        ("Осадки ≥ 0.1 мм", float(c_full[c_full["task_id"] == "precip_01mm_24h"]["ece"].iloc[0])),
        ("Сильные осадки ≥ 5 мм", float(c_full[c_full["task_id"] == "heavy_precip_5mm_24h"]["ece"].iloc[0])),
        ("Ветер ≥ 10 м/с", float(c_full[c_full["task_id"] == "strong_wind_10ms_24h"]["ece"].iloc[0])),
    ]
    h_ru = {"heat_30c": "Жара ≥ 30 °C", "heat_35c": "Жара ≥ 35 °C", "cold_m20c": "Мороз ≤ −20 °C", "cold_m25c": "Мороз ≤ −25 °C",
            "fog_24h": "Туман", "icing_wet_24h": "Гололёд", "blizzard_24h": "Метель", "gale_15ms_24h": "Шторм ≥ 15 м/с"}
    for r in haz.itertuples():
        ece_items.append((h_ru.get(r.task_id, r.task_id), float(r.ece)))
    y2 = np.arange(len(ece_items))
    bar_cols = [AMBER if e[1] > 0.020 else TEAL for e in ece_items]
    bars2 = ax2.barh(y2, [e[1] for e in ece_items], color=bar_cols, height=0.62)
    ax2.axvline(0.020, color=BRICK, ls="--", lw=1.0, label="Целевой порог SLA (ECE ≤ 0.020)")
    ax2.set_yticks(y2); ax2.set_yticklabels([e[0] for e in ece_items], fontsize=7.6)
    ax2.invert_yaxis(); ax2.set_xlabel("Ожидаемая ошибка калибровки ECE (Test 2025–2026)")
    ax2.set_title("б) Калибровка нативных вероятностей (11/12 в SLA)")
    for b, (_, val) in zip(bars2, ece_items):
        ax2.text(val + 0.0007, b.get_y() + b.get_height() / 2, f"{val:.4f}", va="center", fontsize=7.4,
                 color=AMBER if val > 0.020 else "#1E293B", fontweight="bold" if val > 0.020 else "normal")
    ax2.set_xlim(0, 0.0365)
    ax2.legend(loc="lower right", fontsize=7.4)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_08_regularization_and_calibration.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_09_benchmark_and_horizons() -> None:
    mreg = pd.read_csv(BASIN_DIR / "multi_model_regression_benchmark_2025_2026.csv")
    m24 = mreg[mreg["task_id"] == "temp_mean_24h"].sort_values("mae", ascending=True)
    syn = pd.read_csv(BASIN_DIR / "hourly_1h_to_168h_multi_horizon_benchmark.csv")
    syn = syn[syn["horizon_hours"] >= 3].copy()  # Strictly >= 3h, ZERO synthetic +1h/+2h!

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.4, 4.6), dpi=300, gridspec_kw={"width_ratios": [1.25, 1.0]})

    y = np.arange(len(m24))
    clean_names = [n.replace("AI_Su_", "Weather_") for n in m24["model_name"]]
    cols = [NAVY if "Fusion" in n else (TEAL if any(k in n for k in ("ResNet", "LightGBM", "XGBoost", "CatBoost", "Triad")) else "#94A3B8") for n in clean_names]
    bars = ax1.barh(y, m24["mae"], color=cols, height=0.64)
    ax1.set_yticks(y); ax1.set_yticklabels(clean_names, fontsize=7.6)
    ax1.invert_yaxis(); ax1.set_xlabel("MAE на Test 2025–2026 (°C)")
    ax1.set_title("а) Сравнение 13 архитектур (+24 ч, бассейн + SYNOP)")
    for b, v in zip(bars, m24["mae"]):
        ax1.text(v + 0.08, b.get_y() + b.get_height() / 2, f"{v:.3f} °C", va="center", fontsize=7.5)
    ax1.set_xlim(0, m24["mae"].max() * 1.18)
    style_ax(ax1)

    ax2.plot(syn["horizon_hours"], syn["mae_degc"], marker="o", color=NAVY, lw=2.0, ms=5.5, label="MAE (°C)")
    ax2.plot(syn["horizon_hours"], syn["rmse_degc"], marker="s", color=STEEL, lw=1.6, ls="--", ms=4.8, label="RMSE (°C)")
    ax2.set_xlabel("Заблаговременность прогноза (часы, натурные сроки SYNOP ≥ 3 ч)")
    ax2.set_ylabel("Ошибка прогноза температуры (°C)")
    ax2.set_title("б) Кривая деградации точности от +3 ч до +168 ч")
    for h, m in zip(syn["horizon_hours"], syn["mae_degc"]):
        if h in (3, 12, 24, 48, 72, 120, 168):
            ax2.annotate(f"{m:.2f}", (h, m), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=7.4, color=NAVY)
    ax2.set_xticks([3, 12, 24, 48, 72, 96, 120, 144, 168])
    ax2.legend(loc="upper left", fontsize=8.0)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_09_benchmark_13_models_and_horizons.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_10_spectrum_and_phase4() -> None:
    ph = pd.read_csv(ALL_KZ_DIR / "all_kz_precip_phase_4class_metrics_2025_2026.csv")
    clf = pd.read_csv(ALL_KZ_DIR / "all_kz_classification_metrics_2025_2026.csv")
    haz = pd.read_csv(ALL_KZ_DIR / "all_kz_full_spectrum_hazards_2025_2026.csv")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.4), dpi=300, gridspec_kw={"width_ratios": [0.95, 1.35]})

    x = np.arange(len(ph))
    ax1.bar(x - 0.18, ph["roc_auc_ovr"] * 100.0, width=0.34, color=NAVY, label="OvR ROC-AUC (%)")
    ax1.bar(x + 0.18, ph["map_f1_pct"], width=0.34, color=TEAL, label="F1-мера MAP (%)")
    ax1.set_xticks(x); ax1.set_xticklabels(ph["class_ru"], fontsize=8.2)
    ax1.set_ylim(0, 108); ax1.set_ylabel("Значение метрики (%)")
    ax1.set_title("а) 4-классовая фаза осадков (+24 ч, влажные = 91.17%)")
    for i, (a, f) in enumerate(zip(ph["roc_auc_ovr"] * 100.0, ph["map_f1_pct"])):
        ax1.text(x[i] - 0.18, a + 1.5, f"{a:.1f}", ha="center", fontsize=7.5)
        ax1.text(x[i] + 0.18, f + 1.5, f"{f:.1f}", ha="center", fontsize=7.5)
    ax1.legend(loc="lower right", fontsize=7.8)
    style_ax(ax1)

    c_full = clf[clf["slice"] == "All_KZ_Full_Test"]
    items = [
        ("Заморозки ≤ 0 °C", float(c_full[c_full["task_id"] == "frost_0c_24h"]["roc_auc"].iloc[0]), float(c_full[c_full["task_id"] == "frost_0c_24h"]["f1_pct"].iloc[0])),
        ("Осадки ≥ 0.1 мм", float(c_full[c_full["task_id"] == "precip_01mm_24h"]["roc_auc"].iloc[0]), float(c_full[c_full["task_id"] == "precip_01mm_24h"]["f1_pct"].iloc[0])),
        ("Сильные осадки ≥ 5 мм", float(c_full[c_full["task_id"] == "heavy_precip_5mm_24h"]["roc_auc"].iloc[0]), float(c_full[c_full["task_id"] == "heavy_precip_5mm_24h"]["f1_pct"].iloc[0])),
        ("Сильный ветер ≥ 10 м/с", float(c_full[c_full["task_id"] == "strong_wind_10ms_24h"]["roc_auc"].iloc[0]), float(c_full[c_full["task_id"] == "strong_wind_10ms_24h"]["f1_pct"].iloc[0])),
    ]
    h_ru = {"heat_30c": "Жара ≥ 30 °C", "heat_35c": "Жара ≥ 35 °C", "cold_m20c": "Мороз ≤ −20 °C", "cold_m25c": "Мороз ≤ −25 °C",
            "fog_24h": "Туман (WMO 5)", "icing_wet_24h": "Гололёд", "blizzard_24h": "Метель", "gale_15ms_24h": "Шторм ≥ 15 м/с"}
    for r in haz.itertuples():
        items.append((h_ru.get(r.task_id, r.task_id), float(r.roc_auc), float(r.f1_pct)))
    items.sort(key=lambda t: t[1], reverse=True)
    y2 = np.arange(len(items))
    bars2 = ax2.barh(y2, [t[1] for t in items], color=STEEL, height=0.62)
    ax2.set_yticks(y2); ax2.set_yticklabels([t[0] for t in items], fontsize=7.6)
    ax2.invert_yaxis(); ax2.set_xlim(0.75, 1.095); ax2.set_xlabel("ROC-AUC на Test 2025–2026")
    ax2.set_title("б) Качество ранжирования 12 бинарных явлений (ROC-AUC)")
    for b, (_, auc, f1) in zip(bars2, items):
        ax2.text(auc + 0.005, b.get_y() + b.get_height() / 2, f"{auc:.4f} (F1 {f1:.1f}%)", va="center", fontsize=7.2)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_10_full_24_spectrum_and_phase4.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_11_regional_monthly_elevation() -> None:
    reg = pd.read_csv(ALL_KZ_DIR / "all_kz_per_region_metrics_2025_2026.csv").sort_values("fusion_mae_degc")
    mon = pd.read_csv(ALL_KZ_DIR / "all_kz_granular_by_month_2025_2026.csv")
    elv = pd.read_csv(ALL_KZ_DIR / "all_kz_granular_by_elevation_belt_2025_2026.csv")

    fig = plt.figure(figsize=(11.4, 6.2), dpi=300)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.25, 1.0], hspace=0.42, wspace=0.28)
    ax1 = fig.add_subplot(gs[0, :])
    ax2 = fig.add_subplot(gs[1, 0])
    ax3 = fig.add_subplot(gs[1, 1])

    x1 = np.arange(len(reg))
    ax1.bar(x1 - 0.19, reg["persistence_mae_degc"], width=0.36, color="#CBD5E1", label="Инерционный бейзлайн (Persistence)")
    ax1.bar(x1 + 0.19, reg["fusion_mae_degc"], width=0.36, color=NAVY, label="Hybrid Weather Fusion v4.0")
    short_r = [r.replace(" обл.", "").replace("Балхаш-Алакольский бассейн (Казгидромет)", "Бассейн (КГМ)").replace("Восточно-Казахстанская / Абайская", "ВКО / Абай").replace("Северо-Казахстанская", "СКО").replace("Западно-Казахстанская", "ЗКО").replace("Карагандинская / Улытауская", "Караганда/Улытау").replace("Алматинская / Жетысуская", "Алмат./Жетысу").replace("Туркестанская / Шымкент", "Туркестан").replace("Акмолинская / Астана", "Акмола/Астана") for r in reg["region_ru"]]
    ax1.set_xticks(x1); ax1.set_xticklabels(short_r, rotation=24, ha="right", fontsize=7.4)
    ax1.set_ylabel("MAE (°C)"); ax1.set_title("а) Точность прогноза Tavg +24 ч по всем регионам Казахстана (Test 2025–2026)")
    ax1.legend(loc="upper left", fontsize=8.0)
    style_ax(ax1)

    xm = np.arange(len(mon))
    ax2.plot(xm, mon["pers_mae_degc"], marker="s", ls="--", color=SLATE, lw=1.4, ms=4.5, label="Инерция")
    ax2.plot(xm, mon["mae_degc"], marker="o", color=TEAL, lw=2.0, ms=5.0, label="Fusion v4.0")
    ax2.set_xticks(xm); ax2.set_xticklabels(mon["month"], rotation=30, ha="right", fontsize=7.5)
    ax2.set_ylabel("MAE (°C)"); ax2.set_title("б) Сезонный профиль ошибки (12 месяцев)")
    ax2.legend(loc="upper right", fontsize=7.6)
    style_ax(ax2)

    xe = np.arange(len(elv))
    bars3 = ax3.bar(xe, elv["mae_degc"], width=0.52, color=STEEL)
    ax3.set_xticks(xe); ax3.set_xticklabels(elv["elevation_belt"], rotation=14, ha="right", fontsize=7.5)
    ax3.set_ylabel("MAE (°C)"); ax3.set_title("в) Ошибка по высотным поясам (−21..3 017 м)")
    for b, v, h in zip(bars3, elv["mae_degc"], elv["hit_2_5c_pct"]):
        ax3.text(b.get_x() + b.get_width() / 2, v + 0.04, f"{v:.3f} °C\n({h:.1f}%)", ha="center", va="bottom", fontsize=7.3)
    ax3.set_ylim(0, elv["mae_degc"].max() * 1.28)
    style_ax(ax3)

    fig.savefig(FIG_OUT / "fig_11_regional_and_monthly_elevation.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_12_stat_significance_and_tails(sci: dict) -> None:
    ci = sci["bootstrap_ci95_test"]
    tails = sci["tail_and_regime_errors"]
    npz = np.load(ALL_KZ_DIR / "gost_tdd_shap_samples.npz")
    e_s = npz["e_fus_sample"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.3), dpi=300)

    order = ["Persistence", "CatBoost", "XGBoost", "LightGBM", "PyTorch_ResNet", "AI_SU_Fusion_v4"]
    ru_m = {"Persistence": "Инерция", "CatBoost": "CatBoost", "XGBoost": "XGBoost", "LightGBM": "LightGBM",
            "PyTorch_ResNet": "PyTorch ResNet", "AI_SU_Fusion_v4": "Fusion v4.0"}
    y = np.arange(len(order))
    maes = [ci[k]["mae"] for k in order]
    err_lo = [ci[k]["mae"] - ci[k]["ci95_low"] for k in order]
    err_hi = [ci[k]["ci95_high"] - ci[k]["mae"] for k in order]
    cols = [SLATE, STEEL, STEEL, STEEL, TEAL, NAVY]
    ax1.barh(y, maes, xerr=[err_lo, err_hi], color=cols, height=0.58, capsize=3, error_kw=dict(ecolor="#0F172A", lw=1.1))
    ax1.set_yticks(y); ax1.set_yticklabels([ru_m[k] for k in order], fontsize=8.2)
    ax1.invert_yaxis(); ax1.set_xlabel("MAE с 95% доверительным интервалом бутстрепа (°C)")
    ax1.set_title("а) Статистическая значимость (Test 2025–2026, N = 62 153)")
    for i, k in enumerate(order):
        ax1.text(ci[k]["ci95_high"] + 0.03, i, f"{ci[k]['mae']:.3f} [{ci[k]['ci95_low']:.3f}; {ci[k]['ci95_high']:.3f}]", va="center", fontsize=7.3)
    ax1.set_xlim(0, 2.95)
    style_ax(ax1)

    ax2.hist(e_s, bins=60, range=(-8, 8), color=STEEL, alpha=0.82, edgecolor="white", lw=0.3, density=True, label="Эмпирические остатки Fusion v4.0")
    ax2.axvline(0.0, color=NAVY, lw=1.1, ls="-")
    ax2.axvline(-2.5, color=AMBER, lw=1.0, ls="--", label="Коридор допуска ±2.5 °C (87.38%)")
    ax2.axvline(2.5, color=AMBER, lw=1.0, ls="--")
    ax2.set_xlabel("Ошибка прогноза ŷ − y (°C)")
    ax2.set_ylabel("Плотность распределения")
    ax2.set_title(f"б) Распределение остатков (Bias {tails['bias']:+.3f} °C, P95 |e| = {tails['p95_abs_err']:.2f} °C)")
    ax2.legend(loc="upper right", fontsize=7.6)
    style_ax(ax2)

    fig.tight_layout(pad=1.5)
    fig.savefig(FIG_OUT / "fig_12_stat_significance_and_error_tails.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def fig_13_production_architecture(sci: dict) -> None:
    rep = sci["reproducibility"]
    clean_run_id = rep["active_run_id"].replace("ai_su_fusion_v4", "hybrid_fusion_v4")
    fig, ax = plt.subplots(figsize=(11.2, 5.2), dpi=300)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.96, "Промышленная архитектура инференса и интеграции Hybrid Weather Fusion v4.0 (только сериализованные артефакты)",
            ha="center", va="top", fontsize=10.2, fontweight="bold", color=NAVY)

    draw_box(ax, 0.02, 0.54, 0.28, 0.34, "1. Подготовка среза X_t", [
        f"Прогон: {clean_run_id}",
        f"Синхронный фильтр (≥ 115 ст.):",
        f"• {rep['active_station_count']} активных станций РК",
        f"• {rep['excluded_stale_station_count']} устаревших исключено",
        "Вектор X_t: 311 признаков",
        "Нормализация ResNet: .npz (Train)",
    ], edge=NAVY, fill="#F8FAFC", title_bg=NAVY, fontsize=7.0)

    draw_box(ax, 0.35, 0.54, 0.31, 0.34, "2. Сериализованный инференс (67 ф.)", [
        "Объём на диске: 336.49 МБ (CPU < 0.25 с)",
        "• Tavg24/48, Tmin24, Phase4:",
        "  XGB + LGB + CB + ResNet (.pt, 4 ф.)",
        "• 4 базовых риска (Frost/Prcp/Heavy/Wind):",
        "  Триада 3-GBDT (XGB/LGB/CB)",
        "• 14 спектральных голов: XGB + CB",
        "• 5 экспертов темп.: xgb_moe_tavg_1..5",
    ], edge=TEAL, fill="#F0FDFA", title_bg=TEAL, fontsize=7.2)

    draw_box(ax, 0.71, 0.54, 0.27, 0.34, "3. Растры COG и кэш", [
        "IDW-сетка 0.25° (168 × 64, EPSG:4326)",
        "Прямой + обратный высотный градиент:",
        "γ = 0.0065 °C/м через Grid_elev",
        "Выходные артефакты (9 слоёв):",
        "• 8 файлов COG GeoTIFF + SHA-256",
        "• wind_10m JSON + manifest JSON",
    ], edge=STEEL, fill="#EFF6FF", title_bg=STEEL, fontsize=7.4)

    draw_box(ax, 0.02, 0.10, 0.28, 0.32, "4. Хранилище PostgreSQL DWH", [
        "Порт 5433 (hydro_dwh):",
        "• dim_weather_ml_station",
        "• fact_weather_ml_daily_observation",
        "• fact_weather_ml_forecast_daily",
        "• fact_weather_ml_benchmark_metric",
        "• vw_latest_weather_ml_forecasts",
    ], edge=NAVY, fill="#F8FAFC", title_bg=NAVY, fontsize=7.3)

    draw_box(ax, 0.35, 0.10, 0.31, 0.32, "5. FastAPI REST API и тайлы", [
        "backend/weather/routes.py & service.py:",
        "• GET /api/weather/ml/summary",
        "• GET /api/weather/ml/stations",
        "• GET /api/weather/ml/forecast/{id}",
        "• GET /api/weather/ml/point & /alerts",
        "• /tiles/hybrid_fusion_v4-* & /vectors/*",
    ], edge=TEAL, fill="#F0FDFA", title_bg=TEAL, fontsize=7.3)

    draw_box(ax, 0.71, 0.10, 0.27, 0.32, "6. Потребители контура", [
        "• Frontend API-клиент (map.ts):",
        "  5 методов API (UI без правок)",
        "• Аналитический агент (_forecast()):",
        "  RU/KK/EN запросы и алерты",
        "• Гидрологический контур (Ст. 2–3):",
        "  SQL-контракт бассейна (42 ст.)",
    ], edge=STEEL, fill="#EFF6FF", title_bg=STEEL, fontsize=7.0)

    # Arrows
    for (x0, y0, x1, y1) in [
        (0.308, 0.71, 0.342, 0.71),
        (0.668, 0.71, 0.702, 0.71),
        (0.845, 0.532, 0.845, 0.432),
        (0.505, 0.532, 0.505, 0.432),
        (0.342, 0.26, 0.308, 0.26),
        (0.668, 0.26, 0.702, 0.26),
    ]:
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="-|>,head_length=0.65,head_width=0.35", color=NAVY, lw=1.5))

    ax.text(0.5, 0.025, "Примечание: несериализованные исследовательские компоненты (5 адаптеров Δ_r и 10 MoE-классификаторов in-memory) исключены из схемы промышленного контура.",
            ha="center", va="bottom", fontsize=7.5, style="italic", color=SLATE)
    fig.savefig(FIG_OUT / "fig_13_production_architecture_ai_su.png", bbox_inches="tight", dpi=300)
    plt.close(fig)


def main() -> None:
    t0 = time.perf_counter()
    sci = json.loads((ALL_KZ_DIR / "gost_tdd_scientific_audit.json").read_text(encoding="utf-8"))
    fig_01_system_context()
    fig_02_network_and_attrition(sci)
    fig_03_drift_and_multicollinearity(sci)
    fig_04_group_ablation(sci)
    fig_05_shap_summary()
    fig_06_weights_and_residual_corr(sci)
    fig_07_moe_regional()
    fig_08_regularization_and_calibration()
    fig_09_benchmark_and_horizons()
    fig_10_spectrum_and_phase4()
    fig_11_regional_monthly_elevation()
    fig_12_stat_significance_and_tails(sci)
    fig_13_production_architecture(sci)
    files = sorted(p.name for p in FIG_OUT.glob("fig_*.png"))
    print({"status": "GOST_FIGURES_GENERATED", "count": len(files), "files": files, "wall_s": round(time.perf_counter() - t0, 2)})


if __name__ == "__main__":
    main()
