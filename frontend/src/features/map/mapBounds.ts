import type L from "leaflet";

export const KAZAKHSTAN_BOUNDS: [[number, number], [number, number]] = [
  [40, 46],
  [56, 88],
];

export const WORLD_MAP_BOUNDS: [[number, number], [number, number]] = [
  [-85, -180],
  [85, 180],
];

export function pointInKazakhstanBounds(lat: number, lon: number) {
  return lat >= KAZAKHSTAN_BOUNDS[0][0] && lat <= KAZAKHSTAN_BOUNDS[1][0]
    && lon >= KAZAKHSTAN_BOUNDS[0][1] && lon <= KAZAKHSTAN_BOUNDS[1][1];
}

export function clampPointToKazakhstan(lat: number, lon: number): [number, number] {
  return [
    Math.max(KAZAKHSTAN_BOUNDS[0][0], Math.min(KAZAKHSTAN_BOUNDS[1][0], lat)),
    Math.max(KAZAKHSTAN_BOUNDS[0][1], Math.min(KAZAKHSTAN_BOUNDS[1][1], lon)),
  ];
}

export function clampViewToKazakhstan(map: L.Map) {
  map.setMaxBounds(KAZAKHSTAN_BOUNDS);
  map.options.maxBoundsViscosity = 1;
  const center = map.getCenter();
  if (!pointInKazakhstanBounds(center.lat, center.lng)) {
    map.panTo(clampPointToKazakhstan(center.lat, center.lng), { animate: false });
  }
}
