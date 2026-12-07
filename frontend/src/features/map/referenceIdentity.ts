import type { HydroReferenceProperties } from "../../api/map";

/** Reference geometry may open a dossier only through an asserted unique ID. */
export function resolvedReferenceEntityId(
  properties: Pick<HydroReferenceProperties, "identity_status" | "canonical_entity_ids">,
): string | null {
  const ids = properties.canonical_entity_ids;
  if (properties.identity_status !== "RESOLVED" || !Array.isArray(ids) || ids.length !== 1) return null;
  return /^[A-Za-z0-9_-]+$/.test(ids[0]) ? ids[0] : null;
}
