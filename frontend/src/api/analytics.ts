
import type { ExploreResult, ExploreSpec } from "../features/analytics/types";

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
  sources: () => request<{sources: Array<{source_id: string; name: string; category: string;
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
    last_attempt: string | null; scope: string; wave: string}>}>("/api/data/sources", { cache: "no-store" }),
  overview: () => request<any>("/api/analytics/overview"),
  catalog: () => request<any>("/api/analytics/catalog"),
  relationships: () => request<any>("/api/analytics/relationships"),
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
  graph: () => request<any>("/api/analytics/graph"),
  graphExplorer: (limit = 400) =>
    request<any>(`/api/analytics/graph/explorer?limit=${limit}`),
  graphEntity: (iri: string, signal?: AbortSignal) =>
    request<any>(`/api/analytics/graph/entity?iri=${encodeURIComponent(iri)}`, { signal }),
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
};
