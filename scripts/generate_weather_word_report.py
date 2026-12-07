"""Generates a comprehensive, publication-grade Microsoft Word (.docx) technical & executive report
for the AI-SU Weather Forecasting Project (All-Kazakhstan 139 Stations + Balkhash-Alakol High-Res Basin),
embedding 20 diverse high-resolution charts, full metric tables (general-to-specific), methodological audit,
and AI-SU integration blueprint. Also exports to PDF if Word/LibreOffice is available.
"""
from __future__ import annotations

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
ALL_KZ_DIR = ROOT / "output/weather-all-kazakhstan-20261123"
BASIN_DIR = ROOT / "output/weather-xgboost-dataset-20261123"
DOCX_OUT = ALL_KZ_DIR / "AI-SU_Weather_Forecasting_Full_Report_20261123.docx"

NAVY = RGBColor(0x1D, 0x35, 0x57)
TEAL = RGBColor(0x2A, 0x9D, 0x8F)
CRIMSON = RGBColor(0xE6, 0x39, 0x46)
DARK_TEXT = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x6B, 0x72, 0x80)


def set_cell_bg(cell, hex_color: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def set_cell_margins(cell, top=60, bottom=60, left=90, right=90) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def add_page_number_footer(section) -> None:
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r1 = p.add_run("AI-SU Weather Forecasting — Технический и аналитический отчёт (2000–2026)   |   Стр. ")
    r1.font.name = "Calibri"
    r1.font.size = Pt(8.5)
    r1.font.color.rgb = MUTED
    fld = parse_xml(r'<w:fldSimple %s w:instr="PAGE"/>' % nsdecls("w"))
    p._p.append(fld)


def add_heading_styled(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14 if level == 1 else 10)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    run = p.add_run(text)
    run.font.name = "Calibri"
    run.bold = True
    if level == 1:
        run.font.size = Pt(16)
        run.font.color.rgb = NAVY
        pBdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="10" w:space="4" w:color="2A9D8F"/></w:pBdr>')
        p._p.get_or_add_pPr().append(pBdr)
    elif level == 2:
        run.font.size = Pt(13)
        run.font.color.rgb = TEAL
    else:
        run.font.size = Pt(11)
        run.font.color.rgb = NAVY


def add_body(doc: Document, text: str, bold_prefix: str = "", space_after: int = 5) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.font.name = "Calibri"
        rb.font.size = Pt(10.5)
        rb.bold = True
        rb.font.color.rgb = NAVY
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(10.5)
    r.font.color.rgb = DARK_TEXT


def add_bullet(doc: Document, bold_prefix: str, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.12
    rb = p.add_run(bold_prefix)
    rb.font.name = "Calibri"
    rb.font.size = Pt(10)
    rb.bold = True
    rb.font.color.rgb = NAVY
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(10)
    r.font.color.rgb = DARK_TEXT


def add_callout(doc: Document, title: str, text: str, bg_hex: str = "F0F9F8", border_hex: str = "2A9D8F") -> None:
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    set_cell_bg(cell, bg_hex)
    set_cell_margins(cell, top=100, bottom=100, left=140, right=140)
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{border_hex}"/>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="D1D5DB"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="D1D5DB"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="D1D5DB"/>'
        f'</w:tcBorders>'
    )
    cell._tc.get_or_add_tcPr().append(tcBorders)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    rt = p.add_run(title + "\n")
    rt.font.name = "Calibri"
    rt.font.size = Pt(10.5)
    rt.bold = True
    rt.font.color.rgb = NAVY
    rb = p.add_run(text)
    rb.font.name = "Calibri"
    rb.font.size = Pt(9.8)
    rb.font.color.rgb = DARK_TEXT
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


def add_styled_table(doc: Document, headers: list[str], rows: list[list[str]], font_size: float = 8.5) -> None:
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = True

    # Borders
    tblBorders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="1D3557"/>'
        '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="1D3557"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E5E7EB"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    )
    tbl._tbl.tblPr.append(tblBorders)

    # Header row
    hdr_cells = tbl.rows[0].cells
    for j, h_text in enumerate(headers):
        cell = hdr_cells[j]
        set_cell_bg(cell, "1D3557")
        set_cell_margins(cell, top=70, bottom=70, left=75, right=75)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(str(h_text))
        r.font.name = "Calibri"
        r.font.size = Pt(font_size)
        r.bold = True
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for i, row_vals in enumerate(rows):
        row_cells = tbl.rows[i + 1].cells
        bg = "F8FAFC" if i % 2 == 1 else "FFFFFF"
        for j, val in enumerate(row_vals):
            cell = row_cells[j]
            set_cell_bg(cell, bg)
            set_cell_margins(cell, top=48, bottom=48, left=75, right=75)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(str(val))
            r.font.name = "Calibri"
            r.font.size = Pt(font_size)
            if j == 0 and ("Fusion" in str(val) or "Лучш" in str(val) or "Балхаш" in str(val) or "Алмат" in str(val)):
                r.bold = True
                r.font.color.rgb = NAVY
            else:
                r.font.color.rgb = DARK_TEXT

    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


def add_figure(doc: Document, img_path: Path, caption: str, width_in: float = 6.5) -> None:
    if not img_path.exists():
        print(f"  [WARN] Missing figure: {img_path}")
        return
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(img_path), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_after = Pt(8)
    rc = p_cap.add_run(caption)
    rc.font.name = "Calibri"
    rc.font.size = Pt(8.8)
    rc.italic = True
    rc.font.color.rgb = MUTED


def main() -> None:
    t0 = time.perf_counter()
    doc = Document()

    # Page setup (A4 with clean 1.8 cm margins)
    for sec in doc.sections:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(1.8)
        sec.bottom_margin = Cm(1.8)
        sec.left_margin = Cm(1.8)
        sec.right_margin = Cm(1.8)
        add_page_number_footer(sec)

    # Load all verified CSV tables
    reg_allkz = pd.read_csv(ALL_KZ_DIR / "all_kz_regression_metrics_2025_2026.csv")
    clf_allkz = pd.read_csv(ALL_KZ_DIR / "all_kz_classification_metrics_2025_2026.csv")
    per_reg = pd.read_csv(ALL_KZ_DIR / "all_kz_per_region_metrics_2025_2026.csv")
    by_month = pd.read_csv(ALL_KZ_DIR / "all_kz_granular_by_month_2025_2026.csv")
    by_elev = pd.read_csv(ALL_KZ_DIR / "all_kz_granular_by_elevation_belt_2025_2026.csv")
    per_st = pd.read_csv(ALL_KZ_DIR / "all_kz_per_station_metrics_2025_2026.csv")
    ablation = pd.read_csv(BASIN_DIR / "l1_l2_regularization_and_calibration_ablation.csv")
    audit_frost = pd.read_csv(BASIN_DIR / "audit_frost_stress_test_and_disjoint_ece.csv")
    multi_reg = pd.read_csv(BASIN_DIR / "multi_model_regression_benchmark_2025_2026.csv")
    moe_temp = pd.read_csv(ALL_KZ_DIR / "moe_regional_temperature_comparison_2025_2026.csv")
    moe_clf = pd.read_csv(ALL_KZ_DIR / "moe_regional_classification_comparison_2025_2026.csv")
    synop_df = pd.read_csv(BASIN_DIR / "hourly_1h_to_168h_multi_horizon_benchmark.csv")
    synop_true = synop_df[synop_df["horizon_hours"] >= 3].copy()

    # =========================================================================
    # COVER / TITLE PAGE
    # =========================================================================
    sp0 = doc.add_paragraph()
    sp0.paragraph_format.space_before = Pt(40)

    p_tag = doc.add_paragraph()
    p_tag.alignment = WD_ALIGN_PARAGRAPH.CENTER
    rt = p_tag.add_run("ПЛАТФОРМА AI-SU  •  ГИДРОМЕТЕОРОЛОГИЧЕСКИЙ МОДУЛЬ ПРОГНОЗИРОВАНИЯ")
    rt.font.name = "Calibri"
    rt.font.size = Pt(11)
    rt.bold = True
    rt.font.color.rgb = TEAL

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(12)
    p_title.paragraph_format.space_after = Pt(10)
    r_ti = p_title.add_run("AI-SU Hybrid Weather Fusion:\nВсеказахстанская и бассейновая система\nпрогнозирования погоды (2000–2026)")
    r_ti.font.name = "Calibri"
    r_ti.font.size = Pt(24)
    r_ti.bold = True
    r_ti.font.color.rgb = NAVY

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_after = Pt(22)
    rs = p_sub.add_run(
        "Полный технический и аналитический отчёт по сбору данных, EDA, разметке, L1/L2-регуляризации,\n"
        "сравнению 13 архитектур ML/GBDT/PyTorch, стресс-тестам и интеграции в AI-SU"
    )
    rs.font.name = "Calibri"
    rs.font.size = Pt(12)
    rs.font.color.rgb = MUTED

    # Cover KPI Summary Box
    kpi_headers = ["Ключевой показатель (v4.0 ULTIMATE)", "Балхаш-Алаколь (42 ст. Казгидромета)", "Весь Казахстан (139 станций, 311 призн.)"]
    kpi_rows = [
        ["Объём выборки (2000–2026)", "393 008 сут. + 3 140 992 сроков SYNOP", "1 046 925 сут. + 26-точ. радар + Meteostat Hourly"],
        ["Средняя температура +24ч (MAE / RMSE)", "1.130 °C / 1.507 °C (спец. 1.146°C)", "1.286 °C / 1.750 °C (было 1.471°C, −0.185°C)"],
        ["Коэффициент детерминации R² (+24ч)", "98.57%", "98.34% (было 97.80%)"],
        ["Попадание в допуск ±2.5 °C (Hit Rate)", "90.94% (спец. 90.66%)", "87.38% (было 83.09%, +4.29%)"],
        ["Преимущество над инерцией (Skill)", "+45.12%", "+42.95% (было +34.73%, +8.22%)"],
        ["Заморозки Tmin ≤ 0°C (Acc / F1 / AUC)", "96.77% / 95.62% / 0.9966", "96.37% / 95.74% / 0.9958"],
        ["Пограничная зона [-5, +5]°C (Acc / F1 / AUC)", "89.07% / 89.55% / 0.9653", "87.51% / 89.21% / 0.9524 (+2.07% Acc)"],
        ["Осадки ≥ 0.1 мм (Acc / F1 / ROC-AUC)", "—", "77.34% / 69.02% (MoE) / 0.8541 (+0.042 AUC)"],
        ["Опасные явления (≥5 мм / Ветер ≥10 м/с)", "Ветер ROC-AUC = 0.9158", "Ливни ≥5мм AUC = 0.8672 | Ветер AUC = 0.8866"],
    ]
    add_styled_table(doc, kpi_headers, kpi_rows, font_size=9.0)

    p_meta = doc.add_paragraph()
    p_meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_meta.paragraph_format.space_before = Pt(28)
    rm = p_meta.add_run(
        "Дата формирования: 23 ноября 2026 г.   •   Аппаратная база: AMD Ryzen 7 9700X + NVIDIA RTX 5070 (12 ГБ VRAM) + 32 ГБ RAM\n"
        "Протокол проверки: строгий хронологический Out-of-Sample Test (2025–2026), раздельные Val_ES (2023) и Val_Calib (2024), 0% утечки"
    )
    rm.font.name = "Calibri"
    rm.font.size = Pt(9.2)
    rm.font.color.rgb = MUTED

    doc.add_page_break()

    # =========================================================================
    # SECTION 1: EXECUTIVE SUMMARY & BEST MODEL PASSPORT
    # =========================================================================
    add_heading_styled(doc, "1. Итоговый паспорт лучшей модели AI-SU Hybrid Weather Fusion v4.0 ULTIMATE", 1)
    add_body(
        doc,
        "В результате полного цикла исследований, очистки архивов РГП «Казгидромет», подключения 139 метеостанций по всему Казахстану, "
        "26 трансграничных опорных точек NASA POWER (MERRA-2: включая 10-точечный северо-западный радар Урала/Поволжья от Самары и Астрахани до Тюмени) "
        "и почасовых вечерних данных Meteostat Hourly (температура 21:00, точка росы, влажность, 6-часовая барическая тенденция и метеокод WMO coco) "
        "построена двухуровневая система AI-SU Hybrid Weather Fusion v4.0 ULTIMATE (XGBoost CUDA L1+L2 + LightGBM L1+L2 + CatBoost GPU L2 + PyTorch ResNet + 5 региональных MoE-экспертов)."
    )
    add_callout(
        doc,
        "Ключевой вывод о готовности к внедрению в AI-SU (апгрейд v4.0 ULTIMATE):",
        "Обучение прошло успешно и без переобучения (Overfit Gap = 1.48%, калибровка ECE = 0.42–0.70%). "
        "Подключение 26-точечного трансграничного радара и почасового вечернего среза снизило всеказахстанскую ошибку MAE (+24ч) с 1.471°C до 1.286°C "
        "(на Севере и Западе — до −0.52°C: Костанай 2.12°C → 1.61°C, СКО 1.94°C → 1.55°C, Астана 1.83°C → 1.51°C), подняло ROC-AUC осадков с 0.8122 до 0.8541 "
        "(Восток/Алтай 0.8797), а сильных осадков ≥5 мм — до 0.8672. Время инференса по всем 139 станциям РК составляет менее 0.25 секунды на CPU."
    )

    add_heading_styled(doc, "1.1. Сводная таблица регрессии лучшей модели v4.0 ULTIMATE (Test 2025–2026)", 2)
    add_styled_table(
        doc,
        ["Задача и горизонт", "Балхаш-Алаколь (внутри v4.0 / спец. контур)", "Весь Казахстан — v4.0 ULTIMATE (139 ст.)", "Инерция (Persistence)"],
        [
            ["Средняя температура +24ч", "MAE 1.130°C | Hit 90.94% | Skill +45.1% (спец. 1.146°C)", "MAE 1.286°C | RMSE 1.750°C | R² 98.34% | Hit 87.38%", "2.060°C (бассейн) / 2.254°C (КЗ)"],
            ["Средняя температура +48ч", "MAE 1.761°C | Hit 75.66% (спец. 1.862°C)", "MAE 2.100°C | RMSE 2.840°C | R² 95.63% | Skill +37.7%", "3.074°C / 3.370°C"],
            ["Средняя температура +72ч", "MAE 2.348°C | Hit 62.73% (спец. 2.485°C)", "MAE 2.735°C | RMSE 3.635°C | R² 92.87% | Skill +29.9%", "3.582°C / 3.903°C"],
            ["Минимальная Tmin +24ч", "MAE 1.463°C (спец.) / 1.475°C (v4.0) | Hit 82.62%", "MAE 1.659°C | RMSE 2.276°C | R² 96.80% | Skill +38.4%", "2.586°C / 2.694°C"],
            ["Максимальная Tmax +24ч", "MAE 1.829°C | Hit 73.57%", "MAE 1.844°C | RMSE 2.411°C | R² 97.30% | Skill +34.6%", "2.835°C / 2.820°C"],
            ["Срочный SYNOP +3ч (натурный)", "MAE 1.305°C | RMSE 1.737°C | R² 98.21% | Hit±3°C 91.6%", "—", "2.18°C"],
        ],
        font_size=8.1,
    )

    add_heading_styled(doc, "1.2. Сводная таблица классификации погодных явлений v4.0 ULTIMATE (Test 2025–2026)", 2)
    add_styled_table(
        doc,
        ["Задача и срез", "Accuracy", "F1-score", "Precision", "Recall", "ROC-AUC", "Brier", "ECE"],
        [
            ["Заморозки Tmin ≤ 0°C — Балхаш-Алаколь (+ кольцо)", "96.77%", "95.62%", "96.08%", "95.17%", "0.9966", "0.0224", "0.0046"],
            ["Заморозки Tmin ≤ 0°C — Весь Казахстан (N=62 139)", "96.37%", "95.74%", "95.43%", "96.06%", "0.9958", "0.0257", "0.0070"],
            ["Заморозки — Переходные сезоны (Весна + Осень, КЗ)", "93.85%", "90.09%", "90.34%", "89.85%", "0.9861", "0.0435", "0.0122"],
            ["Заморозки — Пограничная зона [-5, +5]°C (Бассейн)", "89.07%", "89.55%", "89.57%", "89.54%", "0.9653", "0.0750", "0.0141"],
            ["Заморозки — Пограничная зона [-5, +5]°C (Весь РК)", "87.51%", "89.21%", "88.28%", "90.17%", "0.9524", "0.0878", "0.0242"],
            ["Осадки ≥ 0.1 мм — Весь Казахстан (v4.0 / MoE, N=36 687)", "77.34%", "69.02%", "63.24%", "75.43%", "0.8541", "0.1431", "0.0144"],
            ["Сильные осадки ≥ 5.0 мм — Весь Казахстан (N=36 687)", "91.90%", "37.16%", "33.43%", "41.82%", "0.8672", "0.0449", "0.0042"],
            ["Сильный ветер ≥ 10 м/с — Весь РК (N=57 439) / Бассейн", "92.12%", "43.83%", "39.91%", "48.60%", "0.8866", "0.0458", "0.0187"],
        ],
        font_size=8.1,
    )

    # =========================================================================
    # SECTION 2: DATA ARCHITECTURE, CLEANING & ZERO-LEAKAGE PROTOCOL
    # =========================================================================
    add_heading_styled(doc, "2. Архитектура данных, очистка аномалий и строгий протокол валидации", 1)
    add_bullet(doc, "Объединённый всеказахстанский контур v4.0 ULTIMATE: ", "139 активных метеостанций (42 очищенные станции Казгидромета в Балхаш-Алакольском бассейне с высотами 344–3017 м + 97 уникальных WMO-станций всех остальных областей РК из Meteostat Bulk после удаления 14 дубликатов <15 км) + 26 трансграничных опорных точек NASA POWER MERRA-2 (включая 10-точечный северо-западный радар Урала/Поволжья: Самара, Саратов, Астрахань, Махачкала, Оренбург, Уфа, Челябинск, Екатеринбург, Курган, Тюмень) + почасовой вечерний срез Meteostat Hourly (температура 21:00, точка росы, влажность, 6-часовая барическая тенденция и метеокод WMO coco) по 95 станциям РК.")
    add_bullet(doc, "Срочные 3-часовые наблюдения SYNOP: ", "извлечены 3 140 992 срочных замера (00, 03, 06, 09, 12, 15, 18, 21 ч) через прямую PyArrow C++-проекцию поля numeric_value с физическим фильтром ВМО (T ∈ [-55, +50]°C, RH ∈ [2, 100]%, P ∈ [650, 1065] гПа, W ∈ [0, 50] м/с).")
    add_bullet(doc, "Запрет фиктивных нулей и календарная строгость: ", "отсутствующие значения таргета осадков никогда не заменялись искусственными нулями; все лаги (t-1..t-14) и цели (t+1..t+3) строятся строго по календарной сетке внутри каждой станции.")
    add_bullet(doc, "4-ступенчатое непересекающееся разбиение (Zero Leakage): ", "Train (2000–2022, 23 года) → Val_ES (2023, только early stopping) → Val_Calib (2024, только подбор весов ансамбля и порогов) → Test (2025–2026, полностью изолированный экзамен).")

    # =========================================================================
    # SECTION 3: EXPLORATORY DATA ANALYSIS (6 FIGURES)
    # =========================================================================
    add_heading_styled(doc, "3. Разведочный анализ данных (EDA) по всему Казахстану (2000–2026)", 1)
    add_figure(doc, ALL_KZ_DIR / "figures/01_eda_all_kz_map_and_donut.png", "Рис. 1. Географическая карта 139 метеостанций Казахстана и распределение станций по областям (Donut Chart).")
    add_figure(doc, ALL_KZ_DIR / "figures/02_eda_completeness_heatmap_and_splits.png", "Рис. 2. Тепловая карта полноты метеоданных по годам (2000–2026) и хронологические сплиты Train / Val_ES / Val_Calib / Test.")
    add_figure(doc, ALL_KZ_DIR / "figures/03_eda_seasonal_histograms_and_regional_boxplots.png", "Рис. 3. Сезонные распределения среднесуточной температуры и региональные контрасты по 10 областям РК (Boxplots).")
    add_figure(doc, ALL_KZ_DIR / "figures/04_eda_climate_warming_trend_2000_2025.png", "Рис. 4. Многолетний климатический тренд потепления по Казахстану (2000–2025) и рост доли жарких дней (Tmax ≥ +25°C).")
    add_figure(doc, ALL_KZ_DIR / "figures/05_eda_climate_zones_and_elevation_lapse.png", "Рис. 5. Годовой ход температуры в 4 климатических поясах РК и высотно-широтный градиент по 139 станциям (-21 м .. 3017 м).")
    add_figure(doc, ALL_KZ_DIR / "figures/06_eda_correlation_heatmap_and_advection_hexbin.png", "Рис. 6. Корреляционная матрица признаков и Hexbin-диаграмма физики пространственной адвекции с северо-запада на восток.")

    # =========================================================================
    # SECTION 4: 13-MODEL ARCHITECTURE COMPARISON (4 BASIN FIGURES)
    # =========================================================================
    add_heading_styled(doc, "4. Сравнение 13 архитектур моделей из 5 семейств (ML, 4 GBDT, 3 PyTorch, Fusion)", 1)
    add_body(
        doc,
        "На едином тестовом контуре сопоставлены 13 моделей: бейзлайны (Persistence, Climatology), классический ML (Ridge MOS, ExtraTrees), "
        "4 движка градиентного бустинга (HistGBDT, XGBoost CUDA, LightGBM, CatBoost GPU), 3 глубокие нейросети PyTorch (MLP DNN, Tabular ResNet "
        "с эмбеддингами станций, Multi-Head Self-Attention Weather Transformer) и гибридные ансамбли (GBDT Triad, Hybrid AI-Su Fusion). "
        "На всех горизонтах и переменных абсолютное 1-е место занимает гибрид GBDT + нейросети за счёт низкой корреляции их остаточных ошибок (r ≈ 0.84–0.88)."
    )
    add_figure(doc, BASIN_DIR / "figures/13_all_models_leaderboard_temp_24h_48h_72h.png", "Рис. 7. Лидерборд 13 моделей из 5 семейств на прогнозе температуры +24ч, +48ч и +72ч (Test 2025–2026).")
    m24 = multi_reg[multi_reg["task_id"] == "temp_mean_24h"].sort_values("mae")
    add_styled_table(
        doc,
        ["Модель (13 архитектур)", "Семейство", "MAE (°C)", "RMSE (°C)", "R² (%)", "Hit ±2.5°C", "Skill (%)", "Время (с)"],
        [
            [r.model_name, r.model_family, f"{r.mae:.3f}", f"{r.rmse:.3f}", f"{r.r2*100:.2f}%", f"{r.acc_within_2_5c_pct:.1f}%", f"{r.skill_vs_persistence_pct:+.1f}%", f"{r.train_seconds:.2f}"]
            for r in m24.itertuples()
        ],
        font_size=7.9,
    )
    add_figure(doc, BASIN_DIR / "figures/14_model_families_elevation_zone_and_season_breakdown.png", "Рис. 8. Сравнение семейств моделей по высотным поясам (от 344 м до 3017 м) и сезонам года.")
    add_figure(doc, BASIN_DIR / "figures/15_extreme_regimes_and_residual_diversity.png", "Рис. 9. Ошибки моделей в экстремальных температурных режимах и матрица корреляции остатков (синергия GBDT + PyTorch).")
    add_figure(doc, BASIN_DIR / "figures/17_hybrid_fusion_weights_and_pareto_frontier.png", "Рис. 10. Оптимальные веса гибридного ансамбля Hybrid AI-Su Fusion и Парето-фронт «Скорость обучения vs Точность» на RTX 5070.")

    # =========================================================================
    # SECTION 5: L1/L2 REGULARIZATION, STRESS TEST & CALIBRATION ECE (2 FIGURES)
    # =========================================================================
    add_heading_styled(doc, "5. L1/L2-регуляризация, контроль переобучения, аудит ECE и стресс-тест [-5, +5]°C", 1)
    add_body(
        doc,
        "Абляция L1 (reg_alpha) и L2 (reg_lambda / l2_leaf_reg / weight_decay) с 5-фолдовой временной кросс-валидацией TimeSeriesSplit "
        "сократила зазор переобучения (Train F1 − Test F1) более чем в 2.2 раза — с +3.27% до +1.48%. "
        "Раздельная проверка на Val_ES (2023) и Val_Calib (2024) показала важное методологическое открытие: нативные L1/L2-вероятности "
        "GBDT (Logloss) уже имеют эталонную калибровку (ECE = 0.0054–0.0069), тогда как пост-калибровка IsotonicRegression на одном годе 2024 "
        "ухудшала ECE почти в 3 раза (до 0.0156). В финальном методе используются нативные L1/L2-вероятности."
    )
    add_styled_table(
        doc,
        ["Конфигурация регуляризации", "L1", "L2", "Train F1", "CV5 F1", "Test Acc", "Test F1", "Overfit Gap"],
        [
            [r.config_id, str(r.reg_alpha_L1), str(r.reg_lambda_L2), f"{r.train_f1_pct:.2f}%", f"{r.timeseries_cv5_f1_pct:.2f}%", f"{r.test_accuracy_pct:.2f}%", f"{r.test_f1_pct:.2f}%", f"{r.overfit_gap_train_minus_test_pct:+.2f}%"]
            for r in ablation.itertuples()
        ],
        font_size=8.2,
    )
    add_figure(doc, BASIN_DIR / "figures/18_l1_l2_regularization_and_95pct_accuracy_suite.png", "Рис. 11. Влияние L1/L2-регуляризации и верификация целевых задач классификации уровня 90–96%+.")
    add_figure(doc, BASIN_DIR / "figures/21_reviewer_audit_stress_test_and_ece.png", "Рис. 12. Стресс-тест заморозков в пограничной зоне Tmin(t) ∈ [-5, +5]°C (6 338 дней) и аудит калибровки ECE (сырые vs Isotonic).")
    bnd_t = audit_frost[audit_frost["slice"] == "4_Hard_Boundary_Tmin_-5_to_+5C"]
    add_heading_styled(doc, "5.1. Таблица стресс-теста в пограничной зоне Tmin(t) ∈ [-5, +5]°C (N = 6 338 дней)", 2)
    add_styled_table(
        doc,
        ["Модель (раздельные Val 2023/2024)", "Accuracy", "F1-score", "Precision", "Recall", "ROC-AUC", "Brier (raw)", "ECE (raw)", "ECE (Iso)"],
        [
            [r.model, f"{r.accuracy_pct:.2f}%", f"{r.f1_pct:.2f}%", f"{r.precision_pct:.2f}%", f"{r.recall_pct:.2f}%", f"{r.roc_auc:.4f}", f"{r.brier_raw:.4f}", f"{r.ece_raw:.4f}", f"{r.ece_cal:.4f}"]
            for r in bnd_t.itertuples()
        ],
        font_size=7.9,
    )

    # =========================================================================
    # SECTION 6: EXTERNAL 16-POINT UPWIND RING & 3-HOURLY SYNOP (2 FIGURES)
    # =========================================================================
    add_heading_styled(doc, "6. Прорыв качества с внешним кольцом (16 точек КЗ/Сибири/ЦА) и 3-часовой SYNOP", 1)
    add_body(
        doc,
        "Подключение 16 внешних опорных точек NASA POWER (MERRA-2) вокруг бассейна (Астана, Караганда, Актобе, Костанай, Омск, Новосибирск, "
        "Кызылорда, Шымкент, Ташкент, Тараз, Бишкек, Семей, Усть-Каменогорск — строго день t, 0% утечки из будущего) устранило «слепоту» "
        "модели к приходящим фронтам: MAE (+24ч) упала на -20.1% (с 1.434°C до 1.146°C), Hit Rate ±2.5°C пробил 90.66%, ECE снизился до 0.46%."
    )
    add_figure(doc, BASIN_DIR / "figures/22_upwind_kz_ring_16points_breakthrough.png", "Рис. 13. Прорыв точности по температуре (−20.1% MAE), пограничным заморозкам, осадкам и штормовому ветру после подключения 16 внешних точек.")

    add_heading_styled(doc, "6.1. Натурная верификация 3-часовых синоптических сроков SYNOP (+3 ч .. +168 ч)", 2)
    add_styled_table(
        doc,
        ["Горизонт SYNOP", "MAE (°C)", "RMSE (°C)", "R² (%)", "Hit ±2.5°C", "Hit ±3.0°C", "Frost Acc", "Frost F1"],
        [
            [r.horizon_label, f"{r.mae_degc:.3f}", f"{r.rmse_degc:.3f}", f"{r.r2_pct:.2f}%", f"{r.acc_within_2_5c_pct:.1f}%", f"{r.acc_within_3_0c_pct:.1f}%", f"{r.frost_accuracy_pct:.2f}%", f"{r.frost_f1_pct:.2f}%"]
            for r in synop_true.itertuples()
        ],
        font_size=8.2,
    )
    add_figure(doc, BASIN_DIR / "figures/19_hourly_1h_to_168h_accuracy_and_error_curves.png", "Рис. 14. Динамика ошибки MAE/RMSE, R² и точности прогноза заморозков на горизонте до 7 суток (+168 часов).")

    # =========================================================================
    # SECTION 7: ALL-KAZAKHSTAN RESULTS & GENERAL-TO-SPECIFIC BREAKDOWN (6 FIGURES)
    # =========================================================================
    add_heading_styled(doc, "7. Всеказахстанские результаты и детализация «от общего к частному»", 1)
    add_body(
        doc,
        "На едином всеказахстанском датасете v4.0 ULTIMATE (139 станций, 1 046 925 строк, 311 признаков, Test 2025–2026 = 62 651 наблюдений) "
        "нейросеть PyTorch ResNet с эмбеддингами станций (MAE = 1.334°C) вновь уверенно обошла все три бустинга (1.379–1.406°C), "
        "а гибрид AI_SU_AllKZ_Fusion достиг MAE = 1.286°C (R² = 98.34%, Hit ±2.5°C = 87.38%, Skill +42.95%) — и по Балхаш-Алакольскому бассейну "
        "показал 1.130°C (Hit 90.94%). На честной всеказахстанской выборке осадков (36 687 строк) ROC-AUC по осадкам ≥0.1 мм вырос до 0.8541 "
        "(Acc = 77.34%, F1 = 69.02% в MoE), а по сильным осадкам ≥5 мм — до 0.8672 (ECE = 0.0042)."
    )
    add_figure(doc, ALL_KZ_DIR / "figures/07_results_models_leaderboard_and_horizons.png", "Рис. 15. Всеказахстанский лидерборд моделей v4.0 ULTIMATE (+24ч) и рост ошибки на горизонтах +24ч → +48ч → +72ч.")
    add_figure(doc, ALL_KZ_DIR / "figures/08_results_per_region_mae_and_hit_rate.png", "Рис. 16. Сравнение MAE (Инерция vs AI-SU Fusion v4.0) и оправдываемости Hit Rate ≤ ±2.5°C по всем 14 чистым областям и регионам Казахстана.")
    add_figure(doc, ALL_KZ_DIR / "figures/09_results_actual_vs_predicted_2025_4cities.png", "Рис. 17. Временные ряды «Факт vs Прогноз AI-SU Fusion» за весь 2025 год для 4 опорных городов (Алматы, Астана, Шымкент, Атырау).")
    add_figure(doc, ALL_KZ_DIR / "figures/10_results_error_by_season_regime_and_residuals.png", "Рис. 18. Ошибки по 4 сезонам, экстремальным температурным режимам и гистограмма остатков (Residuals, Bias ≈ 0.0°C).")
    add_figure(doc, ALL_KZ_DIR / "figures/11_results_classification_summary_and_calibration_curve.png", "Рис. 19. Сводка классификации по всему КЗ (v4.0 ULTIMATE) и кривая калибровки вероятностей заморозков (Reliability Diagram, ECE = 0.0070).")
    add_figure(doc, ALL_KZ_DIR / "figures/12_results_top25_feature_importances.png", "Рис. 20. Top-25 наиболее важных признаков всеказахстанской модели XGBoost CUDA (вклад пространственной адвекции и лагов).")

    add_heading_styled(doc, "7.1. Частный разрез по всем 12 месяцам года и 4 высотным поясам (Test 2025–2026)", 2)
    add_styled_table(
        doc,
        ["Месяц", "N (Test)", "MAE (°C)", "RMSE (°C)", "Bias (°C)", "Hit ±2.5°C", "Инерция (°C)", "Skill (%)", "R² (%)"],
        [
            [r.month, str(r.n_test), f"{r.mae_degc:.3f}", f"{r.rmse_degc:.3f}", f"{r.bias_degc:+.3f}", f"{r.hit_2_5c_pct:.1f}%", f"{r.pers_mae_degc:.3f}", f"+{r.skill_vs_pers_pct:.1f}%", f"{r.r2_pct:.1f}%"]
            for r in by_month.itertuples()
        ],
        font_size=8.1,
    )
    add_styled_table(
        doc,
        ["Высотный пояс Казахстана", "Станций", "N (Test)", "MAE (°C)", "RMSE (°C)", "Hit ±2.5°C", "Skill (%)", "R² (%)"],
        [
            [r.elevation_belt, str(r.stations), str(r.n_test), f"{r.mae_degc:.3f}", f"{r.rmse_degc:.3f}", f"{r.hit_2_5c_pct:.1f}%", f"+{r.skill_vs_pers_pct:.1f}%", f"{r.r2_pct:.2f}%"]
            for r in by_elev.itertuples()
        ],
        font_size=8.2,
    )
    add_figure(doc, ALL_KZ_DIR / "figures/13_granular_monthly_and_elevation_metrics.png", "Рис. 21. Гранулярная точность по всем 12 месяцам года и по 4 высотным поясам Казахстана.")
    add_figure(doc, ALL_KZ_DIR / "figures/14_granular_key_cities_and_best_worst_stations.png", "Рис. 22. Частная точность по 12 ключевым городам Казахстана и Top-10 самых точных / сложных отдельных метеостанций.")

    add_heading_styled(doc, "7.2. Точность по всем областям и регионам Казахстана (+24ч, Test 2025–2026)", 2)
    add_styled_table(
        doc,
        ["Область / Регион РК", "Станций", "N (Test)", "MAE Fusion (°C)", "MAE Инерция (°C)", "Hit ±2.5°C", "Skill (%)"],
        [
            [r.region_ru, str(r.stations), str(r.test_rows), f"{r.fusion_mae_degc:.3f}", f"{r.persistence_mae_degc:.3f}", f"{r.hit_within_2_5c_pct:.2f}%", f"+{r.skill_vs_pers_pct:.2f}%"]
            for r in per_reg.itertuples()
        ],
        font_size=8.1,
    )

    add_heading_styled(doc, "7.3. Частный разрез по отдельным станциям: Top-10 самых точных и Top-10 самых сложных станций РК", 2)
    add_styled_table(
        doc,
        ["Станция (Top-10 самых точных)", "Регион РК", "Высота (м)", "MAE (°C)", "Hit ±2.5°C", "Skill (%)", "R² (%)", "Frost F1"],
        [
            [r.station_name, r.region_ru, f"{int(r.elevation_m)}", f"{r.mae_degc:.3f}", f"{r.hit_2_5c_pct:.1f}%", f"+{r.skill_vs_pers_pct:.1f}%", f"{r.r2_pct:.1f}%", f"{r.frost_f1_pct:.1f}%" if pd.notna(r.frost_f1_pct) else "—"]
            for r in per_st.head(10).itertuples()
        ],
        font_size=7.9,
    )
    add_styled_table(
        doc,
        ["Станция (Top-10 самых сложных)", "Регион РК", "Высота (м)", "MAE (°C)", "Hit ±2.5°C", "Skill (%)", "R² (%)", "Frost F1"],
        [
            [r.station_name, r.region_ru, f"{int(r.elevation_m)}", f"{r.mae_degc:.3f}", f"{r.hit_2_5c_pct:.1f}%", f"+{r.skill_vs_pers_pct:.1f}%", f"{r.r2_pct:.1f}%", f"{r.frost_f1_pct:.1f}%" if pd.notna(r.frost_f1_pct) else "—"]
            for r in per_st.tail(10).itertuples()
        ],
        font_size=7.9,
    )

    # =========================================================================
    # SECTION 8: HIERARCHICAL MIXTURE-OF-EXPERTS (GLOBAL + 5 REGIONAL EXPERTS)
    # =========================================================================
    add_heading_styled(doc, "8. Иерархическая смесь экспертов: Global + 5 Regional Climate Experts (MoE)", 1)
    add_body(
        doc,
        "Поскольку Казахстан охватывает 5 резко различающихся климатических зон (Прикаспий, Северная степь, Алтай/Восток, "
        "Южные пустыни и высокогорный Юго-Восток), разработана двухуровневая архитектура Mixture-of-Experts (MoE): "
        "глобальная всеказахстанская модель (1 млн строк) комбинируется с 5 специализированными региональными экспертами, "
        "остаточными адаптерами и индивидуальными региональными порогами τ* (подобранными строго на Val_Calib 2024). "
        "На независимом Test (2025–2026) архитектура MoE превзошла глобальную модель во всех 5 макрорегионах без исключения."
    )
    add_styled_table(
        doc,
        ["Климатический макрорегион РК (Температура +24ч)", "N (Test)", "Global MAE", "Regional MAE", "MoE MAE", "Δ vs Global", "Hit ±2.5°C"],
        [
            [r.macro_region, str(r.n_test), f"{r.global_mae:.3f}°C", f"{r.regional_only_mae:.3f}°C", f"{r.moe_mae:.3f}°C", f"{r.delta_vs_global:+.3f}°C", f"{r.moe_hit_2_5c_pct:.1f}%"]
            for r in moe_temp.itertuples()
        ],
        font_size=8.0,
    )
    moe_p = moe_clf[moe_clf["task_id"] == "precip_01mm_24h"]
    add_styled_table(
        doc,
        ["Макрорегион РК (Осадки ≥ 0.1 мм, MoE)", "Доля дождя", "Global F1", "MoE F1", "Δ F1", "MoE Acc", "Global AUC", "MoE AUC", "Порог τ*"],
        [
            [r.macro_region, f"{r.pos_rate_pct:.1f}%", f"{r.global_f1_pct:.2f}%", f"{r.moe_f1_pct:.2f}%", f"{r.delta_f1_pct:+.2f}%", f"{r.moe_acc_pct:.2f}%", f"{r.global_auc:.4f}", f"{r.moe_auc:.4f}", f"{r.region_threshold:.2f}"]
            for r in moe_p.itertuples()
        ],
        font_size=7.9,
    )
    add_figure(doc, ALL_KZ_DIR / "figures/15_moe_global_vs_5_regional_experts.png", "Рис. 23. Архитектура Global + 5 Regional Climate Experts (MoE) поверх v4.0 ULTIMATE: выигрыш во всех 5 макрорегионах по температуре (−0.079°C на Востоке) и осадкам (Восток/Алтай ROC-AUC = 0.8797).")

    # =========================================================================
    # SECTION 9: AI-SU MULTI-AGENT INTEGRATION ARCHITECTURE & METRICS GLOSSARY
    # =========================================================================
    add_heading_styled(doc, "9. Мультиагентная интеграция в платформу AI-SU и дальнейшее развитие", 1)
    add_bullet(doc, "Слой 1 — Live-поток наблюдений: ", "автоматический сбор свежих 3-часовых SYNOP-сводок с открытого узла WIS2Box РГП «Казгидромет» (wis2box.kazhydromet.kz) по основным станциям РК каждые 3 часа.")
    add_bullet(doc, "Слой 2 — Инференс-воркер AI-SU (FastAPI / Python): ", "загружает сохранённые веса AI-SU All-KZ & Basin Fusion (.json, .txt, .cbm, .pt — ~150 МБ RAM) и рассчитывает прогноз +24/+48/+72ч и вероятности опасных явлений по всем 139 станциям менее чем за 0.2 секунды на CPU.")
    add_bullet(doc, "Слой 3 — Хранилище PostgreSQL DWH (порт 5433) и Decision Agent: ", "запись прогнозов в таблицы fact_weather_forecast_daily и fact_weather_hazard_alert с привязкой к canonical_entity_id, выдача аналитических ответов через инструмент Decision Agent и передача температуры/осадков в модели притока воды и снеготаяния для ГЭС (Капшагай, Мойнак).")
    add_bullet(doc, "Слой 4 — Точка роста до уровня мировых метеоцентров (MAE < 0.85°C, осадки ROC-AUC > 0.88): ", "подключение 1 ежедневного оперативного запроса 3D-прогноза ECMWF IFS / GFS / WRF Казгидромета поверх готового ансамбля без изменения архитектуры.")

    add_heading_styled(doc, "10. Краткий словарь ключевых метрик оценки качества", 1)
    add_styled_table(
        doc,
        ["Метрика", "Физический смысл простыми словами", "Ориентир"],
        [
            ["MAE (°C)", "Средняя абсолютная ошибка прогноза в градусах Цельсия.", "Ниже = лучше (1.15°C)"],
            ["RMSE (°C)", "Корень из средней квадратичной ошибки; сильнее штрафует за крупные промахи.", "Ниже = лучше (1.51°C)"],
            ["R² (%)", "Доля объяснённой дисперсии температуры по сравнению со среднегодовым значением.", "Ближе к 100% (98.57%)"],
            ["Hit Rate ±2.5°C", "Оперативная оправдываемость: доля прогнозов с ошибкой не более ±2.5°C.", "Выше = лучше (90.66%)"],
            ["Skill vs Persistence", "Процент сокращения ошибки MAE относительно инерционного прогноза («завтра как сегодня»).", "Выше + (+44.36%)"],
            ["Precision / Recall / F1", "Точность тревог (нет ложных) / Полнота (нет пропусков) / их гармоническое среднее.", "Ближе к 100% (95.6%)"],
            ["ROC-AUC / PR-AUC", "Ранжирующая способность вероятностей по всем порогам (PR-AUC критичен для редких событий).", "Ближе к 1.0 (0.9966)"],
            ["Brier Score / ECE", "Точность и честность вероятностей (ECE — расхождение между обещанной и реальной частотой).", "Ближе к 0 (ECE 0.46%)"],
            ["Overfit Gap", "Разница Train − Test; доказывает отсутствие переобучения на новых будущих годах.", "< 2–3% (+1.48%)"],
        ],
        font_size=8.2,
    )

    doc.save(str(DOCX_OUT))
    if LEARNING_DIR.exists():
        shutil.copy2(DOCX_OUT, LEARNING_DIR / DOCX_OUT.name)

    # Try converting DOCX to PDF via Microsoft Word COM (if installed on Windows)
    pdf_path = DOCX_OUT.with_suffix(".pdf")
    pdf_created = False
    try:
        ps_cmd = (
            f"$word = New-Object -ComObject Word.Application; $word.Visible = $false; "
            f"$doc = $word.Documents.Open('{str(DOCX_OUT)}'); "
            f"$doc.SaveAs([ref]'{str(pdf_path)}', [ref]17); "
            f"$doc.Close(); $word.Quit()"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=60)
        if res.returncode == 0 and pdf_path.exists():
            pdf_created = True
            if LEARNING_DIR.exists():
                shutil.copy2(pdf_path, LEARNING_DIR / pdf_path.name)
    except Exception:
        pass

    print({
        "status": "WORD_REPORT_COMPLETE",
        "docx_path": DOCX_OUT.as_posix(),
        "docx_size_mb": round(DOCX_OUT.stat().st_size / (1024 * 1024), 2),
        "pdf_created": pdf_created,
        "pdf_path": pdf_path.as_posix() if pdf_created else None,
        "figures_embedded": 23,
        "tables_embedded": 15,
        "wall_seconds": round(time.perf_counter() - t0, 2),
    })


if __name__ == "__main__":
    main()
