import * as echarts from "echarts";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { analyticsApi } from "../../api/analytics";
import {
  DataTable,
  DataTableBody,
  DataTableCell,
  DataTableHead,
  DataTableHeader,
  DataTableRow,
} from "../../components/ui/DataTable";
import { formatShortDate } from "../../utils/formatters";
import "./HydropowerPotentialWorkbench.css";

type Lang = "ru" | "kk" | "en";
type TabId = "basin" | "plant" | "optimize" | "custom";

const COPY: Record<Lang, Record<string, string>> = {
  ru: {
    eyebrow: "4-УРОВНЕВЫЙ ГИДРОЭНЕРГЕТИЧЕСКИЙ ПОТЕНЦИАЛ И LIVE ML-ПРОГНОЗ",
    title: "Калькулятор и аналитика гидропотенциала Или-Балхашского бассейна",
    subtitle: "Каскад расчёта от физики стока до экологически безопасной выработки + 72-часовой прогноз Hybrid Weather Fusion v4.0",
    mlBadge: "ML-прогноз 72 ч (Weather v4.0)",
    refresh: "Обновить",
    exportCsv: "Экспорт CSV",
    exportJson: "Экспорт JSON",
    tabBasin: "Бассейн и 4 уровня",
    tabPlant: "Детальный разбор ГЭС",
    tabOptimize: "Оптимизация (Энергия + Вода)",
    tabCustom: "Калькулятор своего створа",
    presetBase: "Базовый (20%)",
    presetSsp245: "SSP2-4.5 (+1.5°C, −5%)",
    presetSsp585: "SSP5-8.5 (+3.0°C, −15%)",
    presetEco30: "Экосток 30%",
    presetWet: "Влажный (+1.5°C, +10%)",
    eflowLabel: "Экосток Теннанта",
    dtLabel: "ΔT климата",
    dpLabel: "ΔОсадки",
    kpiInstalled: "Действующий флот РК",
    kpiSustainable: "Устойчивый потенциал (Т4)",
    kpiFirm: "Гарантированная мощность P90",
    kpiLcoe: "Средневзвешенный LCOE",
    kpiLive: "Прогноз +24 / +48 / +72 ч",
    kpiCo2: "Избегаемые выбросы CO₂",
    dagTitle: "4-уровневый каскад речной сети HydroRIVERS (Tree-DP, 19 408 уч.)",
    scenarioTitle: "Сравнение климатических и экологических сценариев (флот РК)",
    plantsTitle: "Сводная верификация 10 ГЭС бассейна (кликните по строке для разбора)",
    loading: "Выполняется физико-экономический расчёт…",
    errorPrefix: "Ошибка расчёта",
    selectPlant: "Выберите ГЭС для детального анализа",
    monthlyTitle: "Помесячный профиль мощности (Т1 Валовой vs Т4 Устойчивый)",
    fdcTitle: "Кривая обеспеченности стока FDC (Вейбулл)",
    live72Title: "Оперативный метео-гидроэнергетический прогноз (+24 / +48 / +72 ч)",
    econTitle: "Экономика (CAPEX / CRF / LCOE) и гидравлика (Колбрук–Уайт)",
    customTitle: "Расчёт произвольного проектного створа ГЭС",
    customSubmit: "Рассчитать 4 уровня потенциала",
    calculating: "Расчёт…",
    colPlant: "ГЭС / Река",
    colScheme: "Схема",
    colInst: "Pуст, МВт",
    colT1: "Т1 Вал., ГВт·ч",
    colT2: "Т2 Тех., ГВт·ч",
    colT4: "Т4 Уст., ГВт·ч",
    colObs: "Факт / Ош.",
    colP90: "P90, МВт",
    colLcoe: "LCOE, $/кВт·ч",
    colLive: "+24/+48/+72ч, МВт",
    colRegime: "Режим",
    damToe: "припл.",
    diversion: "дерив.",
  },
  kk: {
    eyebrow: "4 ДЕҢГЕЙЛІ СУ ЭНЕРГЕТИКАЛЫҚ ӘЛЕУЕТ ЖӘНЕ LIVE ML-БОЛЖАМ",
    title: "Іле-Балқаш бассейнінің гидроәлеует калькуляторы және аналитикасы",
    subtitle:
      "Ағын физикасынан экологиялық қауіпсіз өндіріске дейінгі 4 деңгей + Hybrid Weather Fusion v4.0 72 сағаттық болжамы",
    mlBadge: "ML-болжам 72 сағ (Weather v4.0)",
    refresh: "Жаңарту",
    exportCsv: "CSV экспорт",
    exportJson: "JSON экспорт",
    tabBasin: "Бассейн және 4 деңгей",
    tabPlant: "СЭС егжей-тегжейлі талдауы",
    tabOptimize: "Оңтайландыру (Энергия + Су)",
    tabCustom: "Өз створыңды есептеу",
    presetBase: "Базалық (20%)",
    presetSsp245: "SSP2-4.5 (+1.5°C, −5%)",
    presetSsp585: "SSP5-8.5 (+3.0°C, −15%)",
    presetEco30: "Экоағын 30%",
    presetWet: "Ылғалды (+1.5°C, +10%)",
    eflowLabel: "Теннант экоағыны",
    dtLabel: "Климат ΔT",
    dpLabel: "ΔЖауын-шашын",
    kpiInstalled: "ҚР жұмыс істейтін СЭС",
    kpiSustainable: "Тұрақты әлеует (Т4)",
    kpiFirm: "Кепілдендірілген қуат P90",
    kpiLcoe: "Орташа LCOE",
    kpiLive: "Болжам +24 / +48 / +72 сағ",
    kpiCo2: "Болдырмаған CO₂",
    dagTitle: "HydroRIVERS өзен желісінің 4 деңгейлі каскады (Tree-DP, 19 408 уч.)",
    scenarioTitle: "Климаттық және экологиялық сценарийлерді салыстыру",
    plantsTitle: "Бассейннің 10 СЭС жиынтық верификациясы (талдау үшін жолды басыңыз)",
    loading: "Физика-экономикалық есептеу орындалуда…",
    errorPrefix: "Есептеу қатесі",
    selectPlant: "Егжей-тегжейлі талдау үшін СЭС таңдаңыз",
    monthlyTitle: "Айлық қуат профилі (Т1 Жалпы vs Т4 Тұрақты)",
    fdcTitle: "Ағынмен қамтамасыз ету қисығы FDC (Вейбулл)",
    live72Title: "Жедел метео-гидроэнергетикалық болжам (+24 / +48 / +72 сағ)",
    econTitle: "Экономика (CAPEX / CRF / LCOE) және гидравлика",
    customTitle: "Ерікті жобалық СЭС створын есептеу",
    customSubmit: "4 деңгейлі әлеуетті есептеу",
    calculating: "Есептелуде…",
    colPlant: "СЭС / Өзен",
    colScheme: "Схема",
    colInst: "Pорн, МВт",
    colT1: "Т1 Жалпы, ГВт·сағ",
    colT2: "Т2 Тех., ГВт·сағ",
    colT4: "Т4 Тұр., ГВт·сағ",
    colObs: "Нақты / Қате",
    colP90: "P90, МВт",
    colLcoe: "LCOE, $/кВт·сағ",
    colLive: "+24/+48/+72сағ, МВт",
    colRegime: "Режим",
    damToe: "бөгеттік",
    diversion: "дерив.",
  },
  en: {
    eyebrow: "4-TIER HYDROPOWER POTENTIAL & LIVE ML FORECAST",
    title: "Ili-Balkhash Basin Hydropower Potential Workbench",
    subtitle:
      "Physics-to-sustainability 4-tier cascade + live 72-hour Hybrid Weather Fusion v4.0 forecast",
    mlBadge: "Live ML 72h (Weather v4.0)",
    refresh: "Refresh",
    exportCsv: "Export CSV",
    exportJson: "Export JSON",
    tabBasin: "Basin & 4 Tiers",
    tabPlant: "Plant Deep Dive",
    tabOptimize: "Optimize (Energy + Water)",
    tabCustom: "Custom Site Calculator",
    presetBase: "Baseline (20%)",
    presetSsp245: "SSP2-4.5 (+1.5°C, −5%)",
    presetSsp585: "SSP5-8.5 (+3.0°C, −15%)",
    presetEco30: "E-flow 30%",
    presetWet: "Wet (+1.5°C, +10%)",
    eflowLabel: "Tennant e-flow",
    dtLabel: "Climate ΔT",
    dpLabel: "ΔPrecipitation",
    kpiInstalled: "Operational KZ Fleet",
    kpiSustainable: "Sustainable Potential (T4)",
    kpiFirm: "Firm Power P90",
    kpiLcoe: "Weighted Fleet LCOE",
    kpiLive: "Forecast +24 / +48 / +72h",
    kpiCo2: "Avoided CO₂ Emissions",
    dagTitle: "HydroRIVERS 4-Tier Nested Cascade (Tree-DP, 19,408 reaches)",
    scenarioTitle: "Basin Climate & Ecological Scenario Comparison",
    plantsTitle: "10 Basin HPPs Validation & 72h Forecast (click any row to inspect)",
    loading: "Running physics & economic solver…",
    errorPrefix: "Calculation error",
    selectPlant: "Select a hydropower plant",
    monthlyTitle: "Monthly Power Profile (T1 Gross vs T4 Sustainable)",
    fdcTitle: "Flow Duration Curve (Weibull FDC)",
    live72Title: "Live Weather-Driven Hydropower Forecast (+24 / +48 / +72h)",
    econTitle: "Economics (CAPEX / CRF / LCOE) & Colebrook–White Hydraulics",
    customTitle: "Custom Hydropower Site Calculator",
    customSubmit: "Calculate 4-Tier Potential",
    calculating: "Calculating…",
    colPlant: "HPP / River",
    colScheme: "Scheme",
    colInst: "P_inst, MW",
    colT1: "T1 Gross, GWh",
    colT2: "T2 Tech, GWh",
    colT4: "T4 Sust, GWh",
    colObs: "Obs / Err",
    colP90: "P90, MW",
    colLcoe: "LCOE, $/kWh",
    colLive: "+24/+48/+72h, MW",
    colRegime: "Dispatch regime",
    damToe: "dam-toe",
    diversion: "diversion",
  },
};

function MiniEChart({ option }: { option: Record<string, unknown> }) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current);
    chart.setOption(option, true);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [option]);
  return <div ref={ref} className="hp-chart" />;
}

function downloadBlob(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function nfmt(v: number | null | undefined, digits = 1): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return v.toLocaleString("ru-RU", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export default function HydropowerPotentialWorkbench() {
  const { i18n } = useTranslation();
  const [searchParams] = useSearchParams();
  const rawLang = (i18n.resolvedLanguage || i18n.language || "ru").slice(0, 2).toLowerCase();
  const lang: Lang = rawLang === "kk" ? "kk" : rawLang === "en" ? "en" : "ru";
  const copy = COPY[lang];

  const plantParam = searchParams.get("plant")?.trim() || "";
  const [tab, setTab] = useState<TabId>(() => (plantParam ? "plant" : "basin"));
  const [envFlow, setEnvFlow] = useState(0.2);
  const [deltaT, setDeltaT] = useState(0);
  const [deltaP, setDeltaP] = useState(0);

  const [basin, setBasin] = useState<any>(null);
  const [basinLoading, setBasinLoading] = useState(true);
  const [basinError, setBasinError] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  const [selectedSlug, setSelectedSlug] = useState(() => plantParam || "kapshagai");
  const [plantDetail, setPlantDetail] = useState<any>(null);
  const [plantLoading, setPlantLoading] = useState(false);

  useEffect(() => {
    if (plantParam) {
      setSelectedSlug(plantParam);
      setTab("plant");
    }
  }, [plantParam]);

  const [optWaterPriority, setOptWaterPriority] = useState(0.15);
  const [optStrictEvap, setOptStrictEvap] = useState(false);
  const [optBudget, setOptBudget] = useState(200);
  const [optData, setOptData] = useState<any>(null);
  const [optLoading, setOptLoading] = useState(false);
  const [optError, setOptError] = useState("");

  const [customForm, setCustomForm] = useState({
    name: "Проектная горная ГЭС",
    mean_inflow_m3_s: "24",
    gross_head_m: "165",
    design_discharge_m3_s: "30",
    installed_capacity_mw: "42",
    turbine_type: "francis",
    intake_type: "diversion",
    num_units: "2",
    penstock_length_m: "2400",
    penstock_diameter_m: "2.5",
  });
  const [customResult, setCustomResult] = useState<any>(null);
  const [customLoading, setCustomLoading] = useState(false);
  const [customError, setCustomError] = useState("");

  useEffect(() => {
    let active = true;
    const abort = new AbortController();
    setBasinLoading(true);
    setBasinError("");
    analyticsApi
      .hydropowerPotentialBasinSummary(
        {
          env_flow_fraction: envFlow,
          climate_delta_t_c: deltaT,
          climate_precip_pct: deltaP,
          include_live_weather: true,
        },
        abort.signal,
      )
      .then((res) => {
        if (active) setBasin(res.data);
      })
      .catch((err) => {
        if (active && err.name !== "AbortError") setBasinError(err.message || "Error");
      })
      .finally(() => {
        if (active) setBasinLoading(false);
      });
    return () => {
      active = false;
      abort.abort();
    };
  }, [envFlow, deltaT, deltaP, reloadTick]);

  useEffect(() => {
    if (tab !== "plant" || !selectedSlug) return;
    let active = true;
    const abort = new AbortController();
    setPlantLoading(true);
    analyticsApi
      .hydropowerPotentialPlant(
        selectedSlug,
        {
          env_flow_fraction: envFlow,
          climate_delta_t_c: deltaT,
          climate_precip_pct: deltaP,
          include_live_weather: true,
        },
        abort.signal,
      )
      .then((res) => {
        if (active) setPlantDetail(res.data);
      })
      .catch(() => {
        if (active) setPlantDetail(null);
      })
      .finally(() => {
        if (active) setPlantLoading(false);
      });
    return () => {
      active = false;
      abort.abort();
    };
  }, [tab, selectedSlug, envFlow, deltaT, deltaP, reloadTick]);

  useEffect(() => {
    if (tab !== "optimize") return;
    let active = true;
    const abort = new AbortController();
    setOptLoading(true);
    setOptError("");
    analyticsApi
      .hydropowerOptimizeBasin(
        {
          water_priority: optWaterPriority,
          strict_zero_extra_evap: optStrictEvap,
          budget_mln_usd: optBudget,
          env_flow_fraction: envFlow,
          climate_delta_t_c: deltaT,
          climate_precip_pct: deltaP,
        },
        abort.signal,
      )
      .then((res) => {
        if (active) setOptData(res.data);
      })
      .catch((err) => {
        if (active && err.name !== "AbortError") setOptError(err.message || "Error");
      })
      .finally(() => {
        if (active) setOptLoading(false);
      });
    return () => {
      active = false;
      abort.abort();
    };
  }, [tab, optWaterPriority, optStrictEvap, optBudget, envFlow, deltaT, deltaP, reloadTick]);

  async function runCustom(event: FormEvent) {
    event.preventDefault();
    setCustomLoading(true);
    setCustomError("");
    try {
      const res = await analyticsApi.calculateHydropowerPotential({
        name: customForm.name,
        mean_inflow_m3_s: Number(customForm.mean_inflow_m3_s),
        gross_head_m: Number(customForm.gross_head_m),
        design_discharge_m3_s: Number(customForm.design_discharge_m3_s),
        installed_capacity_mw: Number(customForm.installed_capacity_mw),
        turbine_type: customForm.turbine_type,
        intake_type: customForm.intake_type,
        num_units: Number(customForm.num_units),
        penstock_length_m: Number(customForm.penstock_length_m),
        penstock_diameter_m: Number(customForm.penstock_diameter_m),
        env_flow_fraction: envFlow,
        climate_delta_t_c: deltaT,
        climate_precip_pct: deltaP,
      });
      setCustomResult(res.data);
    } catch (err) {
      setCustomError(err instanceof Error ? err.message : "Error");
    } finally {
      setCustomLoading(false);
    }
  }

  function exportCsv() {
    if (!basin?.plants?.length) return;
    const headers = [
      "slug",
      "name_ru",
      "river_name",
      "status",
      "intake_type",
      "installed_capacity_mw",
      "gross_head_m",
      "tier1_gross_gwh",
      "tier2_technical_gwh",
      "tier4_sustainable_gwh",
      "firm_power_p90_mw",
      "lcoe_usd_kwh",
      "observed_mean_gwh",
      "validation_error_pct",
      "live_24h_mw",
      "live_48h_mw",
      "live_72h_mw",
      "avoided_co2_kt_yr",
    ];
    const rows = basin.plants.map((p: any) =>
      [
        p.slug,
        `"${String(p.name_ru).replace(/"/g, '""')}"`,
        p.river_name,
        p.status,
        p.intake_type,
        p.installed_capacity_mw,
        p.gross_head_m,
        p.annual_gross_energy_gwh,
        p.annual_technical_energy_gwh,
        p.annual_sustainable_energy_gwh,
        p.firm_power_p90_mw,
        p.lcoe_usd_kwh,
        p.observed_mean_generation_gwh ?? "",
        p.validation_error_pct ?? "",
        p.live_24h_power_mw ?? "",
        p.live_48h_power_mw ?? "",
        p.live_72h_power_mw ?? "",
        p.avoided_co2_kt_yr,
      ].join(","),
    );
    downloadBlob(
      `ai_su_hydropower_potential_ef${Math.round(envFlow * 100)}_dt${deltaT}_dp${deltaP}.csv`,
      "\uFEFF" + [headers.join(","), ...rows].join("\n"),
      "text/csv;charset=utf-8",
    );
  }

  function exportJson() {
    const payload = tab === "plant" && plantDetail ? plantDetail : tab === "custom" && customResult ? customResult : basin;
    if (!payload) return;
    downloadBlob(
      `ai_su_hydropower_${tab}.json`,
      JSON.stringify(payload, null, 2),
      "application/json;charset=utf-8",
    );
  }

  const dagOption = useMemo(() => {
    const rn = basin?.basin_river_network_potential;
    const fl = basin?.fleet_summary_operational_kz;
    if (!rn || !fl) return {};
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 16, right: 16, top: 38, bottom: 26, containLabel: true },
      xAxis: {
        type: "category",
        data: ["Т1 Валовой", "Т2 Техн. (DAG)", "Т3 Эконом.", "Т4 Устойч.", "Освоено РК"],
        axisLabel: { fontSize: 11, interval: 0 },
      },
      yAxis: { type: "value", name: "ТВт·ч/год", nameGap: 14, nameTextStyle: { fontSize: 11, align: "left" } },
      series: [
        {
          type: "bar",
          barWidth: "52%",
          data: [
            { value: rn.tier1_gross_theoretical_twh_yr, itemStyle: { color: "#2b5c8f" } },
            { value: rn.tier2_technical_non_overlapping_twh_yr, itemStyle: { color: "#3e7cb1" } },
            { value: rn.tier3_economic_lcoe_le_010_twh_yr, itemStyle: { color: "#5a9bd5" } },
            { value: rn.tier4_ecological_sustainable_twh_yr, itemStyle: { color: "#2d8a68" } },
            { value: Number((fl.tier4_annual_sustainable_energy_gwh / 1000).toFixed(2)), itemStyle: { color: "#d97706" } },
          ],
          label: { show: true, position: "top", fontSize: 11 },
        },
      ],
    };
  }, [basin]);

  const monthlyOption = useMemo(() => {
    const rows = plantDetail?.monthly_profile;
    if (!rows?.length) return {};
    const p90 = plantDetail?.tier4_ecological_sustainable_potential?.firm_power_p90_mw ?? 0;
    return {
      tooltip: { trigger: "axis" },
      legend: { top: 2, textStyle: { fontSize: 11 } },
      grid: { left: 16, right: 16, top: 44, bottom: 24, containLabel: true },
      xAxis: { type: "category", data: rows.map((r: any) => r.month_ru) },
      yAxis: { type: "value", name: "МВт", nameGap: 12 },
      series: [
        {
          name: "Т1 Валовая",
          type: "line",
          smooth: true,
          lineStyle: { type: "dashed", width: 1.5 },
          data: rows.map((r: any) => r.gross_power_mw),
        },
        {
          name: "Т4 Устойчивая",
          type: "bar",
          barWidth: "48%",
          itemStyle: { color: "#1d6fa5" },
          data: rows.map((r: any) => r.sustainable_power_mw),
        },
        {
          name: "P90",
          type: "line",
          symbol: "none",
          lineStyle: { color: "#c2410c", type: "dotted", width: 2 },
          data: rows.map(() => p90),
        },
      ],
    };
  }, [plantDetail]);

  const fdcOption = useMemo(() => {
    const curve = plantDetail?.tier4_ecological_sustainable_potential?.fdc_quantiles_m3_s?.weibull_curve;
    if (!curve?.length) return {};
    const qEnv = plantDetail?.engineering_inputs?.environmental_flow_m3_s ?? 0;
    return {
      tooltip: { trigger: "axis" },
      legend: { top: 2, textStyle: { fontSize: 11 } },
      grid: { left: 16, right: 24, top: 44, bottom: 26, containLabel: true },
      xAxis: {
        type: "category",
        name: "p, %",
        data: curve.map((c: any) => `${c.exceedance_pct}%`),
      },
      yAxis: { type: "value", name: "м³/с", nameGap: 12 },
      series: [
        {
          name: "FDC Q(p)",
          type: "line",
          smooth: true,
          areaStyle: { opacity: 0.16 },
          itemStyle: { color: "#2d8a68" },
          data: curve.map((c: any) => c.discharge_m3_s),
        },
        {
          name: "Q_env",
          type: "line",
          symbol: "none",
          lineStyle: { color: "#dc2626", type: "dashed" },
          data: curve.map(() => qEnv),
        },
      ],
    };
  }, [plantDetail]);

  const fanOption = useMemo(() => {
    const hs = plantDetail?.live_weather_forecast?.horizons;
    if (!hs?.length) return {};
    const labels = hs.map((h: any) => `+${h.lead_hours} ч`);
    const p10 = hs.map((h: any) => Number(h.power_p10_mw ?? h.power_ci_low_mw ?? 0));
    const p50 = hs.map((h: any) => Number(h.power_p50_mw ?? h.forecast_power_mw ?? 0));
    const p90 = hs.map((h: any) => Number(h.power_p90_mw ?? h.power_ci_high_mw ?? 0));
    const bandWidth = p90.map((v: number, i: number) => Number(Math.max(v - p10[i], 0).toFixed(2)));
    return {
      tooltip: {
        trigger: "axis",
        formatter: (params: any[]) => {
          const idx = params?.[0]?.dataIndex ?? 0;
          const h = hs[idx];
          if (!h) return "";
          return [
            `<strong>+${h.lead_hours} ч</strong>`,
            `P90 (тёплый): ${nfmt(p90[idx], 1)} МВт`,
            `P50 (медиана): <strong>${nfmt(p50[idx], 1)} МВт</strong>`,
            `P10 (холодный): ${nfmt(p10[idx], 1)} МВт`,
            `Температура ст. (P10 / P50 / P90): ${h.station_tavg_q10_c ?? "—"} / ${h.station_tavg_q50_c ?? h.station_tavg_c} / ${h.station_tavg_q90_c ?? "—"} °C`,
          ].join("<br/>");
        },
      },
      legend: { top: 2, textStyle: { fontSize: 11 }, data: ["P50 (медиана)", "P90", "P10"] },
      grid: { left: 16, right: 16, top: 38, bottom: 22, containLabel: true },
      xAxis: { type: "category", data: labels },
      yAxis: { type: "value", name: "МВт", nameGap: 10 },
      series: [
        {
          name: "P10_base",
          type: "line",
          stack: "p10_p90_band",
          silent: true,
          symbol: "none",
          lineStyle: { opacity: 0 },
          areaStyle: { opacity: 0 },
          data: p10,
          tooltip: { show: false },
        },
        {
          name: "Коридор P10–P90",
          type: "line",
          stack: "p10_p90_band",
          silent: true,
          symbol: "none",
          lineStyle: { opacity: 0 },
          areaStyle: { color: "rgba(29, 111, 165, 0.16)" },
          data: bandWidth,
          tooltip: { show: false },
        },
        {
          name: "P90",
          type: "line",
          smooth: true,
          symbolSize: 5,
          lineStyle: { color: "#2d8a68", type: "dashed", width: 1.5 },
          itemStyle: { color: "#2d8a68" },
          data: p90,
        },
        {
          name: "P50 (медиана)",
          type: "line",
          smooth: true,
          symbolSize: 7,
          lineStyle: { color: "#1d6fa5", width: 2.5 },
          itemStyle: { color: "#1d6fa5" },
          data: p50,
        },
        {
          name: "P10",
          type: "line",
          smooth: true,
          symbolSize: 5,
          lineStyle: { color: "#64748b", type: "dashed", width: 1.5 },
          itemStyle: { color: "#64748b" },
          data: p10,
        },
      ],
    };
  }, [plantDetail]);

  const paretoOption = useMemo(() => {
    const pts = optData?.lever1_reservoir_slsqp?.kapshagai?.pareto_front;
    if (!pts?.length) return {};
    return {
      tooltip: { trigger: "axis" },
      legend: { top: 2, textStyle: { fontSize: 11 } },
      grid: { left: 16, right: 16, top: 46, bottom: 24, containLabel: true },
      xAxis: { type: "category", data: pts.map((p: any) => `λ=${p.water_priority}`) },
      yAxis: [
        { type: "value", name: "ГВт·ч", nameGap: 12 },
        { type: "value", name: "Экон. исп., млн м³", nameGap: 12 },
      ],
      series: [
        {
          name: "Выработка, ГВт·ч",
          type: "bar",
          barWidth: "42%",
          itemStyle: { color: "#1d6fa5" },
          data: pts.map((p: any) => p.annual_energy_gwh),
        },
        {
          name: "Сэкономлено испарения, млн м³",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          itemStyle: { color: "#2d8a68" },
          data: pts.map((p: any) => p.evap_saved_mcm),
        },
      ],
    };
  }, [optData]);

  const budgetCurveOption = useMemo(() => {
    const curve = optData?.lever3_expansion_portfolio_milp?.budget_efficiency_curve;
    if (!curve?.length) return {};
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 16, right: 24, top: 38, bottom: 24, containLabel: true },
      xAxis: { type: "category", name: "$ млн", data: curve.map((c: any) => `$${c.budget_mln_usd}M`) },
      yAxis: { type: "value", name: "+ГВт·ч/год", nameGap: 12 },
      series: [
        {
          name: "Прирост выработки (MILP)",
          type: "line",
          smooth: true,
          areaStyle: { opacity: 0.18 },
          itemStyle: { color: "#d97706" },
          data: curve.map((c: any) => c.added_annual_energy_gwh),
          label: { show: true, position: "top", fontSize: 10 },
        },
      ],
    };
  }, [optData]);

  const fl = basin?.fleet_summary_operational_kz;
  const lv = basin?.live_weather_driven_forecast;

  return (
    <section className="hp-workbench" data-testid="hydropower-potential-workbench">
      <div className="hp-workbench__head">
        <div className="hp-workbench__title-col">
          <h2>{copy.title}</h2>
          <p>{copy.subtitle}</p>
        </div>
        <div className="hp-workbench__actions">
          <button type="button" onClick={() => setReloadTick((v) => v + 1)} disabled={basinLoading}>
            {copy.refresh}
          </button>
          <button type="button" onClick={exportCsv} disabled={!basin}>
            {copy.exportCsv}
          </button>
          <button type="button" onClick={exportJson} disabled={!basin}>
            {copy.exportJson}
          </button>
        </div>
      </div>

      {basinError && <p className="hp-error" role="alert">{copy.errorPrefix}: {basinError}</p>}

      {fl && (
        <div className="hp-workbench__kpis">
          <div className="hp-kpi">
            <span>{copy.kpiInstalled}</span>
            <strong>{nfmt(fl.installed_capacity_operational_mw, 1)} МВт</strong>
            <small>{fl.operational_plant_count} ГЭС (+{nfmt(fl.installed_capacity_planned_mw, 1)} проект)</small>
          </div>
          <div className="hp-kpi">
            <span>{copy.kpiSustainable}</span>
            <strong>{nfmt(fl.tier4_annual_sustainable_energy_gwh, 1)} ГВт·ч</strong>
            <small>Т1: {nfmt(fl.tier1_annual_gross_energy_gwh, 0)} · КИУМ {nfmt(fl.fleet_capacity_factor_pct, 1)}%</small>
          </div>
          <div className="hp-kpi">
            <span>{copy.kpiFirm}</span>
            <strong>{nfmt(fl.firm_power_p90_mw, 1)} МВт</strong>
            <small>Обеспеченность 90% (Вейбулл)</small>
          </div>
          <div className="hp-kpi">
            <span>{copy.kpiLcoe}</span>
            <strong>${nfmt(fl.fleet_weighted_lcoe_usd_kwh, 4)}/кВт·ч</strong>
            <small>CAPEX ≈ ${nfmt(fl.fleet_replacement_capex_mln_usd, 0)} млн</small>
          </div>
          <div className="hp-kpi">
            <span className="hp-kpi__head-row">
              <span>{copy.kpiLive}</span>
              <em className="hp-muted-tag">
                {lang === "kk" ? "ML-болжам" : lang === "en" ? "ML forecast" : "прогноз ML"}
              </em>
            </span>
            <strong>
              {lv?.fleet_power_24h_mw != null
                ? `${nfmt(lv.fleet_power_24h_mw, 0)} / ${nfmt(lv.fleet_power_48h_mw, 0)} / ${nfmt(lv.fleet_power_72h_mw, 0)} МВт`
                : "—"}
            </strong>
            <small>
              {lv?.valid_date_24h
                ? `На ${formatShortDate(lv.valid_date_24h, lang)} · ${nfmt(lv.fleet_energy_72h_mwh, 0)} МВт·ч / 72 ч`
                : "Нет метео-кэша"}
            </small>
          </div>
          <div className="hp-kpi">
            <span>{copy.kpiCo2}</span>
            <strong>{nfmt(fl.avoided_co2_kt_per_year, 1)} тыс. т</strong>
            <small>Выручка ≈ ${nfmt(fl.indicative_annual_revenue_mln_usd, 1)} млн/год</small>
          </div>
        </div>
      )}

      <div className="hp-workbench__controls">
        <div className="hp-presets">
          {[
            { label: copy.presetBase, ef: 0.2, dt: 0, dp: 0 },
            { label: copy.presetSsp245, ef: 0.2, dt: 1.5, dp: -5 },
            { label: copy.presetSsp585, ef: 0.2, dt: 3.0, dp: -15 },
            { label: copy.presetEco30, ef: 0.3, dt: 0, dp: 0 },
            { label: copy.presetWet, ef: 0.2, dt: 1.5, dp: 10 },
          ].map((preset) => {
            const active = envFlow === preset.ef && deltaT === preset.dt && deltaP === preset.dp;
            return (
              <button
                key={preset.label}
                type="button"
                className={active ? "is-active" : ""}
                onClick={() => {
                  setEnvFlow(preset.ef);
                  setDeltaT(preset.dt);
                  setDeltaP(preset.dp);
                }}
              >
                {preset.label}
              </button>
            );
          })}
        </div>
        <div className="hp-sliders">
          <label>
            {copy.eflowLabel}: {Math.round(envFlow * 100)}%
            <input type="range" min={0} max={0.4} step={0.05} value={envFlow} onChange={(e) => setEnvFlow(Number(e.target.value))} />
          </label>
          <label>
            {copy.dtLabel}: {deltaT >= 0 ? `+${deltaT}` : deltaT} °C
            <input type="range" min={-2} max={4} step={0.5} value={deltaT} onChange={(e) => setDeltaT(Number(e.target.value))} />
          </label>
          <label>
            {copy.dpLabel}: {deltaP >= 0 ? `+${deltaP}` : deltaP}%
            <input type="range" min={-30} max={20} step={5} value={deltaP} onChange={(e) => setDeltaP(Number(e.target.value))} />
          </label>
        </div>
      </div>

      <div className="hp-underline-tabs" role="tablist">
        {(["basin", "plant", "optimize", "custom"] as TabId[]).map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={tab === id ? "is-active" : ""}
            onClick={() => setTab(id)}
          >
            {id === "basin"
              ? copy.tabBasin
              : id === "plant"
                ? copy.tabPlant
                : id === "optimize"
                  ? copy.tabOptimize
                  : copy.tabCustom}
          </button>
        ))}
      </div>

      {basinLoading && !basin && <p role="status">{copy.loading}</p>}

      {tab === "basin" && basin && (
        <div>
          <div className="hp-grid-2">
            <div className="hp-card">
              <h3>{copy.dagTitle}</h3>
              <MiniEChart option={dagOption} />
            </div>
            <div className="hp-card">
              <h3>{copy.scenarioTitle}</h3>
              {basin.scenario_comparison?.length ? (
                <div className="hp-table-wrap">
                  <DataTable>
                    <DataTableHeader>
                      <DataTableRow>
                        <DataTableHead>Сценарий</DataTableHead>
                        <DataTableHead>Т4, ГВт·ч</DataTableHead>
                        <DataTableHead>Δ%</DataTableHead>
                        <DataTableHead>P90, МВт</DataTableHead>
                        <DataTableHead>LCOE</DataTableHead>
                      </DataTableRow>
                    </DataTableHeader>
                    <DataTableBody>
                      {basin.scenario_comparison.map((sc: any) => (
                        <DataTableRow key={sc.scenario_id}>
                          <DataTableCell>{sc.label_ru}</DataTableCell>
                          <DataTableCell>{nfmt(sc.annual_sustainable_energy_gwh, 1)}</DataTableCell>
                          <DataTableCell>{sc.delta_vs_baseline_pct >= 0 ? `+${sc.delta_vs_baseline_pct}%` : `${sc.delta_vs_baseline_pct}%`}</DataTableCell>
                          <DataTableCell>{nfmt(sc.firm_power_p90_mw, 1)}</DataTableCell>
                          <DataTableCell>${nfmt(sc.fleet_weighted_lcoe_usd_kwh, 4)}</DataTableCell>
                        </DataTableRow>
                      ))}
                    </DataTableBody>
                  </DataTable>
                </div>
              ) : (
                <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
                  Активен пользовательский сценарий (экосток {Math.round(envFlow * 100)}%, ΔT = {deltaT} °C, ΔP = {deltaP}%). Нажмите «{copy.presetBase}», чтобы увидеть сводную матрицу 5 сценариев.
                </p>
              )}
            </div>
          </div>

          <div className="hp-card">
            <h3>{copy.plantsTitle}</h3>
            <div className="hp-table-wrap">
              <DataTable>
                <DataTableHeader>
                  <DataTableRow>
                    <DataTableHead>{copy.colPlant}</DataTableHead>
                    <DataTableHead>{copy.colScheme}</DataTableHead>
                    <DataTableHead>{copy.colInst}</DataTableHead>
                    <DataTableHead>{copy.colT1}</DataTableHead>
                    <DataTableHead>{copy.colT2}</DataTableHead>
                    <DataTableHead>{copy.colT4}</DataTableHead>
                    <DataTableHead>{copy.colObs}</DataTableHead>
                    <DataTableHead>{copy.colP90}</DataTableHead>
                    <DataTableHead>{copy.colLcoe}</DataTableHead>
                    <DataTableHead>{copy.colLive}</DataTableHead>
                    <DataTableHead>{copy.colRegime}</DataTableHead>
                  </DataTableRow>
                </DataTableHeader>
                <DataTableBody>
                  {basin.plants.map((p: any) => (
                    <DataTableRow
                      key={p.plant_id}
                      className="hp-clickable-row"
                      onClick={() => {
                        setSelectedSlug(p.slug);
                        setTab("plant");
                      }}
                    >
                      <DataTableCell>
                        <strong>{p.name_ru}</strong>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>р. {p.river_name}</div>
                      </DataTableCell>
                      <DataTableCell>
                        <span className="hp-badge">{p.intake_type === "dam_toe" ? copy.damToe : copy.diversion}</span>
                      </DataTableCell>
                      <DataTableCell>{nfmt(p.installed_capacity_mw, 1)}</DataTableCell>
                      <DataTableCell>{nfmt(p.annual_gross_energy_gwh, 1)}</DataTableCell>
                      <DataTableCell>{nfmt(p.annual_technical_energy_gwh, 1)}</DataTableCell>
                      <DataTableCell><strong>{nfmt(p.annual_sustainable_energy_gwh, 1)}</strong></DataTableCell>
                      <DataTableCell>
                        {p.observed_mean_generation_gwh != null
                          ? `${nfmt(p.observed_mean_generation_gwh, 0)} (${p.validation_error_pct >= 0 ? "+" : ""}${p.validation_error_pct}%)`
                          : "—"}
                      </DataTableCell>
                      <DataTableCell>{nfmt(p.firm_power_p90_mw, 1)}</DataTableCell>
                      <DataTableCell>${nfmt(p.lcoe_usd_kwh, 4)}</DataTableCell>
                      <DataTableCell>
                        {p.live_24h_power_mw != null
                          ? `${nfmt(p.live_24h_power_mw, 1)} / ${nfmt(p.live_48h_power_mw, 1)} / ${nfmt(p.live_72h_power_mw, 1)}`
                          : "—"}
                      </DataTableCell>
                      <DataTableCell>{p.live_dispatch_regime_ru ?? "—"}</DataTableCell>
                    </DataTableRow>
                  ))}
                </DataTableBody>
              </DataTable>
            </div>
          </div>
        </div>
      )}

      {tab === "plant" && (
        <div>
          <div className="hp-plant-bar">
            <label style={{ minWidth: 280 }}>
              {copy.selectPlant}
              <select value={selectedSlug} onChange={(e) => setSelectedSlug(e.target.value)}>
                {(basin?.plants ?? []).map((p: any) => (
                  <option key={p.slug} value={p.slug}>
                    {p.name_ru} ({p.installed_capacity_mw} МВт)
                  </option>
                ))}
              </select>
            </label>
          </div>
          {plantLoading && <p role="status">{copy.loading}</p>}
          {plantDetail && (
            <>
              <div className="hp-grid-2">
                <div className="hp-card">
                  <h3>{copy.monthlyTitle}</h3>
                  <MiniEChart option={monthlyOption} />
                </div>
                <div className="hp-card">
                  <h3>{copy.fdcTitle}</h3>
                  <MiniEChart option={fdcOption} />
                </div>
              </div>
              <div className="hp-grid-2">
                <div className="hp-card">
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 4 }}>
                    <h3 style={{ margin: 0 }}>{copy.live72Title}</h3>
                    <span className="hp-muted-tag">
                      {lang === "kk" ? "ML-болжам" : lang === "en" ? "ML forecast" : "прогноз ML"}
                    </span>
                  </div>
                  <p className="hp-muted-note" role="note">
                    {lang === "kk"
                      ? "CQR LightGBM (P10–P50–P90) және қар еру физикасы бойынша модельдік баға; SCADA телеметриясы емес."
                      : lang === "en"
                        ? "Asymmetric CQR LightGBM (P10–P50–P90) + snowmelt physics model estimate; not real-time SCADA telemetry."
                        : "Асимметричный квантильный прогноз CQR LightGBM (P10–P50–P90) и физика снеготаяния Хока; не является телеметрией SCADA."}
                  </p>
                  {plantDetail.live_weather_forecast?.horizons?.length ? (
                    <>
                      <MiniEChart option={fanOption} />
                      <DataTable>
                        <DataTableHeader>
                          <DataTableRow>
                            <DataTableHead>Горизонт</DataTableHead>
                            <DataTableHead>T ст. (P10 / P50 / P90), °C</DataTableHead>
                            <DataTableHead>Приток, м³/с</DataTableHead>
                            <DataTableHead>Мощность P50 [P10–P90], МВт</DataTableHead>
                            <DataTableHead>Энергия, МВт·ч</DataTableHead>
                          </DataTableRow>
                        </DataTableHeader>
                        <DataTableBody>
                          {plantDetail.live_weather_forecast.horizons.map((h: any) => (
                            <DataTableRow key={h.lead_hours}>
                              <DataTableCell>+{h.lead_hours} ч</DataTableCell>
                              <DataTableCell className="hp-num-cell">
                                {h.station_tavg_q10_c != null
                                  ? `${nfmt(h.station_tavg_q10_c, 1)} / ${nfmt(h.station_tavg_q50_c, 1)} / ${nfmt(h.station_tavg_q90_c, 1)}`
                                  : `${h.station_tavg_c} / ${h.catchment_tavg_c}`}
                              </DataTableCell>
                              <DataTableCell className="hp-num-cell">{nfmt(h.forecast_inflow_m3_s, 1)}</DataTableCell>
                              <DataTableCell className="hp-num-cell">
                                <strong>{nfmt(h.power_p50_mw ?? h.forecast_power_mw, 1)}</strong> [
                                {nfmt(h.power_p10_mw ?? h.power_ci_low_mw, 1)}–
                                {nfmt(h.power_p90_mw ?? h.power_ci_high_mw, 1)}]
                              </DataTableCell>
                              <DataTableCell className="hp-num-cell">{nfmt(h.forecast_daily_energy_mwh, 0)}</DataTableCell>
                            </DataTableRow>
                          ))}
                        </DataTableBody>
                      </DataTable>
                    </>
                  ) : (
                    <p>Метео-кэш недоступен.</p>
                  )}
                </div>
                <div className="hp-card">
                  <h3>{copy.econTitle}</h3>
                  <dl className="hp-meta-list">
                    <div>
                      <dt>LCOE (USD / KZT)</dt>
                      <dd>${plantDetail.tier3_economic_potential.lcoe_usd_kwh} / {plantDetail.tier3_economic_potential.lcoe_kzt_kwh} ₸</dd>
                    </div>
                    <div>
                      <dt>CAPEX / уд. CAPEX</dt>
                      <dd>${plantDetail.tier3_economic_potential.capex_breakdown_mln_usd.total_capex_mln_usd} млн (${plantDetail.tier3_economic_potential.specific_capex_usd_per_kw}/кВт)</dd>
                    </div>
                    <div>
                      <dt>CRF / Окупаемость</dt>
                      <dd>{plantDetail.tier3_economic_potential.crf} / {plantDetail.tier3_economic_potential.simple_payback_years ?? "—"} лет</dd>
                    </div>
                    <div>
                      <dt>λ Колбрука–Уайта</dt>
                      <dd>{plantDetail.tier2_technical_potential.colebrook_white_lambda_design} (потери {plantDetail.tier2_technical_potential.design_head_loss_pct}%)</dd>
                    </div>
                    <div>
                      <dt>Испарение − прямые осадки</dt>
                      <dd>
                        {plantDetail.engineering_inputs.reservoir_water_balance_losses.annual_evaporation_mcm} −{" "}
                        {plantDetail.engineering_inputs.reservoir_water_balance_losses.annual_direct_lake_precip_mcm ?? 0} ={" "}
                        {plantDetail.engineering_inputs.reservoir_water_balance_losses.net_evap_minus_precip_mcm ??
                          plantDetail.engineering_inputs.reservoir_water_balance_losses.annual_evaporation_mcm}{" "}
                        млн м³/год
                      </dd>
                    </div>
                    <div>
                      <dt>С учётом износа / ремонтов</dt>
                      <dd>
                        {plantDetail.tier4_ecological_sustainable_potential.asset_adjusted_annual_gwh ?? "—"} ГВт·ч (готовн.{" "}
                        {Math.round((plantDetail.tier2_technical_potential.asset_combined_availability_factor ?? 0.94) * 100)}%)
                      </dd>
                    </div>
                  </dl>
                </div>
              </div>
              {plantDetail.engineering_passport && (
                <div className="hp-grid-2">
                  <div className="hp-card">
                    <h3>Инженерный паспорт турбин и ограничений</h3>
                    <dl className="hp-meta-list">
                      <div>
                        <dt>Турбины / агрегаты</dt>
                        <dd>{plantDetail.engineering_passport.turbine_model}</dd>
                      </div>
                      <div>
                        <dt>Ввод / модернизация</dt>
                        <dd>{plantDetail.engineering_passport.commissioning_year} / {plantDetail.engineering_passport.last_modernization_year}</dd>
                      </div>
                      <div>
                        <dt>Оператор / роль KEGOC</dt>
                        <dd>{plantDetail.engineering_passport.operator}</dd>
                      </div>
                    </dl>
                  </div>
                  <div className="hp-card">
                    <h3>25-летний коридор водности (2000–2025: P10 / P50 / P90)</h3>
                    {plantDetail.tier4_ecological_sustainable_potential.hydrological_wetness_envelope_25yr ? (
                      <DataTable>
                        <DataTableHeader>
                          <DataTableRow>
                            <DataTableHead>Режим водности</DataTableHead>
                            <DataTableHead>Множ. стока</DataTableHead>
                            <DataTableHead>Т4 Номин., ГВт·ч</DataTableHead>
                            <DataTableHead>С техсост., ГВт·ч</DataTableHead>
                          </DataTableRow>
                        </DataTableHeader>
                        <DataTableBody>
                          {Object.values(
                            plantDetail.tier4_ecological_sustainable_potential.hydrological_wetness_envelope_25yr,
                          ).map((w: any) => (
                            <DataTableRow key={w.label_ru}>
                              <DataTableCell>{w.label_ru}</DataTableCell>
                              <DataTableCell>×{w.runoff_multiplier}</DataTableCell>
                              <DataTableCell><strong>{nfmt(w.annual_sustainable_gwh, 1)}</strong></DataTableCell>
                              <DataTableCell>{nfmt(w.asset_adjusted_gwh, 1)}</DataTableCell>
                            </DataTableRow>
                          ))}
                        </DataTableBody>
                      </DataTable>
                    ) : (
                      <p>Сбросьте сдвиг климата на базовый (0 °C, 0%) для просмотра 25-летнего коридора.</p>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {tab === "optimize" && (
        <div>
          <div className="hp-workbench__controls">
            <div className="hp-sliders">
              <label>
                Приоритет сохранения воды (λ): {optWaterPriority.toFixed(2)}
                <input
                  type="range"
                  min={0}
                  max={0.75}
                  step={0.05}
                  value={optWaterPriority}
                  onChange={(e) => setOptWaterPriority(Number(e.target.value))}
                />
              </label>
              <label>
                Бюджет расширения MILP: ${optBudget} млн
                <input
                  type="range"
                  min={25}
                  max={450}
                  step={25}
                  value={optBudget}
                  onChange={(e) => setOptBudget(Number(e.target.value))}
                />
              </label>
              <label style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 230 }}>
                <input
                  type="checkbox"
                  checked={optStrictEvap}
                  onChange={(e) => setOptStrictEvap(e.target.checked)}
                />
                Строго 0 доп. испарения (защита Балхаша)
              </label>
            </div>
          </div>

          {optError && <p className="hp-error" role="alert">{optError}</p>}
          {optLoading && !optData && <p role="status">{copy.loading}</p>}

          {optData && (
            <>
              <div className="hp-workbench__kpis" style={{ gridTemplateColumns: "repeat(4, minmax(0, 1fr))" }}>
                <div className="hp-kpi">
                  <span>Суммарный прирост выработки</span>
                  <strong>+{nfmt(optData.headline_summary.total_additional_generation_gwh, 1)} ГВт·ч/год</strong>
                  <small>+{optData.headline_summary.total_additional_generation_pct}% (итого {nfmt(optData.headline_summary.optimized_basin_total_gwh, 1)} ГВт·ч)</small>
                </div>
                <div className="hp-kpi">
                  <span>Рычаг 1: SLSQP водохранилища</span>
                  <strong>+{nfmt(optData.headline_summary.reservoir_dispatch_gain_gwh, 1)} ГВт·ч/год</strong>
                  <small>0 CAPEX · S₁₃ ≥ S₁ · Q ≥ Q_env</small>
                </div>
                <div className="hp-kpi">
                  <span>Рычаг 2: BEP агрегаты (0 воды)</span>
                  <strong>+{nfmt(optData.headline_summary.bep_unit_commitment_already_captured_gwh, 1)} ГВт·ч/год</strong>
                  <small>+{optData.lever2_unit_commitment_bep.fleet_zero_water_gain_pct}% без доп. расхода</small>
                </div>
                <div className="hp-kpi">
                  <span>Рычаг 3: MILP портфель (${optBudget}M)</span>
                  <strong>+{nfmt(optData.headline_summary.milp_expansion_gain_gwh, 1)} ГВт·ч/год</strong>
                  <small>−{nfmt(optData.headline_summary.extra_avoided_co2_kt_yr, 1)} тыс. т CO₂/год</small>
                </div>
              </div>

              <div className="hp-grid-2">
                <div className="hp-card">
                  <h3>Фронт Парето Капшагая: Выработка (ГВт·ч) ↔ Сбережение воды</h3>
                  <MiniEChart option={paretoOption} />
                </div>
                <div className="hp-card">
                  <h3>Кривая эффективности бюджета (HiGHS MILP, лимит испарения ≤ 20 млн м³)</h3>
                  <MiniEChart option={budgetCurveOption} />
                </div>
              </div>

              <div className="hp-card">
                <h3>
                  Оптимальный водосберегающий портфель проектов (
                  {optData.lever3_expansion_portfolio_milp.optimal_portfolio.selected_count} шт., CAPEX $
                  {optData.lever3_expansion_portfolio_milp.optimal_portfolio.total_capex_mln_usd} млн, LCOE $
                  {optData.lever3_expansion_portfolio_milp.optimal_portfolio.portfolio_weighted_lcoe_usd_kwh}/кВт·ч)
                </h3>
                <div className="hp-table-wrap">
                  <DataTable>
                    <DataTableHeader>
                      <DataTableRow>
                        <DataTableHead>Проект</DataTableHead>
                        <DataTableHead>Тип</DataTableHead>
                        <DataTableHead>Мощность, МВт</DataTableHead>
                        <DataTableHead>+Энергия, ГВт·ч/год</DataTableHead>
                        <DataTableHead>CAPEX, $ млн</DataTableHead>
                        <DataTableHead>LCOE, $/кВт·ч</DataTableHead>
                        <DataTableHead>Доп. испарение, млн м³</DataTableHead>
                        <DataTableHead>Водосберегающий эффект</DataTableHead>
                      </DataTableRow>
                    </DataTableHeader>
                    <DataTableBody>
                      {optData.lever3_expansion_portfolio_milp.optimal_portfolio.selected_projects.map((pr: any) => (
                        <DataTableRow key={pr.candidate_id}>
                          <DataTableCell><strong>{pr.name_ru}</strong></DataTableCell>
                          <DataTableCell>
                            {pr.category === "REPOWERING_MODERNIZATION"
                              ? "Реновация"
                              : pr.category === "COUNTER_REGULATOR"
                                ? "Контррегулятор"
                                : "Деривация"}
                          </DataTableCell>
                          <DataTableCell className="hp-num-cell">{nfmt(pr.capacity_mw, 1)}</DataTableCell>
                          <DataTableCell className="hp-num-cell"><strong>+{nfmt(pr.annual_energy_gwh, 1)}</strong></DataTableCell>
                          <DataTableCell className="hp-num-cell">${nfmt(pr.capex_mln_usd, 1)}</DataTableCell>
                          <DataTableCell className="hp-num-cell">${nfmt(pr.lcoe_usd_kwh, 4)}</DataTableCell>
                          <DataTableCell className="hp-num-cell">{nfmt(pr.extra_water_evap_mcm_yr ?? pr.extra_evap_mcm_yr, 1)}</DataTableCell>
                          <DataTableCell>{pr.water_conservation_note}</DataTableCell>
                        </DataTableRow>
                      ))}
                    </DataTableBody>
                  </DataTable>
                </div>
              </div>

              {(optData.lever3_expansion_portfolio_milp.repowering_summary ||
                optData.lever3_expansion_portfolio_milp.brune_siltation_audit) && (
                <div className="hp-grid-2">
                  {optData.lever3_expansion_portfolio_milp.repowering_summary && (
                    <div className="hp-card">
                      <h3>Модернизация действующих ГЭС (Repowering)</h3>
                      <p className="hp-muted-note">
                        Замена изношенных турбин и цифровое управление BEP дают прирост выработки без нового затопления и при нулевом дополнительном испарении (Schmitt &amp; Rosa, 2024).
                      </p>
                      <dl className="hp-meta-list">
                        <div>
                          <dt>Выбрано в портфеле MILP</dt>
                          <dd>
                            {optData.lever3_expansion_portfolio_milp.repowering_summary.selected_count} из{" "}
                            {optData.lever3_expansion_portfolio_milp.repowering_summary.candidates_evaluated} проектов
                          </dd>
                        </div>
                        <div>
                          <dt>Прирост выработки</dt>
                          <dd>
                            +{nfmt(optData.lever3_expansion_portfolio_milp.repowering_summary.selected_repowering_gwh, 1)} ГВт·ч/год
                          </dd>
                        </div>
                        <div>
                          <dt>Капитальные затраты (CAPEX)</dt>
                          <dd>
                            ${nfmt(optData.lever3_expansion_portfolio_milp.repowering_summary.selected_repowering_capex_mln_usd, 1)} млн
                          </dd>
                        </div>
                        <div>
                          <dt>Дополнительное испарение</dt>
                          <dd>
                            {nfmt(optData.lever3_expansion_portfolio_milp.repowering_summary.extra_evap_mcm_yr, 1)} млн м³/год
                          </dd>
                        </div>
                      </dl>
                    </div>
                  )}

                  {optData.lever3_expansion_portfolio_milp.brune_siltation_audit &&
                    Object.keys(optData.lever3_expansion_portfolio_milp.brune_siltation_audit).length > 0 && (
                    <div className="hp-card">
                      <h3>Аудит заиления водохранилищ (кривая Бруна, 50 лет)</h3>
                      <p className="hp-muted-note">
                        Коэффициент удержания наносов TE(C/I) по кривой Бруна (1953) и оценка потери полезного объёма за 50-летний горизонт.
                      </p>
                      <div className="hp-table-wrap">
                        <DataTable>
                          <DataTableHeader>
                            <DataTableRow>
                              <DataTableHead>Водохранилище</DataTableHead>
                              <DataTableHead className="hp-num-cell">C / I</DataTableHead>
                              <DataTableHead className="hp-num-cell">Удержание TE, %</DataTableHead>
                              <DataTableHead className="hp-num-cell">Потеря за 50 лет, %</DataTableHead>
                            </DataTableRow>
                          </DataTableHeader>
                          <DataTableBody>
                            {Object.entries(optData.lever3_expansion_portfolio_milp.brune_siltation_audit).map(
                              ([slug, row]: [string, any]) => {
                                const label =
                                  slug === "kapshagai"
                                    ? "Капшагайское вдхр."
                                    : slug === "moinak"
                                      ? "Бестюбинское (Мойнак)"
                                      : slug === "kerbulak"
                                        ? "Кербулакский контррегулятор"
                                        : slug;
                                return (
                                  <DataTableRow key={slug}>
                                    <DataTableCell><strong>{label}</strong></DataTableCell>
                                    <DataTableCell className="hp-num-cell">{nfmt(row.capacity_inflow_ratio, 4)}</DataTableCell>
                                    <DataTableCell className="hp-num-cell">{nfmt(row.brune_trap_efficiency_pct, 2)}%</DataTableCell>
                                    <DataTableCell className="hp-num-cell">{nfmt(row.siltation_50yr_storage_loss_pct, 2)}%</DataTableCell>
                                  </DataTableRow>
                                );
                              },
                            )}
                          </DataTableBody>
                        </DataTable>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      )}

      {tab === "custom" && (
        <div className="hp-card">
          <h3>{copy.customTitle}</h3>
          <form onSubmit={runCustom}>
            <div className="hp-form-grid">
              <label>
                Название створа
                <input value={customForm.name} onChange={(e) => setCustomForm((f) => ({ ...f, name: e.target.value }))} required />
              </label>
              <label>
                Среднегодовой расход Q, м³/с
                <input type="number" step="any" min="0.1" value={customForm.mean_inflow_m3_s} onChange={(e) => setCustomForm((f) => ({ ...f, mean_inflow_m3_s: e.target.value }))} required />
              </label>
              <label>
                Напор брутто H_br, м
                <input type="number" step="any" min="1" value={customForm.gross_head_m} onChange={(e) => setCustomForm((f) => ({ ...f, gross_head_m: e.target.value }))} required />
              </label>
              <label>
                Расчётный расход Q_d, м³/с
                <input type="number" step="any" min="0.1" value={customForm.design_discharge_m3_s} onChange={(e) => setCustomForm((f) => ({ ...f, design_discharge_m3_s: e.target.value }))} required />
              </label>
              <label>
                Установленная мощность, МВт
                <input type="number" step="any" min="0.1" value={customForm.installed_capacity_mw} onChange={(e) => setCustomForm((f) => ({ ...f, installed_capacity_mw: e.target.value }))} required />
              </label>
              <label>
                Тип турбины
                <select value={customForm.turbine_type} onChange={(e) => setCustomForm((f) => ({ ...f, turbine_type: e.target.value }))}>
                  <option value="pelton">Пелтон (высоконапорная)</option>
                  <option value="francis">Фрэнсис (средненапорная)</option>
                  <option value="kaplan">Каплан (низконапорная)</option>
                </select>
              </label>
              <label>
                Схема гидроузла
                <select value={customForm.intake_type} onChange={(e) => setCustomForm((f) => ({ ...f, intake_type: e.target.value }))}>
                  <option value="diversion">Деривационная (diversion)</option>
                  <option value="dam_toe">Приплотинная (dam_toe)</option>
                </select>
              </label>
              <label>
                Число агрегатов
                <input type="number" min="1" max="12" value={customForm.num_units} onChange={(e) => setCustomForm((f) => ({ ...f, num_units: e.target.value }))} required />
              </label>
              <label>
                Длина водовода L, м
                <input type="number" step="any" min="0" value={customForm.penstock_length_m} onChange={(e) => setCustomForm((f) => ({ ...f, penstock_length_m: e.target.value }))} />
              </label>
              <label>
                Диаметр водовода D, м
                <input type="number" step="any" min="0" value={customForm.penstock_diameter_m} onChange={(e) => setCustomForm((f) => ({ ...f, penstock_diameter_m: e.target.value }))} />
              </label>
            </div>
            <button type="submit" className="is-active" disabled={customLoading}>
              {customLoading ? copy.calculating : copy.customSubmit}
            </button>
          </form>
          {customError && <p className="hp-error" role="alert">{customError}</p>}
          {customResult && (
            <dl className="hp-meta-list" style={{ marginTop: 14 }}>
              <div>
                <dt>Т1 Валовой потенциал</dt>
                <dd>{customResult.tier1_theoretical_potential.annual_gross_energy_gwh} ГВт·ч/год ({customResult.tier1_theoretical_potential.mean_gross_power_mw} МВт)</dd>
              </div>
              <div>
                <dt>Т2 Технический потенциал</dt>
                <dd>{customResult.tier2_technical_potential.annual_technical_energy_gwh} ГВт·ч/год (λ = {customResult.tier2_technical_potential.colebrook_white_lambda_design})</dd>
              </div>
              <div>
                <dt>Т3 Экономика (LCOE / CAPEX)</dt>
                <dd>${customResult.tier3_economic_potential.lcoe_usd_kwh}/кВт·ч · ${customResult.tier3_economic_potential.capex_breakdown_mln_usd.total_capex_mln_usd} млн</dd>
              </div>
              <div>
                <dt>Т4 Устойчивый потенциал</dt>
                <dd>{customResult.tier4_ecological_sustainable_potential.annual_sustainable_energy_gwh} ГВт·ч/год (КИУМ {customResult.tier4_ecological_sustainable_potential.capacity_factor_pct}%)</dd>
              </div>
              <div>
                <dt>Гарантированная P90</dt>
                <dd>{customResult.tier4_ecological_sustainable_potential.firm_power_p90_mw} МВт</dd>
              </div>
              <div>
                <dt>Избегаемые выбросы CO₂</dt>
                <dd>{customResult.tier4_ecological_sustainable_potential.avoided_co2_kt_per_year} тыс. т/год</dd>
              </div>
            </dl>
          )}
        </div>
      )}
    </section>
  );
}
