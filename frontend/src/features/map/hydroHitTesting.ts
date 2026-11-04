import type { HydroMapFeatureCollection } from "../../api/map";

type HydroFeature = HydroMapFeatureCollection["features"][number];
type Position = GeoJSON.Position;

function pointOnSegment(lon: number, lat: number, left: Position, right: Position) {
  const cross = (lon - Number(left[0])) * (Number(right[1]) - Number(left[1]))
    - (lat - Number(left[1])) * (Number(right[0]) - Number(left[0]));
  if (Math.abs(cross) > 1e-9) return false;
  return lon >= Math.min(Number(left[0]), Number(right[0])) - 1e-9
    && lon <= Math.max(Number(left[0]), Number(right[0])) + 1e-9
    && lat >= Math.min(Number(left[1]), Number(right[1])) - 1e-9
    && lat <= Math.max(Number(left[1]), Number(right[1])) + 1e-9;
}

function pointInRing(lon: number, lat: number, ring: Position[]) {
  let inside = false;
  for (let current = 0, previous = ring.length - 1; current < ring.length; previous = current, current += 1) {
    const a = ring[previous];
    const b = ring[current];
    if (pointOnSegment(lon, lat, a, b)) return true;
    const crosses = (Number(a[1]) > lat) !== (Number(b[1]) > lat)
      && lon < ((Number(b[0]) - Number(a[0])) * (lat - Number(a[1])))
        / (Number(b[1]) - Number(a[1])) + Number(a[0]);
    if (crosses) inside = !inside;
  }
  return inside;
}

function pointInPolygon(lon: number, lat: number, polygon: Position[][]) {
  if (!polygon.length || !pointInRing(lon, lat, polygon[0])) return false;
  return !polygon.slice(1).some((hole) => pointInRing(lon, lat, hole));
}

function ringArea(ring: Position[]) {
  let twiceArea = 0;
  for (let index = 0; index < ring.length; index += 1) {
    const current = ring[index];
    const next = ring[(index + 1) % ring.length];
    twiceArea += Number(current[0]) * Number(next[1]) - Number(next[0]) * Number(current[1]);
  }
  return Math.abs(twiceArea) / 2;
}

function containingArea(feature: HydroFeature, lat: number, lon: number) {
  if (feature.geometry.type === "Polygon") {
    const polygon = feature.geometry.coordinates;
    return pointInPolygon(lon, lat, polygon) ? ringArea(polygon[0]) : null;
  }
  if (feature.geometry.type === "MultiPolygon") {
    const matches = feature.geometry.coordinates
      .filter((polygon) => pointInPolygon(lon, lat, polygon))
      .map((polygon) => ringArea(polygon[0]));
    return matches.length ? Math.min(...matches) : null;
  }
  return null;
}

export function findReferenceWaterbodyAtPoint(
  features: HydroFeature[],
  lat: number,
  lon: number,
): HydroFeature | null {
  const matches = features.flatMap((feature) => {
    if (feature.properties.feature_type !== "lake_polygon"
      && feature.properties.feature_type !== "reservoir_polygon") return [];
    const area = containingArea(feature, lat, lon);
    return area === null ? [] : [{ feature, area }];
  });
  matches.sort((left, right) => left.area - right.area);
  return matches[0]?.feature ?? null;
}

export function findReferenceRiverAtPoint(
  features: HydroFeature[], lat: number, lon: number,
  project: (lat: number, lon: number) => { x: number; y: number }, tolerancePixels = 6,
): HydroFeature | null {
  const point = project(lat, lon);
  let closest: HydroFeature | null = null;
  let minimum = tolerancePixels * tolerancePixels;
  for (const feature of features) {
    if (feature.properties.feature_type !== "river_reach") continue;
    const lines = feature.geometry.type === "LineString" ? [feature.geometry.coordinates]
      : feature.geometry.type === "MultiLineString" ? feature.geometry.coordinates : [];
    for (const line of lines) {
      for (let index = 1; index < line.length; index += 1) {
        const a = project(Number(line[index - 1][1]), Number(line[index - 1][0]));
        const b = project(Number(line[index][1]), Number(line[index][0]));
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const lengthSquared = dx * dx + dy * dy;
        const t = lengthSquared ? Math.max(0, Math.min(1, ((point.x - a.x) * dx + (point.y - a.y) * dy) / lengthSquared)) : 0;
        const distance = (point.x - a.x - t * dx) ** 2 + (point.y - a.y - t * dy) ** 2;
        if (distance <= minimum) { minimum = distance; closest = feature; }
      }
    }
  }
  return closest;
}
