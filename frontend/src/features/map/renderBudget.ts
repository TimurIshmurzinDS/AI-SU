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

function isPhysicalShape(feature: MapFeature) {
  return feature.geometry_role === "PHYSICAL_GEOMETRY" && !!feature.geometry
    && ["LineString", "MultiLineString", "Polygon", "MultiPolygon"].includes(feature.geometry.type);
}

const geometryBounds = new WeakMap<GeoJSON.Geometry, ViewportBounds>();

function shapeIntersectsViewport(feature: MapFeature, bounds: ViewportBounds) {
  const geometry = feature.geometry!;
  let extent = geometryBounds.get(geometry);
  if (!extent) {
    extent = [Infinity, Infinity, -Infinity, -Infinity];
    const visit = (coordinates: unknown): void => {
      if (!Array.isArray(coordinates)) return;
      if (typeof coordinates[0] === "number" && typeof coordinates[1] === "number") {
        extent![0] = Math.min(extent![0], coordinates[0]);
        extent![1] = Math.min(extent![1], coordinates[1]);
        extent![2] = Math.max(extent![2], coordinates[0]);
        extent![3] = Math.max(extent![3], coordinates[1]);
      } else coordinates.forEach(visit);
    };
    if ("coordinates" in geometry) visit(geometry.coordinates);
    geometryBounds.set(geometry, extent);
  }
  // Conservative rendering filter only. Leaflet performs exact geometry hits;
  // an envelope overlap never establishes object identity or a basin relation.
  return extent[0] <= bounds[2] && extent[2] >= bounds[0]
    && extent[1] <= bounds[3] && extent[3] >= bounds[1];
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
  const shapes = features.filter(feature => categories.has(feature.category)
    && isPhysicalShape(feature) && shapeIntersectsViewport(feature, bounds));
  const candidates = features.filter(
    (feature) => categories.has(feature.category) && !isPhysicalShape(feature) && inside(feature, bounds),
  );
  if (candidates.length <= maxPoints) return [...shapes, ...candidates];

  const stride = candidates.length / maxPoints;
  const sampled: MapFeature[] = [];
  for (let index = 0; index < maxPoints; index += 1) {
    sampled.push(candidates[Math.floor(index * stride)]);
  }

  if (options.selectedId && !sampled.some(({ id }) => id === options.selectedId)) {
    const selected = candidates.find(({ id }) => id === options.selectedId);
    if (selected) sampled[sampled.length - 1] = selected;
  }
  return [...shapes, ...sampled];
}

export function shouldRenderPointSymbol(feature: MapFeature, zoom: number): boolean {
  const geometryType = feature.geometry?.type ?? feature.geometry_type ?? "Point";
  if (
    feature.geometry_role === "PHYSICAL_GEOMETRY"
    && ["LineString", "MultiLineString", "Polygon", "MultiPolygon"].includes(geometryType)
  ) return false;
  if (["river", "lake", "reservoir"].includes(feature.category)) return false;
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
