const configuredApiUrl =
  (import.meta.env.VITE_API_URL as string | undefined)?.trim();

export const API_URL =
  (configuredApiUrl || "").replace(/\/+$/, "");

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
  canonical_entity_id?: string | null;
  geometry_type?: string;
  geometry_role?: string;
  geometry?: GeoJSON.Geometry;
  aliases?: string[];
  label: string;
  type: string;
  category:
    | "hpp"
    | "station"
    | "reservoir"
    | "river"
    | "river_point"
    | "lake"
    | "other";
  category_label: string;
  lat: number;
  lon: number;
  source: string;
  source_kind: "dwh" | "graphdb" | "spatial_registry";
  dataset: string;
  dataset_label: string;
  properties: MapProperty[];
}

export interface MapNetworkLink {
  id: string;
  source_iri: string;
  target_iri: string;
  source_label: string;
  target_label: string;
  predicate: "feeds" | "connectedTo" | string;
  source_lat: number;
  source_lon: number;
  target_lat: number;
  target_lon: number;
  relation_type:
    | "HPP_STATION"
    | "HPP_RIVER"
    | "HPP_RESERVOIR"
    | "STATION_RIVER"
    | "RIVER_TRIBUTARY"
    | "RIVER_FLOWS_INTO";
  evidence_type: "DIRECT" | "COMPUTED" | "INFERRED" | string;
  provenance: unknown;
  geometry?: GeoJSON.Geometry;
  geometry_semantics?: "SEMANTIC_RELATION" | string;
  rendering_mode?: string;
  not_physical_infrastructure?: boolean;
  shared_river?: string;
  shared_river_iri?: string;
  station_role?: string;
  available_parameters?: string[];
  temporal_start?: string | null;
  temporal_end?: string | null;
  map_status?: string;
  blocker?: string | null;
}

export type MapEvidenceRelation = Omit<
  MapNetworkLink,
  "source_lat" | "source_lon" | "target_lat" | "target_lon"
> & {
  source_lat: number | null;
  source_lon: number | null;
  target_lat: number | null;
  target_lon: number | null;
};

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
  const response = await fetch(`${API_URL}${path}`, {
    credentials: "include",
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

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (response.status === 401) {
    window.location.href = "/login";
    throw new Error("Session expired");
  }
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export function eoPlanPayload(entity_iri: string, period: string) {
  return { entity_iri, action: "SHOW_WATER_MASK" as const, periods: [period], threshold: 0 };
}

export interface EOArtifact {
  artifact_id: string;
  canonical_entity: string;
  source_scene_ids: string[];
  operation: string;
  created_at: string;
  crs: string;
  checksum_sha256: string;
  source_url?: string;
  processing_run_id?: string;
  method_version?: string;
  quality_status?: string;
  scientific_validation_status?: string;
  measurement_scope?: string;
  scientific_details?: {
    scene_id: string;
    acquisition_datetime: string;
    threshold: number;
    valid_pixel_ratio: number;
    excluded_pixel_ratio: number;
    cloud_or_shadow_ratio: number | null;
    spatial_resolution_m: number | null;
    surface_area_m2: number;
    surface_area_km2: number;
    reference_validation_status: string;
    validation_metrics: Record<string, number | null> | null;
    processing_backend: string;
  };
}

export interface EOEntityBundle {
  canonical_entity_id: string;
  canonical_entity_iri: string;
  entity: { entity_id: string; canonical_name: string; entity_type: string; status: string };
  coverage: {
    scene_count: number;
    processing_run_count: number;
    observation_count: number;
    artifact_count: number;
    latest_acquisition_datetime: string | null;
    metrics: string[];
  };
  artifacts: EOArtifact[];
  blockers: string[];
}

export interface EOComparison {
  comparison_id: string;
  observations: { scene: { datetime: string; scene_id: string }; area_m2: number; valid_pixel_ratio: number }[];
  comparison: { delta_area_m2: number; relative_change: number | null };
  cross_store?: { stations?: { association?: { sample_size: number; time_range: [string | null, string | null]; metrics: { pearson?: number; spearman?: number; matching_tolerance_hours?: number }; evidence_state: string } }[] } | null;
}

export interface EOProviderStatus {
  configured: boolean;
  enabled: boolean;
  state: "DISABLED" | "CONFIGURED" | "STAC_REACHABLE" | "ASSET_ACCESS_READY" | "ERROR";
  provider: string;
  credentials_configured: boolean;
  stac_reachable: boolean;
  asset_access_ready: boolean;
  raster_backend: string;
  asset_access_issue?: boolean;
  last_probe?: {
    checked_at: string;
    stage: string | null;
    error_code: string | null;
  } | null;
}

export const mapApi = {
  physicalGeometry: (entity_iri: string) => request<{spatial_id?: string; geometry_id?: string; geometry_role: string;
    geometry_type: string; geometry: GeoJSON.Geometry; validation_status: string; provenance?: string;
    source_asset_id?: string; source_dataset?: string; source_feature_id?: string}>(
    `/api/eo/geometry?entity_iri=${encodeURIComponent(entity_iri)}`),
  eoStatus: () => request<{ provider: EOProviderStatus; dynamic_qgis_publication: boolean }>("/api/eo/status"),
  eoArtifacts: () => request<{ artifacts: EOArtifact[] }>("/api/eo/artifacts"),
  eoEntity: (entityId: string) => request<EOEntityBundle>(
    `/api/eo/entities/${encodeURIComponent(entityId)}`
  ),
  eoComparisons: () => request<{ comparisons: EOComparison[] }>("/api/eo/comparisons"),
  eoArtifact: (id: string) => request<any>(`/api/eo/artifacts/${encodeURIComponent(id)}`),
  eoPlan: (entity_iri: string, period: string) =>
    post<any>("/api/eo/plan", eoPlanPayload(entity_iri, period)),
  features: (limit = 7000) =>
    request<any>(
      `/api/analytics/map/features?limit=${limit}`
    ),
  referenceHydrography: () =>
    request<any>("/api/analytics/map/reference-hydrography"),

  graphEntity: (iri: string) =>
    request<any>(
      `/api/analytics/graph/entity?iri=${encodeURIComponent(iri)}`
    ),

  qgisStatus: () =>
    request<QgisStatus>("/api/gis/qgis/status"),
  basinBoundary: () =>
    request<GeoJSON.FeatureCollection>("/api/gis/qgis/basin-boundary"),
};
