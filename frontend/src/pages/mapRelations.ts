import type { MapNetworkLink } from "../api/map";


export function relationTouchesEntity(
  link: MapNetworkLink,
  entityIri: string | null | undefined,
) {
  return Boolean(entityIri && (
    link.source_iri === entityIri || link.target_iri === entityIri
  ));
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
