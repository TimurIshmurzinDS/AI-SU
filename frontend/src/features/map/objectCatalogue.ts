import type { MapFeature } from "../../api/map";


function values(feature: MapFeature, keys: ReadonlySet<string>) {
  return feature.properties
    .filter((property) => keys.has(property.key))
    .flatMap((property) => Array.isArray(property.value) ? property.value : [property.value])
    .flatMap((value) => String(value ?? "").split(","))
    .map((value) => value.trim().toUpperCase())
    .filter(Boolean);
}

function canonicalBasinId(value: string) {
  const normalized = value.replace(/[\s-]+/g, "_");
  if (normalized === "BALHASH_ALAKOL") return "BALKHASH_ALAKOL";
  return normalized;
}

export function featureBasinIds(feature: MapFeature) {
  return new Set(
    values(feature, new Set(["basin", "basin_id", "basin_ids", "basin_code"]))
      .map(canonicalBasinId),
  );
}

export function featureMatchesBasins(
  feature: MapFeature,
  selectedBasinIds: ReadonlySet<string>,
  totalBasinCount: number,
) {
  if (selectedBasinIds.size === 0) return false;
  if (selectedBasinIds.size >= totalBasinCount) return true;
  const basinIds = featureBasinIds(feature);
  return [...basinIds].some((basinId) => selectedBasinIds.has(basinId));
}

function searchableText(feature: MapFeature) {
  return [
    feature.label,
    feature.type,
    feature.category,
    feature.category_label,
    feature.dataset,
    feature.dataset_label,
    feature.canonical_entity_id,
    ...(feature.aliases ?? []),
    ...feature.properties.flatMap((property) => [
      property.key,
      property.label,
      property.value,
    ]),
  ].map((value) => String(value ?? "").toLocaleLowerCase("ru-RU")).join(" ");
}

export function applicationCatalogueResults(
  features: readonly MapFeature[],
  query: string,
  selectedBasinIds: ReadonlySet<string>,
  totalBasinCount: number,
  categories: ReadonlySet<string> = new Set(),
  limit = 80,
) {
  const normalized = query.trim().toLocaleLowerCase("ru-RU");
  return features
    .filter((feature) => featureMatchesBasins(feature, selectedBasinIds, totalBasinCount))
    .filter((feature) => categories.size === 0 || categories.has(feature.category))
    .filter((feature) => !normalized || searchableText(feature).includes(normalized))
    .sort((left, right) => left.label.localeCompare(right.label, "ru-RU"))
    .slice(0, limit);
}
