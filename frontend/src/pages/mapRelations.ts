import type { MapNetworkLink } from "../api/map";


export function relationTouchesEntity(
  link: MapNetworkLink,
  entityIri: string | null | undefined,
) {
  return Boolean(entityIri && (
    link.source_iri === entityIri || link.target_iri === entityIri
  ));
}


export function relationBearingDegrees(
  sourceLat: number,
  sourceLon: number,
  targetLat: number,
  targetLon: number,
) {
  const toRadians = (value: number) => value * Math.PI / 180;
  const sourcePhi = toRadians(sourceLat);
  const targetPhi = toRadians(targetLat);
  const deltaLambda = toRadians(targetLon - sourceLon);
  const y = Math.sin(deltaLambda) * Math.cos(targetPhi);
  const x = Math.cos(sourcePhi) * Math.sin(targetPhi)
    - Math.sin(sourcePhi) * Math.cos(targetPhi) * Math.cos(deltaLambda);
  return Math.round((Math.atan2(y, x) * 180 / Math.PI + 360) % 360);
}


/** CSS arrow artwork points east before rotation; compass bearings point north at 0°. */
export function relationArrowRotationDegrees(
  sourceLat: number,
  sourceLon: number,
  targetLat: number,
  targetLon: number,
) {
  return (relationBearingDegrees(sourceLat, sourceLon, targetLat, targetLon) + 270) % 360;
}


export function filterRenderedRelations(
  links: MapNetworkLink[],
  enabled: boolean,
  activeTypes: ReadonlySet<string>,
) {
  if (!enabled) return [];
  return links.filter((link) =>
    Boolean(link.geometry)
    && link.map_status !== "RELATION_EXISTS_SPATIAL_RENDER_BLOCKED"
    && activeTypes.has(link.relation_type)
  );
}
