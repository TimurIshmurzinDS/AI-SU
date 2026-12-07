
import type { ExploreResult, ExploreSpec } from "../features/analytics/types";
import { cachedRequest } from "../utils/clientCache";

const API_URL = (
  (import.meta.env.VITE_API_URL as string | undefined)?.trim()
  || ""
).replace(/\/+$/, "");

export type ColumnKind =
  | "numeric"
  | "datetime"
  | "boolean"
  | "json"
  | "text";

export interface AnalyticsColumn {
  name: string;
  label: string;
  type: string;
  kind: ColumnKind;
  nullable: boolean;
}

export interface AnalyticsDataset {
  name: string;
  label: string;
  kind: "table" | "view";
  columns: AnalyticsColumn[];
  foreign_keys: Array<{
    columns: string[];
    referred_table: string | null;
    referred_columns: string[];
  }>;
  row_count?: number | null;
}

export interface AnalyticsDashboardLayout {
  version: 1;
  initialized: boolean;
  visuals: Array<Record<string, unknown>>;
}

async function request<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init.headers || {}),
    },
  });

  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("Session expired");
  }

  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") {
        message = body.detail;
      }
    } catch {
      // ignore
    }
    throw new Error(message);
  }

  return response.json();
}

export const analyticsApi = {
  assessmentInventory: (signal?: AbortSignal) =>
    request<{ ok: boolean; data: any }>("/api/analytics/assessment/inventory?scope=ili-balkhash-full", { signal }),
  assessmentNormalization: (signal?: AbortSignal) =>
    request<{ ok: boolean; data: any }>("/api/analytics/assessment/normalization", { signal }),
  assessmentEntity: (entityId: string, signal?: AbortSignal) =>
    request<{ ok: boolean; data: any }>(`/api/analytics/assessment/entities/${encodeURIComponent(entityId)}`, { signal }),
  assessHydropower: (payload: { entity_id?: string; inputs: Record<string, unknown> }, signal?: AbortSignal) =>
    request<{ ok: boolean; data: any }>("/api/analytics/assessment/hydropower", {
      method: "POST", body: JSON.stringify(payload), signal,
    }),
  assessImpacts: (payload: { entity_id?: string; inputs: Record<string, unknown> }, signal?: AbortSignal) =>
    request<{ ok: boolean; data: any }>("/api/analytics/assessment/impacts", {
      method: "POST", body: JSON.stringify(payload), signal,
    }),
  explore: (payload: ExploreSpec, signal?: AbortSignal) =>
    request<{ ok: boolean; data: ExploreResult }>("/api/analytics/explore", {
      method: "POST", body: JSON.stringify(payload), signal,
    }),
  sources: () => cachedRequest("analytics:sources", 180_000, () => request<{sources: Array<{source_id: string; name: string; category: string;
    status: string; enabled: boolean; asset_count: number; record_count: number | null;
    parsed_records: number; normalized_records: number; basin_records: number; canonical_entities: number;
    canonical_created_entities: number; canonical_linked_entities: number; application_entities: number;
    reference_entities: number; record_scope_breakdown: {BASIN_DIRECT: number; BASIN_ENTITY_LINKED: number;
      NATIONAL_CONTEXT: number; GLOBAL_CONTEXT: number; OUT_OF_SCOPE: number; UNRESOLVED_SCOPE: number};
    scope_metric_unit: string;
    scope_breakdown: {BASIN_DIRECT: number; BASIN_ENTITY_LINKED: number;
      NATIONAL_CONTEXT: number; GLOBAL_CONTEXT: number; OUT_OF_SCOPE: number;
      UNRESOLVED_SCOPE: number};
    observations: number; specialized_facts: number; relations: number;
    spatial_features: number; reference_spatial_features: number; canonical_spatial_links: number;
    active_application_geometries: number;
    eo_metrics: null | {raw_catalog_assets: number; basin_aoi_assets: number; eo_ready_entities: number;
      scene_discoveries: number; scene_assets: number; derived_artifacts: number; validated_results: number};
    expected_metric_semantics: Record<string, string>; completed_assets: number | null;
    blocked_assets: number | null; blocker: string | null; readiness_evidence: boolean;
    last_attempt: string | null; scope: string; wave: string}>}>("/api/data/sources")),
  overview: () => cachedRequest("analytics:overview", 90_000, () => request<any>("/api/analytics/overview")),
  catalog: () => cachedRequest("analytics:catalog", 120_000, () => request<any>("/api/analytics/catalog")),
  relationships: () => cachedRequest("analytics:relationships", 120_000, () => request<any>("/api/analytics/relationships")),
  profile: (dataset: string) =>
    request<any>(`/api/analytics/datasets/${encodeURIComponent(dataset)}/profile`),
  rows: (dataset: string, limit = 80, offset = 0) =>
    request<any>(
      `/api/analytics/datasets/${encodeURIComponent(dataset)}/rows?limit=${limit}&offset=${offset}`
    ),
  query: (payload: unknown) =>
    request<any>("/api/analytics/query", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  dashboard: () => request<AnalyticsDashboardLayout>(
    "/api/analytics/dashboard",
    { cache: "no-store" },
  ),
  saveDashboard: (visuals: Array<Record<string, unknown>>, keepalive = false) =>
    request<AnalyticsDashboardLayout>("/api/analytics/dashboard", {
      method: "PUT",
      body: JSON.stringify({ version: 1, visuals }),
      keepalive,
    }),
  graph: () => cachedRequest("analytics:graph", 120_000, () => request<any>("/api/analytics/graph")),
  graphExplorer: (limit = 400) =>
    cachedRequest(`analytics:graphExplorer:${limit}`, 120_000, () => request<any>(`/api/analytics/graph/explorer?limit=${limit}`)),
  graphEntity: (iri: string, _signal?: AbortSignal) =>
    cachedRequest(`analytics:graphEntity:${iri}`, 300_000, () =>
      request<any>(`/api/analytics/graph/entity?iri=${encodeURIComponent(iri)}`),
    ),
  graphSearch: (query: string, entityType?: string, signal?: AbortSignal) =>
    request<any>(
      `/api/analytics/graph/search?q=${encodeURIComponent(query)}&limit=20${entityType ? `&entity_type=${encodeURIComponent(entityType)}` : ""}`,
      { signal },
    ),
  graphNeighborhood: (iri: string, limit = 120, signal?: AbortSignal, depth: 1 | 2 = 1) =>
    request<any>(
      `/api/analytics/graph/neighborhood?iri=${encodeURIComponent(iri)}&limit=${limit}&depth=${depth}`,
      { signal },
    ),
  graphEntityObservations: (iri: string, limit = 60) =>
    request<any>(
      `/api/analytics/graph/entity/observations?iri=${encodeURIComponent(iri)}&limit=${limit}`
    ),
  hydropowerPotentialCatalog: (signal?: AbortSignal) =>
    request<{ ok: boolean; data: any[] }>("/api/analytics/assessment/hydropower-potential/catalog", { signal }),
  hydropowerPotentialBasinSummary: (
    params?: {
      env_flow_fraction?: number;
      climate_delta_t_c?: number;
      climate_precip_pct?: number;
      include_live_weather?: boolean;
    },
    _signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params?.env_flow_fraction !== undefined) qs.set("env_flow_fraction", String(params.env_flow_fraction));
    if (params?.climate_delta_t_c !== undefined) qs.set("climate_delta_t_c", String(params.climate_delta_t_c));
    if (params?.climate_precip_pct !== undefined) qs.set("climate_precip_pct", String(params.climate_precip_pct));
    if (params?.include_live_weather !== undefined) qs.set("include_live_weather", String(params.include_live_weather));
    const q = qs.toString();
    const url = `/api/analytics/assessment/hydropower-potential/basin-summary${q ? `?${q}` : ""}`;
    return cachedRequest(`analytics:hpBasin:${q}`, 120_000, () =>
      request<{ ok: boolean; data: any }>(url),
    );
  },
  hydropowerPotentialPlant: (
    plantId: string,
    params?: {
      env_flow_fraction?: number;
      climate_delta_t_c?: number;
      climate_precip_pct?: number;
      discount_rate?: number;
      tariff_kzt_kwh?: number;
      include_live_weather?: boolean;
    },
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params?.env_flow_fraction !== undefined) qs.set("env_flow_fraction", String(params.env_flow_fraction));
    if (params?.climate_delta_t_c !== undefined) qs.set("climate_delta_t_c", String(params.climate_delta_t_c));
    if (params?.climate_precip_pct !== undefined) qs.set("climate_precip_pct", String(params.climate_precip_pct));
    if (params?.discount_rate !== undefined) qs.set("discount_rate", String(params.discount_rate));
    if (params?.tariff_kzt_kwh !== undefined) qs.set("tariff_kzt_kwh", String(params.tariff_kzt_kwh));
    if (params?.include_live_weather !== undefined) qs.set("include_live_weather", String(params.include_live_weather));
    const q = qs.toString();
    return request<{ ok: boolean; data: any }>(
      `/api/analytics/assessment/hydropower-potential/plant/${encodeURIComponent(plantId)}${q ? `?${q}` : ""}`,
      { signal },
    );
  },
  calculateHydropowerPotential: (payload: Record<string, unknown>, signal?: AbortSignal) =>
    request<{ ok: boolean; data: any }>("/api/analytics/assessment/hydropower-potential/calculate", {
      method: "POST", body: JSON.stringify(payload), signal,
    }),
  hydropowerOptimizeBasin: (
    params?: {
      water_priority?: number;
      strict_zero_extra_evap?: boolean;
      budget_mln_usd?: number;
      max_lcoe_usd_kwh?: number;
      max_extra_evap_mcm?: number;
      env_flow_fraction?: number;
      climate_delta_t_c?: number;
      climate_precip_pct?: number;
    },
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params?.water_priority !== undefined) qs.set("water_priority", String(params.water_priority));
    if (params?.strict_zero_extra_evap !== undefined) qs.set("strict_zero_extra_evap", String(params.strict_zero_extra_evap));
    if (params?.budget_mln_usd !== undefined) qs.set("budget_mln_usd", String(params.budget_mln_usd));
    if (params?.max_lcoe_usd_kwh !== undefined) qs.set("max_lcoe_usd_kwh", String(params.max_lcoe_usd_kwh));
    if (params?.max_extra_evap_mcm !== undefined) qs.set("max_extra_evap_mcm", String(params.max_extra_evap_mcm));
    if (params?.env_flow_fraction !== undefined) qs.set("env_flow_fraction", String(params.env_flow_fraction));
    if (params?.climate_delta_t_c !== undefined) qs.set("climate_delta_t_c", String(params.climate_delta_t_c));
    if (params?.climate_precip_pct !== undefined) qs.set("climate_precip_pct", String(params.climate_precip_pct));
    const q = qs.toString();
    return request<{ ok: boolean; data: any }>(
      `/api/analytics/assessment/hydropower-potential/optimize/basin${q ? `?${q}` : ""}`,
      { signal },
    );
  },
  hydropowerOptimizeReservoir: (
    plantId: string,
    params?: {
      water_priority?: number;
      strict_zero_extra_evap?: boolean;
      env_flow_fraction?: number;
      climate_delta_t_c?: number;
      climate_precip_pct?: number;
    },
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params?.water_priority !== undefined) qs.set("water_priority", String(params.water_priority));
    if (params?.strict_zero_extra_evap !== undefined) qs.set("strict_zero_extra_evap", String(params.strict_zero_extra_evap));
    if (params?.env_flow_fraction !== undefined) qs.set("env_flow_fraction", String(params.env_flow_fraction));
    if (params?.climate_delta_t_c !== undefined) qs.set("climate_delta_t_c", String(params.climate_delta_t_c));
    if (params?.climate_precip_pct !== undefined) qs.set("climate_precip_pct", String(params.climate_precip_pct));
    const q = qs.toString();
    return request<{ ok: boolean; data: any }>(
      `/api/analytics/assessment/hydropower-potential/optimize/reservoir/${encodeURIComponent(plantId)}${q ? `?${q}` : ""}`,
      { signal },
    );
  },
  hydropowerOptimizeRobust: (
    plantId: string,
    params?: {
      water_priority?: number;
      strict_zero_extra_evap?: boolean;
      env_flow_fraction?: number;
    },
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params?.water_priority !== undefined) qs.set("water_priority", String(params.water_priority));
    if (params?.strict_zero_extra_evap !== undefined) qs.set("strict_zero_extra_evap", String(params.strict_zero_extra_evap));
    if (params?.env_flow_fraction !== undefined) qs.set("env_flow_fraction", String(params.env_flow_fraction));
    const q = qs.toString();
    return request<{ ok: boolean; data: any }>(
      `/api/analytics/assessment/hydropower-potential/optimize/robust/${encodeURIComponent(plantId)}${q ? `?${q}` : ""}`,
      { signal },
    );
  },
};
