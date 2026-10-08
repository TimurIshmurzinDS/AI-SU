const API_URL = (
  (import.meta.env.VITE_API_URL as string | undefined)?.trim()
  || (import.meta.env.PROD ? "" : "http://localhost:8000")
).replace(/\/+$/, "");

function tokenHeaders(json = true): HeadersInit {
  const token = localStorage.getItem("access_token");
  return {
    ...(json ? { "Content-Type": "application/json" } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { ...tokenHeaders(!(init.body instanceof FormData)), ...(init.headers || {}) },
  });
  if (response.status === 401) {
    localStorage.removeItem("access_token");
    window.location.href = "/login";
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail || body);
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export interface EOFilePreview {
  asset_id: string;
  original_filename: string;
  size_bytes: number;
  sha256: string;
  raster?: { crs: string | null; width: number; height: number; band_count: number;
    dtype: string[]; nodata: number | null; spatial_extent_wgs84: number[] | null };
  stac?: { scene_id: string; collection: string; datetime: string; asset_keys: string[] };
}

export interface EOPreview {
  preview_id: string;
  input_type: "local_raster_set" | "stac_item";
  files: EOFilePreview[];
  blockers: string[];
  warnings: string[];
}

export interface EOObservation {
  observation_id: string; canonical_entity_id: string; scene_id: string;
  acquisition_datetime: string; metric: string; value: number | null; unit: string;
  quality_status: string; valid_coverage_fraction: number | null;
  scientific_validation_status: string; method_version: string;
  measurement_scope: string; derived_artifact_id: string | null;
}

export interface EOSceneSummary {
  scene_id: string;
  provider: string;
  collection: string;
  acquisition_datetime: string;
  cloud_cover?: number | null;
  asset_keys: string[];
  metadata?: Record<string, unknown>;
}

export const satelliteApi = {
  upload: async (files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<EOPreview>("/api/eo/imports/upload", { method: "POST", body: form });
  },
  discover: (payload: { entity_iri: string; start: string; end: string; limit: number }) =>
    request<{ scenes: Array<Record<string, any>> }>("/api/eo/imports/discover", {
      method: "POST", body: JSON.stringify(payload),
    }),
  scenes: () => request<{ items: EOSceneSummary[] }>(
    "/api/eo/imports/scenes?limit=100&offset=0", { cache: "no-store" },
  ),
  plan: (payload: Record<string, unknown>) => request<any>("/api/eo/imports/plan", {
    method: "POST", body: JSON.stringify(payload),
  }),
  start: (payload: Record<string, unknown>) => request<any>("/api/eo/imports/jobs", {
    method: "POST", body: JSON.stringify(payload),
  }),
  job: (id: string) => request<any>(`/api/ingestion/jobs/${encodeURIComponent(id)}`, { cache: "no-store" }),
  jobs: () => request<any[]>("/api/ingestion/jobs", { cache: "no-store" }),
  retry: (id: string) => request<any>(`/api/eo/imports/jobs/${encodeURIComponent(id)}/retry`, {
    method: "POST", body: JSON.stringify({}),
  }),
  observations: (filters = "") => request<{ items: EOObservation[]; total: number }>(
    `/api/eo/observations${filters ? `?${filters}` : ""}`, { cache: "no-store" },
  ),
  downloadCsv: async (filters = "") => {
    const response = await fetch(`${API_URL}/api/eo/observations.csv${filters ? `?${filters}` : ""}`, {
      headers: tokenHeaders(false),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "eo_water_observations.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  },
};
