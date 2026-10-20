import type { MapFeature } from "../../api/map";

export type ViewportBounds = [west: number, south: number, east: number, north: number];

export interface RenderBudgetOptions {
  maxPoints?: number;
  selectedId?: string | null;
}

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
