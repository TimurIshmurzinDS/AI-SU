export interface AgentGeoJsonOverlay {
  title: string;
  createdAt: string;
  geojson: GeoJSON.FeatureCollection;
}

const STORAGE_KEY = "ai_su_agent_geojson_overlay_v1";

function isFeatureCollection(value: unknown): value is GeoJSON.FeatureCollection {
  if (!value || typeof value !== "object") return false;
  const v = value as Record<string, unknown>;
  return (
    v.type === "FeatureCollection"
    && Array.isArray(v.features)
    && v.features.length > 0
  );
}

/**
 * Recursively scan an agent report's content_json / tool envelopes for a
 * GeoJSON FeatureCollection (e.g. produced by spatial_site_query).
 */
export function extractAgentGeoJson(
  value: unknown,
  depth = 0,
): GeoJSON.FeatureCollection | null {
  if (!value || typeof value !== "object" || depth > 8) return null;
  if (isFeatureCollection(value)) return value;

  if (Array.isArray(value)) {
    for (const item of value) {
      const found = extractAgentGeoJson(item, depth + 1);
      if (found) return found;
    }
    return null;
  }

  const record = value as Record<string, unknown>;
  if ("geojson" in record && isFeatureCollection(record.geojson)) {
    return record.geojson;
  }
  for (const child of Object.values(record)) {
    const found = extractAgentGeoJson(child, depth + 1);
    if (found) return found;
  }
  return null;
}

export function saveAgentGeoJsonOverlay(overlay: AgentGeoJsonOverlay): void {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(overlay));
  } catch {
    // Ignore storage quota errors in private browsing modes.
  }
}

export function readAgentGeoJsonOverlay(): AgentGeoJsonOverlay | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<AgentGeoJsonOverlay>;
    if (!parsed || !isFeatureCollection(parsed.geojson)) return null;
    return {
      title: typeof parsed.title === "string" && parsed.title.trim() ? parsed.title : "Слой запроса агента",
      createdAt: typeof parsed.createdAt === "string" ? parsed.createdAt : new Date().toISOString(),
      geojson: parsed.geojson,
    };
  } catch {
    return null;
  }
}

export function clearAgentGeoJsonOverlay(): void {
  try {
    window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}
