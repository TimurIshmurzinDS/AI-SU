
import * as echarts from "echarts";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import {
  analyticsApi,
  type AnalyticsColumn,
  type AnalyticsDataset,
} from "../api/analytics";
import "./Analytics.css";
import TabularWorkbench from "../features/analytics/TabularWorkbench";
import AssessmentPanel from "../features/analytics/AssessmentPanel";
import HydropowerPotentialWorkbench from "../features/analytics/HydropowerPotentialWorkbench";
import WeatherMlAnalyticsPanel from "../features/analytics/WeatherMlAnalyticsPanel";
import { createClientId } from "../features/analytics/clientId";
import { datasetLabel, fieldLabel } from "../features/analytics/labels";
import { DataTable, DataTableBody, DataTableCell, DataTableHead, DataTableHeader, DataTableRow } from "../components/ui/DataTable";
import { Skeleton } from "../components/ui/Skeleton";
import { formatVisualsCount } from "../utils/formatters";

type ChartType = "bar" | "line" | "area" | "scatter" | "pie" | "donut" | "table" | "kpi";
type Aggregation = "sum" | "avg" | "min" | "max" | "count" | "count_distinct" | "none";

interface VisualState {
  id: string;
  title: string;
  dataset: string;
  chartType: ChartType;
  xField: string;
  yField: string;
  groupField: string;
  aggregation: Aggregation;
  limit: number;
  filters?: Array<{ field: string; operator: "eq"; value: string }>;
  result?: any;
  loading?: boolean;
  error?: string;
}

const CHARTS: Array<{ id: ChartType; icon: string }> = [
  { id: "bar", icon: "▥" }, { id: "line", icon: "⌁" },
  { id: "area", icon: "▰" }, { id: "scatter", icon: "⁙" },
  { id: "pie", icon: "◔" }, { id: "donut", icon: "◉" },
  { id: "table", icon: "▦" }, { id: "kpi", icon: "123" },
];

const AGGS: Aggregation[] = ["sum", "avg", "min", "max", "count", "count_distinct", "none"];

const EDA_COPY = {
  ru: {
    pageTitle: "Аналитика и расчёты",
    description: "Расчёт гидропотенциала, ML-прогноз погоды и исследование таблиц Energy DWH.",
    tabHydro: "Гидропотенциал",
    tabWeather: "ML-прогноз погоды",
    tabDwh: "Конструктор DWH",
    tables: "Таблицы", views: "Представления", rows: "Строки", triples: "Триплеты", unavailable: "Недоступно", loading: "Загрузка…",
    sheet: "Мой аналитический лист", visuals: "визуализаций", add: "Добавить визуализацию", configure: "Настроить", refresh: "Обновить", querying: "Выполняется запрос…", ready: "Готово к построению", build: "Построить", chartTableKpi: "График, таблица или показатель",
    builder: "Конструктор визуализации", builderTitle: "Настройка визуализации", title: "Название", dataset: "Набор данных", chartType: "Тип визуализации", xAxis: "Ось X / категория", yAxis: "Ось Y / показатель", notSelected: "Не выбрано", aggregation: "Агрегация", group: "Группировка / легенда", noGroup: "Без группировки", rowLimit: "Максимум строк", fields: "Поля набора данных", close: "Закрыть",
    newVisual: "Новая визуализация", noValue: "Нет значения", other: "Прочие", eoWarning: "Вычисленный EO-результат не прошёл независимую научную валидацию (COMPUTED_UNVALIDATED).", loadError: "Не удалось загрузить данные DWH", saveError: "Не удалось сохранить аналитический лист", queryError: "Ошибка запроса", selectMeasure: "Выберите показатель", selectAxes: "Выберите оси X и Y", scatterMeasure: "Для оси X точечной диаграммы выберите числовую меру", categoryField: "Для категории выберите категориальное поле, а не числовой показатель или поле происхождения данных", numericMeasure: "Для показателя выберите числовую аналитическую меру",
    charts: { bar: "Столбцы", line: "Линия", area: "Область", scatter: "Точки", pie: "Круг", donut: "Кольцо", table: "Таблица", kpi: "Показатель" },
    aggs: { sum: "Сумма", avg: "Среднее", min: "Минимум", max: "Максимум", count: "Количество", count_distinct: "Уникальные", none: "Без агрегации" },
  },
  kk: {
    pageTitle: "Аналитика және есептеулер",
    description: "Гидроәлеуетті есептеу, ML ауа райы болжамы және Energy DWH кестелерін зерттеу.",
    tabHydro: "Гидроәлеует",
    tabWeather: "ML ауа райы болжамы",
    tabDwh: "DWH конструкторы",
    tables: "Кестелер", views: "Көріністер", rows: "Жолдар", triples: "Триплеттер", unavailable: "Қолжетімсіз", loading: "Жүктелуде…",
    sheet: "Менің аналитикалық парағым", visuals: "визуализация", add: "Визуализация қосу", configure: "Баптау", refresh: "Жаңарту", querying: "Сұрау орындалуда…", ready: "Құруға дайын", build: "Құру", chartTableKpi: "График, кесте немесе көрсеткіш",
    builder: "Визуализация конструкторы", builderTitle: "Визуализацияны баптау", title: "Атауы", dataset: "Деректер жиынтығы", chartType: "Визуализация түрі", xAxis: "X осі / санат", yAxis: "Y осі / көрсеткіш", notSelected: "Таңдалмаған", aggregation: "Агрегация", group: "Топтау / шартты белгілер", noGroup: "Топтаусыз", rowLimit: "Жолдар санының шегі", fields: "Деректер жиынтығының өрістері", close: "Жабу",
    newVisual: "Жаңа визуализация", noValue: "Мәні жоқ", other: "Басқалары", eoWarning: "Есептелген EO нәтижесі тәуелсіз ғылыми валидациядан өтпеген (COMPUTED_UNVALIDATED).", loadError: "DWH деректерін жүктеу мүмкін болмады", saveError: "Аналитикалық парақты сақтау мүмкін болмады", queryError: "Сұрау қатесі", selectMeasure: "Көрсеткішті таңдаңыз", selectAxes: "X және Y осьтерін таңдаңыз", scatterMeasure: "Нүктелік диаграмманың X осі үшін сандық өлшемді таңдаңыз", categoryField: "Санат үшін сандық көрсеткішті немесе дерек тегін емес, санаттық өрісті таңдаңыз", numericMeasure: "Көрсеткіш үшін сандық аналитикалық өлшемді таңдаңыз",
    charts: { bar: "Бағандар", line: "Сызық", area: "Аймақ", scatter: "Нүктелер", pie: "Дөңгелек", donut: "Сақина", table: "Кесте", kpi: "Көрсеткіш" },
    aggs: { sum: "Қосынды", avg: "Орташа", min: "Минимум", max: "Максимум", count: "Саны", count_distinct: "Бірегей мәндер", none: "Агрегациясыз" },
  },
  en: {
    pageTitle: "Analytics & Modeling",
    description: "Hydropower potential modeling, ML weather forecasts, and custom Energy DWH exploration.",
    tabHydro: "Hydropower Potential",
    tabWeather: "ML Weather Forecast",
    tabDwh: "DWH Builder",
    tables: "Tables", views: "Views", rows: "Rows", triples: "Triples", unavailable: "Unavailable", loading: "Loading…",
    sheet: "My analytics sheet", visuals: "visualizations", add: "Add visualization", configure: "Configure", refresh: "Refresh", querying: "Running query…", ready: "Ready to build", build: "Build", chartTableKpi: "Chart, table, or metric",
    builder: "Visualization builder", builderTitle: "Configure visualization", title: "Title", dataset: "Dataset", chartType: "Visualization type", xAxis: "X axis / category", yAxis: "Y axis / metric", notSelected: "Not selected", aggregation: "Aggregation", group: "Group / legend", noGroup: "No grouping", rowLimit: "Maximum rows", fields: "Dataset fields", close: "Close",
    newVisual: "New visualization", noValue: "No value", other: "Other", eoWarning: "This computed EO result has not undergone independent scientific validation (COMPUTED_UNVALIDATED).", loadError: "Unable to load DWH metadata", saveError: "Unable to save analytics sheet", queryError: "Query error", selectMeasure: "Select a metric", selectAxes: "Select X and Y axes", scatterMeasure: "Select a numeric measure for the scatter plot X axis", categoryField: "Select a categorical field rather than a numeric metric or provenance field", numericMeasure: "Select a numeric analytical measure",
    charts: { bar: "Bars", line: "Line", area: "Area", scatter: "Scatter", pie: "Pie", donut: "Donut", table: "Table", kpi: "Metric" },
    aggs: { sum: "Sum", avg: "Average", min: "Minimum", max: "Maximum", count: "Count", count_distinct: "Unique count", none: "No aggregation" },
  },
} as const;

type EdaCopy = (typeof EDA_COPY)[keyof typeof EDA_COPY];

const PROVENANCE_FIELD = /^(source(_|$)|metadata$|updated_at$|created_at$|ingested_at$)/i;
const TEMPORAL_DIMENSION = /(^|_)(year|quarter|month|week|day|date|period)(_|$)/i;
const NON_MEASURE_NUMERIC = /(^|_)(id|row|latitude|longitude|year|quarter|month)(_|$)/i;
const MAX_PIE_SLICES = 12;

function isProvenanceField(column: AnalyticsColumn) {
  return PROVENANCE_FIELD.test(column.name);
}

function isDimension(column: AnalyticsColumn) {
  if (column.kind === "json" || isProvenanceField(column)) return false;
  return column.kind !== "numeric" || TEMPORAL_DIMENSION.test(column.name);
}

function isMeasure(column: AnalyticsColumn) {
  return column.kind === "numeric"
    && !isProvenanceField(column)
    && !NON_MEASURE_NUMERIC.test(column.name);
}

function compatibleFields(ds?: AnalyticsDataset) {
  return {
    dimensions: ds?.columns.filter(isDimension) ?? [],
    measures: ds?.columns.filter(isMeasure) ?? [],
  };
}

function normalizeVisual(v: VisualState, datasets: AnalyticsDataset[]): VisualState {
  const ds = datasets.find((item) => item.name === v.dataset);
  if (!ds || v.chartType === "table") return v;
  const { dimensions, measures } = compatibleFields(ds);
  const isKpi = v.chartType === "kpi";
  const xFields = v.chartType === "scatter" ? measures : dimensions;
  return {
    ...v,
    xField: isKpi
      ? v.xField
      : xFields.some((column) => column.name === v.xField)
        ? v.xField
        : xFields[0]?.name ?? "",
    yField: measures.some((column) => column.name === v.yField)
      ? v.yField
      : measures[0]?.name ?? "",
    groupField: v.chartType === "pie" || v.chartType === "donut" ? "" : v.groupField,
    result: undefined,
    error: undefined,
  };
}

function pieData(rows: Array<Record<string, unknown>>, field: string, copy: EdaCopy) {
  const totals = new Map<string, number>();
  rows.forEach((row) => {
    const name = String(row[field] ?? copy.noValue);
    const value = Number(row.value);
    if (Number.isFinite(value)) totals.set(name, (totals.get(name) ?? 0) + value);
  });
  const sorted = Array.from(totals, ([name, value]) => ({ name, value }))
    .sort((a, b) => b.value - a.value);
  if (sorted.length <= MAX_PIE_SLICES) return sorted;
  const visible = sorted.slice(0, MAX_PIE_SLICES - 1);
  visible.push({
    name: `${copy.other} (${sorted.length - visible.length})`,
    value: sorted.slice(MAX_PIE_SLICES - 1).reduce((sum, item) => sum + item.value, 0),
  });
  return visible;
}

function fmt(value: unknown) {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (Number.isFinite(n)) {
    return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 3 }).format(n);
  }
  return String(value);
}

function cleanVisuals(items: VisualState[]): Array<Record<string, unknown>> {
  return items.map(({
    result: _result,
    loading: _loading,
    error: _visualError,
    ...config
  }) => config);
}

function EChart({ option }: { option: echarts.EChartsOption }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current);
    chart.setOption(option, true);
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [option]);
  return <div className="eda-viz-chart" ref={ref} />;
}

function makeVisual(datasets: AnalyticsDataset[], copy: EdaCopy): VisualState {
  const ds =
    datasets.find((x) => x.name.includes("generation_registry")) ??
    datasets.find((x) => x.name.includes("generation")) ??
    datasets.find((x) => x.kind === "view") ??
    datasets[0];

  const { dimensions, measures } = compatibleFields(ds);
  const dimension = dimensions[0];
  const measure = measures[0];

  return {
    id: createClientId(),
    title: ds?.label ?? copy.newVisual,
    dataset: ds?.name ?? "",
    chartType: "bar",
    xField: dimension?.name ?? "",
    yField: measure?.name ?? "",
    groupField: "",
    aggregation: "sum",
    limit: 250,
  };
}

function optionFor(v: VisualState, copy: EdaCopy, ds?: AnalyticsDataset): echarts.EChartsOption {
  const rows: Array<Record<string, unknown>> = Array.isArray(v.result?.rows)
    ? v.result.rows
    : [];
  const xLabel = ds?.columns.find((c) => c.name === v.xField)?.label ?? v.xField;
  const yLabel = ds?.columns.find((c) => c.name === v.yField)?.label ?? v.yField;

  if (v.chartType === "pie" || v.chartType === "donut") {
    return {
      tooltip: { trigger: "item" },
      legend: { type: "scroll", bottom: 0 },
      series: [{
        type: "pie",
        radius: v.chartType === "donut" ? ["42%", "70%"] : "70%",
        data: pieData(rows, v.xField, copy),
        label: { formatter: "{b}: {d}%" },
      }],
    };
  }

  if (v.chartType === "scatter") {
    return {
      tooltip: {},
      grid: { left: 70, right: 25, top: 25, bottom: 55 },
      xAxis: { type: "value", name: xLabel },
      yAxis: { type: "value", name: yLabel },
      series: [{
        type: "scatter",
        symbolSize: 10,
        data: rows.map((r) => [Number(r[v.xField]), Number(r.value)]),
      }],
    };
  }

  const categories: string[] = Array.from(
    new Set(rows.map((r) => String(r[v.xField] ?? copy.noValue))),
  );
  const groups: string[] = v.groupField
    ? Array.from(new Set(rows.map((r) => String(r[v.groupField] ?? copy.noValue))))
    : ["__one__"];

  const useLineSeries = v.chartType === "line" || v.chartType === "area";
  const series: echarts.SeriesOption[] = groups.map((g) => {
    const data = categories.map((cat) => {
      const row = rows.find((candidate) =>
        String(candidate[v.xField] ?? copy.noValue) === cat
        && (!v.groupField
          || String(candidate[v.groupField] ?? copy.noValue) === g),
      );
      return Number(row?.value ?? 0);
    });

    if (useLineSeries) {
      if (categories.length === 1) {
        return {
          name: g === "__one__" ? yLabel : g,
          type: "scatter",
          symbol: "circle",
          symbolSize: 14,
          data,
        };
      }

      return {
        name: g === "__one__" ? yLabel : g,
        type: "line",
        areaStyle: v.chartType === "area" ? {} : undefined,
        smooth: true,
        showSymbol: true,
        symbolSize: categories.length === 1 ? 12 : 7,
        data,
      };
    }

    return {
      name: g === "__one__" ? yLabel : g,
      type: "bar",
      data,
    };
  });

  return {
    tooltip: { trigger: "axis" },
    legend: { type: "scroll", top: 0 },
    grid: { left: 70, right: 25, top: 42, bottom: 70 },
    xAxis: {
      type: "category",
      name: xLabel,
      data: categories,
      boundaryGap: categories.length === 1,
      axisLabel: { rotate: categories.length > 10 ? 30 : 0, hideOverlap: true },
    },
    yAxis: { type: "value", name: yLabel },
    dataZoom: categories.length > 20
      ? [{ type: "inside" }, { type: "slider", height: 16, bottom: 10 }]
      : undefined,
    series,
  };
}

export default function Analytics() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const copy = EDA_COPY[language];
  const { user } = useAuth();
  const rawTab = searchParams.get("tab");
  const activeTab: "hydro" | "weather" | "dwh" =
    rawTab === "weather" || rawTab === "dwh" || rawTab === "hydro"
      ? rawTab
      : searchParams.has("dataset") || searchParams.has("workbenchDataset")
        ? "dwh"
        : "hydro";
  function selectTab(nextTab: "hydro" | "weather" | "dwh") {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("tab", nextTab);
      return next;
    }, { replace: true });
  }
  const dashboardStorageKey = `eda_dashboard_visuals:${user?.id ?? "anonymous"}`;
  const [catalogDatasets, setDatasets] = useState<AnalyticsDataset[]>([]);
  const datasets = useMemo(() => catalogDatasets.map(dataset => ({ ...dataset,
    label: datasetLabel(dataset.name, language, dataset.label),
    columns: dataset.columns.map(column => ({ ...column, label: fieldLabel(column.name, language, column.label) })),
  })), [catalogDatasets, language]);
  const [visuals, setVisuals] = useState<VisualState[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [overview, setOverview] = useState<any>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [error, setError] = useState("");
  const [hydratedUserId, setHydratedUserId] = useState<number | null>(null);
  const latestVisualsRef = useRef<Array<Record<string, unknown>>>([]);
  const hydratedRef = useRef(false);
  const saveTimerRef = useRef<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    hydratedRef.current = false;
    setOverviewLoading(true);
    setError("");
    const withTimeout = <T,>(promise: Promise<T>, ms = 15_000): Promise<T> =>
      new Promise<T>((resolve, reject) => {
        const timer = window.setTimeout(() => reject(new Error("Request timed out")), ms);
        promise.then(
          (val) => { window.clearTimeout(timer); resolve(val); },
          (err) => { window.clearTimeout(timer); reject(err); },
        );
      });

    Promise.allSettled([
      withTimeout(analyticsApi.catalog()),
      withTimeout(analyticsApi.overview()),
      withTimeout(analyticsApi.dashboard()),
    ])
      .then(async ([catalogRes, overviewRes, dashboardRes]) => {
        if (cancelled) return;
        const items: AnalyticsDataset[] =
          catalogRes.status === "fulfilled" ? (catalogRes.value?.data?.datasets ?? []) : [];
        setDatasets(items);
        if (overviewRes.status === "fulfilled") {
          setOverview(overviewRes.value?.data ?? null);
        } else {
          setOverview(null);
        }
        setOverviewLoading(false);
        if (catalogRes.status === "rejected" && overviewRes.status === "rejected") {
          setError(catalogRes.reason instanceof Error ? catalogRes.reason.message : copy.loadError);
        }
        const dashboardResponse = dashboardRes.status === "fulfilled" ? dashboardRes.value : null;
        let configs: VisualState[] | null = dashboardResponse?.initialized
          ? dashboardResponse.visuals as unknown as VisualState[]
          : null;
        if (configs === null) {
          const scoped = localStorage.getItem(dashboardStorageKey);
          const legacy = localStorage.getItem("eda_dashboard_visuals");
          const saved = scoped || legacy;
          try {
            const parsed = saved ? JSON.parse(saved) : null;
            if (Array.isArray(parsed)) configs = parsed;
          } catch {}
          if (configs === null) configs = items.length ? [makeVisual(items, copy)] : [];
          if (dashboardResponse) {
            void analyticsApi.saveDashboard(cleanVisuals(configs)).catch(() => {});
          }
          if (legacy) localStorage.removeItem("eda_dashboard_visuals");
        }
        if (cancelled) return;
        const requestedDataset = searchParams.get("dataset");
        const requestedMetric = searchParams.get("metric");
        let nextConfigs = configs.map((visual) => normalizeVisual(visual, items));
        const requested: AnalyticsDataset | undefined = (items as AnalyticsDataset[])
          .find((item) => item.name === requestedDataset);
        if (requested) {
          const requestedVisual: VisualState = {
            id: createClientId(), title: requested.label, dataset: requested.name,
            chartType: "line", xField: requested.columns.some((column) => column.name === "acquisition_datetime")
              ? "acquisition_datetime" : compatibleFields(requested).dimensions[0]?.name ?? "",
            yField: requested.columns.some((column) => column.name === "value")
              ? "value" : compatibleFields(requested).measures[0]?.name ?? "",
            groupField: "",
            aggregation: "none", limit: 250,
            filters: requestedMetric ? [{ field: "metric", operator: "eq", value: requestedMetric }] : [],
          };
          if (requestedMetric) requestedVisual.title = `${requested.label} · ${requestedMetric}`;
          try {
            requestedVisual.result = (await analyticsApi.query({
              dataset: requested.name,
              dimensions: [requestedVisual.xField],
              measures: [{ field: requestedVisual.yField, aggregation: "none", alias: "value" }],
              filters: requestedVisual.filters,
              order_by: [{ field: requestedVisual.xField, direction: "asc" }],
              limit: requestedVisual.limit,
            })).data;
          } catch (cause) {
            requestedVisual.error = cause instanceof Error ? cause.message : copy.queryError;
          }
          nextConfigs = [requestedVisual, ...nextConfigs.filter((visual) => visual.dataset !== requested.name)];
        }
        setVisuals(nextConfigs);
        setHydratedUserId(user?.id ?? null);
        hydratedRef.current = true;
      });
    return () => { cancelled = true; };
  }, [user?.id, dashboardStorageKey, copy, searchParams]);

  useEffect(() => {
    if (!user?.id || hydratedUserId !== user.id) return;
    const clean = cleanVisuals(visuals);
    latestVisualsRef.current = clean;
    localStorage.setItem(dashboardStorageKey, JSON.stringify(clean));
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      saveTimerRef.current = null;
      void analyticsApi.saveDashboard(clean).catch((e) => {
        setError(e instanceof Error ? e.message : copy.saveError);
      });
    }, 250);
  }, [visuals, hydratedUserId, user?.id, dashboardStorageKey, copy.saveError]);

  useEffect(() => () => {
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
    if (hydratedRef.current) {
      void analyticsApi.saveDashboard(latestVisualsRef.current, true);
    }
  }, [user?.id]);

  useEffect(() => {
    const flushBeforeLogout = () => {
      if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
      if (hydratedRef.current) {
        void analyticsApi.saveDashboard(latestVisualsRef.current, true);
      }
    };
    window.addEventListener("ai-energy:before-logout", flushBeforeLogout);
    return () => window.removeEventListener("ai-energy:before-logout", flushBeforeLogout);
  }, []);

  function update(id: string, patch: Partial<VisualState>) {
    setVisuals((current) => current.map((v) => (v.id === id ? { ...v, ...patch } : v)));
  }

  function changeDataset(v: VisualState, datasetName: string) {
    const ds = datasets.find((x) => x.name === datasetName);
    const { dimensions, measures } = compatibleFields(ds);
    const dimension = dimensions[0];
    const measure = measures[0];
    update(v.id, {
      dataset: datasetName,
      title: ds?.label ?? v.title,
      xField: dimension?.name ?? "",
      yField: measure?.name ?? "",
      groupField: "",
      result: undefined,
      error: undefined,
    });
  }

  async function run(v: VisualState) {
    update(v.id, { loading: true, error: "" });
    try {
      const dimensions: string[] = [];
      const measures: any[] = [];

      if (v.chartType === "kpi") {
        if (!v.yField) throw new Error(copy.selectMeasure);
        measures.push({
          field: v.yField,
          aggregation: v.aggregation === "none" ? "sum" : v.aggregation,
          alias: "value",
        });
      } else if (v.chartType === "table") {
        [v.xField, v.yField, v.groupField].filter(Boolean).forEach((field) => {
          if (!dimensions.includes(field)) dimensions.push(field);
        });
      } else {
        if (!v.xField || !v.yField) throw new Error(copy.selectAxes);
        const ds = datasets.find((item) => item.name === v.dataset);
        const { dimensions: allowedDimensions, measures: allowedMeasures } = compatibleFields(ds);
        const allowedX = v.chartType === "scatter" ? allowedMeasures : allowedDimensions;
        if (!allowedX.some((column) => column.name === v.xField)) {
          throw new Error(v.chartType === "scatter"
            ? copy.scatterMeasure
            : copy.categoryField);
        }
        if (!allowedMeasures.some((column) => column.name === v.yField)) {
          throw new Error(copy.numericMeasure);
        }
        dimensions.push(v.xField);
        if (v.chartType !== "pie" && v.chartType !== "donut"
          && v.groupField && v.groupField !== v.xField) dimensions.push(v.groupField);
        measures.push({ field: v.yField, aggregation: v.aggregation, alias: "value" });
      }

      const response = await analyticsApi.query({
        dataset: v.dataset,
        dimensions,
        measures,
        filters: v.filters ?? [],
        order_by: [],
        limit: v.chartType === "pie" || v.chartType === "donut"
          ? Math.min(v.limit, 100)
          : v.limit,
      });
      update(v.id, { result: response.data, loading: false });
    } catch (e) {
      update(v.id, {
        loading: false,
        error: e instanceof Error ? e.message : copy.queryError,
      });
    }
  }

  return (
    <div className="eda-dashboard-page">
      <header className="eda-page-header">
        <div>
          <h1>{copy.pageTitle}</h1>
          <p>{copy.description}</p>
        </div>
      </header>

      <nav className="eda-workspace-tabs" role="tablist" aria-label={copy.pageTitle}>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "hydro"}
          className={activeTab === "hydro" ? "is-active" : ""}
          onClick={() => selectTab("hydro")}
        >
          {copy.tabHydro}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "weather"}
          className={activeTab === "weather" ? "is-active" : ""}
          onClick={() => selectTab("weather")}
        >
          {copy.tabWeather}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "dwh"}
          className={activeTab === "dwh" ? "is-active" : ""}
          onClick={() => selectTab("dwh")}
        >
          {copy.tabDwh}
        </button>
      </nav>

      {activeTab === "hydro" && (
        <>
          <HydropowerPotentialWorkbench />
          <AssessmentPanel />
        </>
      )}

      {activeTab === "weather" && <WeatherMlAnalyticsPanel />}

      {activeTab === "dwh" && (
        <>
          <div className="eda-summary eda-summary--dwh">
            <div><span>{copy.tables}</span><strong>{overviewLoading ? "…" : (overview?.dwh?.tables ?? "—")}</strong></div>
            <div><span>{copy.views}</span><strong>{overviewLoading ? "…" : (overview?.dwh?.views ?? "—")}</strong></div>
            <div><span>{copy.rows}</span><strong>{overviewLoading ? "…" : fmt(overview?.dwh?.total_rows)}</strong></div>
            <div>
              <span title="Semantic + Provenance">{copy.triples}</span>
              <strong>
                {overviewLoading
                  ? "…"
                  : !overview || overview?.graph?.status === "UNAVAILABLE" || overview?.graph?.available === false
                    ? copy.unavailable
                    : fmt(overview?.graph?.total_triples)}
              </strong>
            </div>
          </div>

          {error && <div className="eda-error">{error}</div>}
          <TabularWorkbench datasets={datasets} />
          {searchParams.get("dataset") === "vw_eo_water_observations" && (
            <div className="eda-error" role="status">{copy.eoWarning}</div>
          )}

          <div className="eda-dashboard-toolbar">
            <div>
              <strong>{copy.sheet}</strong>
              <span>{formatVisualsCount(visuals.length, language)}</span>
            </div>
            <button
              className="eda-primary"
              onClick={() => {
                const v = makeVisual(datasets, copy);
                setVisuals((current) => [...current, v]);
                setEditingId(v.id);
              }}
            >
              + {copy.add}
            </button>
          </div>

          <div className="eda-visual-grid">
        {visuals.map((v) => {
          const ds = datasets.find((x) => x.name === v.dataset);
          return (
            <article className="eda-visual-card" key={v.id}>
              <div className="eda-visual-head">
                <div>
                  <strong>{v.title}</strong>
                  <span>{ds?.label ?? v.dataset}</span>
                </div>
                <div>
                  <button onClick={() => setEditingId(v.id)}>{copy.configure}</button>
                  <button onClick={() => run(v)}>{copy.refresh}</button>
                  <button onClick={() => setVisuals((c) => c.filter((x) => x.id !== v.id))}>×</button>
                </div>
              </div>

              {v.error && <div className="eda-visual-error">{v.error}</div>}

              {v.loading ? (
                <div className="eda-visual-loading" role="status" aria-live="polite">
                  <span>{copy.querying}</span>
                  <Skeleton className="eda-visual-loading__headline" />
                  <Skeleton className="eda-visual-loading__chart" />
                  <Skeleton className="eda-visual-loading__foot" />
                </div>
              ) : !v.result ? (
                <div className="eda-empty">
                  <span>{CHARTS.find((x) => x.id === v.chartType)?.icon}</span>
                  <strong>{copy.ready}</strong>
                  <button onClick={() => run(v)}>{copy.build}</button>
                </div>
              ) : v.chartType === "table" ? (
                <div className="eda-table-wrap">
                  <DataTable>
                    <DataTableHeader>
                      <DataTableRow>
                        {v.result.columns.map((col: string) => (
                          <DataTableHead key={col}>{v.result.labels?.[col] ?? col}</DataTableHead>
                        ))}
                      </DataTableRow>
                    </DataTableHeader>
                    <DataTableBody>
                      {v.result.rows.map((row: any, i: number) => (
                        <DataTableRow key={i}>
                          {v.result.columns.map((col: string) => <DataTableCell key={col}>{fmt(row[col])}</DataTableCell>)}
                        </DataTableRow>
                      ))}
                    </DataTableBody>
                  </DataTable>
                </div>
              ) : v.chartType === "kpi" ? (
                <div className="eda-kpi">
                  <span>{ds?.columns.find((c) => c.name === v.yField)?.label ?? v.yField}</span>
                  <strong>{fmt(v.result.rows?.[0]?.value)}</strong>
                </div>
              ) : (
                <EChart option={optionFor(v, copy, ds)} />
              )}
            </article>
          );
        })}
      </div>
        </>
      )}

      {editingId && (() => {
        const v = visuals.find((x) => x.id === editingId);
        if (!v) return null;
        const ds = datasets.find((x) => x.name === v.dataset);
        const { dimensions, measures } = compatibleFields(ds);
        const xFields = v.chartType === "scatter" ? measures : dimensions;

        return (
          <div className="eda-modal-backdrop" onMouseDown={(e) => {
            if (e.target === e.currentTarget) setEditingId(null);
          }}>
            <section className="eda-builder">
              <div className="eda-builder-head">
                <div><span>{copy.builder}</span><h2>{copy.builderTitle}</h2></div>
                <button onClick={() => setEditingId(null)}>×</button>
              </div>

              <label>
                <span>{copy.title}</span>
                <input value={v.title} onChange={(e) => update(v.id, { title: e.target.value })} />
              </label>

              <label>
                <span>{copy.dataset}</span>
                <select value={v.dataset} onChange={(e) => changeDataset(v, e.target.value)}>
                  {datasets.map((d) => <option key={d.name} value={d.name}>{d.label}</option>)}
                </select>
                <small>{v.dataset}</small>
              </label>

              <div className="eda-builder-block">
                <span>{copy.chartType}</span>
                <div className="eda-chart-choices">
                  {CHARTS.map((item) => (
                    <button
                      key={item.id}
                      className={v.chartType === item.id ? "active" : ""}
                      onClick={() => {
                        const candidateXFields = item.id === "scatter" ? measures : dimensions;
                        const xField = candidateXFields.some((column) => column.name === v.xField)
                          ? v.xField
                          : candidateXFields[0]?.name ?? "";
                        const yField = measures.some((column) => column.name === v.yField)
                          ? v.yField
                          : measures[0]?.name ?? "";
                        update(v.id, {
                          chartType: item.id,
                          xField,
                          yField,
                          groupField: item.id === "pie" || item.id === "donut" ? "" : v.groupField,
                          result: undefined,
                          error: undefined,
                        });
                      }}
                    >
                      <b>{item.icon}</b><span>{copy.charts[item.id]}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="eda-builder-row">
                <label>
                  <span>{copy.xAxis}</span>
                  <select value={v.xField} onChange={(e) => update(v.id, { xField: e.target.value, result: undefined })}>
                    <option value="">{copy.notSelected}</option>
                    {xFields.map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                  </select>
                </label>
                <label>
                  <span>{copy.yAxis}</span>
                  <select value={v.yField} onChange={(e) => update(v.id, { yField: e.target.value, result: undefined })}>
                    <option value="">{copy.notSelected}</option>
                    {measures.map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                  </select>
                </label>
              </div>

              <div className="eda-builder-row">
                <label>
                  <span>{copy.aggregation}</span>
                  <select value={v.aggregation} onChange={(e) => update(v.id, { aggregation: e.target.value as Aggregation, result: undefined })}>
                    {AGGS.map((a) => <option key={a} value={a}>{copy.aggs[a]}</option>)}
                  </select>
                </label>
                {v.chartType !== "pie" && v.chartType !== "donut" ? (
                  <label>
                    <span>{copy.group}</span>
                    <select value={v.groupField} onChange={(e) => update(v.id, { groupField: e.target.value, result: undefined })}>
                      <option value="">{copy.noGroup}</option>
                      {dimensions.filter((c) => c.name !== v.xField).map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                    </select>
                  </label>
                ) : <div />}
              </div>

              <label>
                <span>{copy.rowLimit}</span>
                <input
                  type="number"
                  min={10}
                  max={5000}
                  value={v.limit}
                  onChange={(e) => update(v.id, { limit: Math.max(10, Math.min(5000, Number(e.target.value) || 10)) })}
                />
              </label>

              <div className="eda-fields-preview">
                <strong>{copy.fields}</strong>
                <div>
                  {ds?.columns.map((c) => (
                    <span key={c.name}>
                      <b>{c.label}</b>
                      <small>{c.name}</small>
                    </span>
                  ))}
                </div>
              </div>

              <div className="eda-builder-footer">
                <button onClick={() => setEditingId(null)}>{copy.close}</button>
                <button
                  className="eda-primary"
                  onClick={async () => {
                    await run(v);
                    setEditingId(null);
                  }}
                >
                  {copy.build}
                </button>
              </div>
            </section>
          </div>
        );
      })()}
    </div>
  );
}
