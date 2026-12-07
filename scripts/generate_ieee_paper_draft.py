"""Generate IEEE Two-Column Scientific Paper Draft (Russian) + Publication Figures + PDF.

Reads verified results directly from:
  - output/hydropower-potential/basin_hydropower_potential_summary.json
  - output/hydropower-potential/plants_hydropower_potential_detailed.json
  - docs/paper/AI_SU_IEEE_Paper_Draft_RU.md

Outputs:
  - docs/paper/figures/fig1_hydropower_4tier_validation.png
  - docs/paper/figures/fig2_seasonal_and_climate_stress.png
  - docs/paper/AI_SU_IEEE_Paper_Draft_RU.docx
  - docs/paper/AI_SU_IEEE_Paper_Draft_RU.pdf
  - Mirrored copies in C:/Users/Timur/Desktop/Code/Learning/
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_PATH = ROOT / "output/hydropower-potential/basin_hydropower_potential_summary.json"
DETAILS_PATH = ROOT / "output/hydropower-potential/plants_hydropower_potential_detailed.json"
OPT_SNAPSHOT_PATH = ROOT / "output/dwh-marts/basin_water_energy_optimization_snapshot.json"
PAPER_DIR = ROOT / "docs/paper"
FIG_DIR = PAPER_DIR / "figures"
MIRROR_DIR = Path(r"C:\Users\Timur\Desktop\Code\Learning")

FIG_DIR.mkdir(parents=True, exist_ok=True)


def build_figures(summary: dict, details: list[dict]) -> tuple[Path, Path]:
    plt.rcParams.update({
        "font.family": "DejaVu Serif",
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "axes.edgecolor": "#222222",
        "axes.linewidth": 0.8,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })

    # --- Figure 1: 4-Tier Cascade (HydroRIVERS DAG) + Empirical Validation & LCOE ---
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.1), dpi=300)
    rn = summary["basin_river_network_potential"]
    fl = summary["fleet_summary_operational_kz"]

    tiers = [
        "Т1: Валовой\n(2 408 уч.)",
        "Т2: Технич.\n(Tree-DP,\n1 088 ст.)",
        "Т3: Эконом.\n(LCOE≤0.10,\n70 ст.)",
        "Т4: Устойч.\n(e-flow +\nООПТ)",
        "Освоено РК\n(9 ГЭС,\n812.7 МВт)",
    ]
    vals_twh = [
        rn["tier1_gross_theoretical_twh_yr"],
        rn["tier2_technical_non_overlapping_twh_yr"],
        rn["tier3_economic_lcoe_le_010_twh_yr"],
        rn["tier4_ecological_sustainable_twh_yr"],
        round(fl["tier4_annual_sustainable_energy_gwh"] / 1000.0, 2),
    ]
    colors = ["#2b5c8f", "#3e7cb1", "#5a9bd5", "#2d8a68", "#d97706"]
    bars = ax1.bar(range(len(tiers)), vals_twh, color=colors, edgecolor="#222222", linewidth=0.7, width=0.62)
    ax1.set_xticks(range(len(tiers)))
    ax1.set_xticklabels(tiers, fontsize=7.6)
    ax1.set_ylabel("Годовая выработка, ТВт·ч/год")
    ax1.set_title("(а) 4-уровневый каскад потенциала (HydroRIVERS DAG)", fontweight="bold", pad=8)
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    ax1.set_ylim(0, max(vals_twh) * 1.18)
    for b, v in zip(bars, vals_twh):
        ax1.text(b.get_x() + b.get_width() / 2, v + 0.45, f"{v:.2f}", ha="center", va="bottom", fontsize=8, fontweight="bold")

    # Panel B: Observed vs Modeled generation on validated HPPs
    val_plants = [p for p in summary["plants"] if p.get("observed_mean_generation_gwh") is not None]
    labels_v = [
        p["name_ru"].replace(" им. Ш. Чокина", "").replace(" им. У. Д. Кантаева", "").replace(" АО «АлЭС»", "")
        for p in val_plants
    ]
    obs_v = [p["observed_mean_generation_gwh"] for p in val_plants]
    mod_v = [p["annual_sustainable_energy_gwh"] for p in val_plants]
    errs_v = [p["validation_error_pct"] for p in val_plants]
    x = np.arange(len(labels_v))
    w = 0.34
    b1 = ax2.bar(x - w / 2, obs_v, width=w, label="Факт (2019–2025)", color="#475569", edgecolor="#222222", linewidth=0.7)
    b2 = ax2.bar(x + w / 2, mod_v, width=w, label="Модель AI-SU (Т4)", color="#1d6fa5", edgecolor="#222222", linewidth=0.7)
    ax2.set_xticks(x)
    ax2.set_xticklabels(["Капшагайская\nГЭС", "Мойнакская\nГЭС", "Алматинский\nкаскад"], fontsize=8.2)
    ax2.set_ylabel("Среднегодовая выработка, ГВт·ч/год")
    ax2.set_title("(б) Верификация модели по факту (MAPE = 4.81%)", fontweight="bold", pad=8)
    ax2.grid(axis="y", linestyle="--", alpha=0.4)
    ax2.set_ylim(0, max(obs_v + mod_v) * 1.24)
    ax2.legend(frameon=True, facecolor="white", edgecolor="#cccccc", fontsize=8, loc="upper right")
    for idx, (o, m, e) in enumerate(zip(obs_v, mod_v, errs_v)):
        ax2.text(idx - w / 2, o + 18, f"{o:.0f}", ha="center", va="bottom", fontsize=7.5)
        ax2.text(idx + w / 2, m + 18, f"{m:.0f}\n({e:+.1f}%)", ha="center", va="bottom", fontsize=7.3, fontweight="bold", color="#0f4c75")

    fig.tight_layout(pad=1.4)
    fig1_path = FIG_DIR / "fig1_hydropower_4tier_validation.png"
    fig.savefig(fig1_path, dpi=300)
    plt.close(fig)

    # --- Figure 2: Seasonal Monthly Generation Profile & CMIP6 Climate Sensitivity ---
    by_id = {d["plant_id"]: d for d in details}
    kap = next(d for d in details if "Капшагай" in d["name_ru"])
    moi = next(d for d in details if "Мойнак" in d["name_ru"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.0), dpi=300)
    months = [r["month_ru"] for r in kap["monthly_profile"]]
    kap_mw = [r["sustainable_power_mw"] for r in kap["monthly_profile"]]
    moi_mw = [r["sustainable_power_mw"] for r in moi["monthly_profile"]]

    xm = np.arange(12)
    ax1.plot(xm, kap_mw, marker="o", linewidth=1.8, markersize=4.5, color="#1d6fa5", label="Капшагайская ГЭС (приплотинная)")
    ax1.plot(xm, moi_mw, marker="s", linewidth=1.8, markersize=4.5, color="#c2410c", label="Мойнакская ГЭС (высоконапорная)")
    ax1.axhline(kap["tier4_ecological_sustainable_potential"]["firm_power_p90_mw"], linestyle=":", color="#1d6fa5", alpha=0.7, linewidth=1.1, label="P90 Капшагай (92.9 МВт)")
    ax1.axhline(moi["tier4_ecological_sustainable_potential"]["firm_power_p90_mw"], linestyle="--", color="#c2410c", alpha=0.7, linewidth=1.1, label="P90 Мойнак (78.9 МВт)")
    ax1.set_xticks(xm)
    ax1.set_xticklabels(months, fontsize=7.8)
    ax1.set_ylabel("Устойчивая мощность, МВт")
    ax1.set_title("(а) Внутригодовой ход мощности ключевых ГЭС", fontweight="bold", pad=8)
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax1.legend(fontsize=7.3, frameon=True, facecolor="white", loc="upper left")

    # Panel B: CMIP6 Climate & Glacier Peak-Water sensitivity (Kapshagai vs Moinak)
    sc_kap = kap["tier4_ecological_sustainable_potential"]["climate_and_glacier_sensitivity"]
    sc_moi = moi["tier4_ecological_sustainable_potential"]["climate_and_glacier_sensitivity"]
    sc_labels = ["База\n(1991–2025)", "SSP2-4.5\n(+1.5°C, −5%)", "SSP5-8.5 +\nPeak Water", "SSP2-4.5 wet\n(+1.5°C, +10%)"]
    dk = [s["delta_energy_pct"] for s in sc_kap]
    dm = [s["delta_energy_pct"] for s in sc_moi]
    xs = np.arange(len(sc_labels))
    ax2.bar(xs - 0.18, dk, width=0.34, color="#1d6fa5", edgecolor="#222222", linewidth=0.7, label="Капшагайская ГЭС")
    ax2.bar(xs + 0.18, dm, width=0.34, color="#c2410c", edgecolor="#222222", linewidth=0.7, label="Мойнакская ГЭС")
    ax2.axhline(0, color="#222222", linewidth=0.8)
    ax2.set_xticks(xs)
    ax2.set_xticklabels(sc_labels, fontsize=7.5)
    ax2.set_ylabel("Изменение годовой выработки, %")
    ax2.set_title("(б) Чувствительность к сценариям CMIP6 / Peak Water", fontweight="bold", pad=8)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(fontsize=7.6, frameon=True, facecolor="white", loc="lower left")
    for idx, (vk, vm) in enumerate(zip(dk, dm)):
        ax2.text(idx - 0.18, vk + (1.2 if vk >= 0 else -3.6), f"{vk:+.1f}%", ha="center", fontsize=7.0)
        ax2.text(idx + 0.18, vm + (1.2 if vm >= 0 else -3.6), f"{vm:+.1f}%", ha="center", fontsize=7.0)
    ax2.set_ylim(min(dk + dm) - 9, max(dk + dm) + 9)

    fig.tight_layout(pad=1.4)
    fig2_path = FIG_DIR / "fig2_seasonal_and_climate_stress.png"
    fig.savefig(fig2_path, dpi=300)
    plt.close(fig)

    # --- Figure 3: Water-Energy Pareto Front (Kapshagai SLSQP) + MILP Budget Curve ---
    opt_snap = json.loads(OPT_SNAPSHOT_PATH.read_text(encoding="utf-8"))
    pareto = opt_snap["lever1_reservoir_slsqp"]["kapshagai"]["pareto_front"]
    bcurve = opt_snap["lever3_expansion_portfolio_milp"]["budget_efficiency_curve"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 3.85), dpi=300)
    lambdas = [f"λ={p['water_priority']}" for p in pareto]
    e_vals = [p["annual_energy_gwh"] for p in pareto]
    ev_saved = [p["evap_saved_mcm"] for p in pareto]
    xp = np.arange(len(lambdas))
    ax1.bar(xp, e_vals, width=0.52, color="#1d6fa5", edgecolor="#222222", linewidth=0.7, label="Выработка, ГВт·ч")
    ax1.set_xticks(xp)
    ax1.set_xticklabels(lambdas, fontsize=8)
    ax1.set_ylabel("Годовая выработка, ГВт·ч", color="#1d6fa5")
    ax1.set_title("(а) Фронт Парето Капшагая: Энергия ↔ Испарение", fontweight="bold", pad=8)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1b = ax1.twinx()
    ax1b.plot(xp, ev_saved, color="#2d8a68", marker="o", linewidth=2.0, markersize=5, label="Экон. испарения, млн м³")
    ax1b.axhline(0, color="#666666", linestyle=":", linewidth=0.8)
    ax1b.set_ylabel("Сэкономлено испарения, млн м³", color="#2d8a68")
    for idx, (ev, es) in enumerate(zip(e_vals, ev_saved)):
        ax1.text(idx, ev + 18, f"{ev:.0f}", ha="center", fontsize=7.2, fontweight="bold")

    b_labels = [f"${int(c['budget_mln_usd'])}M" for c in bcurve]
    b_gwh = [c["added_annual_energy_gwh"] for c in bcurve]
    xb = np.arange(len(b_labels))
    ax2.plot(xb, b_gwh, color="#c2410c", marker="s", linewidth=2.0, markersize=5.5)
    ax2.fill_between(xb, b_gwh, alpha=0.14, color="#c2410c")
    ax2.set_xticks(xb)
    ax2.set_xticklabels(b_labels, fontsize=8)
    ax2.set_ylabel("Прирост генерации (MILP), +ГВт·ч/год")
    ax2.set_title("(б) Кривая эффективности бюджета (HiGHS MILP, ≤20 млн м³)", fontweight="bold", pad=8)
    ax2.grid(True, linestyle="--", alpha=0.35)
    for idx, g in enumerate(b_gwh):
        ax2.text(idx, g + 14, f"+{g:.0f}", ha="center", fontsize=7.5, fontweight="bold")
    ax2.set_ylim(0, max(b_gwh) * 1.18)

    fig.tight_layout(pad=1.4)
    fig3_path = FIG_DIR / "fig3_water_energy_pareto_and_milp.png"
    fig.savefig(fig3_path, dpi=300)
    plt.close(fig)

    return fig1_path, fig2_path, fig3_path


def _set_cell_borders(cell, top=None, bottom=None, left="nil", right="nil"):
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = OxmlElement("w:tcBorders")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        if val is None:
            continue
        el = OxmlElement(f"w:{side}")
        if val == "nil":
            el.set(qn("w:val"), "nil")
        else:
            sz, color = val
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), color)
        tcBorders.append(el)
    tcPr.append(tcBorders)


def _set_cell_margins(cell, top=40, bottom=40, left=60, right=60):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_columns(section, num_cols: int, space_pt: float = 16.0):
    sectPr = section._sectPr
    cols = sectPr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        sectPr.append(cols)
    cols.set(qn("w:num"), str(num_cols))
    cols.set(qn("w:space"), str(int(space_pt * 20)))


def _add_ieee_table(doc: Document, caption: str, headers: list[str], rows: list[list[str]], font_pt: float = 7.5):
    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(6)
    p_cap.paragraph_format.space_after = Pt(3)
    p_cap.paragraph_format.keep_with_next = True
    r_cap = p_cap.add_run(caption)
    r_cap.font.name = "Times New Roman"
    r_cap.font.size = Pt(8.2)
    r_cap.bold = True

    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = True

    # Header row
    for j, h in enumerate(headers):
        cell = tbl.cell(0, j)
        _set_cell_borders(cell, top=(8, "000000"), bottom=(6, "000000"))
        _set_cell_margins(cell, 35, 35, 45, 45)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j > 0 else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(h)
        run.font.name = "Times New Roman"
        run.font.size = Pt(font_pt)
        run.bold = True

    for i, row in enumerate(rows):
        is_last = i == len(rows) - 1
        is_total = row[0].startswith("Итого")
        for j, val in enumerate(row):
            cell = tbl.cell(i + 1, j)
            _set_cell_borders(
                cell,
                top=(4, "000000") if is_total else None,
                bottom=(8, "000000") if is_last else None,
            )
            _set_cell_margins(cell, 28, 28, 45, 45)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j > 0 else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(str(val))
            run.font.name = "Times New Roman"
            run.font.size = Pt(font_pt)
            if is_total:
                run.bold = True

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def build_ieee_docx(summary: dict, fig1: Path, fig2: Path, fig3: Path) -> Path:
    doc = Document()

    # Configure base page setup (A4, IEEE-like tight academic margins)
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.9)
    sec0.left_margin = Cm(1.55)
    sec0.right_margin = Cm(1.55)

    style_normal = doc.styles["Normal"]
    style_normal.font.name = "Times New Roman"
    style_normal.font.size = Pt(9.5)
    style_normal.font.color.rgb = RGBColor(0, 0, 0)
    style_normal.paragraph_format.line_spacing = 1.08
    style_normal.paragraph_format.space_after = Pt(3.5)

    # Running header & footer (B&W hairline)
    hdr = sec0.header.paragraphs[0]
    hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    rh = hdr.add_run("AI-SU: Физико-информированная платформа оценки гидроэнергетического потенциала (черновик IEEE)")
    rh.font.name = "Times New Roman"
    rh.font.size = Pt(8)
    rh.italic = True

    # --- Single-column Title + Author + Abstract + Index Terms ---
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(2)
    p_title.paragraph_format.space_after = Pt(6)
    rt = p_title.add_run(
        "Интегрированная физико-информированная платформа оценки и оперативного прогнозирования "
        "гидроэнергетического потенциала на основе гибридного машинного обучения, гидрологического "
        "моделирования и доказательного LLM-агента (на примере Или-Балхашского бассейна)"
    )
    rt.font.name = "Times New Roman"
    rt.font.size = Pt(15.5)
    rt.bold = True

    p_auth = doc.add_paragraph()
    p_auth.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_auth.paragraph_format.space_after = Pt(8)
    ra = p_auth.add_run("Коллектив разработчиков проекта AI-SU\nРеспублика Казахстан  •  [Аффилиация и e-mail авторов — заполнить перед подачей]")
    ra.font.name = "Times New Roman"
    ra.font.size = Pt(9.5)
    ra.italic = True

    # Abstract
    p_abs = doc.add_paragraph()
    p_abs.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_abs.paragraph_format.space_after = Pt(4)
    r_ab1 = p_abs.add_run("Аннотация — ")
    r_ab1.bold = True
    r_ab1.italic = True
    r_ab1.font.size = Pt(9)
    r_ab2 = p_abs.add_run(
        "Оценка и оперативное управление гидроэнергетическим потенциалом горно-равнинных речных бассейнов Центральной Азии "
        "осложняются высокой изменчивостью снежно-ледникового стока, испарением с поверхности аридных водохранилищ и "
        "необходимостью строгого соблюдения экологических попусков. В работе представлена сквозная архитектура платформы AI-SU, "
        "объединяющая канонизированное хранилище данных (139 метеостанций РК за 2000–2026 гг., 19 408 участков HydroRIVERS, "
        "731 водоём HydroLAKES, фактические расходы 2025 г. и 49 первоисточников ГЭС), многосемейный метеоансамбль Hybrid Weather "
        "Fusion v4.0 (XGBoost, LightGBM, CatBoost, PyTorch ResNet; 311 признаков; SLSQP), строгий 4-уровневый вложенный вычислитель "
        "гидропотенциала (Теоретический → Технический [Колбрук–Уайт, многоагрегатный КПД] → Экономический [CRF/LCOE] → "
        "Экологический/Устойчивый [Теннант, водный баланс, CMIP6]) с точным Tree-DP скринингом неперекрывающихся створов "
        "и доказательный LLM-агент (Qwen3-8B LoRA + закрытый семантический каталог). На тесте 2025–2026 гг. метеоансамбль достигает "
        "MAE = 1.29 °C по РК (1.130 °C по Или-Балхашскому бассейну, −18.9% к baseline, p < 10⁻⁵) и Macro-F1 = 0.779 по фазе осадков. "
        "Верификация 4-уровневой гидроэнергетической модели по многолетней фактической выработке действующих ГЭС (2019–2025 гг.) "
        "показала MAPE = 4.81% (Капшагайская ГЭС −3.00%, Мойнакская +2.77%, Алматинский каскад +8.65%). По графу HydroRIVERS "
        "установлена вложенная иерархия бассейна: 25.67 ТВт·ч (валовой) → 12.78 ТВт·ч (технический) → 4.75 ТВт·ч (экономический, "
        "LCOE ≤ 0.10 USD/кВт·ч) → 3.04 ТВт·ч/год (устойчивый). Действующие 9 ГЭС РК (812.69 МВт) реализуют 2 651.37 ГВт·ч/год "
        "(LCOE = 0.0549 USD/кВт·ч, P90 = 209.59 МВт, предотвращение 1 723.4 тыс. т CO₂/год)."
    )
    r_ab2.font.size = Pt(8.8)

    p_kw = doc.add_paragraph()
    p_kw.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_kw.paragraph_format.space_after = Pt(8)
    r_kw1 = p_kw.add_run("Ключевые слова — ")
    r_kw1.bold = True
    r_kw1.italic = True
    r_kw1.font.size = Pt(8.8)
    r_kw2 = p_kw.add_run(
        "гидроэнергетический потенциал, гидрологическое моделирование, машинное обучение, Hybrid Weather Fusion, "
        "кривая обеспеченности стока (FDC), LCOE, динамическое программирование на графе (Tree-DP), "
        "большие языковые модели (LLM), доказательный агент, Или-Балхашский бассейн."
    )
    r_kw2.font.size = Pt(8.8)
    r_kw2.italic = True

    # --- Switch to IEEE 2-column continuous section ---
    sec_body = doc.add_section(WD_SECTION.CONTINUOUS)
    sec_body.top_margin = sec0.top_margin
    sec_body.bottom_margin = sec0.bottom_margin
    sec_body.left_margin = sec0.left_margin
    sec_body.right_margin = sec0.right_margin
    _set_columns(sec_body, 2, space_pt=14.0)

    def add_h1(text: str):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text.upper())
        r.font.name = "Times New Roman"
        r.font.size = Pt(9.8)
        r.bold = True

    def add_h2(text: str):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(5.5)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        r.font.name = "Times New Roman"
        r.font.size = Pt(9.3)
        r.italic = True
        r.bold = True

    def add_body(text: str, indent: bool = True):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.first_line_indent = Cm(0.45) if indent else Cm(0)
        p.paragraph_format.space_after = Pt(3.0)
        r = p.add_run(text)
        r.font.name = "Times New Roman"
        r.font.size = Pt(9.2)

    def add_eq(eq_text: str, eq_num: str):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        r = p.add_run(f"{eq_text}     ({eq_num})")
        r.font.name = "Cambria Math"
        r.font.size = Pt(8.8)

    # I. Introduction
    add_h1("I. Введение")
    add_body(
        "Гидроэнергетика выполняет двойную системную роль в энергосистемах Центральной Азии: обеспечивает низкоуглеродную "
        "маневренную генерацию для балансирования растущей доли СЭС и ВЭС и формирует основу водохозяйственного регулирования "
        "в условиях аридизации климата [1], [2]. В Республике Казахстан ключевым полигоном водно-энергетического планирования "
        "выступает Или-Балхашский (Балхаш-Алакольский) бассейн, объединяющий Капшагайскую ГЭС (364 МВт), высоконапорную "
        "Мойнакскую ГЭС (300 МВт), Алматинский каскад (43.7 МВт), малые ГЭС области Жетісу и проект Кербулакской контррегулирующей ГЭС (49.5 МВт)."
    )
    add_body(
        "Несмотря на прогресс геопространственного скрининга [3]–[5] и нейросетевой гидрологии [6], прикладные системы сталкиваются "
        "с тремя разрывами: (1) упрощённый ГИС-расчёт игнорирует физику приплотинной и деривационной схем, многоагрегатный КПД, "
        "потери Колбрука–Уайта, испарение аридных водохранилищ и зимний шуго-ледовый режим; (2) метеорологические ML-модели не "
        "связаны с оперативным прогнозом мощности ГЭС и переносом погрешности ±1σ; (3) прямое применение LLM в аналитике без "
        "детерминированного вычислителя ведёт к численным галлюцинациям."
    )
    add_body(
        "В настоящей статье представлена сквозная научно-инженерная платформа AI-SU, устраняющая указанные разрывы путём "
        "интеграции четырёх слоёв: канонизированного хранилища данных, многосемейного метеоансамбля Hybrid Weather Fusion v4.0, "
        "строгого 4-уровневого физико-экономического вычислителя гидропотенциала с Tree-DP скринингом HydroRIVERS и доказательного "
        "LLM-агента Qwen3-8B (LoRA)."
    )

    # II. Related Work
    add_h1("II. Обзор литературы")
    add_body(
        "Иерархическая оценка гидроэнергетического потенциала разделяет ресурс на теоретический, технический, экономический и "
        "экологический уровни. Hoes et al. [3] предложили высокоразрешающий расчёт глобального валового потенциала P = ρgQΔz "
        "по речной сети HydroSHEDS. Gernaat et al. [4] автоматизировали проектирование свыше 3.8 млн виртуальных ГЭС со степенными "
        "функциями CAPEX и расчётом LCOE. Korkovelos et al. [5] разработали открытый Python/GIS-конвейер оценки малых ГЭС, "
        "а Hunt et al. [7] оценили глобальный потенциал сезонных ГАЭС (SPHS)."
    )
    add_body(
        "Гидравлические расчёты бесплотинных и деривационных ГЭС базируются на кривых обеспеченности стока (FDC) с вероятностями "
        "Вейбулла [8], кривых КПД частичной нагрузки Гордона [9] и экологическом стоке Теннанта [10]. В гидрологическом машинном "
        "обучении Kratzert et al. (NeuralHydrology) [6] доказали превосходство региональных LSTM/EA-LSTM над концептуальными "
        "моделями в неизученных бассейнах, а в задачах оперативного прогноза широко применяются ансамбли градиентного бустинга "
        "(XGBoost, LightGBM, CatBoost) [13]–[15] и температурно-индексные модели снеготаяния Хока [12] с учётом климатического "
        "истощения ледников (Peak Water) [16]. Надёжность LLM в инженерной аналитике обеспечивается паттерном Catalog-Bounded "
        "Tool Grounding [17]."
    )

    # III. Methodology
    add_h1("III. Материалы и методология")
    add_h2("A. Канонизированный корпус данных AI-SU")
    add_body(
        "Эмпирическая основа платформы включает: (1) очищенные суточные ряды 139 метеостанций Казахстана за 2000–2026 гг. "
        "(984 072 станция-дня; 119 синхронно активных станций в промышленном инференсе; строго хронологическое разбиение "
        "train 2000–2022 / val 2023–2024 / test 2025–2026); (2) граф речной сети HydroRIVERS v1.0 [18] из 19 408 участков "
        "(2 408 многолетних водотоков Q ≥ 1 м³/с длиной 11 442.7 км) и 731 водоём HydroLAKES; (3) фактические помесячные расходы "
        "р. Или (213–698 м³/с, ср. 417 м³/с) и восточных притоков (51–314 м³/с) за 2025 г., а также 36 отметок уровня Капшагайского "
        "водохранилища (476.15–478.55 м БС); (4) 49 верифицированных фактов по 9 действующим (812.69 МВт) и 1 проектируемой "
        "(49.5 МВт) ГЭС РК с фактической выработкой за 2019–2025 гг."
    )

    add_h2("B. Гибридный ансамбль метеопрогнозирования (Стадия 1)")
    add_body(
        "Подсистема Hybrid Weather Fusion v4.0 прогнозирует 24 метеорологических параметра (+24/+48/+72 ч) на матрице из 311 "
        "признаков (лаги 1–30 сут, термодинамика VPD, двунаправленная орографическая поправка высоты −6.5 °C/км, пространственный "
        "IDW-контекст и синоптические градиенты). Прогноз строится ансамблем четырёх семейств (XGBoost, LightGBM, CatBoost, "
        "табличный PyTorch ResNet) с оптимизацией весов SLSQP на симплексе:"
    )
    add_eq("ŷ(x) = Σ w_m · f_m(x),   Σ w_m = 1,   w_m ≥ 0", "1")
    add_body(
        "Сериализованный промышленный контур (67 файлов, 336.49 МБ) применяет жёсткий фильтр синхронной якорной даты anchor_ts, "
        "исключающий устаревшие станции из оперативного расчёта и карты штормовых предупреждений.", indent=False
    )

    add_h2("C. Физико-информированный 4-уровневый вычислитель гидропотенциала")
    add_body(
        "В модуле backend/analytics/hydropower_potential.py реализована строгая 4-уровневая вложенная модель:"
    )
    add_body(
        "1) Уровень 1 (Теоретический): P_gross = ρ·g·Q·H_br·10⁻⁶ [МВт]. Для Капшагайской ГЭС используется переменный напор "
        "H_br(m) = Z_up(m) − Z_tw по фактическим отметкам 2023–2025 гг."
    )
    add_body(
        "2) Уровень 2 (Технический): гидравлические потери ΔH_loss вычисляются по Дарси–Вейсбаху с итеративным решением уравнения "
        "Колбрука–Уайта для коэффициента трения λ(Re, ε/D):"
    )
    add_eq("ΔH_loss = (λ·L/D + Σξ_i)·(8·Q_p²)/(π²·g·D⁴)", "2")
    add_eq("1/√λ = −2·log₁₀((ε/D)/3.7 + 2.51/(Re·√λ))", "3")
    add_body(
        "Для многоагрегатных ГЭС (N_u ∈ {2,3,4}) оптимизируется число активных агрегатов k* ∈ {1..N_u}, максимизирующее "
        "η_total = η_турб(Q/(k·Q_u,d))·η_ген·η_транс по кривым Гордона (Пелтон α_min=0.10, Каплан 0.20, Фрэнсис 0.28). "
        "В водном балансе водохранилищ вычитаются испарение с зеркала (~1 020 мм/год при 475 м) и фильтрация; зимой (XII–II) "
        "применяется шуго-ледовый коэффициент k_ice = 0.92 (высокогорье) / 0.96 (предгорье).", indent=False
    )
    add_body(
        "3) Уровень 3 (Экономический): расчёт коэффициента возврата капитала CRF и LCOE по методике Gernaat et al. [4] "
        "(r = 8%, n = 40 лет, OPEX = 2%/год, порог рентабельности LCOE ≤ 0.10 USD/кВт·ч):"
    )
    add_eq("CRF = r(1+r)ⁿ / ((1+r)ⁿ − 1),   LCOE = (CAPEX·CRF + OPEX) / E_ann", "4")
    add_body(
        "4) Уровень 4 (Экологический/Устойчивый): накладывается экологический сток Q_env = max(Q_reg, 0.20·Q̄) с физическим "
        "различением приплотинных ГЭС (dam_toe: попуск проходит через турбины, Q_avail = Q_wb) и деривационных ГЭС (diversion: "
        "Q_avail = max(Q_wb − Q_env, 0)). По FDC Вейбулла p_m = m/(N+1) вычисляется гарантированная мощность P90, "
        "избегаемые выбросы CO₂ (0.65 т/МВт·ч) и стресс-сценарии CMIP6 SSP2-4.5 / SSP5-8.5 + Peak Water."
    )
    add_body(
        "Для всего графа HydroRIVERS (19 408 участков, HYRIV_ID → NEXT_DOWN) задача выбора неперекрывающихся виртуальных створов "
        "решается точным Tree-DP динамическим программированием за O(|V|):"
    )
    add_eq("DP_take[u] = w(u) + Σ DP_skip[c];   DP_skip[u] = Σ max(DP_take[c], DP_skip[c])", "5")
    add_body(
        "В оперативном контуре (Стадия 1 → 2 → 3) прогноз Hybrid Weather Fusion v4.0 переносится на высоту зоны стокоформирования "
        "водосбора, вычисляются талый сток Хока, дождевой сток, испарение Пенмана–Дальтона и интервал ±1σ мощности ГЭС на +24/+48/+72 ч.",
        indent=False,
    )

    add_h2("D. Доказательный LLM-агент принятия решений")
    add_body(
        "Агент базируется на локальной модели Qwen/Qwen3-8B с LoRA-адаптером (4-bit NF4, режимы planner и synthesis). Планировщик "
        "транслирует запрос пользователя в операции над закрытым семантическим каталогом (semantic_catalog.py, включая субъект "
        "hydropower_potential), после чего детерминированный исполнитель _hydropower_potential возвращает проверенные числа "
        "и единицы измерения, исключая галлюцинации при генерации ответа."
    )

    # IV. Experimental Results
    add_h1("IV. Экспериментальные результаты и валидация")
    add_h2("A. Точность метеорологического ансамбля")
    add_body(
        "На тесте 2025–2026 гг. ансамбль Hybrid Weather Fusion v4.0 показал MAE(T_avg, +24 ч) = 1.29 °C по Казахстану и "
        "1.130 °C по Или-Балхашскому бассейну (улучшение к базовой модели на 18.9%, p < 10⁻⁵ по тесту Диболда–Мариано), "
        "MAE(+48 ч) = 1.761 °C, MAE(+72 ч) = 2.348 °C, Macro-F1 = 0.779 по 4 фазам осадков и ROC-AUC = 0.989 по заморозкам."
    )

    add_h2("B. Верификация 4-уровневой модели ГЭС и речного графа")
    add_body(
        "Сводные результаты по 10 ГЭС бассейна и речному графу HydroRIVERS приведены в Таблицах I–II и на Рис. 1–2. "
        "Учёт приплотинной схемы и испарения Капшагайского водохранилища (~1.88 км³/год) снизил ошибку модели с −46.05% до −3.00%. "
        "По трём станциям с многолетней фактической выработкой достигнута средняя ошибка MAPE = 4.81%."
    )

    # Switch temporarily to full-width 1-column section for wide IEEE tables & 2-panel figures!
    sec_wide = doc.add_section(WD_SECTION.CONTINUOUS)
    sec_wide.top_margin = sec0.top_margin
    sec_wide.bottom_margin = sec0.bottom_margin
    sec_wide.left_margin = sec0.left_margin
    sec_wide.right_margin = sec0.right_margin
    _set_columns(sec_wide, 1)

    # Table I (HPP 4-tier validation)
    t1_headers = ["ГЭС (река, схема)", "Pуст, МВт", "H, м", "Т1 Вал., ГВт·ч", "Т2 Тех., ГВт·ч", "Т4 Уст., ГВт·ч", "Факт, ГВт·ч", "Ош., %", "P90, МВт", "LCOE, $/кВтч", "+24ч, МВт"]
    t1_rows = []
    for p in summary["plants"]:
        scheme = "припл." if p["intake_type"] == "dam_toe" else "дерив."
        short_name = (
            p["name_ru"]
            .replace(" им. Ш. Чокина", "")
            .replace(" им. У. Д. Кантаева", "")
            .replace(" АО «АлЭС»", "")
            .replace(" (BaskanPOWER)", "")
            .replace(" (ГЭС-2, 3, 4)", "")
            .replace(" контррегулирующая ГЭС (проект)", " (проект)")
        )
        t1_rows.append([
            f"{short_name} ({p['river_name']}, {scheme})",
            f"{p['installed_capacity_mw']:.1f}",
            f"{p['gross_head_m']:.1f}",
            f"{p['annual_gross_energy_gwh']:.1f}",
            f"{p['annual_technical_energy_gwh']:.1f}",
            f"{p['annual_sustainable_energy_gwh']:.1f}",
            f"{p['observed_mean_generation_gwh']:.1f}" if p.get("observed_mean_generation_gwh") else "—",
            f"{p['validation_error_pct']:+.2f}" if p.get("validation_error_pct") is not None else "—",
            f"{p['firm_power_p90_mw']:.1f}",
            f"{p['lcoe_usd_kwh']:.4f}",
            f"{p['live_24h_power_mw']:.1f}" if p.get("live_24h_power_mw") is not None else "—",
        ])
    fl = summary["fleet_summary_operational_kz"]
    lv = summary["live_weather_driven_forecast"]
    t1_rows.insert(9, [
        "Итого действ. флот РК (9 ГЭС)",
        f"{fl['installed_capacity_operational_mw']:.2f}",
        "—",
        f"{fl['tier1_annual_gross_energy_gwh']:.1f}",
        f"{fl['tier2_annual_technical_energy_gwh']:.1f}",
        f"{fl['tier4_annual_sustainable_energy_gwh']:.1f}",
        "MAPE 4.81%",
        "—",
        f"{fl['firm_power_p90_mw']:.1f}",
        f"{fl['fleet_weighted_lcoe_usd_kwh']:.4f}",
        f"{lv['fleet_power_24h_mw']:.1f}",
    ])
    _add_ieee_table(doc, "ТАБЛИЦА I. 4-УРОВНЕВЫЙ ГИДРОЭНЕРГЕТИЧЕСКИЙ ПОТЕНЦИАЛ ГЭС ИЛИ-БАЛХАШСКОГО БАССЕЙНА И ВЕРИФИКАЦИЯ", t1_headers, t1_rows, font_pt=7.2)

    # Embed Figure 1
    p_f1 = doc.add_paragraph()
    p_f1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_f1.paragraph_format.space_before = Pt(3)
    p_f1.paragraph_format.space_after = Pt(2)
    p_f1.add_run().add_picture(str(fig1), width=Inches(6.75))
    p_f1c = doc.add_paragraph()
    p_f1c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_f1c.paragraph_format.space_after = Pt(6)
    rf1 = p_f1c.add_run("Рис. 1. (а) 4-уровневая вложенная иерархия потенциала речной сети HydroRIVERS (Tree-DP, 19 408 участков); (б) верификация модельной устойчивой выработки по фактическим данным ГЭС 2019–2025 гг. (MAPE = 4.81%).")
    rf1.font.size = Pt(8.2)
    rf1.italic = True

    # Table II (HydroRIVERS DAG 4-tier)
    rn = summary["basin_river_network_potential"]
    t2_headers = ["Уровень иерархии (HydroRIVERS DAG)", "Ср. мощность, МВт", "Энергия, ТВт·ч/год", "Створов / участков", "Применённые ограничения"]
    t2_rows = [
        ["Уровень 1. Теоретический (валовой)", f"{rn['tier1_gross_theoretical_mw']:.1f}", f"{rn['tier1_gross_theoretical_twh_yr']:.2f}", f"{rn['perennial_reaches_q_ge_1cms']} уч.", "Полный сток Q ≥ 1 м³/с (11 442.7 км)"],
        ["Уровень 2. Технический (Tree-DP)", f"{rn['tier2_technical_non_overlapping_mw']:.1f}", f"{rn['tier2_technical_non_overlapping_twh_yr']:.2f}", f"{rn['dag_non_overlapping_sites_selected']} ст.", "Без подпора, η=0.84, ΔH_loss=8%"],
        ["Уровень 3. Экономический", f"{rn['tier3_economic_lcoe_le_010_mw']:.1f}", f"{rn['tier3_economic_lcoe_le_010_twh_yr']:.2f}", f"{rn['dag_economically_viable_sites']} ст.", f"LCOE ≤ 0.10 $/кВт·ч (мед. {rn['median_viable_site_lcoe_usd_kwh']:.4f})"],
        ["Уровень 4. Экологический (устойчивый)", f"{rn['tier4_ecological_sustainable_mw']:.1f}", f"{rn['tier4_ecological_sustainable_twh_yr']:.2f}", f"{rn['dag_economically_viable_sites']} ст.", "Экосток Теннанта 20% + ООПТ"],
        ["Итого освоено флотом РК (9 ГЭС)", f"{fl['tier4_annual_sustainable_energy_gwh']/8.76:.1f}", f"{fl['tier4_annual_sustainable_energy_gwh']/1000.0:.2f}", "9 ГЭС", f"Остаточный резерв ≈ {summary['untapped_sustainable_mean_power_mw']:.1f} МВт ср."],
    ]
    _add_ieee_table(doc, "ТАБЛИЦА II. ВЛОЖЕННАЯ 4-УРОВНЕВАЯ ОЦЕНКА ПОТЕНЦИАЛА РЕЧНОЙ СЕТИ ИЛИ-БАЛХАША (19 408 УЧАСТКОВ)", t2_headers, t2_rows, font_pt=7.6)

    # Embed Figure 2
    p_f2 = doc.add_paragraph()
    p_f2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_f2.paragraph_format.space_before = Pt(2)
    p_f2.paragraph_format.space_after = Pt(2)
    p_f2.add_run().add_picture(str(fig2), width=Inches(6.75))
    p_f2c = doc.add_paragraph()
    p_f2c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_f2c.paragraph_format.space_after = Pt(6)
    rf2 = p_f2c.add_run("Рис. 2. (а) Внутригодовой профиль устойчивой мощности и гарантированный уровень P90 для Капшагайской и Мойнакской ГЭС; (б) климатическая чувствительность выработки по сценариям CMIP6 SSP2-4.5 и SSP5-8.5 с фактором деградации ледников Peak Water.")
    rf2.font.size = Pt(8.2)
    rf2.italic = True

    # Embed Figure 3 (Water-Energy Optimization Pareto + MILP)
    p_f3 = doc.add_paragraph()
    p_f3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_f3.paragraph_format.space_before = Pt(2)
    p_f3.paragraph_format.space_after = Pt(2)
    p_f3.add_run().add_picture(str(fig3), width=Inches(6.75))
    p_f3c = doc.add_paragraph()
    p_f3c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_f3c.paragraph_format.space_after = Pt(6)
    rf3 = p_f3c.add_run("Рис. 3. Водосберегающая оптимизация выработки: (а) фронт Парето Капшагайского вдхр. (SciPy SLSQP, S₁₃ ≥ S₁, Q ≥ 150 м³/с); (б) кривая эффективности бюджета HiGHS MILP (лимит доп. испарения ≤ 20 млн м³/год).")
    rf3.font.size = Pt(8.2)
    rf3.italic = True

    # --- Return to 2-column IEEE layout for Optimization, Discussion, Conclusion & References ---
    sec_tail = doc.add_section(WD_SECTION.CONTINUOUS)
    sec_tail.top_margin = sec0.top_margin
    sec_tail.bottom_margin = sec0.bottom_margin
    sec_tail.left_margin = sec0.left_margin
    sec_tail.right_margin = sec0.right_margin
    _set_columns(sec_tail, 2, space_pt=14.0)

    add_h2("C. Водосберегающая оптимизация выработки (SLSQP + BEP + MILP)")
    add_body(
        "Применение трёхрычажной оптимизации при сохранении водного баланса (S₁₃ ≥ S₁, Q ≥ Q_env, учёт прямых осадков "
        "на зеркало 289.9 мм/год по 25-летнему архиву 407 689 станция-дней и берегового предела Капшагая 479.8 м БС) "
        "увеличивает суммарную выработку с 2 651.37 до 3 108.10 ГВт·ч/год (+456.73 ГВт·ч, +17.23%, −296.9 тыс. т CO₂/год): "
        "SLSQP-график Капшагая (+39.7 ГВт·ч) и Мойнака (+23.1 ГВт·ч; 25-летнее матожидание P10/P50/P90: +31.6 и +16.6 ГВт·ч), "
        "оптимальная агрегатная диспетчеризация BEP (+64.61 ГВт·ч без доп. воды) и водосберегающий портфель HiGHS MILP "
        "в бюджете $200 млн (+393.93 ГВт·ч, 5 проектов, LCOE = $0.0527/кВт·ч). Учёт паспортов турбин и износа в витрине DWH "
        "vw_hpp_full_digital_twin снизил ошибку Алматинского каскада (1953 г.) до −3.0%."
    )

    add_h1("V. Обсуждение и ограничения")
    add_body(
        "В оперативном контуре на дату 2026-03-08 (запуск ai_su_fusion_v4-20260307T00Z) прогнозируемая суммарная мощность "
        "действующего флота составляет 217.03 МВт (+24 ч) → 217.30 МВт (+48 ч) → 220.50 МВт (+72 ч) (5 208.7 МВт·ч/сут). "
        "Стресс-тест CMIP6 SSP5-8.5 + Peak Water (+3.0 °C, −12% осадков, ледниковый фактор 0.85) выявляет риск падения годовой "
        "выработки на 28–38%, что подтверждает экономический приоритет контррегулирующей Кербулакской ГЭС (LCOE = 0.0350 $/кВт·ч)."
    )
    add_body(
        "Ключевыми направлениями развития являются: (1) замена геоморфологических уклонов HydroRIVERS на высокоточную ЦМР FABDEM "
        "(30 м) с алгоритмом breaching для снижения вертикального смещения напора; (2) сопряжение с гляциологической моделью OGGM "
        "и региональной сетью EA-LSTM (NeuralHydrology) для прогнозирования стока в неизученных горных створах; (3) переход к "
        "стохастической оптимизации каскада (SDDP/MILP) с учётом твёрдого стока, заиления и ирригационных приоритетов. Все модули "
        "промышленного контура (REST API, DWH-схема, агент, фронтенд-клиент) верифицированы автоматическими тестами (55/55 pytest, "
        "0 ошибок TypeScript)."
    )

    add_h1("VI. Заключение")
    add_body(
        "Разработана и экспериментально подтверждена интегрированная платформа AI-SU, объединяющая многосемейное ML-метеопрогнозирование "
        "(MAE = 1.130 °C по бассейну), 4-уровневую физико-экономическую модель гидропотенциала (MAPE = 4.81% по факту выработки "
        "ГЭС), точный Tree-DP скрининг 19 408 участков HydroRIVERS и доказательный LLM-агент Qwen3-8B (LoRA). Действующий флот "
        "9 ГЭС РК (812.69 МВт) обеспечивает 2 651.37 ГВт·ч/год устойчивой генерации (LCOE = 0.0549 USD/кВт·ч, −1 723.4 тыс. т CO₂/год), "
        "а остаточный экологически устойчивый потенциал бассейна (≈ 44.6 МВт ср., суммарно до 3.04 ТВт·ч/год) оптимально реализуется "
        "вводом Кербулакской ГЭС и точечных малых деривационных ГЭС."
    )

    add_h1("Список литературы")
    refs = [
        "[1] IEA, Hydropower Special Market Report: Analysis and Forecast to 2030. Paris: IEA Publications, 2021.",
        "[2] IPCC, Climate Change 2021: The Physical Science Basis (AR6 WG1). Cambridge Univ. Press, 2021.",
        "[3] O. A. C. Hoes et al., \"Systematic high-resolution assessment of global hydropower potential,\" PLOS ONE, vol. 12, no. 2, e0171844, 2017.",
        "[4] D. E. H. J. Gernaat et al., \"High-resolution assessment of global technical and economic hydropower potential,\" Nature Energy, vol. 2, no. 10, pp. 821–828, 2017.",
        "[5] A. Korkovelos et al., \"A geospatial assessment of small-scale hydropower potential in Sub-Saharan Africa,\" Energies, vol. 11, no. 11, 3100, 2018.",
        "[6] F. Kratzert et al., \"Rainfall-runoff modelling using Long Short-Term Memory (LSTM) networks,\" Hydrol. Earth Syst. Sci., vol. 22, pp. 6005–6022, 2018.",
        "[7] J. D. Hunt et al., \"Global resource potential of seasonal pumped hydropower storage,\" Nature Communications, vol. 11, 947, 2020.",
        "[8] R. M. Vogel and N. M. Fennessey, \"Flow-duration curves. I: New interpretation,\" J. Water Resour. Plan. Manag., vol. 120, no. 4, pp. 485–504, 1994.",
        "[9] J. L. Gordon, \"Hydraulic turbine efficiency,\" Can. J. Civ. Eng., vol. 28, no. 2, pp. 238–253, 2001.",
        "[10] D. L. Tennant, \"Instream flow regimens for fish, wildlife, recreation and related environmental resources,\" Fisheries, vol. 1, no. 4, pp. 6–10, 1976.",
        "[11] M. V. F. Pereira and L. M. V. G. Pinto, \"Multi-stage stochastic optimization applied to energy planning,\" Math. Program., vol. 52, pp. 359–375, 1991.",
        "[12] R. Hock, \"Temperature index melt modelling in mountain areas,\" J. Hydrology, vol. 282, pp. 104–115, 2003.",
        "[13] T. Chen and C. Guestrin, \"XGBoost: A scalable tree boosting system,\" in Proc. 22nd ACM SIGKDD, 2016, pp. 785–794.",
        "[14] G. Ke et al., \"LightGBM: A highly efficient gradient boosting decision tree,\" NeurIPS, vol. 30, 2017.",
        "[15] L. Prokhorenkova et al., \"CatBoost: Unbiased boosting with categorical features,\" NeurIPS, vol. 31, 2018.",
        "[16] M. Huss and R. Hock, \"Global-scale hydrological response to future glacier mass loss,\" Nature Climate Change, vol. 8, pp. 135–140, 2018.",
        "[17] P. Lewis et al., \"Retrieval-augmented generation for knowledge-intensive NLP tasks,\" NeurIPS, vol. 33, 2020.",
        "[18] B. Lehner and G. Grill, \"Global river hydrography and network routing,\" Hydrological Processes, vol. 27, no. 15, pp. 2171–2186, 2013.",
    ]
    for ref in refs:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.left_indent = Cm(0.42)
        p.paragraph_format.first_line_indent = Cm(-0.42)
        p.paragraph_format.space_after = Pt(1.8)
        r = p.add_run(ref)
        r.font.name = "Times New Roman"
        r.font.size = Pt(7.8)

    out_docx = PAPER_DIR / "AI_SU_IEEE_Paper_Draft_RU.docx"
    doc.save(str(out_docx))
    return out_docx


def export_docx_to_pdf(docx_path: Path, pdf_path: Path) -> None:
    import subprocess

    src = str(docx_path.resolve()).replace("'", "''")
    dst = str(pdf_path.resolve()).replace("'", "''")
    ps_script = (
        "$word = New-Object -ComObject Word.Application; "
        "$word.Visible = $false; "
        "$word.DisplayAlerts = 0; "
        f"$doc = $word.Documents.Open('{src}', $false, $true); "
        f"$doc.ExportAsFixedFormat('{dst}', 17, $false, 0, 0, 1, 1, 0, $true, $true, 1); "
        "$doc.Close($false); "
        "$word.Quit();"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        check=True,
        capture_output=True,
        text=True,
    )


def verify_pdf(pdf_path: Path) -> dict[str, object]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    pages = len(reader.pages)
    first_text = (reader.pages[0].extract_text() or "").strip()
    return {
        "pdf": str(pdf_path),
        "pages": pages,
        "size_kb": round(pdf_path.stat().st_size / 1024.0, 1),
        "has_text": len(first_text) > 100,
    }


def main() -> None:
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    details = json.loads(DETAILS_PATH.read_text(encoding="utf-8"))

    fig1, fig2, fig3 = build_figures(summary, details)
    docx_path = build_ieee_docx(summary, fig1, fig2, fig3)
    pdf_path = PAPER_DIR / "AI_SU_IEEE_Paper_Draft_RU.pdf"
    export_docx_to_pdf(docx_path, pdf_path)
    info = verify_pdf(pdf_path)

    mirrored = []
    if MIRROR_DIR.is_dir():
        for src in (PAPER_DIR / "AI_SU_IEEE_Paper_Draft_RU.md", docx_path, pdf_path):
            dst = MIRROR_DIR / src.name
            try:
                shutil.copy2(src, dst)
                mirrored.append(str(dst))
            except PermissionError:
                mirrored.append(f"SKIPPED_LOCKED: {dst}")

    print(json.dumps({
        "figures": [str(fig1), str(fig2), str(fig3)],
        "docx": str(docx_path),
        "pdf_verification": info,
        "mirrored": mirrored,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
