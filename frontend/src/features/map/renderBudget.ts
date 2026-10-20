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

export interface ClusterDisplayItem {
  kind: "cluster";
  id: string;
  category: MapFeature["category"];
  lat: number;
  lon: number;
  count: number;
  featureIds: string[];
}

export type DisplayItem = FeatureDisplayItem | ClusterDisplayItem;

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

function gridSize(zoom: number) {
  if (zoom <= 4) return 4;
  if (zoom <= 5) return 2.4;
  if (zoom <= 6) return 1.3;
  return 0;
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
  const remaining = selected
    ? candidates.filter((feature) => feature.id !== selected.id)
    : candidates;
  const cellSize = gridSize(zoom);
  if (!cellSize) {
    const limited = selectRenderableFeatures(remaining, categories, bounds, options);
    return [...limited.map(featureItem), ...(selected ? [featureItem(selected)] : [])];
  }

  const cells = new Map<string, MapFeature[]>();
  for (const feature of remaining) {
    const x = Math.floor((feature.lon - bounds[0]) / cellSize);
    const y = Math.floor((feature.lat - bounds[1]) / cellSize);
    const key = `${feature.category}:${x}:${y}`;
    const values = cells.get(key) ?? [];
    values.push(feature);
    cells.set(key, values);
  }

  const result: DisplayItem[] = [];
  for (const [key, values] of cells) {
    if (values.length === 1) {
      result.push(featureItem(values[0]));
      continue;
    }
    result.push({
      kind: "cluster",
      id: `cluster:${key}`,
      category: values[0].category,
      lat: values.reduce((sum, feature) => sum + feature.lat, 0) / values.length,
      lon: values.reduce((sum, feature) => sum + feature.lon, 0) / values.length,
      count: values.length,
      featureIds: values.map(({ id }) => id),
    });
  }
  if (selected) result.push(featureItem(selected));
  return result;
}
