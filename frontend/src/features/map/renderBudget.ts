import type { MapFeature } from "../../api/map";

export type ViewportBounds = [west: number, south: number, east: number, north: number];

export interface RenderBudgetOptions {
  maxPoints?: number;
  selectedId?: string | null;
}

export interface FeatureDisplayItem {
  kind: "feature";
  feature: MapFeature;
  category: MapFeature["category"];
  lat: number;
  lon: number;
  count: 1;
}

export type DisplayItem = FeatureDisplayItem;

function inside(feature: MapFeature, bounds: ViewportBounds) {
  const [west, south, east, north] = bounds;
  return feature.lon >= west && feature.lon <= east && feature.lat >= south && feature.lat <= north;
}

/**
 * Keeps Leaflet interaction work bounded while retaining the complete source
 * catalogue for search, inspection, and exact river-at-point resolution.
 * Sampling is stable so layer toggles do not make symbols jump at random.
 */
export function selectRenderableFeatures(
  features: MapFeature[],
  categories: ReadonlySet<string>,
  bounds: ViewportBounds,
  options: RenderBudgetOptions = {},
) {
  const maxPoints = Math.max(1, options.maxPoints ?? 2_000);
  const candidates = features.filter(
    (feature) => categories.has(feature.category) && inside(feature, bounds),
  );
  if (candidates.length <= maxPoints) return candidates;

  const stride = candidates.length / maxPoints;
  const sampled: MapFeature[] = [];
  for (let index = 0; index < maxPoints; index += 1) {
    sampled.push(candidates[Math.floor(index * stride)]);
  }

  if (options.selectedId && !sampled.some(({ id }) => id === options.selectedId)) {
    const selected = candidates.find(({ id }) => id === options.selectedId);
    if (selected) sampled[sampled.length - 1] = selected;
  }
  return sampled;
}

export function shouldRenderPointSymbol(feature: MapFeature, zoom: number): boolean {
  const geometryType = feature.geometry?.type ?? feature.geometry_type ?? "Point";
  if (
    feature.geometry_role === "PHYSICAL_GEOMETRY"
    && ["LineString", "MultiLineString", "Polygon", "MultiPolygon"].includes(geometryType)
  ) return false;
  if (feature.category === "river") return false;
  if (feature.category === "river_point" && zoom < 8) return false;
  return true;
}

function featureItem(feature: MapFeature): FeatureDisplayItem {
  return {
    kind: "feature",
    feature,
    category: feature.category,
    lat: feature.lat,
    lon: feature.lon,
    count: 1,
  };
}

export function buildDisplayItems(
  features: MapFeature[],
  categories: ReadonlySet<string>,
  bounds: ViewportBounds,
  zoom: number,
  options: RenderBudgetOptions = {},
): DisplayItem[] {
  const candidates = features.filter(
    (feature) => categories.has(feature.category)
      && inside(feature, bounds)
      && shouldRenderPointSymbol(feature, zoom),
  );
  const selected = options.selectedId
    ? candidates.find((feature) => feature.id === options.selectedId)
    : undefined;
  if (zoom < 7) return selected ? [featureItem(selected)] : [];

  const remaining = selected
    ? candidates.filter((feature) => feature.id !== selected.id)
    : candidates;
  const limited = selectRenderableFeatures(remaining, categories, bounds, options);
  return [...limited.map(featureItem), ...(selected ? [featureItem(selected)] : [])];
}
