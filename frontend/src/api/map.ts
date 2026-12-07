import { cachedRequest } from "../utils/clientCache";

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
  source_kind: "dwh" | "graphdb" | "spatial_registry" | "publication";
  dataset: string;
  publication_dataset?: string | null;
  dataset_label: string;
  properties: MapProperty[];
}

export interface HydroMapLayer {
  id: string;
  title: string;
  geometry_types: string[];
  geometry_semantics: string;
  selectable: boolean;
  min_zoom: number;
}

export interface HydroMapCatalog {
  country_code: "KZ";
  bounds: [number, number, number, number];
  max_feature_limit: number;
  total_features: number;
  feature_counts: Record<string, number>;
  basin_counts: Record<string, number>;
  layers: HydroMapLayer[];
}

export interface HydroReferenceProperties {
  reference_feature_id: string;
  source_feature_id: string;
  feature_type: "river_reach" | "lake_polygon" | "reservoir_polygon" | "catchment";
  feature_name: string | null;
  name_status?: "SOURCE_NAMED" | "SOURCE_LINKED" | "UNRESOLVED" | string;
  name_evidence?: string | null;
  name_source_feature_id?: string | null;
  name_source_url?: string | null;
  basin_ids: string[];
  canonical_entity_ids: string[];
  identity_status: "RESOLVED" | "UNRESOLVED" | string;
  geometry_semantics: "REFERENCE_FEATURE";
  source_asset_id: string;
  source_checksum: string;
  source_version: string;
  hydrology: {
    discharge_m3_s?: number;
    reach_length_km?: number;
    upstream_area_km2?: number;
    local_catchment_area_km2?: number;
    strahler_order?: number;
    flow_order?: number;
    downstream_source_feature_id?: string | number;
    surface_area_km2?: number;
    volume_million_m3?: number;
    average_depth_m?: number;
    average_discharge_m3_s?: number;
    elevation_m?: number;
    lake_type_code?: number;
  };
}

export interface HydroMapFeatureCollection
  extends GeoJSON.FeatureCollection<GeoJSON.Geometry, HydroReferenceProperties> {
  count: number;
  matched_count: number;
  truncated: boolean;
  metadata: {
    query: {
      bbox: [number, number, number, number];
      zoom: number;
      categories: string[];
      basin_id: string | null;
      region_id: string | null;
      limit: number;
    };
    geometry_semantics: "INDIVIDUAL_REFERENCE_FEATURES";
    source_geometry_unchanged: true;
    selection_strategy: "BASIN_BALANCED_HYDROLOGIC_IMPORTANCE" | "HYDROLOGIC_IMPORTANCE" | "VIEWPORT_STABLE_ID";
    renderable_candidate_count: number;
    scope_counts?: Partial<Record<HydroReferenceProperties["feature_type"], number>>;
    matched_counts?: Partial<Record<HydroReferenceProperties["feature_type"], number>>;
    rendered_counts?: Partial<Record<HydroReferenceProperties["feature_type"], number>>;
    unassigned_count?: number;
  };
}

export interface HydroSearchFeatureCollection
  extends GeoJSON.FeatureCollection<GeoJSON.Geometry, HydroReferenceProperties> {
  count: number;
  total: number;
  offset: number;
  limit: number;
  has_more: boolean;
  metadata: {
    query: string;
    categories: string[];
    basin_id: string | null;
    index_scope: "FULL_NATIONAL_REFERENCE_HYDROGRAPHY";
    stable_sort: "REFERENCE_FEATURE_ID_ASC";
  };
}

export interface RiverAtPointResponse {
  status: "OK" | "PARTIAL" | "NOT_FOUND";
  reference_feature_id: string | null;
  source_feature_id?: string;
  feature_name?: string | null;
  basin_ids?: string[];
  canonical_entity_id: string | null;
  canonical_entity_candidates?: string[];
  distance_m: number | null;
  blockers: string[];
  max_distance_m?: number;
  tie_break?: {
    rule: "DISTANCE_THEN_STABLE_REFERENCE_ID";
    distance_precision_m: number;
    candidate_count: number;
  };
  hydrology?: HydroReferenceProperties["hydrology"];
  reference_identity?: {
    display_name: string;
    name_status: string;
    name_evidence?: string | null;
    source_name: string;
    source_feature_id: string;
  };
  nearby_monitoring_stations?: Array<{
    entity_id?: string | null;
    name?: string | null;
    lat: number;
    lon: number;
    basin_id?: string | null;
    distance_to_reach_m: number;
    relation: "NEAREST_MONITORING_STATION_CANDIDATE";
    evidence_type: "SPATIAL_PROXIMITY_SAME_BASIN";
    identity_confirmed: false;
    observation_date?: string | null;
    water_level_cm?: number | null;
    discharge_m3_s?: number | null;
    water_temperature_c?: number | null;
    water_state_code?: number | null;
    dangerous_level_cm?: number | null;
    adverse_level_cm?: number | null;
    source_name?: string | null;
  }>;
}

export interface HydroEntityResponse<T> {
  status: "OK" | "PARTIAL" | "DEGRADED" | "NOT_FOUND";
  entity_id: string;
  blockers: string[];
  profile?: T | null;
  relations?: T[];
  observations?: T[];
  metadata?: Record<string, unknown>;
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

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    credentials: "include",
    signal,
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

async function boundaryPublication<T>(apiPath: string, staticPath: string): Promise<T> {
  try {
    const publication = await request<T>(apiPath);
    const candidate = publication as { type?: unknown; features?: unknown };
    if (candidate?.type !== "FeatureCollection" || !Array.isArray(candidate.features)) {
      throw new Error("Boundary API returned an invalid publication");
    }
    return publication;
  } catch (apiError) {
    const response = await fetch(staticPath, { credentials: "same-origin" });
    if (response.ok) {
      const publication = await response.json() as T;
      const candidate = publication as { type?: unknown; features?: unknown };
      if (candidate?.type === "FeatureCollection" && Array.isArray(candidate.features)) {
        return publication;
      }
    }
    throw apiError;
  }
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

export interface SatelliteProductCatalog {
  schema_version: number;
  title: string;
  items: import("../features/map/satelliteProducts").SatelliteProduct[];
  total: number;
  read_only: boolean;
  layer_availability?: import("../features/map/satelliteProducts").SatelliteLayerAvailability[];
}

export interface SatelliteComparison {
  product_id: string;
  evidence_state: string;
  sample_size: number;
  summary?: string;
  association: { pearson: number; spearman: number } | null;
  exclusions: { product_id: string; reason: string }[];
  caveat?: string;
}

export type { ForecastCapabilities, LayerDefinition, MapSelection } from "../features/map/types";

export const mapApi = {
  basinCatchments: (offset: number) => request<import("../features/map/catchments").CatchmentPage>(
    `/api/analytics/assessment/basin-reference?feature_type=subbasin_l7&limit=100&offset=${offset}`),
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
  satelliteProducts: (entityId?: string, start?: string, end?: string) => {
    const params = new URLSearchParams();
    if (entityId) params.set("entity_id", entityId);
    if (start) params.set("start", start);
    if (end) params.set("end", end);
    const suffix = params.size ? `?${params.toString()}` : "";
    return request<SatelliteProductCatalog>(`/api/eo/products${suffix}`);
  },
  satelliteComparison: (productId: string) => request<SatelliteComparison>(
    `/api/eo/products/${encodeURIComponent(productId)}/comparison`
  ),
  activeFireObservations: () => request<GeoJSON.FeatureCollection>(
    "/api/eo/observations/active-fires"
  ),
  forecastCapabilities: (signal?: AbortSignal) => request<import("../features/map/types").ForecastCapabilities>(
    "/api/weather/capabilities",
    signal,
  ),
  forecastTileUrl: (runId: string, variableId: string, validTime: string) =>
    `${API_URL}/api/weather/tiles/${encodeURIComponent(runId)}/${encodeURIComponent(variableId)}/${encodeURIComponent(validTime)}/{z}/{x}/{y}.png?style=20261021-wind-field-v2`,
  forecastVectors: (runId: string, variableId: string, validTime: string,
    bbox: [number, number, number, number], density = 30, signal?: AbortSignal) => request<Record<string, unknown>>(
      `/api/weather/vectors/${encodeURIComponent(runId)}/${encodeURIComponent(variableId)}/${encodeURIComponent(validTime)}?bbox=${bbox.join(",")}&density=${density}`,
      signal,
    ),
  weatherMlSummary: (_signal?: AbortSignal) =>
    cachedRequest("map:weatherMlSummary", 120_000, () =>
      request<Record<string, unknown>>("/api/weather/ml/summary"),
    ),
  weatherMlStationInsight: (stationId: string, _signal?: AbortSignal) =>
    cachedRequest(`map:weatherMlInsight:${stationId}`, 120_000, () =>
      request<Record<string, any>>(`/api/weather/ml/station-insight/${encodeURIComponent(stationId)}`),
    ),
  weatherMlStations: (
    params: { region?: string; macro_region?: string; basin_only?: boolean; q?: string; limit?: number } = {},
    _signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params.region) qs.set("region", params.region);
    if (params.macro_region) qs.set("macro_region", params.macro_region);
    if (params.basin_only) qs.set("basin_only", "true");
    if (params.q) qs.set("q", params.q);
    if (params.limit) qs.set("limit", String(params.limit));
    const suffix = qs.size ? `?${qs.toString()}` : "";
    return cachedRequest(`map:weatherMlStations:${suffix}`, 120_000, () =>
      request<{ total: number; items: Array<Record<string, unknown>> }>(
        `/api/weather/ml/stations${suffix}`,
      ),
    );
  },
  weatherMlStationForecast: (stationId: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/api/weather/ml/forecast/${encodeURIComponent(stationId)}`, signal),
  weatherMlPointForecast: (lat: number, lon: number, _signal?: AbortSignal) =>
    cachedRequest(`map:weatherMlPoint:${lat.toFixed(3)},${lon.toFixed(3)}`, 120_000, () =>
      request<Record<string, unknown>>(
        `/api/weather/ml/point?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`,
      ),
    ),
  weatherMlAlerts: (
    params: { min_prob?: number; hazard?: string; region?: string; limit?: number } = {},
    _signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams();
    if (params.min_prob !== undefined) qs.set("min_prob", String(params.min_prob));
    if (params.hazard) qs.set("hazard", params.hazard);
    if (params.region) qs.set("region", params.region);
    if (params.limit) qs.set("limit", String(params.limit));
    const suffix = qs.size ? `?${qs.toString()}` : "";
    return cachedRequest(`map:weatherMlAlerts:${suffix}`, 90_000, () =>
      request<{ total: number; items: Array<Record<string, unknown>> }>(
        `/api/weather/ml/alerts${suffix}`,
      ),
    );
  },
  eoPlan: (entity_iri: string, period: string) =>
    post<any>("/api/eo/plan", eoPlanPayload(entity_iri, period)),
  features: (limit = 7000, _signal?: AbortSignal) =>
    cachedRequest(`map:features:${limit}`, 180_000, () =>
      request<any>(`/api/analytics/map/features?limit=${limit}`),
    ),
  referenceHydrography: () =>
    request<any>("/api/analytics/map/reference-hydrography"),
  hydroCatalog: () =>
    cachedRequest("map:hydroCatalog", 180_000, () =>
      request<{ ok: true; data: HydroMapCatalog }>("/api/analytics/map/catalog"),
    ),
  hydroFeatures: (query: {
    bbox: [number, number, number, number];
    zoom: number;
    categories?: string[];
    basinId?: string;
    regionId?: string;
    limit?: number;
  }, signal?: AbortSignal) => {
    const params = new URLSearchParams({
      bbox: query.bbox.join(","),
      zoom: String(query.zoom),
      limit: String(query.limit ?? 2000),
    });
    if (query.categories?.length) params.set("categories", query.categories.join(","));
    if (query.basinId) params.set("basin_id", query.basinId);
    if (query.regionId) params.set("region_id", query.regionId);
    return request<{ ok: true; data: HydroMapFeatureCollection }>(
      `/api/analytics/map/features/v2?${params.toString()}`,
      signal,
    );
  },
  hydroSearch: (query: {
    q?: string;
    categories?: string[];
    basinId?: string;
    offset?: number;
    limit?: number;
  }, signal?: AbortSignal) => {
    const params = new URLSearchParams({
      q: query.q ?? "",
      offset: String(query.offset ?? 0),
      limit: String(query.limit ?? 80),
    });
    if (query.categories?.length) params.set("categories", query.categories.join(","));
    if (query.basinId) params.set("basin_id", query.basinId);
    return request<{ ok: true; data: HydroSearchFeatureCollection }>(
      `/api/analytics/map/hydro-search?${params.toString()}`,
      signal,
    );
  },
  objectRelations: (identity: {entity_id?: string; reference_feature_id?: string}, signal?: AbortSignal) => {
    const params = new URLSearchParams({radius_m:'1500', limit:'20'});
    if (identity.entity_id) params.set('entity_id', identity.entity_id);
    if (identity.reference_feature_id) params.set('reference_feature_id', identity.reference_feature_id);
    return request<{ok:true; data: import('../features/map/objectRelations').ObjectRelationsResponse}>(
      `/api/analytics/map/object-relations?${params}`, signal);
  },
  riverAtPoint: (lat: number, lon: number, maxDistanceM = 1500, referenceFeatureId?: string) =>
    request<{ ok: true; data: RiverAtPointResponse }>(
      `/api/analytics/map/river-at-point?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}&max_distance_m=${encodeURIComponent(maxDistanceM)}${referenceFeatureId ? `&reference_feature_id=${encodeURIComponent(referenceFeatureId)}` : ""}`
    ),
  hydroEntityProfile: <T = Record<string, unknown>>(entityId: string) =>
    request<{ ok: true; data: HydroEntityResponse<T> }>(
      `/api/analytics/hydro/entities/${encodeURIComponent(entityId)}/profile`
    ),
  hydroEntityNetwork: <T = Record<string, unknown>>(entityId: string) =>
    request<{ ok: true; data: HydroEntityResponse<T> }>(
      `/api/analytics/hydro/entities/${encodeURIComponent(entityId)}/network`
    ),
  hydroEntityObservations: <T = Record<string, unknown>>(
    entityId: string,
    filters: { parameter?: string; start?: string; end?: string } = {}
  ) => {
    const params = new URLSearchParams();
    if (filters.parameter) params.set("parameter", filters.parameter);
    if (filters.start) params.set("start", filters.start);
    if (filters.end) params.set("end", filters.end);
    const suffix = params.size ? `?${params.toString()}` : "";
    return request<{ ok: true; data: HydroEntityResponse<T> }>(
      `/api/analytics/hydro/entities/${encodeURIComponent(entityId)}/observations${suffix}`
    );
  },

  graphEntity: (iri: string) =>
    request<any>(
      `/api/analytics/graph/entity?iri=${encodeURIComponent(iri)}`
    ),

  qgisStatus: () =>
    request<QgisStatus>("/api/gis/qgis/status"),
  basinBoundaries: () =>
    boundaryPublication<GeoJSON.FeatureCollection<GeoJSON.Polygon | GeoJSON.MultiPolygon, {
      basin_id: string; name: string; aliases?: string[]; source_locator?: string;
    }>>("/api/gis/qgis/basins", "/data/kazakhstan-basin-boundaries.geojson"),
  regionBoundaries: () =>
    boundaryPublication<GeoJSON.FeatureCollection>(
      "/api/gis/qgis/regions",
      "/data/kazakhstan-administrative-regions.geojson",
    ),
  kazakhstanBoundary: () =>
    request<GeoJSON.FeatureCollection>("/api/gis/qgis/kazakhstan-boundary"),
  basinBoundary: () =>
    request<GeoJSON.FeatureCollection>("/api/gis/qgis/basin-boundary"),
};
