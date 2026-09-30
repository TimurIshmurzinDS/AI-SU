
import * as echarts from "echarts";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import {
  analyticsApi,
  type AnalyticsColumn,
  type AnalyticsDataset,
} from "../api/analytics";
import "./Analytics.css";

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
  result?: any;
  loading?: boolean;
  error?: string;
}

const CHARTS: Array<{ id: ChartType; label: string; icon: string }> = [
  { id: "bar", label: "Столбцы", icon: "▥" },
  { id: "line", label: "Линия", icon: "⌁" },
  { id: "area", label: "Область", icon: "▰" },
  { id: "scatter", label: "Точки", icon: "⁙" },
  { id: "pie", label: "Круг", icon: "◔" },
  { id: "donut", label: "Кольцо", icon: "◉" },
  { id: "table", label: "Таблица", icon: "▦" },
  { id: "kpi", label: "Показатель", icon: "123" },
];

const AGGS: Array<{ id: Aggregation; label: string }> = [
  { id: "sum", label: "Сумма" },
  { id: "avg", label: "Среднее" },
  { id: "min", label: "Минимум" },
  { id: "max", label: "Максимум" },
  { id: "count", label: "Количество" },
  { id: "count_distinct", label: "Уникальные" },
  { id: "none", label: "Без агрегации" },
];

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

function pieData(rows: Array<Record<string, unknown>>, field: string) {
  const totals = new Map<string, number>();
  rows.forEach((row) => {
    const name = String(row[field] ?? "Нет значения");
    const value = Number(row.value);
    if (Number.isFinite(value)) totals.set(name, (totals.get(name) ?? 0) + value);
  });
  const sorted = Array.from(totals, ([name, value]) => ({ name, value }))
    .sort((a, b) => b.value - a.value);
  if (sorted.length <= MAX_PIE_SLICES) return sorted;
  const visible = sorted.slice(0, MAX_PIE_SLICES - 1);
  visible.push({
    name: `Прочие (${sorted.length - visible.length})`,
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

function makeVisual(datasets: AnalyticsDataset[]): VisualState {
  const ds =
    datasets.find((x) => x.name.includes("generation_registry")) ??
    datasets.find((x) => x.name.includes("generation")) ??
    datasets.find((x) => x.kind === "view") ??
    datasets[0];

  const { dimensions, measures } = compatibleFields(ds);
  const dimension = dimensions[0];
  const measure = measures[0];

  return {
    id: crypto.randomUUID(),
    title: ds?.label ?? "Новая визуализация",
    dataset: ds?.name ?? "",
    chartType: "bar",
    xField: dimension?.name ?? "",
    yField: measure?.name ?? "",
    groupField: "",
    aggregation: "sum",
    limit: 250,
  };
}

function optionFor(v: VisualState, ds?: AnalyticsDataset): echarts.EChartsOption {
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
        data: pieData(rows, v.xField),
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
    new Set(rows.map((r) => String(r[v.xField] ?? "Нет значения"))),
  );
  const groups: string[] = v.groupField
    ? Array.from(new Set(rows.map((r) => String(r[v.groupField] ?? "Нет значения"))))
    : ["__one__"];

  const useLineSeries = v.chartType === "line" || v.chartType === "area";
  const series: echarts.SeriesOption[] = groups.map((g) => {
    const data = categories.map((cat) => {
      const row = rows.find((candidate) =>
        String(candidate[v.xField] ?? "Нет значения") === cat
        && (!v.groupField
          || String(candidate[v.groupField] ?? "Нет значения") === g),
      );
      return Number(row?.value ?? 0);
    });

    if (useLineSeries) {
      return {
        name: g === "__one__" ? yLabel : g,
        type: "line",
        areaStyle: v.chartType === "area" ? {} : undefined,
        smooth: true,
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
  const { user } = useAuth();
  const dashboardStorageKey = `eda_dashboard_visuals:${user?.id ?? "anonymous"}`;
  const [datasets, setDatasets] = useState<AnalyticsDataset[]>([]);
  const [visuals, setVisuals] = useState<VisualState[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [overview, setOverview] = useState<any>(null);
  const [error, setError] = useState("");
  const [hydratedUserId, setHydratedUserId] = useState<number | null>(null);
  const latestVisualsRef = useRef<Array<Record<string, unknown>>>([]);
  const hydratedRef = useRef(false);
  const saveTimerRef = useRef<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    hydratedRef.current = false;
    Promise.all([analyticsApi.catalog(), analyticsApi.overview(), analyticsApi.dashboard()])
      .then(async ([catalogResponse, overviewResponse, dashboardResponse]) => {
        if (cancelled) return;
        const items = catalogResponse.data?.datasets ?? [];
        setDatasets(items);
        setOverview(overviewResponse.data);
        let configs: VisualState[] | null = dashboardResponse.initialized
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
          if (configs === null) configs = [makeVisual(items)];
          await analyticsApi.saveDashboard(cleanVisuals(configs));
          if (legacy) localStorage.removeItem("eda_dashboard_visuals");
        }
        if (cancelled) return;
        setVisuals(configs.map((visual) => normalizeVisual(visual, items)));
        setHydratedUserId(user?.id ?? null);
        hydratedRef.current = true;
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Не удалось загрузить EDA"));
    return () => { cancelled = true; };
  }, [user?.id, dashboardStorageKey]);

  useEffect(() => {
    if (!user?.id || hydratedUserId !== user.id) return;
    const clean = cleanVisuals(visuals);
    latestVisualsRef.current = clean;
    localStorage.setItem(dashboardStorageKey, JSON.stringify(clean));
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      saveTimerRef.current = null;
      void analyticsApi.saveDashboard(clean).catch((e) => {
        setError(e instanceof Error ? e.message : "Не удалось сохранить аналитический лист");
      });
    }, 250);
  }, [visuals, hydratedUserId, user?.id, dashboardStorageKey]);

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
        if (!v.yField) throw new Error("Выберите показатель");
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
        if (!v.xField || !v.yField) throw new Error("Выберите оси X и Y");
        const ds = datasets.find((item) => item.name === v.dataset);
        const { dimensions: allowedDimensions, measures: allowedMeasures } = compatibleFields(ds);
        const allowedX = v.chartType === "scatter" ? allowedMeasures : allowedDimensions;
        if (!allowedX.some((column) => column.name === v.xField)) {
          throw new Error(v.chartType === "scatter"
            ? "Для оси X точечной диаграммы выберите числовую меру"
            : "Для категории выберите категориальное поле, а не числовой показатель или provenance");
        }
        if (!allowedMeasures.some((column) => column.name === v.yField)) {
          throw new Error("Для показателя выберите числовую аналитическую меру");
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
        filters: [],
        order_by: [],
        limit: v.chartType === "pie" || v.chartType === "donut"
          ? Math.min(v.limit, 100)
          : v.limit,
      });
      update(v.id, { result: response.data, loading: false });
    } catch (e) {
      update(v.id, {
        loading: false,
        error: e instanceof Error ? e.message : "Ошибка запроса",
      });
    }
  }

  return (
    <div className="eda-dashboard-page">
      <header className="eda-page-header">
        <div>
          <span>EXPLORATORY DATA ANALYSIS</span>
          <h1>EDA Dashboard</h1>
          <p>Собирайте собственные графики, KPI и таблицы из Energy DWH.</p>
        </div>
        <div className="eda-summary">
          <div><span>Таблицы</span><strong>{overview?.dwh?.tables ?? "—"}</strong></div>
          <div><span>Views</span><strong>{overview?.dwh?.views ?? "—"}</strong></div>
          <div><span>Строки</span><strong>{fmt(overview?.dwh?.total_rows)}</strong></div>
          <div><span title="Semantic + Provenance">Триплеты</span><strong>{overview?.graph?.status === "UNAVAILABLE" ? "Недоступно" : overview ? fmt(overview?.graph?.total_triples) : "Загрузка…"}</strong></div>
        </div>
      </header>

      {error && <div className="eda-error">{error}</div>}

      <div className="eda-dashboard-toolbar">
        <div>
          <strong>Мой аналитический лист</strong>
          <span>{visuals.length} визуализаций</span>
        </div>
        <button
          className="eda-primary"
          onClick={() => {
            const v = makeVisual(datasets);
            setVisuals((current) => [...current, v]);
            setEditingId(v.id);
          }}
        >
          + Добавить рисунок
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
                  <button onClick={() => setEditingId(v.id)}>Настроить</button>
                  <button onClick={() => run(v)}>Обновить</button>
                  <button onClick={() => setVisuals((c) => c.filter((x) => x.id !== v.id))}>×</button>
                </div>
              </div>

              {v.error && <div className="eda-visual-error">{v.error}</div>}

              {v.loading ? (
                <div className="eda-empty">Выполняется запрос…</div>
              ) : !v.result ? (
                <div className="eda-empty">
                  <span>{CHARTS.find((x) => x.id === v.chartType)?.icon}</span>
                  <strong>Готово к построению</strong>
                  <button onClick={() => run(v)}>Построить</button>
                </div>
              ) : v.chartType === "table" ? (
                <div className="eda-table-wrap">
                  <table>
                    <thead>
                      <tr>
                        {v.result.columns.map((col: string) => (
                          <th key={col}>{v.result.labels?.[col] ?? col}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {v.result.rows.map((row: any, i: number) => (
                        <tr key={i}>
                          {v.result.columns.map((col: string) => <td key={col}>{fmt(row[col])}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : v.chartType === "kpi" ? (
                <div className="eda-kpi">
                  <span>{ds?.columns.find((c) => c.name === v.yField)?.label ?? v.yField}</span>
                  <strong>{fmt(v.result.rows?.[0]?.value)}</strong>
                </div>
              ) : (
                <EChart option={optionFor(v, ds)} />
              )}
            </article>
          );
        })}

        <button
          className="eda-add-tile"
          onClick={() => {
            const v = makeVisual(datasets);
            setVisuals((current) => [...current, v]);
            setEditingId(v.id);
          }}
        >
          <span>+</span>
          <strong>Добавить рисунок</strong>
          <small>График, таблица или KPI</small>
        </button>
      </div>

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
                <div><span>VISUAL BUILDER</span><h2>Настройка рисунка</h2></div>
                <button onClick={() => setEditingId(null)}>×</button>
              </div>

              <label>
                <span>Название</span>
                <input value={v.title} onChange={(e) => update(v.id, { title: e.target.value })} />
              </label>

              <label>
                <span>Набор данных</span>
                <select value={v.dataset} onChange={(e) => changeDataset(v, e.target.value)}>
                  {datasets.map((d) => <option key={d.name} value={d.name}>{d.label}</option>)}
                </select>
                <small>{v.dataset}</small>
              </label>

              <div className="eda-builder-block">
                <span>Тип рисунка</span>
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
                      <b>{item.icon}</b><span>{item.label}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="eda-builder-row">
                <label>
                  <span>Ось X / категория</span>
                  <select value={v.xField} onChange={(e) => update(v.id, { xField: e.target.value, result: undefined })}>
                    <option value="">Не выбрано</option>
                    {xFields.map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                  </select>
                </label>
                <label>
                  <span>Ось Y / показатель</span>
                  <select value={v.yField} onChange={(e) => update(v.id, { yField: e.target.value, result: undefined })}>
                    <option value="">Не выбрано</option>
                    {measures.map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                  </select>
                </label>
              </div>

              <div className="eda-builder-row">
                <label>
                  <span>Агрегация</span>
                  <select value={v.aggregation} onChange={(e) => update(v.id, { aggregation: e.target.value as Aggregation, result: undefined })}>
                    {AGGS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
                  </select>
                </label>
                {v.chartType !== "pie" && v.chartType !== "donut" ? (
                  <label>
                    <span>Группировка / легенда</span>
                    <select value={v.groupField} onChange={(e) => update(v.id, { groupField: e.target.value, result: undefined })}>
                      <option value="">Без группировки</option>
                      {dimensions.filter((c) => c.name !== v.xField).map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}
                    </select>
                  </label>
                ) : <div />}
              </div>

              <label>
                <span>Максимум строк</span>
                <input
                  type="number"
                  min={10}
                  max={5000}
                  value={v.limit}
                  onChange={(e) => update(v.id, { limit: Math.max(10, Math.min(5000, Number(e.target.value) || 10)) })}
                />
              </label>

              <div className="eda-fields-preview">
                <strong>Поля набора данных</strong>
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
                <button onClick={() => setEditingId(null)}>Закрыть</button>
                <button
                  className="eda-primary"
                  onClick={async () => {
                    await run(v);
                    setEditingId(null);
                  }}
                >
                  Построить
                </button>
              </div>
            </section>
          </div>
        );
      })()}
    </div>
  );
}
