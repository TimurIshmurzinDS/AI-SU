export interface AreaObservation {
  product_id: string; date: string; acquisition_datetime: string; area_km2: number;
  area_lower_km2?: number | null; area_upper_km2?: number | null;
  artifact_id: string | null; scene_id: string; valid_pixel_fraction: number;
  scene_coverage_fraction: number | null; scientific_validation: string;
  mask_tiles?: { tile_id: string; bounds: [[number, number], [number, number]]; url: string; sha256: string }[];
  quality_state?: string; unknown_area_km2?: number | null; observed_acquisition_days?: string[];
  window_start?: string; window_end?: string; full_calendar_month?: boolean; comparative_eligible?: boolean;
  provenance: Record<string, unknown>;
}

export function areaUnknownSupport(row?: Pick<AreaObservation, "area_km2" | "unknown_area_km2">) {
  if (!row || typeof row.unknown_area_km2 !== "number" || !Number.isFinite(row.unknown_area_km2)
      || row.unknown_area_km2 < 0 || !Number.isFinite(row.area_km2) || row.area_km2 < 0) return null;
  return { unknownKm2: row.unknown_area_km2,
    relativeToKnownWaterPercent: row.area_km2 > 0 ? row.unknown_area_km2 / row.area_km2 * 100 : null };
}
export interface AreaMonth { month: string; area_km2: number | null; area_lower_km2?: number | null;
  area_upper_km2?: number | null; sample_count: number; product_ids: string[]; quality_state?: string; quality_flags?: string[];
  unavailable_reason?: string | null;
  window_start?: string; window_end?: string; full_calendar_month?: boolean;
  calendar_eligible?: boolean; comparative_eligible?: boolean }

export function areaMaskUrl(tile: { url: string; sha256: string }, palette: "cyan" | "orange"): string | null {
  if (!/^[a-f0-9]{64}$/.test(tile.sha256) || !tile.url.startsWith("/api/eo/full-extent/jobs/")) return null;
  try {
    const url = new URL(tile.url, "https://mask.invalid");
    const pins = url.searchParams.getAll("sha256");
    if (pins.length > 1 || (pins.length === 1 && pins[0] !== tile.sha256)) return null;
    url.searchParams.set("sha256", tile.sha256);
    url.searchParams.set("palette", palette);
    return url.pathname + url.search;
  } catch { return null; }
}

export function areaMonthCounts(series: Pick<AreaSeries, "monthly">) {
  const observed = series.monthly.filter(row => typeof row.area_km2 === "number"
    && Number.isFinite(row.area_km2) && row.area_km2 >= 0);
  const calendarKnown = observed.every(row => typeof row.full_calendar_month === "boolean");
  const calendarEligible = (row: AreaMonth) => row.full_calendar_month === true && row.calendar_eligible !== false;
  const comparisonKnown = calendarKnown && observed.every(row => typeof row.comparative_eligible === "boolean"
    && typeof row.quality_state === "string");
  return {
    monthlyRows: series.monthly.length,
    observedMonths: observed.length,
    fullCalendarMonths: calendarKnown ? observed.filter(calendarEligible).length : null,
    comparableMonths: comparisonKnown ? observed.filter(row => calendarEligible(row)
      && row.comparative_eligible === true && row.quality_state === "COMPLETE").length : null,
  };
}

export function areaChartRows(series: Pick<AreaSeries, "monthly">) {
  return series.monthly.map(row => {
    const comparable = row.comparative_eligible !== false
      && (!row.quality_state || row.quality_state === "COMPLETE");
    return { ...row, comparable_area_km2: comparable ? row.area_km2 : null,
      provisional_area_km2: comparable ? null : row.area_km2 };
  });
}
export interface AreaTrendDiagnostics {
  status: string; method: string; observed_months: number; expected_months: number;
  required_observed_months?: number; interpolated_months: number;
  slope_km2_per_year: number | null; slope_ci95_low: number | null; slope_ci95_high: number | null;
  r_squared: number | null; p_value: number | null; kendall_tau: number | null; kendall_p_value: number | null;
  lower_bound_slope_km2_per_year: number | null; upper_bound_slope_km2_per_year: number | null;
  interpretation: string; causal_attribution: false; limitations?: string[];
}
export interface AreaDescriptiveDiagnostics {
  status: string; method: string; observed_months: number; expected_months: number; missing_months: number;
  interpolated_months: number; mean_km2: number | null; median_km2: number | null;
  standard_deviation_km2: number | null; coefficient_of_variation_percent: number | null;
  p10_km2: number | null; p90_km2: number | null; mean_valid_pixel_fraction: number | null;
  minimum_valid_pixel_fraction: number | null; mean_classification_band_width_km2: number | null;
  maximum_classification_band_width_km2: number | null; seasonal_median_range_km2: number | null;
  largest_yoy_gain: { from: string; to: string; change_km2: number; change_percent: number | null } | null;
  largest_yoy_loss: { from: string; to: string; change_km2: number; change_percent: number | null } | null;
  causal_attribution: false; limitations?: string[];
}
export interface AreaSeries {
  series_id: string; aoi_spatial_id: string; aoi_checksum: string; method_version: string;
  parameters_hash: string; metric: string; scope: string; object_scope?: string;
  monthly: AreaMonth[]; observations: AreaObservation[];
  summary: { observed_months: number; expected_months: number; observation_count: number;
    change_km2: number | null; change_percent: number | null; min_km2: number | null; max_km2: number | null;
    first_observed_date: string | null; last_observed_date: string | null; missing_months: string[];
    comparative_observed_months?: number; comparison_start_month?: string | null; comparison_end_month?: string | null };
  seasonal_comparisons: { from: string; to: string; change_km2: number; change_percent: number | null }[];
  annual_summaries?: { year: number; observed_months: number; expected_months: number;
    mean_km2: number | null; median_km2: number | null; min_km2: number | null; max_km2: number | null }[];
  descriptive_diagnostics?: AreaDescriptiveDiagnostics;
  trend_diagnostics?: AreaTrendDiagnostics;
  limitations?: string[]; job_id?: string;
}
export interface AreaAnalysis {
  kind: "surface_area_analysis"; analysis_id?: string; entity_id?: string; entity_iri?: string;
  label: string; state: string; start: string; end: string; series: AreaSeries[];
  warnings: string[]; excluded?: { product_id: string; reason: string }[]; methodology?: string;
  jobs?: { job_id: string; state: string; component_id?: string; object_scope?: string;
    completed_tile_tasks: number; total_tile_tasks: number; estimated_output_bytes: number;
    scientific_validation: string; publication_state?: string;
    completed_months?: number; total_months?: number }[];
  publication_errors?: string[];
}

const NATIONAL_WARNING_COPY = {
  ru: {
    NATIONAL_ENTITY_NOT_REGISTERED: "Водный объект ещё не зарегистрирован в национальном каталоге анализа.",
    NATIONAL_ENTITY_AMBIGUOUS: "Название неоднозначно: выберите водный объект из списка кандидатов.",
    RESOLUTION_SUITABILITY_UNASSESSED: "Геометрия водного объекта и пригодность спутникового разрешения ещё не проверены.",
    INSUFFICIENT_SPATIAL_RESOLUTION: "Русло уже разрешения спутникового снимка; площадь для него не рассчитывается.",
  },
  kk: {
    NATIONAL_ENTITY_NOT_REGISTERED: "Су нысаны ұлттық талдау каталогында әлі тіркелмеген.",
    NATIONAL_ENTITY_AMBIGUOUS: "Атау бірмәнді емес: кандидаттар тізімінен су нысанын таңдаңыз.",
    RESOLUTION_SUITABILITY_UNASSESSED: "Су нысанының геометриясы мен спутниктік ажыратымдылығы әлі тексерілмеген.",
    INSUFFICIENT_SPATIAL_RESOLUTION: "Өзен арнасы спутниктік сурет ажыратымдылығынан тар; ауданы есептелмейді.",
  },
  en: {
    NATIONAL_ENTITY_NOT_REGISTERED: "This water object is not registered in the national analysis catalogue.",
    NATIONAL_ENTITY_AMBIGUOUS: "This name is ambiguous; choose the intended water object from the candidates.",
    RESOLUTION_SUITABILITY_UNASSESSED: "The water geometry and suitability of satellite resolution have not been assessed.",
    INSUFFICIENT_SPATIAL_RESOLUTION: "The river is narrower than the satellite image resolution; its area is not calculated.",
  },
} as const;

export function areaNationalWarning(warnings: string[] | undefined, language: string): string | null {
  const copy = NATIONAL_WARNING_COPY[language as keyof typeof NATIONAL_WARNING_COPY] ?? NATIONAL_WARNING_COPY.en;
  for (const key of ["INSUFFICIENT_SPATIAL_RESOLUTION", "RESOLUTION_SUITABILITY_UNASSESSED", "NATIONAL_ENTITY_AMBIGUOUS", "NATIONAL_ENTITY_NOT_REGISTERED"] as const) {
    if (warnings?.includes(key)) return copy[key];
  }
  return null;
}

export function surfaceAreaAttachments(content: Record<string, unknown>): AreaAnalysis[] {
  if (!Array.isArray(content.attachments)) return [];
  return content.attachments.filter((item): item is AreaAnalysis => Boolean(
    item && typeof item === "object" && item.kind === "surface_area_analysis"
    && typeof item.label === "string" && typeof item.state === "string" && Array.isArray(item.series)
    && item.series.every((series: AreaSeries) => Array.isArray(series?.monthly) && Array.isArray(series?.observations) && series.summary),
  ));
}

export function observationForMonth(series: Pick<AreaSeries, "monthly" | "observations">, month: string): AreaObservation | null {
  const value = series.monthly.find((item) => item.month === month)?.area_km2;
  if (value == null) return null;
  return [...series.observations].filter((item) => item.date.startsWith(month))
    .sort((a, b) => Math.abs(a.area_km2 - value) - Math.abs(b.area_km2 - value))[0] ?? null;
}

export function observationTemporalLabel(
  row: Pick<AreaObservation, "date" | "window_start" | "window_end">,
): string {
  return row.window_start && row.window_end
    ? `${row.window_start} — ${row.window_end}`
    : row.date;
}

function cell(value: unknown) {
  const text = value == null ? "" : String(value);
  return `"${(/^[=+@\-\t\r]/.test(text) ? "'" + text : text).replaceAll('"', '""')}"`;
}
export function areaRowKey(seriesId: string, month: string): string {
  return `${seriesId}\u0000${month}`;
}

export function areaMonthWindowLabel(
  row: Pick<AreaMonth, "window_start" | "window_end" | "comparative_eligible">,
  excludedLabel: string,
): string {
  if (!row.window_start || !row.window_end) return "—";
  const range = `${row.window_start} — ${row.window_end}`;
  return row.comparative_eligible === false ? `${range} · ${excludedLabel}` : range;
}

export function areaQualityLabel(
  row: Pick<AreaMonth, "quality_state" | "quality_flags" | "unavailable_reason">,
  labels: Readonly<Record<string, string>>,
  missingLabel = "—",
): string {
  const values = [row.quality_state ? labels[row.quality_state] ?? row.quality_state : undefined,
    row.unavailable_reason ? labels[row.unavailable_reason] ?? row.unavailable_reason : undefined,
    ...(row.quality_flags ?? []).map((flag) => labels[flag] ?? flag)]
    .filter((value): value is string => Boolean(value));
  return values.length ? [...new Set(values)].join(" · ") : missingLabel;
}

export function areaCsv(analysis: AreaAnalysis, selectedRows?: ReadonlySet<string>): string {
  const header = ["entity_id", "label", "series_id", "object_scope", "scope", "aoi_spatial_id", "aoi_checksum", "method_version", "parameters_hash", "month", "area_km2", "area_lower_km2", "area_upper_km2", "quality_state", "sample_count", "product_ids", "window_start", "window_end", "full_calendar_month", "comparative_eligible", "quality_flags", "unavailable_reason"];
  const rows = analysis.series.flatMap((series) => series.monthly
    .filter((row) => !selectedRows || selectedRows.has(areaRowKey(series.series_id, row.month)))
    .map((row) => [analysis.entity_id,
    analysis.label, series.series_id, series.object_scope, series.scope, series.aoi_spatial_id, series.aoi_checksum, series.method_version,
    series.parameters_hash, row.month, row.area_km2, row.area_lower_km2, row.area_upper_km2, row.quality_state,
    row.sample_count, row.product_ids.join(";"), row.window_start, row.window_end,
    row.full_calendar_month, row.comparative_eligible, (row.quality_flags ?? []).join(";"),
    row.unavailable_reason].map(cell).join(",")));
  return "\uFEFF" + [header.join(","), ...rows].join("\r\n");
}

export function downloadArea(analysis: AreaAnalysis, format: "csv" | "json", selectedRows?: ReadonlySet<string>) {
  const selectedAnalysis = selectedRows && format === "json" ? {
    ...analysis,
    series: analysis.series.map((series) => ({
      ...series,
      monthly: series.monthly.filter((row) => selectedRows.has(areaRowKey(series.series_id, row.month))),
    })).filter((series) => series.monthly.length),
  } : analysis;
  const blob = new Blob([format === "csv" ? areaCsv(analysis, selectedRows) : JSON.stringify(selectedAnalysis, null, 2)],
    { type: format === "csv" ? "text/csv;charset=utf-8" : "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `surface-area-${selectedRows ? "selected-" : ""}${analysis.analysis_id ?? "report"}.${format}`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
