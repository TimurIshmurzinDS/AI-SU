export type LayerGroup = "boundaries" | "water" | "infrastructure" | "satellite" | "forecast" | "context";
export type LayerKind = "vector" | "raster" | "tile" | "symbols";

export interface LayerDefinition {
  id: string;
  title: string;
  group: LayerGroup;
  kind: LayerKind;
  available: boolean;
  unavailableReason?: string;
  defaultEnabled?: boolean;
  defaultOpacity?: number;
  exclusiveGroup?: string;
  timeAware?: boolean;
  units?: string;
}

export interface LayerState {
  enabled: boolean;
  desiredEnabled: boolean;
  opacity: number;
}

export interface ForecastFreshness {
  age_hours: number;
  stale: boolean;
  discovered_at: string;
}

export interface ForecastRunCapability {
  run_id: string;
  run_time: string;
  status: "discovered" | "partial" | "complete" | "failed" | "retired" | string;
  available_from: string;
  available_to: string;
  lead_hours: number[];
  valid_times: string[];
  variable_valid_times?: Record<string, string[]>;
  variables: string[];
  gaps: number[];
  artifact_count: number;
  unavailable_reasons: string[];
  freshness: ForecastFreshness;
}

export interface ForecastModelCapability {
  model_id: string;
  label: string;
  provider: string;
  spatial_resolution_degrees?: number;
  configured_max_lead_hours?: number;
  registered_variables?: string[];
  unavailable_reasons?: string[];
  runs: ForecastRunCapability[];
}

export interface ForecastCapabilities {
  schema_version: number;
  generated_at: string;
  models: ForecastModelCapability[];
  timeline_contract: "EXACT_DISCOVERED_VALID_TIMES" | string;
}

export interface MapSelection {
  kind: "feature" | "river" | "relation";
  id: string;
  canonicalEntityId?: string | null;
  label?: string | null;
  lat?: number;
  lon?: number;
}

export interface MapWorkbenchState {
  catalogue: LayerDefinition[];
  layers: Record<string, LayerState>;
  capabilities: ForecastCapabilities | null;
  forecast: {
    selectedModelId: string | null;
    selectedRunId: string | null;
    selectedVariableId: string | null;
    requestedTime: string | null;
  };
  selection: MapSelection | null;
  reducedMotion: boolean;
  timelinePlaying: boolean;
}

export type MapWorkbenchAction =
  | { type: "CATALOGUE_REFRESH"; layers: LayerDefinition[] }
  | { type: "CAPABILITIES_REFRESH"; capabilities: ForecastCapabilities }
  | { type: "TOGGLE_LAYER"; layerId: string; enabled: boolean }
  | { type: "SET_OPACITY"; layerId: string; opacity: number }
  | { type: "SET_MODEL"; modelId: string }
  | { type: "SET_RUN"; runId: string }
  | { type: "SET_VARIABLE"; variableId: string }
  | { type: "SET_TIME"; validTime: string }
  | { type: "SET_SELECTION"; selection: MapSelection | null }
  | { type: "SET_REDUCED_MOTION"; reduced: boolean }
  | { type: "SET_PLAYING"; playing: boolean };
