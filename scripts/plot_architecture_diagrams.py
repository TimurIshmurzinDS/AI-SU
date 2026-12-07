"""Generates 2 publication-grade engineering architecture diagrams for the Full Master Documentation:
  - figures/00a_architecture_end_to_end_pipeline.png
  - figures/00b_model_ensemble_and_moe_math_architecture.png
"""
from __future__ import annotations

from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[1]
ALL_KZ_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
FIG_DIR = ALL_KZ_DIR / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)


def _exact_feature_counts() -> dict[str, int]:
    feats = json.loads((ALL_KZ_DIR / "models/all_kz_feature_schema.json").read_text(encoding="utf-8"))["feature_cols"]
    g = {"geo": 0, "cal": 0, "base": 0, "lags": 0, "adv_d": 0, "ev": 0, "adv_e": 0, "upw": 0, "rad": 0}
    for f in feats:
        if f in {"latitude", "longitude", "elevation_m", "in_balkhash_alakol_basin", "station_code_int"}: g["geo"] += 1
        elif f in {"year", "month", "doy", "sin_doy", "cos_doy", "sin_2doy", "cos_2doy"}: g["cal"] += 1
        elif f.startswith("rad_") or f.startswith("radar_"): g["rad"] += 1
        elif f.startswith("upw_") or f.startswith("macro_"): g["upw"] += 1
        elif f.startswith("kz_ev_"): g["adv_e"] += 1
        elif f.startswith("ev_"): g["ev"] += 1
        elif f.startswith("kz_"): g["adv_d"] += 1
        elif any(k in f for k in ("_lag_", "_diff_", "_roll_")): g["lags"] += 1
        else: g["base"] += 1
    assert sum(g.values()) == len(feats) == 311
    return g


def draw_box(ax, x, y, w, h, title, body, fc="#F8FAFC", ec="#1D3557", title_color="#1D3557", lw=1.6, fs_t=9.2, fs_b=7.7):
    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.018", facecolor=fc, edgecolor=ec, linewidth=lw)
    ax.add_patch(box)
    ax.text(x + w / 2, y + h - 0.022, title, ha="center", va="top", fontsize=fs_t, fontweight="bold", color=title_color)
    if body:
        ax.text(x + w / 2, y + h - 0.056, body, ha="center", va="top", fontsize=fs_b, color="#1F2937", linespacing=1.28)


def arrow(ax, x1, y1, x2, y2, color="#334155", lw=1.6):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>,head_width=0.35,head_length=0.55", color=color, lw=lw))


def build_diagram_a() -> None:
    fig, ax = plt.subplots(figsize=(16.5, 9.2), dpi=180)
    fig.patch.set_facecolor("white")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

    ax.text(0.5, 0.975, "Сквозная архитектура и инженерный пайплайн AI-SU Hybrid Weather Fusion v4.0 ULTIMATE", ha="center", va="top", fontsize=14, fontweight="bold", color="#1D3557")
    ax.text(0.5, 0.942, "От сырых метеоданных 2000–2026 и 311 физических признаков до 24 прогнозов, растров карты, PostgreSQL DWH и Decision Agent AI-SU", ha="center", va="top", fontsize=9.8, color="#475569")

    # ROW 1: 4 Data Sources (top)
    draw_box(ax, 0.02, 0.77, 0.22, 0.14, "1. РГП «Казгидромет»", "42 очищенные станции бассейна\n393 008 сут. (2000–2026)\n3 140 992 сроков SYNOP (00..21ч)\nВысоты 344–3 017 м (PyArrow C++)", fc="#EFF6FF", ec="#1D4ED8", title_color="#1E3A8A")
    draw_box(ax, 0.265, 0.77, 0.22, 0.14, "2. Meteostat WMO Daily", "97 уникальных ст. по РК\n(после дедупликации <15 км)\nИтого: 139 ст. / 1 046 925 строк\nЕдиные 14 чистых областей РК", fc="#EFF6FF", ec="#1D4ED8", title_color="#1E3A8A")
    draw_box(ax, 0.51, 0.77, 0.22, 0.14, "3. Meteostat Hourly (95 ст.)", "Вечерний срез строго UTC 0..18\n(05:00–23:00 дня t, 0% утечки!)\nT_21h, точка росы, RH, dp6h,\nметеокод WMO coco (99.4% заполн.)", fc="#ECFEFF", ec="#0E7490", title_color="#155E75")
    draw_box(ax, 0.755, 0.77, 0.225, 0.14, "4. NASA POWER MERRA-2", "26 трансграничных точек (день t)\n16 КЗ/Сибирь/ЦА + 10 СЗ Урал/Волга\n(Самара..Тюмень): T2M, RH2M, PS,\nPRECTOT, WS10M, ΔT24h, ΔP24h", fc="#ECFEFF", ec="#0E7490", title_color="#155E75")

    # Arrows down to Row 2
    for xmid in (0.13, 0.375, 0.62, 0.865):
        arrow(ax, xmid, 0.77, xmid, 0.715)

    fc = _exact_feature_counts()
    # ROW 2: Cleaning + Labeling + Feature Engine (exact verified 311 counts!)
    draw_box(ax, 0.02, 0.54, 0.30, 0.17, "5. Очистка ВМО и строгая разметка", "• Фильтр ВМО: T∈[-58,+50]°C, RH∈[1,100]%\n• Запрет фиктивных нулей для осадков (NaN)\n• Календарный сдвиг: date[t+k]−date[t] == k\n• 24 таргета: ΔT(+24/48ч), T(+72ч), Tmin/max,\n  Wspd, ΔPres, RH, ΔDwpt, log1p(Prcp),\n  4 фазы, 3 класса неба, 12 бин. явлений", fc="#FEFCE8", ec="#B45309", title_color="#92400E")
    draw_box(ax, 0.35, 0.54, 0.32, 0.17, "6. Feature Engine — ровно 311 признаков", f"• Гео ({fc['geo']}) + Календарь ({fc['cal']}) + База/Климат ({fc['base']}) = {fc['geo']+fc['cal']+fc['base']}\n• Лаги t−1..t−7, разности, скользящие 3/7/14д ({fc['lags']})\n• Суточная ({fc['adv_d']}) + вечерняя ({fc['adv_e']}) СЗ/ЮЗ адвекция ({fc['adv_d']+fc['adv_e']})\n• Вечерний срез UTC 0..18 (21:00/роса/dp/coco) ({fc['ev']})\n• Кольцо КЗ/Сиб ({fc['upw']}) + СЗ-радар ({fc['rad']}) = {fc['upw']+fc['rad']}  [Σ=311]", fc="#F0FDF4", ec="#15803D", title_color="#166534")
    draw_box(ax, 0.70, 0.54, 0.28, 0.17, "7. 4-ступенчатый сплит (Zero Leakage)", "Строго по календарным годам без перемешивания:\n• Train (2000–2022): 887 269 строк (обучение)\n• Val_ES (2023): 49 456 строк (Early Stopping)\n• Val_Calib (2024): 47 549 строк (веса SLSQP, τ*)\n• Test (2025–2026): 62 651 строк (изолир. экзамен)", fc="#FEF2F2", ec="#DC2626", title_color="#991B1B")

    arrow(ax, 0.32, 0.625, 0.35, 0.625)
    arrow(ax, 0.67, 0.625, 0.70, 0.625)

    # Arrows down to Row 3 (Training & Models)
    arrow(ax, 0.51, 0.54, 0.36, 0.485)
    arrow(ax, 0.84, 0.54, 0.72, 0.485)

    # ROW 3: Training Core + MoE + Calibration (exact 67 files / 336.49 MB / 352,193 params!)
    draw_box(ax, 0.02, 0.28, 0.52, 0.20, "8. Многосемейное обучение (RTX 5070 + L1/L2-регуляризация)", "67 сериализованных файлов моделей (336.49 МБ) для 24 прогнозных голов:\n• XGBoost CUDA (29 ф., L1=3, L2=12)   • LightGBM (10 ф., L1=3, L2=12)\n• CatBoost GPU (24 ф., L2=12)           • PyTorch ResNet (4 ф., 352 193 весов)\n• SLSQP выпуклая оптимизация весов строго на Val_Calib (2024)\n• Нативные L1/L2 вероятности (ECE = 0.14–0.70%, Overfit Gap = +1.48%)", fc="#EEF2FF", ec="#4338CA", title_color="#312E81")
    draw_box(ax, 0.57, 0.28, 0.41, 0.20, "9. Иерархическая смесь MoE (Global + 5 экспертов)", "5 физико-географических макрорегионов Казахстана:\n1. Запад и Прикаспий (26 ст.)   2. Север/Центр Степь (34 ст.)\n3. Восток и Алтай (12 ст.)         4. Юг и Пустыни (22 ст.)\n5. Юго-Восток и Горы (45 ст.)\nКомбинация Global + Regional + Residual Adapter + локальные τ*\n(выигрыш во всех 5 регионах по температуре и ROC-AUC осадков)", fc="#F0FDFA", ec="#0F766E", title_color="#134E4A")

    arrow(ax, 0.54, 0.38, 0.57, 0.38)

    # Arrows down to Row 4 (Production AI-SU)
    for xmid in (0.14, 0.38, 0.62, 0.86):
        arrow(ax, xmid, 0.28, xmid, 0.215)

    # ROW 4: Production AI-SU Serving & End Consumers
    draw_box(ax, 0.02, 0.03, 0.22, 0.18, "10. Растры карты AI-SU", "IDW + поправка рельефа 0.0065°C/м\n9 слоёв COG GeoTIFF (0.25° РК)\n+ векторы ветра wind_10m JSON\n/api/weather/tiles & /vectors", fc="#F8FAFC", ec="#0F766E", title_color="#0F766E")
    draw_box(ax, 0.265, 0.03, 0.22, 0.18, "11. PostgreSQL DWH (5433)", "dim_weather_ml_station (139)\nfact_weather_ml_forecast_daily\nfact_weather_ml_daily_observation\nfact_weather_ml_benchmark_metric\n+ vw_latest & vw_active_alerts", fc="#F8FAFC", ec="#1D3557", title_color="#1D3557")
    draw_box(ax, 0.51, 0.03, 0.22, 0.18, "12. FastAPI + Decision Agent", "5 маршрутов /api/weather/ml/*\n(summary, stations, forecast, point, alerts)\nИнференс 139 ст. на CPU < 0.25 с\nИнтеграция в _forecast() чата AI-SU", fc="#F8FAFC", ec="#4338CA", title_color="#312E81")
    draw_box(ax, 0.755, 0.03, 0.225, 0.18, "13. Конечная цель AI-SU", "Погода → Вода → Гидроэнергетика:\n• ↑/↓ Расход Q (м³/с) и уровень H (см)\n• ↑ Снеготаяние (PDD) + дождевой сток\n• ↓ Испарение водохранилищ (VPD·u)\n• ↑/↓ Гидроэнергопотенциал P=ηρgQH", fc="#FFF7ED", ec="#C2410C", title_color="#9A3412")

    plt.tight_layout()
    plt.savefig(FIG_DIR / "00a_architecture_end_to_end_pipeline.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def build_diagram_b() -> None:
    fig, ax = plt.subplots(figsize=(16.0, 8.2), dpi=180)
    fig.patch.set_facecolor("white")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

    ax.text(0.5, 0.97, "Математическая архитектура ансамбля AI-SU Hybrid Weather Fusion v4.0 + PyTorch ResNet + MoE", ha="center", va="top", fontsize=13.5, fontweight="bold", color="#1D3557")
    ax.text(0.5, 0.935, "Параллельное слияние 3 семейств GBDT и глубокой табличной нейросети с эмбеддингами станций и 5 региональными экспертами", ha="center", va="top", fontsize=9.5, color="#475569")

    fc = _exact_feature_counts()
    # Input Layer (exact verified subgroup counts summing to 311!)
    draw_box(ax, 0.02, 0.36, 0.16, 0.32, "Входной вектор\nX_t ∈ R^311", f"• Гео/Кал./База ({fc['geo']+fc['cal']+fc['base']})\n• Лаги/Окна ({fc['lags']})\n• Вечер 21:00/coco ({fc['ev']})\n• СЗ/ЮЗ адвекция ({fc['adv_d']+fc['adv_e']})\n• Кольцо КЗ/Сиб ({fc['upw']})\n• СЗ-радар Урал ({fc['rad']})\n• Сумма ровно = 311\nДельта-таргет:\nΔy = y_{{t+1}} − y_t", fc="#F0FDF4", ec="#15803D", title_color="#166534", fs_b=7.5)

    # 4 Parallel Engines
    draw_box(ax, 0.23, 0.72, 0.27, 0.17, "Ветвь 1: XGBoost CUDA (L1+L2)", "Depth-wise деревья (depth=6–7)\nL = Σ l(y,ŷ) + γT + ½·12||w||₂² + 3||w||₁\nNative NaN split • colsample=0.7\nСилён на резких порогах (0°C, фронты)", fc="#EFF6FF", ec="#1D4ED8", title_color="#1E3A8A", fs_b=7.6)
    draw_box(ax, 0.23, 0.51, 0.27, 0.17, "Ветвь 2: LightGBM (L1+L2)", "Leaf-wise рост (num_leaves=63–95)\nmin_child_samples=45 • L1=3, L2=12\nГлубокие асимметричные разбиения\nдля горного и степного микроклимата", fc="#EFF6FF", ec="#0284C7", title_color="#075985", fs_b=7.6)
    draw_box(ax, 0.23, 0.30, 0.27, 0.17, "Ветвь 3: CatBoost GPU (L2)", "Симметричные деревья (Oblivious Trees)\ndepth=6–7 • l2_leaf_reg=12.0\nЕдиный предикат на уровень глубины →\nмощная регуляризация против шума", fc="#ECFEFF", ec="#0E7490", title_color="#155E75", fs_b=7.6)
    draw_box(ax, 0.23, 0.06, 0.27, 0.20, "Ветвь 4: PyTorch Tabular ResNet", "Imputer(median) + StandardScaler (Train)\nE(s_i)∈R^16 → Linear(327→256)\n2×[LayerNorm→GELU→Lin→Drop→Lin + Skip]\nHuberLoss(δ=2) / BCE / CrossEntropy\nAdamW (wd=5e-4) + OneCycleLR (352 193 вес.)\n№1 среди одиночных моделей (1.334°C!)", fc="#FAF5FF", ec="#7C3AED", title_color="#5B21B6", fs_b=7.4)

    for ym in (0.805, 0.595, 0.385, 0.16):
        arrow(ax, 0.18, 0.52, 0.23, ym)

    # SLSQP Fusion
    draw_box(ax, 0.55, 0.42, 0.20, 0.30, "SLSQP Convex\nHybrid Fusion", "Обучение весов строго\nна Val_Calib (2024):\n\nmin_w MAE(y, Σ w_k ŷ_k)\n  + 0.01·Σ(w_k − 1/K)²\n  s.t. Σ w_k = 1, w_k ≥ 0\n\nСинергия ошибок:\nr(GBDT, ResNet) ≈ 0.85\n→ MAE 1.334 → 1.286°C!", fc="#FEFCE8", ec="#B45309", title_color="#92400E", fs_b=7.5)

    for ym in (0.805, 0.595, 0.385, 0.16):
        arrow(ax, 0.50, ym, 0.55, 0.57)

    # MoE + Calibration
    draw_box(ax, 0.55, 0.10, 0.20, 0.26, "5 Regional MoE\n+ Пороги τ*", "Для макрорегиона r ∈ {1..5}:\nŷ_MoE = w_g·ŷ_glob\n + w_l·ŷ_reg(r)\n + w_res·(ŷ_glob + Δ_r)\n\nКлассификация:\np_MoE = α_r·p_g + (1−α_r)·p_r\nτ_r* = argmax F1(Val24, r)", fc="#F0FDFA", ec="#0F766E", title_color="#134E4A", fs_b=7.4)

    arrow(ax, 0.65, 0.42, 0.65, 0.36)

    # 24 Output Heads
    draw_box(ax, 0.79, 0.60, 0.19, 0.29, "10 Непрерывных\nвеличин (Регрессия)", "• Tavg +24ч (1.286°C)\n• Tavg +48ч (2.100°C)\n• Tavg +72ч (2.735°C)\n• Tmin +24ч (1.659°C)\n• Tmax +24ч (1.844°C)\n• Ветер (0.884 м/с)\n• Давление (2.07 гПа)\n• Влажность (7.68%)\n• Точка росы (2.27°C)\n• Осадки (0.94 мм)", fc="#EFF6FF", ec="#1D3557", title_color="#1D3557", fs_b=7.5)
    draw_box(ax, 0.79, 0.35, 0.19, 0.21, "2 Мультиклассовых\nголовы (Softmax)", "• 4 фазы осадков:\n  Сухо / Дождь /\n  Мокрый снег / Снег\n  (3 влажн.: 91.17%)\n• 3 состояния неба:\n  Ясно / Обл. / Непог.", fc="#ECFEFF", ec="#0E7490", title_color="#155E75", fs_b=7.5)
    draw_box(ax, 0.79, 0.06, 0.19, 0.25, "12 Бинарных рисков\n(ECE 0.14–0.70%)", "• Заморозки (AUC 0.996)\n• Осадки ≥0.1 (0.854)\n• Ливень ≥5мм (0.867)\n• Ветер ≥10/≥15 м/с\n• Жара ≥30/≥35°C\n• Мороз ≤−20/−25°C\n• Туман (AUC 0.914)\n• Гололёд (AUC 0.927)\n• Метель (AUC 0.956)", fc="#FEF2F2", ec="#DC2626", title_color="#991B1B", fs_b=7.4)

    arrow(ax, 0.75, 0.62, 0.79, 0.74)
    arrow(ax, 0.75, 0.50, 0.79, 0.45)
    arrow(ax, 0.75, 0.23, 0.79, 0.19)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "00b_model_ensemble_and_moe_math_architecture.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    build_diagram_a()
    build_diagram_b()
    print("Generated 00a and 00b architecture diagrams.")
