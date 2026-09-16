import type { EOProviderStatus, MapFeature } from "../api/map";

export type EOSelectionState =
  | "NO_ENTITY_SELECTED"
  | "UNSUPPORTED_ENTITY_TYPE"
  | "CANONICAL_RESERVOIR_REQUIRED"
  | "CANONICAL_ENTITY_NOT_FOUND"
  | "MISSING_GEOMETRY"
  | "MISSING_ANALYSIS_ZONE"
  | "AOI_AREA_LIMIT"
  | "AOI_RASTER_WINDOW_LIMIT"
  | "AOI_NOT_CHECKED"
  | "AOI_READY"
  | "GRAPH_UNAVAILABLE";

export type EOExecutionState = "RASTER_ACCESS_NOT_READY" | "EXECUTABLE" | null;

export interface EOPlanSummary {
  state: string;
  reason?: string | null;
  aoi?: {
    geometry_id?: string;
    geometry_type?: string;
    aoi_role?: "PHYSICAL_GEOMETRY" | "EO_ANALYSIS_ZONE";
    area_km2?: number;
    limitations?: string[];
  } | null;
}

export interface SelectedGraphEntity {
  iri?: string;
  type?: string;
  properties?: Array<{ predicate?: string; value?: unknown }>;
}

const CANONICAL_IRI = /^https:\/\/aiforenergy\.kz\/id\/entity\/([A-Za-z0-9_-]+)$/;

export function canonicalEntityId(iri?: string): string | null {
  return CANONICAL_IRI.exec(iri ?? "")?.[1] ?? null;
}

export function isWaterBodySelection(
  feature: MapFeature | null,
  detail: SelectedGraphEntity | null,
): boolean {
  if (!feature) return false;
  if (detail && feature.iri && detail.iri === feature.iri) {
    const asserted = (detail.properties ?? [])
      .filter((item) => item.predicate?.endsWith("#type"))
      .map((item) => String(item.value ?? "").split(/[/#]/).at(-1)?.toLowerCase());
    if (asserted.length) return asserted.some((type) => ["reservoir", "lake", "river"].includes(type ?? ""));
  }
  return ["reservoir", "lake", "river"].includes(feature.type.trim().toLowerCase());
}

export const isReservoirSelection = isWaterBodySelection;

export function selectionState(
  feature: MapFeature | null,
  detail: SelectedGraphEntity | null,
  plan: EOPlanSummary | null,
): EOSelectionState {
  if (!feature) return "NO_ENTITY_SELECTED";
  if (plan?.reason === "CANONICAL_RESERVOIR_REQUIRED"
      || plan?.reason === "CANONICAL_WATER_ENTITY_REQUIRED"
      || plan?.reason === "INVALID_CANONICAL_ENTITY") return "CANONICAL_RESERVOIR_REQUIRED";
  if (plan?.reason === "CANONICAL_ENTITY_NOT_FOUND") return "CANONICAL_ENTITY_NOT_FOUND";
  if (plan?.reason === "MISSING_GEOMETRY") return "MISSING_GEOMETRY";
  if (plan?.reason === "MISSING_ANALYSIS_ZONE") return "MISSING_ANALYSIS_ZONE";
  if (plan?.reason === "AOI_AREA_LIMIT") return "AOI_AREA_LIMIT";
  if (plan?.reason === "AOI_RASTER_WINDOW_LIMIT") return "AOI_RASTER_WINDOW_LIMIT";
  if (plan?.reason === "GRAPH_UNAVAILABLE") return "GRAPH_UNAVAILABLE";
  if (!isWaterBodySelection(feature, detail)) return "UNSUPPORTED_ENTITY_TYPE";
  if (!canonicalEntityId(feature.iri)) return "CANONICAL_RESERVOIR_REQUIRED";
  return plan?.aoi ? "AOI_READY" : "AOI_NOT_CHECKED";
}

export function executionState(
  selection: EOSelectionState,
  plan: EOPlanSummary | null,
  provider: EOProviderStatus | null,
): EOExecutionState {
  if (selection !== "AOI_READY") return null;
  return plan?.state === "READY" && provider?.asset_access_ready
    ? "EXECUTABLE" : "RASTER_ACCESS_NOT_READY";
}

export function blockerCode(
  selection: EOSelectionState,
  execution: EOExecutionState,
  plan: EOPlanSummary | null,
): string | null {
  if (plan?.reason) return plan.reason;
  if (selection === "AOI_READY") {
    return execution === "RASTER_ACCESS_NOT_READY" ? execution : null;
  }
  return selection === "AOI_NOT_CHECKED" ? "NOT_CHECKED" : selection;
}
