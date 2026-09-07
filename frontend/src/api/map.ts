const configuredApiUrl =
  (import.meta.env.VITE_API_URL as string | undefined)?.trim();

export const API_URL =
  (configuredApiUrl || "http://localhost:8000").replace(/\/+$/, "");

export const QGIS_WMS_PROXY_URL =
  `${API_URL}/api/gis/qgis/wms`;

export interface MapProperty {
  key: string;
  label: string;
  value: unknown;
}

export interface MapFeature {
  id: string;
  iri?: string;
  label: string;
  type: string;
  category:
    | "hpp"
    | "station"
    | "reservoir"
    | "river"
    | "lake"
    | "other";
  category_label: string;
  lat: number;
  lon: number;
  source: string;
  source_kind: "dwh" | "graphdb";
  dataset: string;
  dataset_label: string;
  properties: MapProperty[];
}

export interface QgisPublishedLayer {
  name: string;
  title: string;
}

export interface QgisStatus {
  ok: boolean;
  available: boolean;
  service?: string;
  wms_version?: string;
  layers: QgisPublishedLayer[];
  error?: string | null;
}

async function request<T>(path: string): Promise<T> {
  const token = localStorage.getItem("access_token");

  const response = await fetch(`${API_URL}${path}`, {
    headers: {
      ...(token
        ? { Authorization: `Bearer ${token}` }
        : {}),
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

export const mapApi = {
  features: (limit = 7000) =>
    request<any>(
      `/api/analytics/map/features?limit=${limit}`
    ),

  graphEntity: (iri: string) =>
    request<any>(
      `/api/analytics/graph/entity?iri=${encodeURIComponent(iri)}`
    ),

  qgisStatus: () =>
    request<QgisStatus>("/api/gis/qgis/status"),
};
