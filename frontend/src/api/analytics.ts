
const API_URL =
  import.meta.env.VITE_API_URL ??
  "http://localhost:8000";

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

function getToken() {
  return localStorage.getItem("access_token");
}

async function request<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init.headers || {}),
    },
  });

  if (response.status === 401) {
    localStorage.removeItem("access_token");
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
  graph: () => request<any>("/api/analytics/graph"),
  graphExplorer: (limit = 400) =>
    request<any>(`/api/analytics/graph/explorer?limit=${limit}`),
  graphEntity: (iri: string) =>
    request<any>(`/api/analytics/graph/entity?iri=${encodeURIComponent(iri)}`),
};
