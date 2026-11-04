import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { analyticsApi, type AnalyticsDataset } from "../../api/analytics";
import { COPY, type Copy } from "./copy";
import { displayValue, fieldLabel } from "./labels";
import { analyticalRows, csvExport, profileSelection, temporalSeries, type Group, type Row, type Stats } from "./statistics";
import type { ExploreResult, Filter } from "./types";
import "./workbench.css";

function fmt(value: unknown): string {
  if (value == null || typeof value === "number" && !Number.isFinite(value)) return "—";
  return typeof value === "object" ? JSON.stringify(value) : typeof value === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: 6 }) : String(value);
}

type Presentation = { label: (field: string) => string; cell: (field: string, value: unknown) => unknown };
function StatsTable({ groups, copy, label, cell }: { groups: Group[]; copy: Copy } & Presentation) {
  const metrics: [keyof Stats, string][] = [["count", copy.count], ["missing", copy.missing], ["non_finite", copy.nonFinite],
    ["min", copy.min], ["max", copy.max], ["mean", copy.mean], ["median", copy.median], ["std", copy.std], ["q25", "Q25"], ["q75", "Q75"]];
  return <div className="tw-scroll"><table><thead><tr><th>{copy.field}</th>{metrics.map(([key, title]) => <th key={key}>{title}</th>)}</tr></thead>
    <tbody>{groups.flatMap((group, index) => [
      <tr className="tw-group" key={`g${index}`}><th colSpan={metrics.length + 1}>{Object.entries(group.group).map(([f, v]) => `${label(f)}: ${fmt(cell(f, v))}`).join(" · ") || "∅"} · n={group.row_count}</th></tr>,
      ...Object.entries(group.fields).map(([field, stats]) => <tr key={`${index}-${field}`}><th>{label(field)}</th>{metrics.map(([key]) =>
        <td key={key} data-testid={`${key}-${field}`}>{fmt(stats[key])}</td>)}</tr>),
    ])}</tbody></table></div>;
}

function Charts({ rows, result, copy, label, cell }: { rows: Row[]; result: ExploreResult; copy: Copy } & Presentation) {
  const [measure, setMeasure] = useState(result.numeric_fields[0] ?? "");
  const dates = result.datetime_fields;
  const [date, setDate] = useState(dates[0] ?? "");
  const [mode, setMode] = useState("histogram");
  const groups = useMemo(() => profileSelection(rows, [], result.group_fields), [rows, result.group_fields]);
  if (!result.numeric_fields.length) return null;
  return <section className="tw-charts"><h3>{copy.chart}</h3><p>{copy.chartScope}</p>
    <div className="tw-controls"><label>{copy.measure}<select value={measure} onChange={e => setMeasure(e.target.value)}>
      {result.numeric_fields.map(f => <option key={f} value={f}>{label(f)}</option>)}</select></label>
      <select aria-label={copy.chart} value={mode} onChange={e => setMode(e.target.value)}><option value="histogram">{copy.histogram}</option>
        {dates.length > 0 && <option value="time">{copy.time}</option>}</select>
      {mode === "time" && <label>{copy.date}<select value={date} onChange={e => setDate(e.target.value)}>{dates.map(f => <option key={f} value={f}>{label(f)}</option>)}</select></label>}
    </div>
    {groups.length > 12 && <p>{copy.moreCharts}</p>}
    <div className="tw-chart-grid">{groups.slice(0, 12).map((group, index) => {
      const members = rows.filter(row => result.group_fields.every(f => row[f] === group.group[f]));
      const values = members.map(r => r[measure]).filter((v): v is number => typeof v === "number" && Number.isFinite(v));
      if (!values.length) return null;
      const lo = Math.min(...values), hi = Math.max(...values), bins = hi === lo ? 1 : Math.min(10, Math.ceil(Math.sqrt(values.length)));
      const width = hi === lo ? 1 : (hi - lo) / bins;
      const histogram = Array.from({ length: bins }, (_, i) => ({ x: `${fmt(lo + i * width)}…${fmt(hi === lo ? hi : lo + (i + 1) * width)}`, value: 0 }));
      for (const value of values) histogram[Math.min(bins - 1, Math.floor((value - lo) / width))]!.value++;
      const temporal = temporalSeries(members, measure, date);
      return <figure key={index}><figcaption>{Object.entries(group.group).map(([f, v]) => `${label(f)}: ${fmt(cell(f, v))}`).join(" · ")} · {label(measure)} · n={values.length}</figcaption>
        <div style={{ width: "100%", height: 240 }} data-testid="preview-chart"><ResponsiveContainer width="100%" height="100%">
          {mode === "time" ? <LineChart data={temporal}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="x" /><YAxis /><Tooltip />
            <Line dataKey="value" stroke="#168bc3" isAnimationActive={false} connectNulls={false} /></LineChart>
            : <BarChart data={histogram}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="x" /><YAxis allowDecimals={false} /><Tooltip />
              <Bar dataKey="value" fill="#168bc3" isAnimationActive={false} /></BarChart>}
        </ResponsiveContainer></div></figure>;
    })}</div>
  </section>;
}

function download(filename: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function TabularWorkbench({ datasets }: { datasets: AnalyticsDataset[] }) {
  const { i18n } = useTranslation();
  const [searchParams] = useSearchParams();
  const requestedDataset = searchParams.get("workbenchDataset");
  const copy = COPY[i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru"];
  const [dataset, setDataset] = useState("");
  const [fields, setFields] = useState<string[]>([]);
  const [filters, setFilters] = useState<Filter[]>([]);
  const [order, setOrder] = useState("");
  const [direction, setDirection] = useState<"asc" | "desc">("asc");
  const [limit, setLimit] = useState(50);
  const [result, setResult] = useState<ExploreResult | null>(null);
  const [selection, setSelection] = useState<number[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const appliedRequestedDataset = useRef<string | null>(null);
  const ds = datasets.find(d => d.name === dataset);
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const label = (field: string) => fieldLabel(field, language, ds?.columns.find(c => c.name === field)?.label ?? field);
  const cell = (field: string, value: unknown) => displayValue(field, value, language);

  function invalidate() {
    generation.current++; controller.current?.abort(); setLoading(false); setResult(null); setSelection([]); setError("");
  }
  function chooseDataset(name: string) {
    invalidate(); setDataset(name); setFields(datasets.find(d => d.name === name)?.columns.slice(0, 12).map(c => c.name) ?? []);
    setFilters([]); setOrder(""); setDirection("asc"); setLimit(50);
  }
  useEffect(() => {
    if (!datasets.length) return;
    if (requestedDataset !== appliedRequestedDataset.current) {
      appliedRequestedDataset.current = requestedDataset;
      if (requestedDataset) {
        const requested = datasets.find(d => d.name === requestedDataset);
        chooseDataset(requested?.name ?? datasets[0]!.name);
        return;
      }
    }
    if (!datasets.some(d => d.name === dataset)) chooseDataset(datasets[0]!.name);
  }, [datasets, dataset, requestedDataset]); // only datasets from the loaded catalogue may be selected
  useEffect(() => () => { generation.current++; controller.current?.abort(); }, []);

  async function run(offset = 0) {
    invalidate();
    if (!fields.length) { setError(copy.noFields); return; }
    const current = generation.current;
    controller.current = new AbortController();
    setLoading(true);
    try {
      const typedFilters = filters.map(f => ({ ...f, value: ds?.columns.find(c => c.name === f.field)?.kind === "numeric"
        && f.operator !== "is_null" && f.operator !== "not_null" ? Number(f.value) : f.value }));
      if (filters.some(f => ds?.columns.find(c => c.name === f.field)?.kind === "numeric" && !["is_null", "not_null"].includes(f.operator)
        && (String(f.value).trim() === "" || !Number.isFinite(Number(f.value))))) throw new Error(copy.value);
      const response = await analyticsApi.explore({ dataset, fields, filters: typedFilters,
        order_by: order ? [{ field: order, direction }] : [], limit, offset }, controller.current.signal);
      if (current === generation.current) setResult(response.data);
    } catch (e) {
      if (current === generation.current && !(e instanceof DOMException && e.name === "AbortError")) setError(e instanceof Error ? e.message : copy.requestError);
    } finally { if (current === generation.current) setLoading(false); }
  }
  const calculationRows = useMemo(() => result ? analyticalRows(result.rows, result.non_finite_cells) : [], [result]);
  const selectedRows = useMemo(() => selection.map(i => calculationRows[i]!).filter(Boolean), [selection, calculationRows]);
  const selectedGroups = useMemo(() => result ? profileSelection(selectedRows, result.numeric_fields, result.group_fields) : [], [selectedRows, result]);
  const updateFilter = (index: number, patch: Partial<Filter>) => { invalidate(); setFilters(filters.map((f, i) => i === index ? { ...f, ...patch } : f)); };
  const exportRows = selection.length ? selectedRows : calculationRows;

  return <section className="tabular-workbench" data-testid="tabular-workbench" aria-busy={loading}>
    <h2>{copy.title}</h2>
    {!datasets.length ? <p>{copy.noDataset}</p> : <>
      <div className="tw-controls"><label>{copy.dataset}<select value={dataset} onChange={e => chooseDataset(e.target.value)}>
        {datasets.map(d => <option key={d.name} value={d.name}>{d.label} · {d.name}</option>)}</select></label>
        <label>{copy.order}<select value={order} onChange={e => { invalidate(); setOrder(e.target.value); }}><option value="">—</option>
          {ds?.columns.filter(c => c.kind !== "json").map(c => <option value={c.name} key={c.name}>{c.label}</option>)}</select></label>
        <label>{copy.direction}<select value={direction} onChange={e => { invalidate(); setDirection(e.target.value as "asc" | "desc"); }}>
          <option value="asc">{copy.ascending}</option><option value="desc">{copy.descending}</option></select></label>
        <label>{copy.limit}<select value={limit} onChange={e => { invalidate(); setLimit(Number(e.target.value)); }}>
          {[10, 50, 100, 500].map(n => <option key={n}>{n}</option>)}</select></label>
      </div>
      <fieldset className="tw-fields"><legend>{copy.fields} ({fields.length}/40)</legend>{ds?.columns.map(c => <label key={c.name} title={c.name}>
        <input type="checkbox" checked={fields.includes(c.name)} disabled={!fields.includes(c.name) && fields.length >= 40}
          onChange={e => { invalidate(); setFields(e.target.checked ? [...fields, c.name] : fields.filter(f => f !== c.name)); }} />{c.label}</label>)}</fieldset>
      <div className="tw-filters">{filters.map((filter, index) => <div className="tw-controls" key={index}>
        <select aria-label={`${copy.filterField} ${index + 1}`} value={filter.field} onChange={e => updateFilter(index, { field: e.target.value, value: "" })}>
          {ds?.columns.filter(c => c.kind !== "json").map(c => <option key={c.name} value={c.name}>{c.label}</option>)}</select>
        <select aria-label={`${copy.operator} ${index + 1}`} value={filter.operator} onChange={e => updateFilter(index, { operator: e.target.value })}>
          {(["eq", "ne", "gt", "gte", "lt", "lte", "contains", "is_null", "not_null"] as const).map(op => <option key={op} value={op}>{copy[op]}</option>)}</select>
        {!["is_null", "not_null"].includes(filter.operator) && <input aria-label={`${copy.value} ${index + 1}`} value={String(filter.value)}
          type={ds?.columns.find(c => c.name === filter.field)?.kind === "datetime" ? "date" : "text"} onChange={e => updateFilter(index, { value: e.target.value })} />}
        <button onClick={() => { invalidate(); setFilters(filters.filter((_, i) => i !== index)); }}>{copy.remove}</button>
      </div>)}</div>
      <div className="tw-actions"><button disabled={filters.length >= 20} onClick={() => { invalidate(); setFilters([...filters, { field: ds?.columns.find(c => c.kind !== "json")?.name ?? "", operator: "eq", value: "" }]); }}>{copy.addFilter}</button>
        <button className="eda-primary" disabled={loading || !fields.length} onClick={() => void run()}>{loading ? copy.loading : copy.run}</button>
        <button onClick={() => chooseDataset(dataset)}>{copy.reset}</button></div>
      {error && <p className="eda-error" role="alert">{error}</p>}
      {loading && <p role="status">{copy.loading}</p>}
      {result && <>
        <div className="tw-population" data-testid="full-statistics"><h3>{copy.full}: {result.total_rows.toLocaleString()}</h3>
          {result.statistics.distribution_status !== "exact" && <p role="status">{copy.unsupported}</p>}
          {result.statistics.groups_truncated && <p role="status">{copy.groupLimit}</p>}
          <StatsTable groups={result.statistics.groups} copy={copy} label={label} cell={cell} /></div>
        <div className="tw-controls"><h3>{copy.preview}: {result.rows.length} / {result.total_rows} · {result.rows.length ? result.spec.offset + 1 : 0}–{result.spec.offset + result.rows.length}</h3>
          <button disabled={!result.spec.offset} onClick={() => void run(Math.max(0, result.spec.offset - limit))}>{copy.previous}</button>
          <button disabled={result.spec.offset + result.rows.length >= result.total_rows} onClick={() => void run(result.spec.offset + limit)}>{copy.next}</button></div>
        {!result.rows.length && <p>{copy.empty}</p>}
        <div className="tw-scroll"><table data-testid="preview-table"><thead><tr><th><input type="checkbox" aria-label={copy.selectAll}
          checked={selection.length > 0 && selection.length === result.rows.length} onChange={e => setSelection(e.target.checked ? result.rows.map((_, i) => i) : [])} /></th>
          {result.columns.map(c => <th key={c}>{ds?.columns.find(f => f.name === c)?.label ?? c}</th>)}</tr></thead><tbody>
          {result.rows.map((row, i) => <tr key={i}><td><input type="checkbox" aria-label={`${copy.selectRow} ${i + 1}`} checked={selection.includes(i)}
            onChange={e => setSelection(e.target.checked ? [...selection, i] : selection.filter(v => v !== i))} /></td>
            {result.columns.map(c => <td key={c}>{result.non_finite_cells.some(cell => cell.index === i && cell.fields.includes(c)) ? copy.nonFinite : fmt(cell(c, row[c]))}</td>)}</tr>)}</tbody></table></div>
        {selection.length > 0 && <div data-testid="selected-statistics"><h3>{copy.selected}: {selection.length}</h3><StatsTable groups={selectedGroups} copy={copy} label={label} cell={cell} /></div>}
        <div className="tw-actions"><button onClick={() => download(`${result.dataset}-${selection.length ? "selected-preview" : "preview"}.csv`, csvExport(result.columns, exportRows), "text/csv;charset=utf-8")}>
          {selection.length ? copy.csvSelected : copy.csvPreview}</button><button onClick={() => download(`${result.dataset}-evidence.json`, JSON.stringify({ ...result,
            preview_selection: { scope: "selected_preview_rows", indices: selection, rows: selection.map(i => result.rows[i]), groups: selectedGroups,
              non_finite_cells: result.non_finite_cells.filter(cell => selection.includes(cell.index)), snapshot_sha256: result.snapshot_sha256 } }, null, 2), "application/json")}>{copy.json}</button></div>
        <Charts key={result.snapshot_sha256} rows={selection.length ? selectedRows : calculationRows} result={result} copy={copy} label={label} cell={cell} />
        <p className="tw-note">{copy.licence}</p>
        <details><summary>{copy.evidence}</summary><pre>{JSON.stringify({ spec: result.spec, query: result.query, method: result.method,
          group_fields: result.group_fields, generated_at: result.generated_at, snapshot_sha256: result.snapshot_sha256 }, null, 2)}</pre></details>
      </>}
    </>}
  </section>;
}
