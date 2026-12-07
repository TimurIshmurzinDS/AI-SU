"""Appends Section 12 (4-Class Precipitation Phase + Full 24-Component Weather Spectrum)
to output/weather-all-kazakhstan-20261123/all_kazakhstan_weather_models_and_eda.ipynb
and syncs it to C:/Users/Timur/Desktop/Code/Learning/.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
import shutil
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ALL_KZ_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
NB_PATH = ALL_KZ_DIR / "all_kazakhstan_weather_models_and_eda.ipynb"
LEARNING_DIR = Path(r"C:\Users\Timur\Desktop\Code\Learning")


def img_output_cell(img_path: Path, title_md: str) -> dict:
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    return {
        "cell_type": "code",
        "execution_count": 99,
        "metadata": {},
        "outputs": [
            {
                "data": {"image/png": b64, "text/plain": [f"<Figure: {img_path.name}>"]},
                "metadata": {},
                "output_type": "display_data",
            }
        ],
        "source": [
            f"# {title_md}\n",
            f"from IPython.display import Image, display\n",
            f"display(Image(filename='figures/{img_path.name}'))\n",
        ],
    }


def main() -> None:
    nb = json.loads(NB_PATH.read_text(encoding="utf-8"))
    # Remove any previous Section 12 cells if re-running
    nb["cells"] = [
        c for c in nb["cells"]
        if not any("12. Полный спектр погоды Казахстана" in ln or "16_precip_phase_4class_rain_sleet_snow.png" in ln or "17_full_weather_spectrum_kazakhstan.png" in ln for ln in c.get("source", []))
    ]

    phase_df = pd.read_csv(ALL_KZ_DIR / "all_kz_precip_phase_4class_metrics_2025_2026.csv")
    phase_sum = json.loads((ALL_KZ_DIR / "all_kz_precip_phase_4class_summary_2025_2026.json").read_text(encoding="utf-8"))
    spec_reg = pd.read_csv(ALL_KZ_DIR / "all_kz_full_spectrum_regression_2025_2026.csv")
    spec_haz = pd.read_csv(ALL_KZ_DIR / "all_kz_full_spectrum_hazards_2025_2026.csv")
    sky_df = pd.read_csv(ALL_KZ_DIR / "all_kz_sky_state_3class_2025_2026.csv")

    lines = [
        "---\n",
        "## 12. Полный спектр погоды Казахстана (24 прогноза): Фаза осадков (`Дождь / Мокрый снег / Снег`), Ветер, Давление, Влажность, Облачность и Опасные явления\n",
        "\n",
        "Поверх базовых температурных и осадочных моделей `v4.0 ULTIMATE` на тех же `311` признаках (26-точечный трансграничный радар + почасовой вечерний срез `Meteostat Hourly`) обучены и строго проверены на **Тесте 2025–2026 (`0%` утечки)** все оставшиеся физически наблюдаемые элементы погоды Казахстана:\n",
        "\n",
        "### 12.1. 4-классовая модель фазы осадков завтра (`Сухо / Дождь / Мокрый снег / Снег`, N = " + f"{phase_sum['n_test']:,}" + ")\n",
        f"- **Общая точность (4 класса, MAP):** **`{phase_sum['overall_map_accuracy_pct']:.2f}%`**, Weighted-F1 = **`{phase_sum['overall_map_weighted_f1_pct']:.2f}%`**, Macro OvR ROC-AUC = **`{phase_sum['macro_ovr_roc_auc']:.4f}`**\n",
        f"- **Различение «Дождь vs Снег» (когда идут осадки, N = {phase_sum['conditional_rain_vs_snow_n']:,}):** **`Accuracy = {phase_sum['conditional_rain_vs_snow_accuracy_pct']:.2f}%`**, **`ROC-AUC = {phase_sum['conditional_rain_vs_snow_roc_auc']:.4f}`**\n",
        f"- **Различение 3 влажных фаз (`Дождь / Мокрый снег / Снег`, N = {phase_sum['conditional_wet_3way_n']:,}):** **`Accuracy = {phase_sum['conditional_wet_3way_accuracy_pct']:.2f}%`**\n",
        "\n",
        "| Фаза осадков (`+24ч`) | N (Test) | OvR ROC-AUC | F1 (MAP) | F1 (Сбаланс.) | Precision (MAP) | Recall (MAP) | ECE |\n",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |\n",
    ]
    for r in phase_df.itertuples():
        lines.append(
            f"| **{r.class_ru}** | {r.test_support:,} | **`{r.roc_auc_ovr:.4f}`** | {r.map_f1_pct:.2f}% | **{r.bal_f1_pct:.2f}%** | {r.map_precision_pct:.2f}% | {r.map_recall_pct:.2f}% | `{r.ece:.4f}` |\n"
        )

    lines.extend([
        "\n",
        "### 12.2. Непрерывные метеовеличины (`+24ч`: Ветер, Давление, Влажность, Точка росы, Осадки мм)\n",
        "\n",
        "| Величина (`+24ч`) | N (Test) | MAE | RMSE | R² (%) | Корр. r | Инерция | Skill (%) | Допуск Hit |\n",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |\n",
    ])
    for r in spec_reg.itertuples():
        lines.append(
            f"| **{r.title_ru}** | {r.n_test:,} | **`{r.mae:.3f} {r.unit}`** | {r.rmse:.3f} | {r.r2_pct:.2f}% | {r.pearson_r:.3f} | {r.pers_mae:.3f} | **`+{r.skill_vs_pers_pct:.2f}%`** | {r.hit_rate_pct:.1f}% ({r.hit_tol}) |\n"
        )

    lines.extend([
        "\n",
        "### 12.3. Опасные и практические погодные явления (`+24ч`, Тест 2025–2026)\n",
        "\n",
        "| Явление (`+24ч`) | Полож. (Test) | Accuracy | F1-score | Precision | Recall | ROC-AUC | Brier | ECE |\n",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |\n",
    ])
    for r in spec_haz.itertuples():
        lines.append(
            f"| **{r.title_ru}** | {r.n_pos_test:,} ({r.pos_rate_pct:.2f}%) | **{r.accuracy_pct:.2f}%** | **{r.f1_pct:.2f}%** | {r.precision_pct:.1f}% | {r.recall_pct:.1f}% | **`{r.roc_auc:.4f}`** | {r.brier:.4f} | `{r.ece:.4f}` |\n"
        )

    lines.extend([
        "\n",
        "### 12.4. Состояние неба (3 класса WMO `coco`: Ясно / Облачно / Осадки или Туман)\n",
        "| Класс неба (`+24ч`) | N (Test) | Доля (%) | OvR ROC-AUC | F1-score | ECE |\n",
        "| :--- | :---: | :---: | :---: | :---: | :---: |\n",
    ])
    for r in sky_df.itertuples():
        lines.append(
            f"| **{r.class_ru}** | {r.n_support:,} | {r.share_pct:.1f}% | **`{r.roc_auc_ovr:.4f}`** | {r.f1_pct:.2f}% | `{r.ece:.4f}` |\n"
        )

    nb["cells"].append({"cell_type": "markdown", "metadata": {}, "source": lines})
    nb["cells"].append(img_output_cell(ALL_KZ_DIR / "figures/16_precip_phase_4class_rain_sleet_snow.png", "4-Class Precipitation Phase (Dry / Rain / Sleet / Snow)"))
    nb["cells"].append(img_output_cell(ALL_KZ_DIR / "figures/17_full_weather_spectrum_kazakhstan.png", "Full Weather Spectrum Suite (All 24 Meteorological Elements & Hazards)"))

    NB_PATH.write_text(json.dumps(nb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if LEARNING_DIR.exists():
        shutil.copy2(NB_PATH, LEARNING_DIR / NB_PATH.name)
    print(f"Section 12 appended to {NB_PATH.name} -> total cells: {len(nb['cells'])} ({NB_PATH.stat().st_size/1024/1024:.2f} MB)")


if __name__ == "__main__":
    main()
