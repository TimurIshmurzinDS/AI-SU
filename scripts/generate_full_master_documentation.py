"""Generates the complete Engineering Technical Design Document (TDD) for
AI-SU Hybrid Weather Fusion v4.0 ULTIMATE + 5 Regional MoE Experts + 24-Component Weather Spectrum.

Zero marketing fluff: every section provides exact data contracts, mathematical formulas,
exact counts summing to 311 features, exact SLSQP & MoE weights, Before/After L1/L2 & ECE
calibration numbers, 67 serialized model inventory, live-pipeline latency/RAM budgets,
and unvarnished NASA POWER MERRA-2 latency limitations + live substitution architecture.

Outputs:
  - output/weather-all-kazakhstan-20261123/AI-SU_Weather_ML_Full_Project_Documentation_20261123.docx & .pdf
  - output/weather-all-kazakhstan-20261123/AI-SU_Weather_Forecasting_Full_Report_20261123.docx & .pdf
  - output/weather-all-kazakhstan-20261123/AI-SU_WEATHER_ML_FULL_DOCUMENTATION_RU.md
  - Synced to docs/weather_ml/ and C:/Users/Timur/Desktop/Code/Learning/.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import time

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LEARNING_DIR = Path(r"C:\Users\Timur\Desktop\Code\Learning")
DOCS_DIR = ROOT / "docs/weather_ml"
ALL_KZ_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
BASIN_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
DOCX_OUT = ALL_KZ_DIR / "AI-SU_Weather_ML_Full_Project_Documentation_20261123.docx"
DOCX_ALIAS = ALL_KZ_DIR / "AI-SU_Weather_Forecasting_Full_Report_20261123.docx"
MD_OUT = ALL_KZ_DIR / "AI-SU_WEATHER_ML_FULL_DOCUMENTATION_RU.md"

NAVY = RGBColor(0x1D, 0x35, 0x57)
TEAL = RGBColor(0x0F, 0x76, 0x6E)
CRIMSON = RGBColor(0xB9, 0x1C, 0x1C)
DARK_TEXT = RGBColor(0x11, 0x18, 0x27)
MUTED = RGBColor(0x4B, 0x55, 0x63)


def set_cell_bg(cell, hex_color: str) -> None:
    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>'))


def set_cell_margins(cell, top=48, bottom=48, left=75, right=75) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def add_footer(section) -> None:
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p.add_run("AI-SU Hybrid Weather Fusion v4.0 ULTIMATE — Technical Design Document (TDD)   |   Стр. ")
    r.font.name = "Calibri"; r.font.size = Pt(8.3); r.font.color.rgb = MUTED
    p._p.append(parse_xml(r'<w:fldSimple %s w:instr="PAGE"/>' % nsdecls("w")))


def h1(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(13); p.paragraph_format.space_after = Pt(4); p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.font.name = "Calibri"; r.font.size = Pt(14.5); r.bold = True; r.font.color.rgb = NAVY
    p._p.get_or_add_pPr().append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="10" w:space="3" w:color="0F766E"/></w:pBdr>'))


def h2(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(9); p.paragraph_format.space_after = Pt(3); p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.font.name = "Calibri"; r.font.size = Pt(11.8); r.bold = True; r.font.color.rgb = TEAL


def body(doc: Document, text: str, bold_prefix: str = "", space_after: float = 3.5) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after); p.paragraph_format.line_spacing = 1.13
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.font.name = "Calibri"; rb.font.size = Pt(9.8); rb.bold = True; rb.font.color.rgb = NAVY
    r = p.add_run(text)
    r.font.name = "Calibri"; r.font.size = Pt(9.8); r.font.color.rgb = DARK_TEXT


def bullet(doc: Document, bold_prefix: str, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(2.0); p.paragraph_format.line_spacing = 1.11
    rb = p.add_run(bold_prefix)
    rb.font.name = "Calibri"; rb.font.size = Pt(9.4); rb.bold = True; rb.font.color.rgb = NAVY
    r = p.add_run(text)
    r.font.name = "Calibri"; r.font.size = Pt(9.4); r.font.color.rgb = DARK_TEXT


def code_box(doc: Document, title: str, code_text: str, bg: str = "F8FAFC", border: str = "1D3557") -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    set_cell_bg(cell, bg)
    set_cell_margins(cell, top=70, bottom=70, left=110, right=110)
    cell._tc.get_or_add_tcPr().append(
        parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'<w:left w:val="single" w:sz="20" w:space="0" w:color="{border}"/>'
            f'<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            f'<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            f'</w:tcBorders>'
        )
    )
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2); p.paragraph_format.line_spacing = 1.12
    rt = p.add_run(title + "\n")
    rt.font.name = "Calibri"; rt.font.size = Pt(9.6); rt.bold = True; rt.font.color.rgb = NAVY
    rc = p.add_run(code_text)
    rc.font.name = "Consolas"; rc.font.size = Pt(8.1); rc.font.color.rgb = DARK_TEXT
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(3)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], font_size: float = 7.6, left_cols: set[int] | None = None) -> None:
    left_cols = left_cols if left_cols is not None else {0}
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = True
    tbl._tbl.tblPr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="6" w:space="0" w:color="1D3557"/>'
            '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="1D3557"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
            '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
            '</w:tblBorders>'
        )
    )
    for j, h_text in enumerate(headers):
        cell = tbl.rows[0].cells[j]
        set_cell_bg(cell, "1D3557")
        set_cell_margins(cell, top=55, bottom=55, left=60, right=60)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j in left_cols else WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(str(h_text))
        r.font.name = "Calibri"; r.font.size = Pt(font_size); r.bold = True; r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for i, rvals in enumerate(rows):
        bg = "F8FAFC" if i % 2 == 1 else "FFFFFF"
        for j, val in enumerate(rvals):
            cell = tbl.rows[i + 1].cells[j]
            set_cell_bg(cell, bg)
            set_cell_margins(cell, top=36, bottom=36, left=60, right=60)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j in left_cols else WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(str(val))
            r.font.name = "Calibri"; r.font.size = Pt(font_size)
            if j == 0 and any(k in str(val) for k in ("ИТОГО", "Fusion", "MoE", "v4.0", "13_Hybrid")):
                r.bold = True; r.font.color.rgb = NAVY
            else:
                r.font.color.rgb = DARK_TEXT
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(3.5)


def add_fig(doc: Document, img_path: Path, caption: str, width_in: float = 6.6) -> bool:
    if not img_path.is_file():
        return False
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(3); p.paragraph_format.space_after = Pt(1.5); p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(img_path), width=Inches(width_in))
    pc = doc.add_paragraph()
    pc.alignment = WD_ALIGN_PARAGRAPH.CENTER; pc.paragraph_format.space_after = Pt(6)
    rc = pc.add_run(caption)
    rc.font.name = "Calibri"; rc.font.size = Pt(8.3); rc.italic = True; rc.font.color.rgb = MUTED
    return True


def classify_311_features(feats: list[str]) -> list[tuple[str, list[str], str, str]]:
    """Partitions ALL 311 exact features into mutually exclusive subgroups whose sum MUST equal 311."""
    groups: list[tuple[str, list[str], str, str]] = [
        ("1. География, рельеф и идентификатор станции", [], "latitude, longitude, elevation_m, in_balkhash_alakol_basin, station_code_int", "Постоянные координаты станции, высота над уровнем моря (м), флаг бассейна и целочисленный индекс s_i ∈ {0..138} для nn.Embedding(141, 16)."),
        ("2. Календарь и циклические гармоники", [], "year, month, doy, sin/cos(2π·doy/365.25), sin/cos(4π·doy/365.25)", "Первая и вторая Фурье-гармоники дня года (устраняют разрыв 31 дек ↔ 1 янв) + тренд потепления year."),
        ("3. Базовые суточные наблюдения дня t и климатология", [], "tavg, tmin, tmax, prcp, snow, wdir, wspd, wpgt, pres, diurnal_range_t, clim_*_m, anom_*_vs_clim, wmax_unified_t", "Текущие измерения дня t, суточная амплитуда (tmax−tmin), месячная норма станции (fit на Train) и аномалия x_t − clim_m, объединённый порыв wpgt.fillna(ev_wspd_max_h_t)."),
        ("4. Временные лаги, разности и скользящие окна (t−1..t−14)", [], "*_lag_{1,2,3,7}d, *_diff_{1,2,3}d, *_roll_{3,7,14}d_{mean,std,min,sum}", "Строго календарные сдвиги (проверка date[t]−date[t−k]==k внутри станции): тепловая инерция, барическая тенденция за 24/72ч, накопленные осадки за 3 и 7 дней."),
        ("5. Пространственная адвекция по сети РК (Daily Upwind KNN)", [], "kz_knn4_local_tavg_t, kz_upwind_nw4_*, kz_upwind_sw3_*, kz_advect_*", "4 ближайшие станции с СЗ (lon2 < lon1−0.6°, 80–950 км) и 3 с ЮЗ, приведённые к уровню моря T_sl = T + 0.0065·h и пересчитанные на высоту целевой станции."),
        ("6. Вечерний синоптический срез (UTC 0..18 = 05..23ч дня t)", [], "ev_{temp,dwpt,dew_dep,rhum,pres,wspd,wu,wv,coco}_{late,eve,noon,morn}, ev_cooling_*, ev_dp_*, ev_cloudy/wet_*", "Унифицированная схема из Meteostat Hourly (95 ст., hour<=18 UTC) и Казгидромет SYNOP 3ч (42 ст., сроки 06/15/18/21ч): температура/точка росы/RH/давление к 23:00, dp6h/dp12h, ветровой вектор (u,v), код WMO coco."),
        ("7. Вечерняя пространственная адвекция (Evening Upwind NW-4)", [], "kz_ev_upwind_nw4_{temp_late,dp_noon_late,rhum_late,wet_frac}, kz_ev_advect_temp_late_diff", "Перенос вечерней температуры (с поправкой 0.0065°C/м), падения давления с полудня до вечера, вечерней влажности и доли влажных часов с наветренных СЗ-станций РК."),
        ("8. Внешнее кольцо КЗ/Сибирь/ЦА — NASA POWER (9 ключевых точек + 9 макроиндексов)", [], "upw_{astana,karaganda,shymkent,tashkent,semey,omsk,novosibirsk,aktobe,bishkek}_{t2m,min,max,prectotcorr,ws10m_max,ps,rh2m,dt24,dp24} + macro_*", "Синхронные метеополя дня t и суточные градиенты ΔT24h, ΔP24h на 9 опорных узлах вокруг Казахстана/Сибири/ЦА + 9 сводных макроградиентов (СЗ−СВ, ЮЗ−СЗ, макс. осадки/ветер)."),
        ("9. Северо-Западный трансграничный радар Урал/Поволжье (10 точек + 10 макроиндексов)", [], "rad_{samara,saratov,astrakhan,makhachkala,orenburg,ufa,chelyabinsk,yekaterinburg,kurgan,tyumen}_* + radar_{ural,volga,caspian}_* (90+10)", "10 внешних точек западнее и севернее границы РК (день t, 90 фич) + 10 сводных макроиндексов Урала/Поволжья/Каспия: ранний перехват циклонов и арктических вторжений за 24–48 ч до границы РК."),
    ]
    used: set[str] = set()
    for f in feats:
        if f in {"latitude", "longitude", "elevation_m", "in_balkhash_alakol_basin", "station_code_int"}:
            groups[0][1].append(f)
        elif f in {"year", "month", "doy", "sin_doy", "cos_doy", "sin_2doy", "cos_2doy"}:
            groups[1][1].append(f)
        elif f.startswith("rad_") or f.startswith("radar_"):
            groups[8][1].append(f)
        elif f.startswith("upw_") or f.startswith("macro_"):
            groups[7][1].append(f)
        elif f.startswith("kz_ev_"):
            groups[6][1].append(f)
        elif f.startswith("ev_"):
            groups[5][1].append(f)
        elif f.startswith("kz_"):
            groups[4][1].append(f)
        elif any(k in f for k in ("_lag_", "_diff_", "_roll_")):
            groups[3][1].append(f)
        else:
            groups[2][1].append(f)
        used.add(f)

    total = sum(len(g[1]) for g in groups)
    assert total == len(feats) == 311, f"Feature sum mismatch: {total} vs {len(feats)}"
    return groups


def main() -> None:
    t0 = time.perf_counter()
    doc = Document()
    for sec in doc.sections:
        sec.page_width = Cm(21.0); sec.page_height = Cm(29.7)
        sec.top_margin = Cm(1.55); sec.bottom_margin = Cm(1.55)
        sec.left_margin = Cm(1.55); sec.right_margin = Cm(1.55)
        add_footer(sec)

    # Load ALL dynamic verified artifacts
    schema = json.loads((ALL_KZ_DIR / "models/all_kz_feature_schema.json").read_text(encoding="utf-8"))
    feats: list[str] = schema["feature_cols"]
    feat_groups = classify_311_features(feats)
    audit = json.loads((ALL_KZ_DIR / "engineering_audit_metadata_v4.json").read_text(encoding="utf-8"))
    reg_allkz = pd.read_csv(ALL_KZ_DIR / "all_kz_regression_metrics_2025_2026.csv")
    clf_allkz = pd.read_csv(ALL_KZ_DIR / "all_kz_classification_metrics_2025_2026.csv")
    per_reg = pd.read_csv(ALL_KZ_DIR / "all_kz_per_region_metrics_2025_2026.csv")
    by_month = pd.read_csv(ALL_KZ_DIR / "all_kz_granular_by_month_2025_2026.csv")
    by_elev = pd.read_csv(ALL_KZ_DIR / "all_kz_granular_by_elevation_belt_2025_2026.csv")
    per_st = pd.read_csv(ALL_KZ_DIR / "all_kz_per_station_metrics_2025_2026.csv")
    moe_temp = pd.read_csv(ALL_KZ_DIR / "moe_regional_temperature_comparison_2025_2026.csv")
    moe_clf = pd.read_csv(ALL_KZ_DIR / "moe_regional_classification_comparison_2025_2026.csv")
    phase_df = pd.read_csv(ALL_KZ_DIR / "all_kz_precip_phase_4class_metrics_2025_2026.csv")
    phase_sum = json.loads((ALL_KZ_DIR / "all_kz_precip_phase_4class_summary_2025_2026.json").read_text(encoding="utf-8"))
    spec_reg = pd.read_csv(ALL_KZ_DIR / "all_kz_full_spectrum_regression_2025_2026.csv")
    spec_haz = pd.read_csv(ALL_KZ_DIR / "all_kz_full_spectrum_hazards_2025_2026.csv")
    sky_df = pd.read_csv(ALL_KZ_DIR / "all_kz_sky_state_3class_2025_2026.csv")
    ablation = pd.read_csv(BASIN_DIR / "l1_l2_regularization_and_calibration_ablation.csv")
    audit_frost = pd.read_csv(BASIN_DIR / "audit_frost_stress_test_and_disjoint_ece.csv")
    multi_reg = pd.read_csv(BASIN_DIR / "multi_model_regression_benchmark_2025_2026.csv")
    synop_df = pd.read_csv(BASIN_DIR / "hourly_1h_to_168h_multi_horizon_benchmark.csv")
    synop_true = synop_df[synop_df["horizon_hours"] >= 3].copy()

    fus_reg = reg_allkz[reg_allkz["model"] == "AI_SU_AllKZ_Fusion"].set_index("task_id")
    fw = audit["fusion_weights_val24"]
    cov = audit["feature_coverage_pct"]
    sp = audit["splits"]

    def get_clf(tid: str, sl: str = "All_KZ_Full_Test"):
        return clf_allkz[(clf_allkz["task_id"] == tid) & (clf_allkz["slice"] == sl)].iloc[0]

    r_frost = get_clf("frost_0c_24h", "All_KZ_Full_Test")
    r_frost_hb = get_clf("frost_0c_24h", "All_KZ_Hard_Boundary_-5_to_+5C")
    r_precip = get_clf("precip_01mm_24h")
    r_heavy = get_clf("heavy_precip_5mm_24h")
    r_wind = get_clf("strong_wind_10ms_24h")

    fig_count = 0
    tbl_count = 0

    # =========================================================================
    # TITLE BLOCK — TECHNICAL DESIGN DOCUMENT (TDD)
    # =========================================================================
    p0 = doc.add_paragraph(); p0.paragraph_format.space_before = Pt(6); p0.paragraph_format.space_after = Pt(2)
    r0 = p0.add_run("TECHNICAL DESIGN DOCUMENT (TDD)  •  AI-SU WEATHER FORECASTING ML/DL ENGINE")
    r0.font.name = "Calibri"; r0.font.size = Pt(10); r0.bold = True; r0.font.color.rgb = TEAL

    pt = doc.add_paragraph(); pt.paragraph_format.space_after = Pt(4)
    rt = pt.add_run("AI-SU Hybrid Weather Fusion v4.0 ULTIMATE:\nПолная инженерно-математическая спецификация пайплайна, данных, 311 признаков, 24 моделей и промышленного контура")
    rt.font.name = "Calibri"; rt.font.size = Pt(18.5); rt.bold = True; rt.font.color.rgb = NAVY

    code_box(
        doc,
        "Паспорт документа (Воспроизводимость и контракты):",
        f"Версия системы : ai_su_fusion_v4 (4.0-ultimate) | Дата фиксации: 2026-11-23\n"
        f"Охват          : 139 метеостанций РК (42 Казгидромет + 97 Meteostat WMO) | 1 046 925 суточных строк (2000–2026)\n"
        f"Матрица X_t    : 311 числовых признаков (сумма 9 подгрупп = 311) | 24 целевых головы | 67 файлов весов ({audit['total_models_size_mb']} МБ)\n"
        f"Сплиты (0% утеч): Train (2000–22)={sp['train_rows']:,} | Val_ES (2023)={sp['val_es_rows']:,} | Val_Calib (2024)={sp['val_calib_rows']:,} | Test (2025–26)={sp['test_rows']:,}\n"
        f"Ключевые метрики: Tavg+24ч MAE={fus_reg.loc['tavg_24h','all_kz_mae']:.3f}°C РК / {fus_reg.loc['tavg_24h','basin_only_mae']:.3f}°C Бассейн | Осадки AUC=0.8541 | 3 влажн. фазы=91.17% (Дождь/Снег 99.46%, см. разд. 6.3)\n"
        f"Стенд и код    : Ryzen 7 9700X (<=8 thr) + RTX 5070 12GB | Инференс: ~8.8s cold / <0.25s warm CPU | Pytest: 17/17 PASS\n"
        f"Keywords       : XGBoost CUDA, LightGBM, CatBoost GPU, PyTorch ResNet (352,193 params), SLSQP, Hierarchical MoE, L1/L2, ECE, Zero Leakage, COG, DWH, AI-SU",
        bg="F0F9F8", border="0F766E",
    )

    # =========================================================================
    # SECTION 1: BUSINESS & PHYSICAL VALUE — WEATHER -> HYDROLOGY -> HYDROPOWER
    # =========================================================================
    h1(doc, "1. Конечная цель: связь «Погода → Водные ресурсы → Гидроэнергетический потенциал»")
    body(
        doc,
        "Конечная цель данного исследования в платформе AI-SU — НЕ «прогноз погоды ради прогноза погоды», а построение точного "
        "экзогенного метеорологического драйвера (Стадия 1), на основе которого рассчитывается и прогнозируется фактор влияния погоды "
        "на водные ресурсы и гидроэнергетику Казахстана: повышение или снижение уровня воды H (см), расхода рек Q (м³/с), притока "
        "в водохранилища V (млн м³) и, как следствие, РОСТ или СНИЖЕНИЕ гидроэнергетического потенциала и выработки ГЭС (P_ГЭС, МВт·ч)."
    )
    code_box(
        doc,
        "Физико-математическая цепочка AI-SU (как 24 метеопрогноза переводятся в рост / падение гидроэнергопотенциала):",
        "СТАДИЯ 1 (наша ML/DL-система v4.0):  X_t ∈ R^311  ──▶  24 прогноза (Tavg/min/max, Prcp_mm, Фаза Дождь/Снег, RH, Td, Wspd, Pres, Sky, Риски)\n"
        "                                                                │\n"
        "СТАДИЯ 2 (Гидрологический баланс водосбора — рост ↑ или падение ↓ уровня H и расхода Q):\n"
        "   • Талый сток в горах (Degree-Day Snowmelt):  M_melt = k_m · max(Tavg − T_0, 0)         [Tavg > 0°C → ↑ Q, ↑ H]\n"
        "   • Мгновенный дождевой сток (лаг 1–3 сут):    R_rain = c_r · prcp_mm · P(Дождь)         [Дождь/Ливень → ↑↑ резкий рост Q, H]\n"
        "   • Накопление снежного запаса (SWE):          ΔSWE   = +prcp_mm · P(Снег)               [Снег → отложенный ↑ весенний потенциал]\n"
        "   • Потери на испарение с водохранилищ:        E_evap ∝ (e_s(T) − e_a(Td)) · f(Wspd)     [Жара + сухой RH + ветер → ↓ H, ↓ V]\n"
        "   • Ледостав / шуга на гидропостах:            Tmin ≤ −15..−25°C                         [↓ пропускная способность, зажоры]\n"
        "                                                                ▼\n"
        "СТАДИЯ 3 (Гидроэнергетический потенциал и выработка ГЭС — Капшагай, Мойнак, малые ГЭС):\n"
        "   P_ГЭС(t+k) = η · ρ · g · Q(t+k) · H_напор(t+k)    (η ≈ 0.85–0.92, ρ = 1000 кг/м³, g = 9.81 м/с²)\n"
        "   → При прогнозе роста притока (ΔQ > 0, ΔH > 0): ГЭС планирует ↑ увеличение генерации и предпаводковую сработку без холостых сбросов.\n"
        "   → При прогнозе снижения притока (ΔQ < 0, ΔE_evap ↑): ГЭС переходит в режим сбережения воды и сохранения напора H_напор.",
        bg="F0F9F8", border="0F766E",
    )

    h2(doc, "1.1. Почему построена собственная ML/DL-система вместо внешнего Weather API")
    bullet(doc, "1. Орографическая точность в горных зонах формирования стока (344–3 017 м): ", "Более 80% стока рек Или, Каратал, Аксу, Лепсы и Чарын формируется в высокогорье Заилийского и Джунгарского Алатау. Глобальные 25-км NWP-сетки сглаживают горный рельеф и дают ошибку 3–6 °C (а значит, неверно определяют границу снеготаяния 0 °C и фазу дождь/снег!). Наша система обучена на 26-летних рядах 42 станций Казгидромета + 97 WMO-станциях РК и даёт MAE = 1.130 °C в бассейне (1.286 °C по всему РК).")
    bullet(doc, "2. Суверенность и отсутствие лимитов API: ", "Публичные API (например, Open-Meteo) блокируются по HTTP 429 при массовых расчётах по 139 точкам. Собственный движок AI-SU (336.49 МБ на диске) работает автономно в контуре заказчика, пересчитывая все 139 станций × 24 параметра на CPU за <0.25 с.")
    bullet(doc, "3. Честные вероятности (ECE < 1%) для расчёта гидрорисков: ", "Откалиброванные вероятности P(Дождь), P(Снег), P(Ливень ≥5 мм), P(Заморозки) и P(Жара ≥30–35 °C) напрямую подаются в регрессионные/гидрологические модели AI-SU для оценки вероятного диапазона ΔQ, ΔH и ΔP_ГЭС.")
    bullet(doc, "4. Готовый фундамент для MOS v5.0: ", "При появлении оперативного доступа к 3D-полям ECMWF IFS / WRF Казгидромета они подключаются поверх готовых 311 фич без переделки архитектуры.")

    h2(doc, "1.2. Матрица влияния 24 метеопрогнозов на водные ресурсы и гидроэнергопотенциал (↑ рост / ↓ снижение)")
    biz_rows = [
        ["1. tavg_24h (°C)", "Интенсивность снеготаяния M = k_m·max(Tavg,0) в горном поясе", "Tavg > 0°C: ↑ рост притока Q и выработки ГЭС; похолодание < 0°C: ↓ спад талого стока", "Ошибка ±2 °C в горах даёт ±20–30% ошибки суточного талого притока в реки бассейна"],
        ["2. tavg_48h (°C)", "Формирование 2-суточной волны таяния (лаг добегания воды до Капшагая/Мойнака)", "Устойчивое потепление +48ч: ↑ прогнозируемый рост уровня H и потенциала ГЭС", "Позднее выявление волны тепла → нехватка свободной ёмкости водохранилища"],
        ["3. tavg_72h (°C)", "3-суточный тренд прогрева/выхолаживания водосбора", "Заблаговременный сигнал ↑ роста или ↓ падения притока для плана сработки ГЭС", "Пропуск 3-суточной волны паводка → вынужденный холостой сброс мимо турбин"],
        ["4. tmin_24h (°C)", "Ночное промерзание снежника и ночная пауза в таянии ледников", "Tmin > 0°C ночью: круглосуточное таяние (↑↑ скачок Q); Tmin < 0°C: ↓ торможение стока", "Переоценка ночного таяния при отрицательных Tmin искажает прогноз пика паводка"],
        ["5. tmax_24h (°C)", "Дневной пик таяния ледников + термический драйвер испарения с водохранилищ", "В горах: ↑ дневной пик Q; на равнине (Балхаш/Капшагай): ↑ испарение → ↓ уровень H", "Недооценка дневного пика испарения искажает водный баланс оз. Балхаш"],
        ["6. prcp_mm_24h (мм)", "Прямой вход жидкой влаги в водосбор (мм × площадь водосбора → млн м³)", "↑ Прямой рост объёма стока V, уровня H и выработки ГЭС (при дождевой фазе)", "Ошибка количественных осадков → промах в расчёте дождевого паводка"],
        ["7. phase4 (Сухо/Дождь/Мокрый снег/Снег)", "Критическое разделение: мгновенный жидкий сток vs консервация в снежном покрове (SWE)", "Дождь: ↑↑ быстрый рост Q и P_ГЭС (1–3 сут); Снег: 0 сегодня, но ↑ будущий весенний потенциал; Сухо: ↓ истощение стока", "Принять дождь за снег (или наоборот) = 100% ошибка в сроке прихода воды на ГЭС"],
        ["8. precip_01mm_24h", "Вероятность увлажнения почвы (предварительное насыщение водосбора)", "Высокая P(≥0.1 мм) повышает коэффициент стока c_r → ↑ усиление отклика Q на следующий дождь", "На сухой почве сток впитывается, на влажной — сразу идёт в русло"],
        ["9. heavy_precip_5mm", "Ливневый паводок и селевая опасность в предгорьях Заилийского Алатау", "↑↑ Экстремальный рост уровня H и расхода Q; риск превышения пропускной способности ГТС", "Пропуск ливня ≥5–15 мм — угроза паводка, селя и аварийных сбросов на ГЭС"],
        ["10. rhum_24h (%)", "Контроль испаряемости (дефицит влажности воздуха над зеркалом воды)", "Низкая RH (<30%): ↑↑ интенсивное испарение → ↓ падение уровня H и напора H_напор", "Занижение испарения на аридном Балхаше искажает прогноз уровня водохранилищ"],
        ["11. dwpt_24h (°C)", "Парциальное давление пара e_a(Td) в уравнении испарения Пенмана–Монтейта", "Большой дефицит (T − Td): ↑ потери воды → ↓ потенциал; малый (T − Td < 2°C): ↓ испарение, туман", "Без точки росы невозможно точно рассчитать VPD и суточные потери воды"],
        ["12. wspd_24h (м/с)", "Турбулентный перенос влаги с поверхности воды + генерация сопряжённых ВЭС (P~v³)", "Сильный сухой ветер над водохранилищем: ↑ испарение и сгонно-нагонные колебания H (↓ напор) + ↑ выработка ВЭС", "Усиление ветра ускоряет испарение и меняет баланс ГЭС/ВЭС в единой энергосистеме"],
        ["13. pres_24h (гПа)", "Индикатор прохождения циклонов/антициклонов (Skill +49.54%!)", "Падение давления (циклон): предвестник осадков → ↑ будущий рост Q; антициклон → ↓ сухой спад", "Ранний синоптический маркер смены водного режима за 24–48 ч"],
        ["14. sky_state_3c", "Приход солнечной радиации (радиационное таяние ледников + испарение + СЭС)", "Ясно: ↑ радиационное таяние ледников и ↑ испарение + ↑ СЭС; Пасмурно: ↓ радиация", "Уточняет баланс радиационного таяния и замещения генерации ГЭС ↔ СЭС"],
        ["15. frost_0c_24h", "Переход температуры через 0 °C (включение/выключение снеготаяния и ледообразования)", "P(Frost) ↑: резкое ↓ падение талого стока Q; осенью — старт ледовых явлений на реках", "Ключевой бинарный переключатель (0°C) режима горных рек"],
        ["16–17. heat_30c / 35c", "Экстремальные волны жары и засухи (аномальное испарение + таяние высокогорных ледников)", "В равнинах: ↑↑ потери воды → ↓ уровень H водохранилищ; в высокогорье: ↑↑ ледниковый сток + пик спроса на ГЭС", "Определяет риск маловодья и пиковую потребность в маневренной мощности ГЭС"],
        ["18–19. cold_m20 / m25", "Сильные морозы, промерзание малых рек, шуга и зажоры льда", "↓ Резкое снижение зимней водности Q, риск забивки водозаборов шугой и падения выработки ГЭС", "Аварийная остановка турбин из-за шуги + максимальный зимний спрос в энергосети"],
        ["20. icing_wet_24h", "Переход через 0 °C с осадками (ледяная корка на почве/снежнике и обледенение ЛЭП ГЭС)", "Образование ледяной корки повышает последующий коэффициент стока (↑ паводковый риск) + риск ЛЭП", "Увеличение поверхностного стока при таянии + угроза отключения выдачи мощности ГЭС"],
        ["21. blizzard_24h", "Метель и ветровой перенос снега (перераспределение снегозапасов в бассейне)", "Локальное ↑ накопление снега в балках и ущельях (весенние очаги талого стока) + штормовой риск", "Неравномерность снегозапаса меняет форму весеннего гидрографа"],
        ["22–24. strong_wind_10ms / gale_15ms / fog_24h", "Сгонно-нагонные явления на Балхаше/Капшагае, штормовая защита ГТС/ВЭС и туман", "Шторм ≥15 м/с: волнение и нагон уровня у плотин; туман: нулевое испарение (RH≈100%)", "Эксплуатационная безопасность гидротехнических сооружений и подстанций"],
    ]
    add_table(doc, ["Метеотаргет (24 выхода)", "Физический механизм влияния на воду", "Эффект на гидрологию (H, Q, V) и гидроэнергопотенциал (↑ / ↓)", "Цена ошибки для AI-SU"], biz_rows, font_size=6.9, left_cols={0, 1, 2, 3})
    tbl_count += 1

    # =========================================================================
    # SECTION 2: COMPLETE END-TO-END PIPELINE
    # =========================================================================
    h1(doc, "2. Полный End-to-End пайплайн: от сырых архивов до ответа Decision Agent")
    if add_fig(doc, ALL_KZ_DIR / "figures/00a_architecture_end_to_end_pipeline.png", "Рис. 1. Сквозная инженерная архитектура и потоки данных AI-SU Hybrid Weather Fusion v4.0 ULTIMATE.", width_in=6.7): fig_count += 1

    pipe_rows = [
        ["1. Сбор Казгидромет (Daily + SYNOP 3ч)", "output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/\nscripts/build_weather_xgboost_dataset.py", "Сырые архивы 42 ст. Казгидромета: 393 008 сут. + 3 140 992 сроков SYNOP (PyArrow struct)", "Проекция col.field('numeric_value') в C++ PyArrow; фильтр ВМО T∈[-58,50], RH∈[1,100], P∈[650,1080], W∈[0,50]; маппинг сроков 06/15/18/21ч", "Очищенный датасет бассейна (42 ст., 393 008 сут.) + _kazhydromet_42_basin_ev.parquet"],
        ["2. Сбор Meteostat Daily + дедупликация", "scripts/build_and_train_all_kazakhstan_weather_model.py", "Каталог WMO станций РК (111 активных станций bulk.meteostat.net/v2/daily/*.csv.gz)", "Удалены 14 станций ближе <15 км к 42 ст. Казгидромета (приоритет у Казгидромета); перевод wspd км/ч→м/с; очистка 4 битых кодов областей (QS/PA/AS/AM→14 обл.)", "97 уникальных ст. Meteostat + 42 Казгидромет = 139 станций, 1 046 925 суточных строк"],
        ["3. Сбор Meteostat Hourly (вечерний срез)", "scripts/build_and_train_all_kz_v4_ultimate.py (_fetch_and_agg_meteostat_hourly)", "97 станций bulk.meteostat.net/v2/hourly/{id}.csv.gz (13 колонок, 2000–2026, ~8 потоков)", "Отброшены 2 станции с <500 строк (осталось 95); строгий фильтр UTC hour <= 18 (05:00–23:00 местного дня t, 0% утечки); расчёт T/Td/RH/P/coco и dp6h/dp12h", "meteostat_hourly_agg_cache/MS_*.parquet (95 ст.) + сшивка с 42 ст. Казгидромета в единую схему ev_*"],
        ["4. Сбор 26-точ. радара NASA POWER", "scripts/train_upwind_kz_ring_nasa_power.py\nscripts/upgrade_all_kz_transboundary_radar_v3.py", "NASA POWER API (MERRA-2, daily/point, 2000-01-01..2026-09-30, 7 параметров × 26 точек)", "Замена заглушек ≤-900 на NaN; расчёт суточных перепадов dt24, dp24 и 19 макроградиентов (9 в кольце + 10 в СЗ-радаре); сшивка по date (строго день t)", "nasa_power_upwind_kz_ring_16points_2000_2026.parquet + nasa_power_nw_ural_volga_radar_10pts_2000_2026.parquet"],
        ["5. Feature Engine (311 фич) + разметка 24 таргетов", "scripts/build_and_train_all_kz_v4_ultimate.py\nscripts/train_precip_phase_4class_all_kz.py\nscripts/train_full_weather_spectrum_all_kz.py", "Объединённая таблица 1 046 925 строк × 139 станций", "Календарные лаги (проверка Δdate==k), климатология строго по Train, направленная СЗ-4/ЮЗ-3 адвекция (lapse 0.0065°C/м), разметка 24 таргетов без фиктивных нулей для prcp", "all_kz_weather_labeled_daily.parquet (~680 МБ, 1 046 925 × 332 кол.) + all_kz_feature_schema.json (311 фич)"],
        ["6. Хронологический сплит (Zero Leakage)", "Во всех скриптах обучения (year <= 2022 / == 2023 / == 2024 / >= 2025)", "1 046 925 строк (2000-01-01..2026-09-30)", "Train=887 269 (2000–22) | Val_ES=49 456 (2023, только early stopping) | Val_Calib=47 549 (2024, только SLSQP/τ*) | Test=62 651 (2025–26). Imputer+Scaler fit ТОЛЬКО на Train", "4 полностью непересекающихся по времени подвыборки (0% утечки)"],
        ["7. Обучение 4 семейств + SLSQP + 5 MoE", "build_and_train_all_kz_v4_ultimate.py\ntrain_global_regional_moe_all_kz.py\ntrain_precip_phase_4class_all_kz.py\ntrain_full_weather_spectrum_all_kz.py", "X_tr ∈ R^(887269×311), RTX 5070 12GB + CPU ≤ 8 потоков", "Обучение XGBoost CUDA (L1=3,L2=12), LightGBM (L1=3,L2=12), CatBoost GPU (L2=12), PyTorch ResNet (352 193 вес.), SLSQP-веса на Val24, 5 региональных MoE + Residual Adapters + τ*", "67 файлов моделей в models/ (336.49 МБ) + 12 CSV/JSON таблиц верификации Test 2025–2026"],
        ["8. Публикация растров, DWH и Live API", "backend/weather/ai_su_ml.py\nAI-For-Energy-parser/src/dwh/weather_ml.py\nscripts/sync_weather_ml_to_dwh.py", "67 файлов моделей + последний вектор признаков по 139 станциям", "CPU-инференс 139×24 (8.75s cold / <0.25s warm); IDW+рельеф интерполяция 0.25° (168×64) в 8 COG GeoTIFF + wind_10m JSON; upsert в 4 таблицы DWH + fact_forecast_artifact", "storage/forecast/products/ai_su_fusion_v4/ (9 слоёв + JSON/Parquet) + DWH + /api/weather/ml/* + Decision Agent _forecast()"],
    ]
    add_table(doc, ["Этап пайплайна", "Скрипты / модули", "Вход (формат и объём)", "Операции, фильтрация и отброшенные данные", "Выходной артефакт"], pipe_rows, font_size=6.9, left_cols={0, 1, 2, 3, 4})
    tbl_count += 1

    # =========================================================================
    # SECTION 3: DATA & LABELING SPECIFICATION
    # =========================================================================
    h1(doc, "3. Полная спецификация данных, сшивки и разметки 24 таргетов (Data & Labeling Spec)")
    h2(doc, "3.1. Контракт 4 источников данных, часовых поясов и логики сшивки")
    src_rows = [
        ["1. Казгидромет Daily + SYNOP 3ч", "station_code, source_date, source_term_hour (0..21 шаг 3ч), temp_3h_air, temp_3h_dew, humidity_3h, atm_3h_sea/st, bar_tend2, amount_o, wind_dir, wind_speed, rrr, weather_ww", "Сутки + 3ч сроки (местное время РК UTC+5), 2000–2026", "42 ст. бассейна (393 008 сут., 3 140 992 сроков); высоты 344–3 017 м", "Ключ (station_id, date); сроки 06/15/18/21ч маппятся напрямую в схему ev_*_morn/noon/eve/late"],
        ["2. Meteostat WMO Daily Bulk", "date, tavg, tmin, tmax, prcp, snow, wdir, wspd(km/h→m/s), wpgt(km/h→m/s), pres(hPa), tsun", "Сутки, 2000-01-01..2026-09-30", "97 уникальных ст. после дедупликации <15 км (из 111 отброшено 14 дублей)", "station_id='MS_'+id; регионы QS/PA/AS/AM исправлены в 14 чистых обл. РК; prcp=NaN сохраняется как NaN"],
        ["3. Meteostat WMO Hourly Bulk", "date, hour(UTC 0..23), temp, dwpt, rhum, prcp, snow, wdir, wspd(km/h→m/s), wpgt, pres, tsun, coco(1..27)", "Почасовая / 3ч (UTC!), 2000–2026", "95 ст. (2 ст. отброшены при <500 строк); 100% temp/dwpt/rhum/pres, 99.4% coco", "КРИТИЧНО: Казахстан = UTC+5 → оставляются СТРОГО hour <= 18 UTC (= 05:00..23:00 местного дня t). Срезы: morn(0–5), noon(8–11), eve(12–15), late(16–18 UTC)"],
        ["4. NASA POWER MERRA-2 (26 точек)", "T2M, T2M_MIN, T2M_MAX, PRECTOTCORR, WS10M_MAX, PS(kPa), RH2M + расчётные dt24, dp24", "Сутки (UTC day t), 2000-01-01..2026-09-30", "100% покрытие по всем 9 770 суткам (заглушки ≤-900 → NaN)", "Broadcast-сшивка по date (строго день t, без t+1!) ко всем 139 станциям РК"],
    ]
    add_table(doc, ["Источник", "Точная схема колонок", "Частота и часовой пояс", "Покрытие и отсев", "Логика сшивки и Zero-Leakage"], src_rows, font_size=7.0, left_cols={0, 1, 2, 3, 4})
    tbl_count += 1

    h2(doc, "3.2. Координаты всех 26 трансграничных опорных точек NASA POWER (MERRA-2)")
    pts_rows = [
        ["Внешнее кольцо (9 в All-KZ X_t + 7 в Бассейне)", "Астана (51.17°N, 71.45°E), Караганда (49.80°, 73.11°), Шымкент (42.34°, 69.59°), Ташкент (41.30°, 69.24°), Семей (50.41°, 80.23°), Омск (54.99°, 73.32°), Новосибирск (55.01°, 82.94°), Актобе (50.28°, 57.17°), Бишкек (42.87°, 74.57°) [+ в бассейновом контуре: Жезказган, Кызылорда, Павлодар, Усть-Каменогорск, Костанай, Тараз, Барнаул]"],
        ["СЗ-радар Урал/Поволжье (10 точек в All-KZ X_t)", "Самара (53.20°N, 50.10°E), Саратов (51.53°, 46.03°), Астрахань (46.35°, 48.04°), Махачкала (42.98°, 47.50°), Оренбург (51.77°, 55.10°), Уфа (54.74°, 55.97°), Челябинск (55.16°, 61.44°), Екатеринбург (56.84°, 60.61°), Курган (55.44°, 65.34°), Тюмень (57.15°, 65.53°)"],
    ]
    add_table(doc, ["Подсистема радара (строго день t)", "Точный список опорных точек и координат (WGS84)"], pts_rows, font_size=7.4, left_cols={0, 1})
    tbl_count += 1

    h2(doc, "3.3. Точные формулы разметки всех 24 таргетов и математика трансформации цели")
    body(
        doc,
        "Для КАЖДОГО таргета на горизонте k ∈ {1, 2, 3} дня выполняется жёсткая календарная проверка внутри группы station_id: "
        "если (date[i+k] − date[i]).days != k, то target = NaN (строка исключается из обучения и теста для этой головы). "
        "Фиктивное заполнение NaN нулями для осадков ЗАПРЕЩЕНО."
    )
    code_box(
        doc,
        "Математическое обоснование 3 типов целевого преобразования (Target Transformation):",
        "1. ДЕЛЬТА-ТАРГЕТИРОВАНИЕ:  y_train = y_{t+k} − y_t,   прогноз: ŷ_{t+k} = y_t + f_θ(X_t)\n"
        "   Применяется для: tavg_24h, tavg_48h, pres_24h, dwpt_24h.\n"
        "   Почему: автокорреляция r(y_t, y_{t+1}) ≈ 0.96–0.98. Размах y_t в РК равен 80 °C (−45..+35°C), а суточный скачок Δy имеет\n"
        "   стационарное распределение N(0, σ≈3.1°C) во все сезоны. Деревья и ResNet тратят 100% ёмкости на физику фронта Δy, а не на\n"
        "   воспроизведение сезонного фона, и автоматически переносят линейный тренд потепления без экстраполяционной ошибки деревьев.\n\n"
        "2. ЛОГАРИФМИЧЕСКОЕ ПРЕОБРАЗОВАНИЕ:  y_train = log(1 + max(prcp_{t+1}, 0)),   прогноз: ŷ_{t+1} = max(exp(f_θ(X_t)) − 1, 0)\n"
        "   Применяется для: prcp_mm_24h (суточная сумма осадков, мм).\n"
        "   Почему: распределение осадков имеет тяжёлый правый хвост (67% нулей, редкие ливни 40–90 мм). При прямой MSE редкий ливень\n"
        "   60 мм создаёт градиент в 3600× сильнее 1 мм и перетягивает прогноз вверх; log1p стабилизирует дисперсию (стабилизатор Бокса–Кокса).\n\n"
        "3. ПРЯМОЙ ТАРГЕТ:  y_train = y_{t+k}  (для tavg_72h, tmin_24h, tmax_24h, wspd_24h, rhum_24h, и все классификации).\n"
        "   Почему: на +72ч и для ветра/влажности инерция ослабевает (r ≈ 0.60–0.85), а у Tmin/Tmax сильная связь с вечерней точкой\n"
        "   ev_temp_late важнее суточного лага tmin_t; прямой таргет с ограничением диапазона (RH∈[0,100], Wspd≥0) даёт ниже MAE на Val_Calib.",
        bg="FEFCE8", border="B45309",
    )

    lbl_rows = [
        ["tavg_24h / 48h / 72h", "Регрессия (Δy / Δy / direct)", "target_tavg_next_{1,2,3}d = shift(-k) при Δdate==k", "62 153 / 62 020 / 61 905"],
        ["tmin_24h / tmax_24h", "Регрессия (direct)", "target_tmin_next_1d, target_tmax_next_1d (Δdate==1)", "62 139 / 62 150"],
        ["wspd_24h / pres_24h", "Регрессия (direct / Δy)", "target_wspd_next_1d (м/с), target_pres_next_1d (гПа)", "61 816 / 37 269"],
        ["rhum_24h / dwpt_24h", "Регрессия (direct / Δy)", "shift(-1) от ev_rhum_late (%) и ev_dwpt_late (°C)", "57 352 / 57 352"],
        ["prcp_mm_24h", "Регрессия (log1p)", "log1p(target_prcp_next_1d) строго при prcp_{t+1}.notna()", "36 596"],
        ["phase4 (4 класса)", "Мультикласс (Softmax 4)", "0=Сухо (prcp<0.1); при prcp≥0.1: 3=Снег (Tmax≤0.5°C ∨ (Tavg≤−1°C ∧ (Tmax≤2°C ∨ NaN))); 1=Дождь (не Снег ∧ (Tmin≥1.5°C ∨ (Tavg≥3°C ∧ (Tmin≥0°C ∨ NaN)))); 2=Мокрый снег (прочие влажные около 0°C)", "36 687 (0:66.9%, 1:18.1%, 2:4.4%, 3:10.7%)"],
        ["sky_state_3c (3 класса)", "Мультикласс (Softmax 3)", "По WMO ev_coco_late(t+1): 0=Ясно/Малообл (coco∈[1,2]); 1=Облачно/Пасм (coco∈[3,4]); 2=Туман/Осадки (coco≥5)", "32 097 (0:45.1%, 1:44.9%, 2:10.0%)"],
        ["frost_0c_24h", "Бинарная (LogLoss)", "1[target_tmin_next_1d <= 0.0°C]", "62 139 (pos 42.46%)"],
        ["precip_01mm / heavy_5mm", "Бинарная (LogLoss)", "1[target_prcp_next_1d >= 0.1 мм] / 1[target_prcp_next_1d >= 5.0 мм]", "36 687 (33.12% / 5.73%)"],
        ["strong_wind_10ms / gale_15ms", "Бинарная (LogLoss)", "wmax_unified = wpgt.fillna(ev_wspd_max_h_t); 1[wmax_{t+1} >= 10.0 / 15.0 м/с]", "57 439 (6.32% / 0.66%)"],
        ["heat_30c / heat_35c", "Бинарная (LogLoss)", "1[target_tmax_next_1d >= 30.0°C] / 1[target_tmax_next_1d >= 35.0°C]", "62 150 (16.15% / 5.42%)"],
        ["cold_m20c / cold_m25c", "Бинарная (LogLoss)", "1[target_tmin_next_1d <= −20.0°C] / 1[target_tmin_next_1d <= −25.0°C]", "62 139 (4.51% / 1.67%)"],
        ["fog_24h", "Бинарная (LogLoss)", "1[target_coco_next_1d == 5] (официальный код WMO Fog)", "32 097 (3.37%, 1 081 pos)"],
        ["icing_wet_24h (Гололёд)", "Бинарная (LogLoss)", "1[(Tmin_{t+1} <= 0.0°C) ∧ (Tmax_{t+1} > 0.0°C) ∧ (prcp_{t+1} >= 0.1 мм)]", "36 687 (5.75%, 2 111 pos)"],
        ["blizzard_24h (Метель)", "Бинарная (LogLoss)", "1[(Tavg_{t+1} <= 0.0°C) ∧ (prcp_{t+1} >= 0.5 мм) ∧ (wmax_{t+1} >= 10.0 м/с)]", "32 105 (1.52%, 488 pos)"],
    ]
    add_table(doc, ["Таргет (все 24)", "Тип и трансформ", "Точное математическое правило разметки (строго на t+1)", "N (Test 2025–2026) и баланс"], lbl_rows, font_size=7.0, left_cols={0, 1, 2, 3})
    tbl_count += 1

    # =========================================================================
    # SECTION 4: EXHAUSTIVE FEATURE STORE (ALL 311 FEATURES)
    # =========================================================================
    h1(doc, "4. Полная расшифровка всех 311 признаков (Feature Store Specification)")
    h2(doc, "4.1. Точная декомпозиция всех 311 признаков по 9 подгруппам (сумма строго = 311)")
    fg_rows = []
    for gname, flist, pat, desc in feat_groups:
        avg_cov = sum(cov.get(c, 0.0) for c in flist) / max(len(flist), 1)
        min_cov = min(cov.get(c, 0.0) for c in flist) if flist else 0.0
        fg_rows.append([gname, str(len(flist)), f"{avg_cov:.1f}% (min {min_cov:.1f}%)", pat, desc])
    fg_rows.append(["ИТОГО (строгая проверка all_kz_feature_schema.json)", str(sum(len(g[1]) for g in feat_groups)), "100% учтено", "Ровно 311 числовых признаков в X_t", "Исключены только ID/строки, target_*, label_* и константы (nunique<2 на Train)"])
    add_table(doc, ["Подгруппа признаков", "Кол-во", "Заполн. (%)", "Шаблоны имён колонок", "Формула / Физический смысл"], fg_rows, font_size=7.0, left_cols={0, 3, 4})
    tbl_count += 1

    h2(doc, "4.2. Математические формулы ключевых инженерных признаков и политика NaN")
    code_box(
        doc,
        "Точные формулы расчёта нетривиальных признаков (код scripts/build_and_train_all_kz_v4_ultimate.py):",
        "1. Направленная пространственная адвекция (Upwind NW-4 / SW-3 KNN с поправкой рельефа):\n"
        "   d_km(s1, s2) = sqrt( ((lat1−lat2)·111)² + ((lon1−lon2)·111·cos(lat1))² )\n"
        "   Отбор СЗ-соседей: lon2 < lon1 − 0.6°  ∧  80 км <= d_km <= 950 км (берутся 4 ближайших; фоллбэк: 4 ближайших любых).\n"
        "   Приведение к уровню моря (стандартный адиабатический градиент γ = 0.0065 °C/м):\n"
        "     T_sl(s2, t) = T(s2, t) + 0.0065 · elev(s2)\n"
        "     kz_ev_upwind_nw4_temp_late(s1, t) = mean_{s2 ∈ NW4(s1)}[ T_sl_late(s2, t) ] − 0.0065 · elev(s1)\n"
        "     kz_ev_advect_temp_late_diff(s1, t) = kz_ev_upwind_nw4_temp_late(s1, t) − ev_temp_late(s1, t)\n\n"
        "2. Вечерние барические тенденции, охлаждение и вектор ветра (строго hour <= 18 UTC = до 23:00 местного дня t):\n"
        "   ev_dp_eve_to_late  = ev_pres_late(16–18 UTC) − ev_pres_eve(12–15 UTC)   [3–6ч барическая тенденция]\n"
        "   ev_dp_noon_to_late = ev_pres_late(16–18 UTC) − ev_pres_noon(8–11 UTC)   [6–9ч тенденция прихода циклона]\n"
        "   ev_dp_morn_to_late = ev_pres_late(16–18 UTC) − ev_pres_morn(0–5 UTC)    [12–18ч суточный ход давления]\n"
        "   ev_dew_dep = temp − dwpt  (дефицит точки росы; < 2°C → туман/насыщение)\n"
        "   wu = −wspd · sin(wdir·π/180),   wv = −wspd · cos(wdir·π/180)            [зональная и меридиональная компоненты]\n\n"
        "3. Циклические гармоники дня года:\n"
        "   sin_doy = sin(2π·doy/365.25), cos_doy = cos(2π·doy/365.25), sin_2doy = sin(4π·doy/365.25), cos_2doy = cos(4π·doy/365.25)\n\n"
        "4. ПОЛИТИКА ОБРАБОТКИ ПРОПУСКОВ (NaN):\n"
        "   • GBDT (XGBoost / LightGBM / CatBoost): NaN передаются НАТИВНО без импутации! В каждом узле дерева алгоритм учит\n"
        "     оптимальное направление по умолчанию (default_left/right) для пропусков — это сохраняет информативность отсутствия сенсора.\n"
        "   • PyTorch Tabular ResNet: SimpleImputer(strategy='median') + StandardScaler() обучаются СТРОГО на Train (2000–2022)\n"
        "     и применяются через .transform() к Val_ES (2023), Val_Calib (2024) и Test (2025–2026) — 0% утечки статистик.",
        bg="F8FAFC", border="1D3557",
    )

    h2(doc, "4.3. Полная расшифровка обозначений (словарь: что значит каждое сокращение, префикс и суффикс)")
    dict_rows = [
        ["tavg / tmin / tmax", "°C", "Среднесуточная / минимальная (ночная) / максимальная (дневная) температура воздуха"],
        ["t2m / t2m_min / t2m_max", "°C", "Температура воздуха на высоте 2 м на внешней опорной точке (NASA POWER MERRA-2)"],
        ["prcp / prectotcorr", "мм", "Суточная сумма осадков (дождь + снег в водном эквиваленте; на радаре — с поправкой MERRA-2)"],
        ["snow", "мм / см", "Высота снежного покрова на станции в день t"],
        ["wspd / wpgt / wmax_unified_t", "м/с", "Средняя скорость ветра / максимальный порыв ветра / объединённый макс. порыв (wpgt или макс. часовой)"],
        ["ws10m_max", "м/с", "Максимальная суточная скорость ветра на высоте 10 м на внешней точке радара"],
        ["wdir / wu / wv", "° / м/с", "Направление ветра (градусы азимута 0–360°) и векторные компоненты: wu (запад–восток), wv (север–юг)"],
        ["pres / ps", "гПа / кПа", "Атмосферное давление на станции / на уровне моря (на радаре NASA POWER — ps в кПа)"],
        ["rhum / rh2m", "%", "Относительная влажность воздуха (локально по станции / на высоте 2 м на внешнем радаре)"],
        ["dwpt / dew_dep", "°C", "Точка росы (Td — температура конденсации) и дефицит точки росы (T − Td; < 2 °C → риск тумана и осадков)"],
        ["coco", "код 1–27", "Международный код состояния погоды ВМО: 1–2 ясно, 3–4 облачно, 5–6 туман, 7–27 дождь/мокрый снег/снег/гроза"],
        ["diurnal_range_t", "°C", "Суточная амплитуда температуры (tmax − tmin): индикатор ясной антициклональной vs пасмурной погоды"],
        ["clim_*_m / anom_*_vs_clim", "°C, м/с", "Многолетняя норма станции для данного месяца (посчитана строго на Train) и отклонение дня t от нормы"],
        ["doy / sin_doy / cos_doy", "1..366 / [-1,1]", "Номер дня в году и его 1-я / 2-я циклические гармоники (sin_2doy, cos_2doy) для плавной сезонности"],
        ["Префикс ev_*", "вечер дня t", "Внутрисуточные и вечерние признаки строго до 23:00 дня t (morn=утро, noon=15ч, eve=18ч, late=21–23ч)"],
        ["ev_cooling_* / ev_dp_*", "°C / гПа", "Вечернее падение температуры (late − noon/eve) и 3/6/12-часовая барическая тенденция давления (late − eve/noon/morn)"],
        ["ev_cloudy_frac / wet_coco_frac", "доля 0..1", "Доля часов дня t (до 23:00), когда было облачно (coco≥3) или шли осадки (coco≥7), и число влажных часов (wet_prcp_hrs)"],
        ["Префиксы kz_upwind_* / kz_ev_*", "адвекция РК", "Пространственная адвекция с 4 наветренных СЗ-станций (nw4) и 3 ЮЗ-станций (sw3) РК с поправкой высоты 0.0065 °C/м"],
        ["Префиксы upw_* / rad_*", "внеш. радар", "Погода дня t на 9 узлах кольца КЗ/Сибирь/ЦА (upw_*) и 10 узлах СЗ-радара Урал/Поволжье (rad_*)"],
        ["macro_* / radar_*", "градиенты", "Сводные макрорегиональные индексы и разности температур/давления (СЗ−СВ, Урал, Поволжье, Каспий)"],
        ["Суффиксы _lag_Nd / _diff_Nd / _roll_Nd", "время", "Значение N дней назад (1, 2, 3, 7 дн.) / изменение за N дней (dt24, dp24) / скользящее среднее, std, min, sum за 3, 7, 14 дн."],
    ]
    add_table(doc, ["Обозначение / префикс / суффикс", "Ед. изм.", "Понятная расшифровка на русском (что именно означает)"], dict_rows, font_size=7.0, left_cols={0, 2})
    tbl_count += 1

    h2(doc, "4.4. Полный исчерпывающий перечень всех 311 колонок X_t (из all_kz_feature_schema.json)")
    full_f_rows = [[gname, str(len(flist)), ", ".join(flist)] for gname, flist, _, _ in feat_groups]
    add_table(doc, ["Подгруппа", "N", "Полный список точных имён колонок (1-в-1 с контрактом инференса)"], full_f_rows, font_size=6.5, left_cols={0, 2})
    tbl_count += 1

    # =========================================================================
    # SECTION 5: MATHEMATICS, MODELING & COMPLETE MODEL REGISTRY
    # =========================================================================
    h1(doc, "5. Математика, численное моделирование, архитектура Fusion и полный реестр всех моделей")
    if add_fig(doc, ALL_KZ_DIR / "figures/00b_model_ensemble_and_moe_math_architecture.png", "Рис. 2. Математическая архитектура ансамбля AI-SU Hybrid Weather Fusion v4.0 + PyTorch ResNet (352 193 весов) + 5 Regional MoE.", width_in=6.7): fig_count += 1

    h2(doc, "5.1. Покомпонентная архитектура Fusion-модели, ансамблей и нейросетей (каждая деталь отдельно)")
    body(
        doc,
        "Система AI-SU Hybrid Weather Fusion v4.0 ULTIMATE — это не одиночный алгоритм, а трёхуровневая гибридная архитектура: "
        "(Уровень 1) 4 разнородных базовых движка (3 семейства градиентного бустинга + глубокая табличная нейросеть PyTorch ResNet), "
        "(Уровень 2) выпуклый ансамбль SLSQP Hybrid Fusion с весами, обученными строго на независимом годе Val_Calib (2024), "
        "(Уровень 3) иерархическая смесь экспертов Global + 5 Regional MoE Experts + остаточные адаптеры Δ_r(x) и локальные пороги τ*_r. "
        "Ниже разобран каждый компонент отдельно: его точная инженерная цель, внутреннее устройство, гиперпараметры и роль в ансамбле."
    )
    comp_rows = [
        [
            "Ветвь 1:\nXGBoost CUDA\n(Depth-Wise GBDT)",
            "Точный захват резких нелинейных порогов (0°C, прорыв холодного фронта, скачок давления dp6h) и нативная работа с пропусками NaN.",
            "Поуровневый (depth-wise) рост деревьев с GPU-гистограммами (tree_method='hist', device='cuda'). Оптимальный вес листа с L1/L2: w_j* = −soft_threshold(G_j, α=3.0) / (H_j + λ=12.0). Параметры: max_depth=6–7, min_child_weight=25, subsample=0.8, colsample_bytree=0.7, lr=0.035–0.04, n_estimators=900–1500, early_stopping=40–50 на Val_ES (2023).",
            "29 сериализованных файлов (206.69 МБ). Базовая модель для всех 24 голов и 5 региональных MoE-экспертов; вес в tavg_24h = 0.1679, в классификации = 0.34–0.55."
        ],
        [
            "Ветвь 2:\nLightGBM\n(Leaf-Wise GBDT)",
            "Глубокие асимметричные решающие пути под локальные микроклиматы РК (высокогорье 3 017 м vs степь Костаная vs пустыня Кызылорды).",
            "Полистовой (leaf-wise) рост: расщепляется лист с максимальным приростом Gain. Ограничения против переобучения: num_leaves=63–95, max_depth=6–8, min_child_samples=45, reg_alpha=3.0, reg_lambda=12.0, subsample=0.8 (freq=1), colsample_bytree=0.7, lr=0.035–0.04, n_jobs=8.",
            "10 файлов (83.73 МБ). Лучший из 3 GBDT на регрессии (+24ч: 1.379°C) и лидер весов на +72ч (0.5873), Tmax (0.5141), Tmin (0.3990) и 4-классовой фазе осадков phase4 (0.5345)."
        ],
        [
            "Ветвь 3:\nCatBoost GPU\n(Oblivious Trees)",
            "Структурная регуляризация ансамбля и подавление шума на редких сенсорных выбросах и конвективных осадках.",
            "Симметричные деревья (Oblivious Trees): все узлы на глубине d используют один и тот же предикат (feature_k > thr), формируя таблицу из 2^d (64–128) ячеек — физически невозможно переобучиться на 1 станцию. Параметры: depth=6–7, l2_leaf_reg=12.0, iterations=1000–1800, lr=0.045–0.05, task_type='GPU'.",
            "24 файла (40.67 МБ). Стабилизатор ансамбля; ключевой второй движок (вес 0.35–0.65) во всех 5 спектральных регрессиях (ветер, давление, RH, роса, осадки мм) и 8 штормовых рисках (вес 0.45)."
        ],
        [
            "Ветвь 4:\nPyTorch Tabular ResNet\n+ Station Embeddings",
            "Аппроксимация гладких физических полей (адвекция 26 точек, термодинамика) без «лесенки» деревьев + обучение плотного вектора микроклимата каждой из 139 станций.",
            "Вход: SimpleImputer(median) + StandardScaler (fit строго на Train) -> x∈R^311 + nn.Embedding(141, 16) [2 256 вес.] -> concat R^327 -> Linear(327→256) [83 968] -> ResBlock1 (LN→GELU→Lin256→LN→GELU→Drop0.15→Lin256 + skip) [132 608] -> ResBlock2 (Drop0.10 + skip) [132 608] -> Head (LN→GELU→Lin256→1) [769]. ИТОГО = ровно 352 193 параметра! HuberLoss(δ=2.0)/BCE/CE, AdamW(lr=3.5e-3, wd=5e-4), OneCycleLR (9–10 эпох, batch=16384), grad_clip=2.0.",
            "4 файла (5.40 МБ: tavg_24h, tavg_48h, tmin_24h, phase4). На >1M строк обошла КАЖДЫЙ бустинг (1.334°C против 1.379–1.406°C) и получила главный SLSQP-вес 0.6188 на +24ч и 0.5634 на +48ч!"
        ],
        [
            "Уровень 2:\nSLSQP Convex\nHybrid Fusion",
            "Математическое снижение дисперсии ошибки за счёт объединения слабо коррелированных семейств (деревья GBDT vs гладкая нейросеть ResNet).",
            "Корреляция остатков r(XGB, LGB)≈0.96, но r(GBDT, ResNet)≈0.84–0.88. По формуле дисперсии суммы Var(w1·e1+w2·e2)=w1²σ1²+w2²σ2²+2w1w2ρσ1σ2 низкое ρ снижает MAE с 1.334°C (ResNet) и 1.379°C (LGB) до 1.286°C (−0.048°C). Веса w_k находятся через SLSQP на Val_Calib (2024) с L2-притяжением 0.01·Σ(w_k−1/K)².",
            "Обеспечивает лучший баланс точности и устойчивости на строго независимом Test 2025–2026 без утечки весов из теста."
        ],
        [
            "Уровень 3:\nGlobal + 5 Regional\nMoE + Adapter Δ_r(x)",
            "Совместить знание общестрановой синоптики (1 млн строк) со спецификой 5 климатов РК (Прикаспий, Северная степь, Алтай, Юг, Высокогорье Юго-Востока).",
            "В каждом макрорегионе r обучаются: (a) региональный эксперт ŷ_r (только станции r, depth=6, L1=3, L2=12) и (b) остаточный адаптер Δ_r(x) (depth=4, L1=5, L2=25), предсказывающий ошибку глобальной модели (y − ŷ_g). Смешивание (w_g, w_r, w_res) и пороги τ*_r оптимизируются строго на Val_Calib (2024).",
            "Побеждает единую глобальную модель во ВСЕХ 5 макрорегионах РК по температуре (−0.079°C на Востоке/Алтае, −0.041°C на Юге) и во ВСЕХ 5 регионах по ROC-AUC осадков (Восток 0.8797)."
        ],
    ]
    add_table(doc, ["Компонент архитектуры", "Инженерная цель (Зачем нужен)", "Внутреннее устройство, слои и гиперпараметры", "Роль в продакшне и измеримый вклад"], comp_rows, font_size=6.8, left_cols={0, 1, 2, 3})
    tbl_count += 1

    h2(doc, "5.2. Точная математическая формулировка всех алгоритмов и функций потерь")
    code_box(
        doc,
        "1. Регуляризованный функционал GBDT (XGBoost / LightGBM / CatBoost):",
        "L^(t)(φ) = Σ_{i=1..N} l(y_i, ŷ_i^(t−1) + f_t(x_i)) + Ω(f_t),   где  Ω(f) = γ·T + (1/2)·λ·Σ_{j=1..T} w_j² + α·Σ_{j=1..T} |w_j|\n"
        "  • Регрессия: l = (y − ŷ)² (RMSE) или |y − ŷ| (MAE eval);  Бинарная: l = −[y·log(p) + (1−y)·log(1−p)] (LogLoss);\n"
        "  • Мультикласс (4 фазы / 3 неба): l = −Σ_{c=0..C−1} 1[y=c]·log(softmax(z)_c).\n"
        "  • XGBoost: depth-wise hist (max_depth=6–7, min_child_weight=25, α=3.0, λ=12.0, subsample=0.8, colsample=0.7).\n"
        "  • LightGBM: leaf-wise (num_leaves=63–95, max_depth=6–8, min_child_samples=45, α=3.0, λ=12.0, n_jobs=8).\n"
        "  • CatBoost: симметричные деревья Oblivious Trees (depth=6–7, единый сплит на уровень, l2_leaf_reg=12.0).\n\n"
        "2. Точная архитектура PyTorch Tabular ResNet + Station Embeddings (352 193 обучаемых параметра):\n"
        "   Вход: x ∈ R^311 (StandardScaler), s ∈ {0..140} → E = nn.Embedding(141, 16) → concat([x, E(s)]) ∈ R^327\n"
        "   Проекция: h_0 = Linear(327 → 256)\n"
        "   ResBlock 1: h_1 = h_0 + Linear(256→256)(Dropout(0.15)(GELU(LayerNorm(Linear(256→256)(GELU(LayerNorm(h_0)))))))\n"
        "   ResBlock 2: h_2 = h_1 + Linear(256→256)(Dropout(0.10)(GELU(LayerNorm(Linear(256→256)(GELU(LayerNorm(h_1)))))))\n"
        "   Выход: ŷ = Linear(256 → K)(GELU(LayerNorm(h_2)))   [K=1 регрессия/бинарная, K=4 для фаз осадков]\n"
        "   Потери: HuberLoss(δ=2.0): L_δ(e)=0.5·e² при |e|≤2, иначе 2(|e|−1); BCEWithLogitsLoss; CrossEntropyLoss.\n"
        "   Оптимизатор: AdamW(lr=3.5e-3, weight_decay=5e-4), OneCycleLR (9–10 эпох, batch=16384), grad_clip=2.0, EarlyStop на Val_ES (2023).\n\n"
        "3. Выпуклая оптимизация весов Hybrid Fusion (SLSQP строго на Val_Calib 2024):\n"
        "   min_{w ∈ R^K}  (1/N_2024) Σ |y_i − Σ_{k=1..K} w_k · ŷ_{i,k}| + 0.01 · Σ (w_k − 1/K)²   s.t.  Σ w_k = 1,  w_k ≥ 0.\n"
        "   (Для 4-классовой фазы минимизируется MultiClass LogLoss на Val_Calib 2024 с тем же симплекс-ограничением.)\n\n"
        "4. Иерархическая смесь экспертов (Global + 5 Regional MoE + Residual Adapter):\n"
        "   Для каждого из 5 макрорегионов r: обучаются (a) глобальная модель ŷ_g, (b) региональный эксперт ŷ_r (только на станциях r),\n"
        "   (c) остаточный адаптер Δ_r(x) (depth=4, L1=5, L2=25), предсказывающий ошибку глобальной модели (y − ŷ_g) на регионе r.\n"
        "   Итог регрессии:    ŷ_MoE(x, r) = w_g^(r)·ŷ_g(x) + w_l^(r)·ŷ_r(x) + w_res^(r)·(ŷ_g(x) + Δ_r(x)),  подбор весов на Val24.\n"
        "   Итог классификации: p_MoE(x, r) = α_r·p_g(x) + (1−α_r)·p_r(x) (min Brier на Val24), порог τ_r* = argmax_τ F1_{Val24, r}(p ≥ τ).",
        bg="F8FAFC", border="4338CA",
    )

    h2(doc, "5.3. Полный бенчмарк всех 13 исследованных архитектур из 5 семейств (Бассейн + SYNOP 21:00)")
    m24 = multi_reg[multi_reg["task_id"] == "temp_mean_24h"].sort_values("mae")
    keep_notes = {
        "13_Hybrid_AI_Su_Fusion": "В ПРОДАКШЕНЕ (основа v4.0): мин. ошибка за счёт синергии GBDT+NN",
        "12_GBDT_Triad_Blend": "В ПРОДАКШЕНЕ (для задач без ResNet)",
        "07_LightGBM_LeafWise": "В ПРОДАКШЕНЕ (ветвь 2 ансамбля; лидер в Tmin/Tmax/+72ч/phase4)",
        "06_XGBoost_CUDA": "В ПРОДАКШЕНЕ (ветвь 1 ансамбля + база 5 MoE-экспертов)",
        "08_CatBoost_GPU": "В ПРОДАКШЕНЕ (ветвь 3, регуляризатор ансамбля)",
        "10_PyTorch_ResNet_Emb": "В ПРОДАКШЕНЕ (ветвь 4; №1 одиночная на 1M+ строках РК: 1.334°C!)",
        "11_PyTorch_Transformer": "Отбракован в проме: уступает ResNet при 3× большем времени обучения",
        "09_PyTorch_MLP_DNN": "Отбракован: слабее ResNet (нет skip-connections и emb станций)",
        "05_HistGBDT_Sklearn": "Отбракован: слабее XGB/LGB/CB при тех же табличных фичах",
        "04_ExtraTrees_RF": "Отбракован: раздутые леса (>1 ГБ RAM) и хуже точность на фронтах",
        "03_Ridge_MOS_Linear": "Линейный бейзлайн (не ловит нелинейные пороги 0°C и адвекцию)",
        "01_Persistence_Baseline": "Нулевой физический бейзлайн («завтра как сегодня», Skill = 0%)",
        "02_Climatology_Norm": "Климатическая норма месяца (показывает базовую сезонную дисперсию)",
    }
    add_table(
        doc,
        ["Модель (13 архитектур)", "Семейство", "MAE (°C)", "RMSE", "R² (%)", "Hit±2.5", "Skill (%)", "Время", "Статус и причина решения"],
        [
            [r.model_name, r.model_family, f"{r.mae:.3f}", f"{r.rmse:.3f}", f"{r.r2*100:.2f}%", f"{r.acc_within_2_5c_pct:.1f}%", f"{r.skill_vs_persistence_pct:+.1f}%", f"{r.train_seconds:.1f}s", keep_notes.get(r.model_name, "Бенчмарк")]
            for r in m24.itertuples()
        ],
        font_size=7.0, left_cols={0, 1, 8},
    )
    tbl_count += 1

    h2(doc, "5.4. Точная таблица весов ансамблей (SLSQP / Val_Calib 2024) и метрик для КАЖДОЙ из 24 голов")
    sr_map = spec_reg.set_index("task_id")
    sh_map = spec_haz.set_index("task_id")

    def fmt_w(d: dict[str, float]) -> str:
        return ", ".join(f"{k.replace('PyTorch_','')}:{v:.3f}" for k, v in d.items())

    heads_rows = [
        ["1. tavg_24h", "XGB+LGB+CB+ResNet (Δy)", fmt_w(fw["tavg_24h"]), "—", f"MAE {fus_reg.loc['tavg_24h','all_kz_mae']:.3f}°C (Басс. {fus_reg.loc['tavg_24h','basin_only_mae']:.3f}°C), R² {fus_reg.loc['tavg_24h','all_kz_r2_pct']:.2f}%, Hit {fus_reg.loc['tavg_24h','all_kz_hit_2_5c_pct']:.2f}%"],
        ["2. tavg_48h", "XGB+LGB+CB+ResNet (Δy)", fmt_w(fw["tavg_48h"]), "—", f"MAE {fus_reg.loc['tavg_48h','all_kz_mae']:.3f}°C (Басс. {fus_reg.loc['tavg_48h','basin_only_mae']:.3f}°C), R² {fus_reg.loc['tavg_48h','all_kz_r2_pct']:.2f}%"],
        ["3. tavg_72h", "XGB+LGB+CB (direct)", fmt_w(fw["tavg_72h"]), "—", f"MAE {fus_reg.loc['tavg_72h','all_kz_mae']:.3f}°C (Басс. {fus_reg.loc['tavg_72h','basin_only_mae']:.3f}°C), Skill +{fus_reg.loc['tavg_72h','skill_vs_persistence_pct']:.1f}%"],
        ["4. tmin_24h", "XGB+LGB+CB+ResNet (direct)", fmt_w(fw["tmin_24h"]), "—", f"MAE {fus_reg.loc['tmin_24h','all_kz_mae']:.3f}°C (Басс. {fus_reg.loc['tmin_24h','basin_only_mae']:.3f}°C), Hit {fus_reg.loc['tmin_24h','all_kz_hit_2_5c_pct']:.2f}%"],
        ["5. tmax_24h", "XGB+LGB+CB (direct)", fmt_w(fw["tmax_24h"]), "—", f"MAE {fus_reg.loc['tmax_24h','all_kz_mae']:.3f}°C (Басс. {fus_reg.loc['tmax_24h','basin_only_mae']:.3f}°C), R² {fus_reg.loc['tmax_24h','all_kz_r2_pct']:.2f}%"],
    ]
    for idx, (tid, lbl) in enumerate([("wspd_24h","6. wspd_24h"), ("pres_24h","7. pres_24h"), ("rhum_24h","8. rhum_24h"), ("dwpt_24h","9. dwpt_24h"), ("prcp_mm_24h","10. prcp_mm_24h")]):
        r = sr_map.loc[tid]
        xw = float(r["xgb_weight"]); cw = round(1.0 - xw, 2)
        tr_lbl = "Δy" if tid in ("pres_24h", "dwpt_24h") else ("log1p" if tid == "prcp_mm_24h" else "direct")
        heads_rows.append([lbl, f"XGB+CB ({tr_lbl})", f"XGB:{xw:.2f}, CB:{cw:.2f}", "—", f"MAE {r['mae']:.3f} {r['unit']}, R² {r['r2_pct']:.1f}%, Skill +{r['skill_vs_pers_pct']:.1f}%, Hit {r['hit_rate_pct']:.1f}%"])

    heads_rows.append([
        "11. phase4 (4 кл.)", "XGB+LGB+CB+ResNet (Softmax)", fmt_w(phase_sum["fusion_weights"]),
        f"MAP / mult {phase_sum['balanced_multipliers_val24']}",
        f"Acc {phase_sum['overall_map_accuracy_pct']:.2f}%, Macro AUC {phase_sum['macro_ovr_roc_auc']:.4f}, 3 влажн. {phase_sum['conditional_wet_3way_accuracy_pct']:.2f}%"
    ])
    heads_rows.append([
        "12. sky_state_3c", "XGB+CB (Softmax 3)", "XGB:0.55, CB:0.45", "MAP argmax",
        f"Acc 59.25%, W-F1 58.08%, Ясно vs Обл./Ос.: Acc 68.69%, AUC 0.7569"
    ])
    for lbl, r in [
        ("13. frost_0c_24h", r_frost),
        ("14. precip_01mm_24h", r_precip),
        ("15. heavy_precip_5mm", r_heavy),
        ("16. strong_wind_10ms", r_wind),
    ]:
        heads_rows.append([
            lbl, "Оффлайн: XGB+LGB+CB+RN*;\nПрод: 3-GBDT (LogLoss)", "Оффл: 0.34/0.30/0.24/0.12*;\nПрод: XGB:0.386, LGB:0.341, CB:0.273", f"τ*={r['threshold']:.2f}",
            f"Acc {r['accuracy_pct']:.2f}%, F1 {r['f1_pct']:.2f}%, AUC {r['roc_auc']:.4f}, ECE {r['ece']:.4f}"
        ])
    for idx, (tid, lbl) in enumerate([
        ("heat_30c", "17. heat_30c"), ("heat_35c", "18. heat_35c"),
        ("cold_m20c", "19. cold_m20c"), ("cold_m25c", "20. cold_m25c"),
        ("fog_24h", "21. fog_24h"), ("icing_wet_24h", "22. icing_wet_24h"),
        ("blizzard_24h", "23. blizzard_24h"), ("gale_15ms_24h", "24. gale_15ms_24h"),
    ]):
        r = sh_map.loc[tid]
        heads_rows.append([
            lbl, "XGB+CB (LogLoss)", "XGB:0.55, CB:0.45", f"τ*={r['threshold']:.2f}",
            f"Acc {r['accuracy_pct']:.2f}%, F1 {r['f1_pct']:.2f}%, AUC {r['roc_auc']:.4f}, ECE {r['ece']:.4f}"
        ])
    add_table(doc, ["Голова (все 24)", "Состав и таргет", "Точные числовые веса (Val_Calib 2024)", "Порог τ*", "Верифицированные метрики (Test 2025–2026)"], heads_rows, font_size=6.8, left_cols={0, 1, 2, 4})
    tbl_count += 1

    h2(doc, "5.5. Математика, границы и точные веса 5 региональных экспертов MoE")
    body(
        doc,
        "Точное правило разбиения 139 станций на 5 физико-географических макрорегионов (assign_macro_region в train_global_regional_moe_all_kz.py): "
        "(5) Юго-Восток/Горы [45 ст.]: in_basin==1 ∨ Алмат/Жетысу; (1) Запад/Прикаспий [26 ст.]: Атырау/Мангистау/ЗКО/Актюб ∨ lon<61.5°; "
        "(3) Восток/Алтай [12 ст.]: ВКО/Абай ∨ (lon≥79° ∧ lat≥48°); (4) Юг/Пустыни [22 ст.]: Кызылорда/Туркестан/Жамбыл ∨ lat<46.5°; "
        "(2) Север/Центр Степь [34 ст.]: все остальные станции (Костанай, СКО, Акмола/Астана, Павлодар, Караганда)."
    )
    add_table(
        doc,
        ["Макрорегион РК (Температура +24ч)", "N Test", "Global MAE", "Regional MAE", "MoE MAE", "Δ vs Global", "Hit±2.5", "Точные веса (w_glob, w_reg, w_res)"],
        [
            [r.macro_region, str(r.n_test), f"{r.global_mae:.4f}°C", f"{r.regional_only_mae:.4f}°C", f"{r.moe_mae:.4f}°C", f"{r.delta_vs_global:+.4f}°C", f"{r.moe_hit_2_5c_pct:.2f}%", str(r.weights_glob_reg_res)]
            for r in moe_temp.itertuples()
        ],
        font_size=7.3,
    )
    tbl_count += 1
    add_table(
        doc,
        ["Задача и макрорегион (MoE Классификация)", "Доля+", "Global F1", "MoE F1", "Δ F1", "Global AUC", "MoE AUC", "Вес α_glob", "Порог τ*_r"],
        [
            [f"{r.task_id} | {r.macro_region}", f"{r.pos_rate_pct:.1f}%", f"{r.global_f1_pct:.2f}%", f"{r.moe_f1_pct:.2f}%", f"{r.delta_f1_pct:+.2f}%", f"{r.global_auc:.4f}", f"{r.moe_auc:.4f}", f"{r.alpha_global:.2f}", f"{r.region_threshold:.2f}"]
            for r in moe_clf.itertuples()
        ],
        font_size=7.0,
    )
    tbl_count += 1

    h2(doc, f"5.6. Сводный инвентарь всех {audit['model_files_count']} сериализованных файлов моделей ({audit['total_models_size_mb']} МБ)")
    eng_summary = {}
    for item in audit["model_inventory"]:
        e = item["engine"]
        eng_summary.setdefault(e, {"cnt": 0, "mb": 0.0, "files": []})
        eng_summary[e]["cnt"] += 1
        eng_summary[e]["mb"] += item["size_mb"]
        eng_summary[e]["files"].append(f"{item['file']} ({item['size_mb']}MB)")
    inv_rows = [
        [eng, str(v["cnt"]), f"{v['mb']:.2f} МБ", ", ".join(v["files"])]
        for eng, v in eng_summary.items()
    ]
    inv_rows.append(["ИТОГО НА ДИСКЕ (output/.../models/)", str(audit["model_files_count"]), f"{audit['total_models_size_mb']:.2f} МБ", "Полный продакшн-комплект для CPU-инференса всех 24 голов + 5 рег. экспертов температуры MoE"])
    add_table(doc, ["Движок", "Файлов", "Объём", "Точные имена файлов артефактов"], inv_rows, font_size=6.7, left_cols={0, 3})
    tbl_count += 1
    body(
        doc,
        "1) PyTorch ResNet (.pt): на диске в папке models/ лежат ровно 4 чекпоинта (resnet_all_kz_tavg_24h.pt, tavg_48h.pt, tmin_24h.pt, phase4.pt) "
        "плюс статистики Train-нормализации resnet_scaler_stats.npz — ВСЕ 4 нейросети реально загружаются и работают в CPU-инференсе backend/weather/ai_su_ml.py "
        "с точными SLSQP-весами из Табл. 5.4. Для 4 бинарных голов (строки 13–16: frost, precip, heavy, wind) ResNet с весом 0.12 использовался in-memory "
        "при оффлайн-валидации, но отдельные .pt-файлы на диск не сохранялись — поэтому продакшн-инференс честно использует перенормированную триаду "
        "3 сериализованных GBDT (XGB 0.386 / LGB 0.341 / CB 0.273). "
        "2) MoE: из компонентов разд. 5.5 на диск сериализованы 5 региональных экспертов температуры (xgb_moe_tavg_1..5.json — входят в 29 файлов XGBoost). "
        "5 остаточных адаптеров Δ_r(x) и 10 региональных MoE-классификаторов валидировались in-memory в train_global_regional_moe_all_kz.py и не сериализованы.",
        bold_prefix="Прозрачность сериализации (ResNet .pt и MoE — строго 1-в-1 с диском): ",
    )

    # =========================================================================
    # SECTION 6: REGULARIZATION & CALIBRATION — BEFORE VS AFTER
    # =========================================================================
    h1(doc, "6. Регуляризация L1/L2 и калибровка вероятностей: «До» и «После» в цифрах")
    h2(doc, "6.1. Что именно ломалось ДО регуляризации и почему выбраны reg_alpha=3.0, reg_lambda=12.0")
    ab0 = ablation.iloc[0]
    ab4 = ablation.iloc[3]
    ab5 = ablation.iloc[4]
    body(
        doc,
        f"Численный разбор строго по результатам абляции (Табл. ниже, Бассейн 42 ст., задача заморозков Tmin ≤ 0°C): "
        f"при отсутствии штрафов ({ab0['config_id']}: L1={ab0['reg_alpha_L1']}, L2={ab0['reg_lambda_L2']}, max_depth=10) "
        f"деревья запоминали шумные конвективные дни 2000–2022 гг.: Train F1 = {ab0['train_f1_pct']:.2f}%, тогда как на строго новом "
        f"Test 2025–2026 F1 падал до {ab0['test_f1_pct']:.2f}% (Overfit Gap = +{ab0['overfit_gap_train_minus_test_pct']:.2f}%). "
        f"Введение L1+L2 ElasticNet ({ab4['config_id']}: reg_alpha={ab4['reg_alpha_L1']}, reg_lambda={ab4['reg_lambda_L2']}) занулило "
        f"шумовые сплиты и сжало логиты листьев w_j* = −G_j/(H_j+λ), сократив Overfit Gap в 2.0× (до +{ab4['overfit_gap_train_minus_test_pct']:.2f}% "
        f"при сопоставимом Test F1 = {ab4['test_f1_pct']:.2f}%), а объединение в регуляризованный ансамбль ({ab5['config_id']}) "
        f"довело Overfit Gap до +{ab5['overfit_gap_train_minus_test_pct']:.2f}% (сокращение в 2.21×!), подняв TimeSeriesSplit CV5 F1 "
        f"с {ab0['timeseries_cv5_f1_pct']:.2f}% до {ab5['timeseries_cv5_f1_pct']:.2f}% (+{ab5['timeseries_cv5_f1_pct']-ab0['timeseries_cv5_f1_pct']:.2f}%) "
        f"и Test F1 с {ab0['test_f1_pct']:.2f}% до {ab5['test_f1_pct']:.2f}% (+{ab5['test_f1_pct']-ab0['test_f1_pct']:.2f}%)."
    )
    add_table(
        doc,
        ["Конфигурация (Абляция L1/L2)", "L1 (α)", "L2 (λ)", "Train F1", "CV5 F1", "Test Acc", "Test F1", "Overfit Gap (Train−Test)"],
        [
            [r.config_id, str(r.reg_alpha_L1), str(r.reg_lambda_L2), f"{r.train_f1_pct:.2f}%", f"{r.timeseries_cv5_f1_pct:.2f}%", f"{r.test_accuracy_pct:.2f}%", f"{r.test_f1_pct:.2f}%", f"{r.overfit_gap_train_minus_test_pct:+.2f}%"]
            for r in ablation.itertuples()
        ],
        font_size=7.6,
    )
    tbl_count += 1

    h2(doc, "6.2. Почему IsotonicRegression провалилась на 1 годе валидации, а нативные LogLoss-вероятности победили")
    body(
        doc,
        "Изотоническая регрессия (IsotonicRegression) строит кусочно-постоянную ступенчатую функцию без параметрических ограничений (до O(N) степеней свободы). "
        "При обучении на одном годе Val_Calib (2024) она подгоняется к локальной погодной аномалии 2024 года и создаёт «ступеньки» в хвостах распределения. "
        "В результате на Тесте 2025–2026 ошибка калибровки ECE при IsotonicRegression УХУДШИЛАСЬ почти в 3 раза (с 0.0054 до 0.0156), тогда как нативные "
        "вероятности L1/L2-регуляризованных GBDT (минимизирующих строго собственное правило оценки — Binary/MultiClass LogLoss) уже обладают "
        "эталонной калибровкой ECE = 0.0014–0.0070 (0.14%–0.70%) без пост-искажений."
    )
    bnd_t = audit_frost[audit_frost["slice"] == "4_Hard_Boundary_Tmin_-5_to_+5C"]
    add_table(
        doc,
        ["Модель (Стресс-тест [-5, +5]°C, N=6 338)", "Acc", "F1", "Prec", "Rec", "ROC-AUC", "Brier (raw)", "ECE (raw)", "ECE (Isotonic)"],
        [
            [r.model, f"{r.accuracy_pct:.2f}%", f"{r.f1_pct:.2f}%", f"{r.precision_pct:.2f}%", f"{r.recall_pct:.2f}%", f"{r.roc_auc:.4f}", f"{r.brier_raw:.4f}", f"{r.ece_raw:.4f}", f"{r.ece_cal:.4f}"]
            for r in bnd_t.itertuples()
        ],
        font_size=7.4,
    )
    tbl_count += 1

    h2(doc, "6.3. Прямой аудит Train → Val_Calib → Test (v4.0) и стресс-тесты «почему 99%+»")
    add_table(
        doc,
        ["Модель v4.0 ULTIMATE (XGBoost)", "Train (2000–2022)", "Val_Calib (2024)", "Test (2025–2026)", "Инженерный вердикт"],
        [
            ["Температура +24ч (MAE)", "1.179 °C", "1.326 °C", "1.384 °C (Fusion 1.286°C)", "Зазор 0.20°C, Val ≈ Test — переобучения нет"],
            ["Заморозки Tmin ≤ 0°C (Acc / F1 / AUC)", "96.98% / 96.37% / 0.997", "96.03% / 95.09% / 0.995", "96.31% / 95.67% / 0.996", "Зазор +0.7%, Test выше Val 2024 — стабильно"],
            ["Осадки ≥ 0.1 мм (Acc / F1 / AUC)", "90.29% / 80.90% / 0.960", "79.42% / 72.50% / 0.874", "77.89% / 68.75% / 0.853", "Умеренный зазор на конвективном шуме; отчёт строго по Test (ECE=1.4%)"],
        ],
        font_size=7.4, left_cols={0, 4},
    )
    tbl_count += 1
    add_table(
        doc,
        ["Показатель > 99% (круглый год)", "Причина (дисбаланс классов / сезонность)", "Честный стресс-тест на Test 2025–2026 (без лёгких сезонов)"],
        [
            ["Экстр. мороз ≤ −25°C (Acc 99.01%, AUC 0.991)", "Доля 1.67% (заглушка «всегда 0» = 98.33% Acc); летом −25°C невозможен.", "ТОЛЬКО лютая зима (Tmin(t) ≤ −15°C, N=6 040, база 84.2%): Acc = 91.71%, F1 = 72.99%, AUC = 0.9479."],
            ["Штормовой ветер ≥ 15 м/с (Acc 99.03%)", "Доля 0.66% (380 из 57 439; заглушка «всегда 0» = 99.34% Acc).", "Реальная оценка редкого шторма: F1 = 30.42%, ROC-AUC = 0.8985, ECE = 0.0055."],
            ["Жара Tmax ≥ +30°C (AUC 0.9908)", "В холодные 8 месяцев года «не жара» тривиальна.", "ТОЛЬКО жаркий режим (Tmax(t) ≥ +25°C, N=17 988, база 55.3%): Acc = 87.09%, F1 = 88.53%, AUC = 0.9462."],
            ["Заморозки Tmin ≤ 0°C (AUC 0.9958)", "В июле (+25°C) и январе (−20°C) знак очевиден.", "ТОЛЬКО пограничная зона [-5, +5]°C: Acc = 87.51% (РК) / 89.07% (Бассейн), AUC = 0.9524 / 0.9653."],
            ["Дождь vs Снег (Acc 99.46%, AUC 0.9999)", "Переходная зона (−1…+3°C) вынесена в класс «Мокрый снег»; лето vs зима при MAE=1.29°C разделяется почти безошибочно.", "Все 3 влажные фазы вместе (Дождь/Мокрый снег/Снег, N=12 151): Acc = 91.17%; Мокрый снег F1 = 45.96%."],
        ],
        font_size=7.3, left_cols={0, 1, 2},
    )
    tbl_count += 1

    # =========================================================================
    # SECTION 7: REAL LIVE PIPELINE, LATENCY, RAM & UNVARNISHED LIMITATIONS
    # =========================================================================
    h1(doc, "7. Реальный Live-пайплайн, бюджет памяти и честные инженерные ограничения (без прикрас)")
    h2(doc, "7.1. Критическое ограничение NASA POWER MERRA-2 (лаг 2–3 дня) и Live-замена в 23:00")
    code_box(
        doc,
        "Честный разбор оперативной задержки внешних источников и архитектуры в 23:00 (UTC+5):",
        "ПРОБЛЕМА (без прикрас):\n"
        "  Архив NASA POWER MERRA-2, использованный для бесшовного 26-летнего обучения (2000–2026) 26 трансграничных точек,\n"
        "  имеет реальную задержку публикации реанализа 2–3 суток. В 23:00 дня t получить сегодняшнее значение дня t из NASA POWER НЕВОЗМОЖНО.\n\n"
        "ИНЖЕНЕРНОЕ РЕШЕНИЕ ДЛЯ LIVE-РАБОТЫ В 23:05 (UTC+5 = 18:05 UTC):\n"
        "  1. Все 139 станций РК: 42 ст. Казгидромета поступают с открытого узла WIS2Box (wis2box.kazhydromet.kz, каждые 3 часа,\n"
        "     задержка <15 мин); 97 остальных ст. РК — из WMO SYNOP / NOAA ISD-Lite / METAR (UTC 0..18).\n"
        "  2. Все 26 трансграничных точек (Самара, Саратов, Астрахань, Оренбург, Уфа, Челябинск, Екатеринбург, Курган, Тюмень,\n"
        "     Омск, Новосибирск, Барнаул, Ташкент, Бишкек и др.) являются КРУПНЫМИ ДЕЙСТВУЮЩИМИ МЕТЕОСТАНЦИЯМИ WMO/METAR.\n"
        "     В 23:05 дня t их фактические наблюдения за день t (T2M, Tmin, Tmax, RH, PS, Wmax, Prcp) подставляются в колонки\n"
        "     rad_* и upw_* в реальном времени из WMO SYNOP/METAR (или оперативного анализа GFS 00Z/12Z F000, который уже есть в парсере AI-SU!).\n"
        "  3. Graceful Degradation при обрыве связи: если 1–5 внешних точек недоступны, их поля передаются как NaN — GBDT нативно\n"
        "     уходят по запасным ветвям (деградация MAE ≤ +0.08..+0.15°C вместо падения сервиса).\n"
        "  4. ТЕКУЩИЙ СТАТУС В РЕПОЗИТОРИИ: в AI-SU уже работают оффлайн/батч-публикатор `scripts/sync_weather_ml_to_dwh.py`,\n"
        "     9 растровых слоёв карты, API `/api/weather/ml/*` и интеграция в Decision Agent (на последнем синхронном общестрановом срезе\n"
        "     архива без «зомби-станций» — дата anchor_ts выбирается автоматически при охвате >= 115 активных станций РК).\n"
        "     Следующий операционный спринт — подключение cron-демона 23:05 для live-пополнения строки дня t из WIS2Box + METAR.",
        bg="FEF2F2", border="B91C1C",
    )

    h2(doc, "7.2. Бюджет диска, RAM, латентности и сводка продакшн-контура (единый реестр 67 файлов)")
    eng_line = ", ".join(f"{eng}: {v['cnt']} ф. ({v['mb']:.2f} МБ)" for eng, v in eng_summary.items())
    infra_rows = [
        ["Модели на диске (models/)", f"{audit['model_files_count']} файлов ({audit['total_models_size_mb']:.2f} МБ): {eng_line} — строго 1-в-1 с Табл. 5.6"],
        ["Потребление RAM в FastAPI-воркере", "~220–280 МБ (температура + осадки + ветер) или ~700–850 МБ при одновременной загрузке всех 67 файлов; кэш готового прогноза 139 ст. в _cached_station_forecasts() < 2 МБ RAM"],
        ["Время инференса на CPU (без GPU)", "Холодный прогон 139 ст. × 24 головы + генерация 8 COG GeoTIFF (168×64) + wind_10m JSON = 8.75 с; тёплый расчёт в RAM < 0.25 с; HTTP GET /api/weather/ml/* < 5 мс"],
        ["FastAPI REST API (backend/weather/routes.py)", "GET /api/weather/ml/summary | /stations?q=Almaty&region=...&basin_only=true | /forecast/{station_id} | /point?lat=&lon= | /alerts?min_prob=0.25 + тайлы /tiles/ai_su_fusion_v4-... & /vectors/..."],
        ["PostgreSQL DWH (src/dwh/schema.py, weather_ml.py)", "4 таблицы + 2 представления (см. точную DDL-схему в разд. 7.3) + регистрация в dim_forecast_model / fact_forecast_run / fact_forecast_artifact"],
        ["Decision Agent (semantic_query_engine.py)", "Концепт 'forecast' расширен RU/KK/EN терминами; исполнитель _forecast() возвращает прогнозы AI-SU Fusion v4.0 по городам/областям РК + активные предупреждения"],
        ["Верификация интеграции (CI)", "17/17 pytest PASSED (12/12 test_weather_api.py + 5/5 test_weather_ml_integration.py, включая проверку отсутствия зомби-станций и обратного лапса высоты IDW) + frontend tsc --noEmit = 0 ошибок; UI-шаблон и CSS не затронуты"],
    ]
    add_table(doc, ["Компонент продакшна AI-SU", "Точная техническая спецификация и замеры"], infra_rows, font_size=7.2, left_cols={0, 1})
    tbl_count += 1

    h2(doc, "7.3. Точные SQL DDL-схемы таблиц DWH (AI-For-Energy-parser/src/dwh/schema.py)")
    code_box(
        doc,
        "PostgreSQL DWH (hydro_dwh, порт 5433) — колонки, типы данных, первичные и внешние ключи:",
        "CREATE TABLE IF NOT EXISTS dim_weather_ml_station (\n"
        "  station_id TEXT PRIMARY KEY, wmo_id TEXT, station_name TEXT NOT NULL, region_ru TEXT NOT NULL,\n"
        "  macro_region TEXT NOT NULL, source_network TEXT NOT NULL, in_balkhash_alakol_basin BOOLEAN NOT NULL DEFAULT FALSE,\n"
        "  latitude DOUBLE PRECISION NOT NULL, longitude DOUBLE PRECISION NOT NULL, elevation_m DOUBLE PRECISION,\n"
        "  created_at TIMESTAMPTZ DEFAULT NOW(), updated_at TIMESTAMPTZ DEFAULT NOW()\n"
        "); -- PK: (station_id); INDEX idx_weather_ml_station_region ON (region_ru, macro_region)\n\n"
        "CREATE TABLE IF NOT EXISTS fact_weather_ml_daily_observation (\n"
        "  station_id TEXT NOT NULL REFERENCES dim_weather_ml_station(station_id) ON DELETE CASCADE,\n"
        "  obs_date DATE NOT NULL, tavg_c DOUBLE PRECISION, tmin_c DOUBLE PRECISION, tmax_c DOUBLE PRECISION,\n"
        "  prcp_mm DOUBLE PRECISION, wspd_ms DOUBLE PRECISION, pres_hpa DOUBLE PRECISION,\n"
        "  rhum_evening_pct DOUBLE PRECISION, dwpt_evening_c DOUBLE PRECISION, wmo_coco_evening INTEGER,\n"
        "  PRIMARY KEY (station_id, obs_date)\n"
        ");\n\n"
        "CREATE TABLE IF NOT EXISTS fact_weather_ml_forecast_daily (\n"
        "  run_id TEXT NOT NULL, model_version TEXT NOT NULL,\n"
        "  station_id TEXT NOT NULL REFERENCES dim_weather_ml_station(station_id) ON DELETE CASCADE,\n"
        "  base_date DATE NOT NULL, valid_date_24h DATE NOT NULL,\n"
        "  tavg_24h_c DOUBLE PRECISION, tavg_48h_c DOUBLE PRECISION, tavg_72h_c DOUBLE PRECISION,\n"
        "  tmin_24h_c DOUBLE PRECISION, tmax_24h_c DOUBLE PRECISION, wspd_24h_ms DOUBLE PRECISION,\n"
        "  pres_24h_hpa DOUBLE PRECISION, rhum_24h_pct DOUBLE PRECISION, dwpt_24h_c DOUBLE PRECISION, prcp_24h_mm DOUBLE PRECISION,\n"
        "  precip_phase_24h TEXT, p_dry DOUBLE PRECISION, p_rain DOUBLE PRECISION, p_sleet DOUBLE PRECISION, p_snow DOUBLE PRECISION,\n"
        "  sky_state_24h TEXT, p_sky_clear DOUBLE PRECISION, p_sky_cloudy DOUBLE PRECISION, p_sky_wet_fog DOUBLE PRECISION,\n"
        "  p_frost DOUBLE PRECISION, p_precip_01mm DOUBLE PRECISION, p_heavy_precip_5mm DOUBLE PRECISION, p_strong_wind_10ms DOUBLE PRECISION,\n"
        "  p_heat_30c DOUBLE PRECISION, p_heat_35c DOUBLE PRECISION, p_cold_m20c DOUBLE PRECISION, p_cold_m25c DOUBLE PRECISION,\n"
        "  p_fog DOUBLE PRECISION, p_icing DOUBLE PRECISION, p_blizzard DOUBLE PRECISION, p_gale_15ms DOUBLE PRECISION,\n"
        "  alert_count INTEGER NOT NULL DEFAULT 0, active_alerts JSONB NOT NULL DEFAULT '[]'::jsonb,\n"
        "  PRIMARY KEY (run_id, station_id)\n"
        "); -- VIEWS: vw_latest_weather_ml_forecasts, vw_weather_ml_active_alerts\n\n"
        "CREATE TABLE IF NOT EXISTS fact_weather_ml_benchmark_metric (\n"
        "  metric_key TEXT PRIMARY KEY, model_version TEXT NOT NULL, benchmark_suite TEXT NOT NULL, payload JSONB NOT NULL\n"
        ");",
        bg="F8FAFC", border="1D3557",
    )

    h2(doc, "7.4. Сквозной контракт передачи прогнозов в гидрологический и гидроэнергетический контур (Стадия 1 → Стадия 2–3)")
    body(
        doc,
        "Чтобы закрыть связь между Разделом 1 (гидроэнергетическая цель) и продакшн-слоем DWH, фиксируется чёткий SQL-контракт агрегации "
        "метеопрогнозов 42 станций Балхаш-Алакольского бассейна (in_balkhash_alakol_basin = TRUE) в экзогенные входные векторы "
        "для гидрологических и ГЭС-моделей (Капшагайская ГЭС, Мойнакская ГЭС, гидропосты из существующих таблиц vw_hpp_hydrology_daily и bridge_hpp_hydrology_station)."
    )
    code_box(
        doc,
        "Контракт агрегации Weather ML → Гидрологический баланс (Q, H) → Гидроэнергопотенциал (P_ГЭС):",
        "-- Входной SQL-запрос для Стадии 2 (Гидрологический модуль прогноза ΔQ, ΔH и P_ГЭС):\n"
        "SELECT valid_date_24h,\n"
        "  AVG(GREATEST(tavg_24h_c, 0.0)) FILTER (WHERE elevation_m >= 1500) AS mountain_pdd_melt_c,   -- индекс таяния (PDD)\n"
        "  AVG(prcp_24h_mm * p_rain)                                          AS basin_liquid_rain_mm, -- мгновенный дождевой сток\n"
        "  AVG(prcp_24h_mm * p_snow)                                          AS basin_swe_gain_mm,    -- прирост снежного запаса\n"
        "  AVG(0.6108*EXP(17.27*tavg_24h_c/(tavg_24h_c+237.3))\n"
        "    - 0.6108*EXP(17.27*dwpt_24h_c/(dwpt_24h_c+237.3)))               AS reservoir_vpd_kpa,    -- драйвер испарения (кПа)\n"
        "  MAX(p_heavy_precip_5mm)                                            AS max_flood_rain_prob,\n"
        "  MAX(p_cold_m20c)                                                   AS max_ice_jam_prob\n"
        "FROM vw_latest_weather_ml_forecasts\n"
        "WHERE in_balkhash_alakol_basin = TRUE GROUP BY valid_date_24h;\n\n"
        "СТАТУС РЕАЛИЗАЦИИ (честно): Стадия 1 (24 метеопрогноза -> vw_latest_weather_ml_forecasts + 9 слоёв COG карты + API + Агент)\n"
        "РЕАЛИЗОВАНА и покрыта тестами (17/17 pytest). Стадия 2–3 (прямая модель предсказания Q_t+k, H_t+k и P_ГЭС = η·ρ·g·Q·H на стыке\n"
        "vw_latest_weather_ml_forecasts JOIN vw_hpp_hydrology_daily) зафиксирована данным контрактом как следующий этап внедрения AI-SU.",
        bg="F0F9F8", border="0F766E",
    )

    h2(doc, "7.5. Реальные JSON-контракты REST API (/api/weather/ml/forecast/{station_id} и /alerts — синхронный срез без зомби-станций)")
    live_manifest_path = ROOT / "AI-For-Energy-parser/storage/forecast/products/ai_su_fusion_v4/latest_manifest.json"
    live_fc_path = ROOT / "AI-For-Energy-parser/storage/forecast/products/ai_su_fusion_v4/latest_station_forecasts.json"
    live_manifest = json.loads(live_manifest_path.read_text(encoding="utf-8"))
    live_fc = json.loads(live_fc_path.read_text(encoding="utf-8"))
    sample_st = next((r for r in live_fc if str(r.get("station_id")) == "4317690"), live_fc[0])
    sample_st_compact = {
        k: sample_st.get(k)
        for k in [
            "run_id", "model_id", "model_version", "station_id", "wmo_id", "station_name",
            "region_ru", "macro_region", "in_balkhash_alakol_basin", "latitude", "longitude", "elevation_m",
            "base_date", "valid_date_24h", "tavg_24h_c", "tavg_48h_c", "tavg_72h_c", "tmin_24h_c", "tmax_24h_c",
            "wspd_24h_ms", "pres_24h_hpa", "rhum_24h_pct", "dwpt_24h_c", "prcp_24h_mm",
            "precip_phase_24h", "p_dry", "p_rain", "p_sleet", "p_snow", "sky_state_24h",
            "p_frost", "p_precip_01mm", "p_heavy_precip_5mm", "active_alerts", "alert_count",
        ]
    }
    all_live_alerts = []
    for r in live_fc:
        for a in r.get("active_alerts", []):
            if float(a.get("probability", 0.0)) >= 0.20:
                all_live_alerts.append({
                    "station_id": r["station_id"], "station_name": r["station_name"], "region_ru": r["region_ru"],
                    "base_date": r["base_date"], "valid_date_24h": r["valid_date_24h"],
                    "tavg_24h_c": r["tavg_24h_c"], "precip_phase_24h": r["precip_phase_24h"], **a,
                })
    all_live_alerts.sort(key=lambda x: x["probability"], reverse=True)
    alerts_sample = {
        "schema_version": 1,
        "model_id": "ai_su_fusion_v4",
        "run_id": live_manifest["run_id"],
        "active_station_count": live_manifest["station_count"],
        "excluded_stale_station_count": live_manifest.get("excluded_stale_station_count", 0),
        "total": len(all_live_alerts),
        "items": all_live_alerts[:1],
    }
    code_box(
        doc,
        f"Реальные ответы API из синхронного прогона {live_manifest['run_id']} ({live_manifest['station_count']} активных станций на единую дату {sample_st['base_date']}, отсеяно {live_manifest.get('excluded_stale_station_count', 0)} устаревших/зомби-станций):",
        f"Пример 1 — GET /api/weather/ml/forecast/{sample_st['station_id']} ({sample_st['station_name']}, {sample_st['elevation_m']} м):\n"
        + json.dumps(sample_st_compact, ensure_ascii=False, indent=2)
        + "\n\nПример 2 — GET /api/weather/ml/alerts?min_prob=0.20&limit=1:\n"
        + json.dumps(alerts_sample, ensure_ascii=False, indent=2),
        bg="F8FAFC", border="4338CA",
    )

    h2(doc, "7.6. Пошаговый алгоритм инференс-воркера (23:05 UTC+5) и формула IDW-интерполяции растров")
    code_box(
        doc,
        "Алгоритм generate_latest_forecasts_and_publish() (backend/weather/ai_su_ml.py):",
        "ШАГ 1 [Синхронный срез и сборка X_t ∈ R^(N_active×311) в 23:05 UTC+5 — защита от «зомби-станций»]:\n"
        "  1.1 Выбор единой синхронной даты anchor_ts: последняя дата, на которую одновременно отчитались >= 115 станций РК.\n"
        "      Жёсткий фильтр df['date'] == anchor_ts исключает закрытые/устаревшие станции (например, 4337830 Ассы 2022-12-31),\n"
        "      исключая фейковые зимние алерты и мешанину сезонов в растрах (отсеянные ID пишутся в excluded_stale_station_ids).\n"
        "  1.2 Присоединение 14-дневных календарных лагов (Δdate == k) и вечернего среза UTC 0..18 (до 23:00 местного дня t).\n"
        "  1.3 Расчёт СЗ-4 / ЮЗ-3 адвекции с поправкой рельефа: T_sl = T + 0.0065·elev -> T_adv = mean(T_sl_NW4) − 0.0065·elev.\n"
        "  1.4 Присоединение дня t по 26 внешним точкам (live: WMO SYNOP/METAR/GFS F000) и 19 макроградиентов; порядок = all_kz_feature_schema.json.\n"
        "  1.5 Для PyTorch ResNet: загрузка Train-статистик из models/resnet_scaler_stats.npz (311 фич для температур; 310 фич без all-NaN wpgt для phase4).\n\n"
        "ШАГ 2 [Вызов ансамблей 24 голов на CPU (1-в-1 с 67 файлами на диске)]:\n"
        "  2.1 Температурный блок: tavg_24h/48h/tmin_24h -> 4-семейный ансамбль XGB + LGB + CB + РЕАЛЬНЫЙ PyTorch ResNet (.pt)\n"
        "      с точными весами SLSQP из Табл. 5.4 (ResNet: 0.6188 / 0.5634 / 0.3524); tavg_72h и tmax_24h -> XGB+LGB+CB.\n"
        "      При use_delta (tavg_24h, tavg_48h) -> ŷ = y_t + Σ w_k·f_k(X_t).\n"
        "  2.2 Спектр непрерывных величин (Wspd, ΔPres, RH, ΔDwpt, log1p(Prcp)): XGB + CB, для осадков -> exp(ŷ) − 1, клип RH∈[0,100], Wspd≥0.\n"
        "  2.3 Мультиклассовые головы: phase4 -> 4-семейный Softmax XGB(0.178)+LGB(0.535)+CB(0.136)+ResNet(.pt, 0.151);\n"
        "      sky_state_3c -> Softmax 3: XGB(0.55)+CB(0.45).\n"
        "  2.4 12 бинарных рисков: 4 базовых (frost/precip/heavy/wind) -> сериализованная 3-GBDT Триада XGB(0.386)+LGB(0.341)+CB(0.273);\n"
        "      8 спектральных (heat/cold/fog/icing/blizzard/gale) -> XGB(0.55)+CB(0.45); сравнение с едиными τ* из Табл. 5.4 -> active_alerts.\n\n"
        "ШАГ 3 [Пространственная IDW-интерполяция с прямым И обратным восстановлением рельефа в COG GeoTIFF (0.25°, 168×64, EPSG:4326)]:\n"
        "  Область РК: lon ∈ [46.0, 88.0], lat ∈ [40.0, 56.0], шаг 0.25° (168×64 пикселей).\n"
        "  Для каждого узла сетки (lat, lon) и станции (lat_j, lon_j):\n"
        "    d_j² = (lat − lat_j)² + ((lon − lon_j) · cos(lat))² + 0.08,    w_j = 1 / (d_j²)^1.35\n"
        "  Для температурных полей (γ = 0.0065 °C/м) — ПРЯМОЕ приведение и ОБРАТНАЯ проекция на рельеф:\n"
        "    1) Прямое приведение станций к 350 м:      v_j* = v_j + γ · (elev_j − 350.0)\n"
        "    2) Интерполяция приведённого поля и высот: Grid_ref = Σ(w_j·v_j*)/Σw_j,   Grid_elev = Σ(w_j·elev_j)/Σw_j\n"
        "    3) Обратный спуск на реальную высоту узла: Grid(lat, lon) = Grid_ref − γ · (Grid_elev − 350.0)\n"
        "       (Grid_elev по 120+ станциям служит лёгким прокси рельефа до подключения полного 30-м растра SRTM/Copernicus DEM.)\n"
        "  Сохранение 8 COG GeoTIFF + wind_10m JSON с SHA-256 -> latest_manifest.json + upsert в PostgreSQL DWH.",
        bg="FEFCE8", border="B45309",
    )

    # =========================================================================
    # SECTION 8: EMPIRICAL EVIDENCE, VISUAL DIAGNOSTICS & GRANULAR BREAKDOWNS
    # =========================================================================
    h1(doc, "8. Верифицированные экспериментальные результаты, EDA и гранулярная диагностика (Test 2025–2026)")
    h2(doc, "8.1. Сравнение областей РК: эффект v1 → v4.0 ULTIMATE (ликвидация провала Севера и Запада)")
    add_table(
        doc,
        ["Область / Регион РК (14 чистых регионов)", "Станций", "N (Test)", "MAE Fusion v4.0", "MAE Инерция", "Hit ±2.5°C", "Skill (%)"],
        [
            [r.region_ru, str(r.stations), str(r.test_rows), f"{r.fusion_mae_degc:.3f}°C", f"{r.persistence_mae_degc:.3f}°C", f"{r.hit_within_2_5c_pct:.2f}%", f"+{r.skill_vs_pers_pct:.2f}%"]
            for r in per_reg.itertuples()
        ],
        font_size=7.5,
    )
    tbl_count += 1

    h2(doc, "8.2. Натурная верификация 3-часовых сроков SYNOP (+3ч .. +168ч, без синтетических +1ч/+2ч)")
    add_table(
        doc,
        ["Горизонт SYNOP", "MAE (°C)", "RMSE (°C)", "R² (%)", "Hit ±2.5°C", "Hit ±3.0°C", "Frost Acc", "Frost F1"],
        [
            [r.horizon_label, f"{r.mae_degc:.3f}", f"{r.rmse_degc:.3f}", f"{r.r2_pct:.2f}%", f"{r.acc_within_2_5c_pct:.1f}%", f"{r.acc_within_3_0c_pct:.1f}%", f"{r.frost_accuracy_pct:.2f}%", f"{r.frost_f1_pct:.2f}%"]
            for r in synop_true.itertuples()
        ],
        font_size=7.5,
    )
    tbl_count += 1

    h2(doc, "8.3. Гранулярные таблицы по 12 месяцам, 4 высотным поясам и Top-10 станциям")
    add_table(
        doc,
        ["Месяц", "N (Test)", "MAE (°C)", "RMSE", "Bias (°C)", "Hit ±2.5°C", "Инерция", "Skill (%)", "R² (%)"],
        [
            [r.month, str(r.n_test), f"{r.mae_degc:.3f}", f"{r.rmse_degc:.3f}", f"{r.bias_degc:+.3f}", f"{r.hit_2_5c_pct:.1f}%", f"{r.pers_mae_degc:.3f}", f"+{r.skill_vs_pers_pct:.1f}%", f"{r.r2_pct:.1f}%"]
            for r in by_month.itertuples()
        ],
        font_size=7.4,
    )
    tbl_count += 1
    add_table(
        doc,
        ["Высотный пояс РК", "Станций", "N (Test)", "MAE (°C)", "RMSE", "Hit ±2.5°C", "Skill (%)", "R² (%)"],
        [
            [r.elevation_belt, str(r.stations), str(r.n_test), f"{r.mae_degc:.3f}", f"{r.rmse_degc:.3f}", f"{r.hit_2_5c_pct:.1f}%", f"+{r.skill_vs_pers_pct:.1f}%", f"{r.r2_pct:.2f}%"]
            for r in by_elev.itertuples()
        ],
        font_size=7.5,
    )
    tbl_count += 1
    add_table(
        doc,
        ["Фаза осадков (+24ч, N=36 687)", "Support", "Доля", "OvR AUC", "MAP F1", "BAL F1", "Prec (MAP)", "Rec (MAP)", "ECE"],
        [
            [r.class_ru, f"{r.test_support:,}", f"{r.test_share_pct:.1f}%", f"{r.roc_auc_ovr:.4f}", f"{r.map_f1_pct:.2f}%", f"{r.bal_f1_pct:.2f}%", f"{r.map_precision_pct:.1f}%", f"{r.map_recall_pct:.1f}%", f"{r.ece:.4f}"]
            for r in phase_df.itertuples()
        ],
        font_size=7.4,
    )
    tbl_count += 1

    # Embed all key verified visual diagnostics (cleanly numbered)
    h2(doc, "8.4. Полный пакет верифицированных графиков диагностики, EDA, абляции и результатов")
    figs = [
        (ALL_KZ_DIR / "figures/01_eda_all_kz_map_and_donut.png", "Рис. 3. Карта 139 метеостанций Казахстана и распределение по областям."),
        (ALL_KZ_DIR / "figures/02_eda_completeness_heatmap_and_splits.png", "Рис. 4. Полнота рядов 2000–2026 и 4 хронологических сплита Zero-Leakage."),
        (ALL_KZ_DIR / "figures/05_eda_climate_zones_and_elevation_lapse.png", "Рис. 5. Годовой ход в 4 климатических зонах и высотный градиент (-21..3017 м)."),
        (ALL_KZ_DIR / "figures/06_eda_correlation_heatmap_and_advection_hexbin.png", "Рис. 6. Корреляционная матрица и физика СЗ-адвекции воздушных масс."),
        (BASIN_DIR / "figures/13_all_models_leaderboard_temp_24h_48h_72h.png", "Рис. 7. Лидерборд 13 моделей из 5 семейств (+24/+48/+72ч)."),
        (BASIN_DIR / "figures/15_extreme_regimes_and_residual_diversity.png", "Рис. 8. Ошибки в экстремальных режимах и корреляция остатков (синергия GBDT + PyTorch)."),
        (BASIN_DIR / "figures/17_hybrid_fusion_weights_and_pareto_frontier.png", "Рис. 9. Веса Hybrid Fusion и Парето-фронт «Скорость vs Точность» на RTX 5070."),
        (BASIN_DIR / "figures/18_l1_l2_regularization_and_95pct_accuracy_suite.png", "Рис. 10. Абляция L1/L2-регуляризации (сокращение Overfit Gap в 2.2×)."),
        (BASIN_DIR / "figures/21_reviewer_audit_stress_test_and_ece.png", "Рис. 11. Стресс-тест пограничных заморозков [-5, +5]°C и аудит ECE (сырые L1/L2 vs Isotonic)."),
        (BASIN_DIR / "figures/22_upwind_kz_ring_16points_breakthrough.png", "Рис. 12. Прорыв качества после подключения трансграничного кольца (-20.1% MAE)."),
        (BASIN_DIR / "figures/19_hourly_1h_to_168h_accuracy_and_error_curves.png", "Рис. 13. Натурные кривые точности SYNOP от +3 часов до +168 часов."),
        (ALL_KZ_DIR / "figures/07_results_models_leaderboard_and_horizons.png", "Рис. 14. Всеказахстанский лидерборд v4.0 ULTIMATE (+24/+48/+72ч, PyTorch ResNet 1.334°C, Fusion 1.286°C)."),
        (ALL_KZ_DIR / "figures/08_results_per_region_mae_and_hit_rate.png", "Рис. 15. MAE (Инерция vs AI-SU Fusion v4.0) и Hit ±2.5°C по всем 14 чистым областям РК."),
        (ALL_KZ_DIR / "figures/09_results_actual_vs_predicted_2025_4cities.png", "Рис. 16. Факт vs Прогноз AI-SU v4.0 за 2025 год: Алматы, Астана, Шымкент, Атырау."),
        (ALL_KZ_DIR / "figures/10_results_error_by_season_regime_and_residuals.png", "Рис. 17. Ошибки по сезонам, экстремальным режимам и распределение остатков (Bias ≈ 0.0°C)."),
        (ALL_KZ_DIR / "figures/11_results_classification_summary_and_calibration_curve.png", "Рис. 18. Классификация v4.0 и диаграмма калибровки вероятностей (ECE = 0.0070)."),
        (ALL_KZ_DIR / "figures/12_results_top25_feature_importances.png", "Рис. 19. Top-25 наиболее значимых признаков из 311 фич (вечерний срез, адвекция, 26-точ. радар)."),
        (ALL_KZ_DIR / "figures/13_granular_monthly_and_elevation_metrics.png", "Рис. 20. Гранулярная точность по всем 12 месяцам года и 4 высотным поясам РК."),
        (ALL_KZ_DIR / "figures/14_granular_key_cities_and_best_worst_stations.png", "Рис. 21. Точность по 12 ключевым городам и Top-10 самых точных / сложных станций."),
        (ALL_KZ_DIR / "figures/15_moe_global_vs_5_regional_experts.png", "Рис. 22. Global + 5 Regional MoE Experts поверх v4.0 по температуре и осадкам."),
        (ALL_KZ_DIR / "figures/16_precip_phase_4class_rain_sleet_snow.png", "Рис. 23. 4-классовая модель фазы осадков (матрица ошибок, OvR AUC/F1, сезонный ход 2025–2026)."),
        (ALL_KZ_DIR / "figures/17_full_weather_spectrum_kazakhstan.png", "Рис. 24. Полный 24-компонентный спектр погоды Казахстана (8 непрерывных величин + 13 явлений)."),
    ]
    for p, cap in figs:
        if add_fig(doc, p, cap, width_in=6.55):
            fig_count += 1

    # Save DOCX + Alias + Sync to docs/weather_ml/ and Learning/
    doc.save(str(DOCX_OUT))
    shutil.copy2(DOCX_OUT, DOCX_ALIAS)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DOCX_OUT, DOCS_DIR / DOCX_OUT.name)
    if LEARNING_DIR.exists():
        shutil.copy2(DOCX_OUT, LEARNING_DIR / DOCX_OUT.name)
        shutil.copy2(DOCX_ALIAS, LEARNING_DIR / DOCX_ALIAS.name)

    # Convert to PDF via Microsoft Word COM
    pdf_out = DOCX_OUT.with_suffix(".pdf")
    pdf_alias = DOCX_ALIAS.with_suffix(".pdf")
    pdf_created = False
    try:
        ps_cmd = (
            f"$word = New-Object -ComObject Word.Application; $word.Visible = $false; "
            f"$doc = $word.Documents.Open('{str(DOCX_OUT)}'); "
            f"$doc.SaveAs([ref]'{str(pdf_out)}', [ref]17); "
            f"$doc.Close(); $word.Quit()"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=120)
        if res.returncode == 0 and pdf_out.exists():
            pdf_created = True
            shutil.copy2(pdf_out, pdf_alias)
            shutil.copy2(pdf_out, DOCS_DIR / pdf_out.name)
            if LEARNING_DIR.exists():
                shutil.copy2(pdf_out, LEARNING_DIR / pdf_out.name)
                shutil.copy2(pdf_alias, LEARNING_DIR / pdf_alias.name)
    except Exception:
        pass

    # Write comprehensive Markdown TDD mirror
    md_parts = [
        "# AI-SU Hybrid Weather Fusion v4.0 ULTIMATE — Technical Design Document (TDD)\n\n",
        f"- **Версия:** `ai_su_fusion_v4` (`4.0-ultimate`) | **Охват:** 139 станций РК (`1 046 925` сут., 2000–2026)\n",
        f"- **Признаки:** ровно **311** (`all_kz_feature_schema.json`) | **Таргеты:** **24** головы | **Модели на диске:** **{audit['model_files_count']}** файлов (`{audit['total_models_size_mb']} МБ`)\n",
        f"- **PyTorch ResNet:** `{audit['resnet_param_count']:,}` обучаемых параметров (`Embedding(141,16) → 256 → 2×ResBlock → Head`)\n",
        f"- **SLSQP-веса (`tavg_24h` на Val_Calib 2024):** `{fw['tavg_24h']}`\n",
        f"- **SLSQP-веса (`tavg_48h` / `tmin_24h` / `phase4`):** `{fw['tavg_48h']}` / `{fw['tmin_24h']}` / `{phase_sum['fusion_weights']}`\n",
        "- **Сплиты (Zero Leakage):** `Train (2000–22) = 887 269` | `Val_ES (2023) = 49 456` | `Val_Calib (2024) = 47 549` | `Test (2025–26) = 62 651`\n",
        "- **Live-ограничение NASA POWER (2–3 дн. лаг):** в 23:05 UTC+5 все 26 внешних точек заменяются на оперативные сводки WMO SYNOP/METAR / GFS F000; при обрыве отдельных точек GBDT деградируют нативно по NaN.\n",
        f"- **Полный Word/PDF TDD:** `{DOCX_OUT.name}` ({round(DOCX_OUT.stat().st_size/1024/1024,2)} МБ, {fig_count} схем/графиков, {tbl_count} инженерных таблиц).\n",
    ]
    MD_OUT.write_text("".join(md_parts), encoding="utf-8")
    shutil.copy2(MD_OUT, DOCS_DIR / MD_OUT.name)
    if LEARNING_DIR.exists():
        shutil.copy2(MD_OUT, LEARNING_DIR / MD_OUT.name)

    print({
        "status": "TDD_FULL_ENGINEERING_DOC_COMPLETE",
        "docx_path": DOCX_OUT.as_posix(),
        "docx_size_mb": round(DOCX_OUT.stat().st_size / (1024 * 1024), 2),
        "pdf_created": pdf_created,
        "pdf_path": pdf_out.as_posix() if pdf_created else None,
        "features_verified": len(feats),
        "models_inventoried": audit["model_files_count"],
        "figures_embedded": fig_count,
        "tables_embedded": tbl_count,
        "wall_seconds": round(time.perf_counter() - t0, 2),
    })


if __name__ == "__main__":
    main()
