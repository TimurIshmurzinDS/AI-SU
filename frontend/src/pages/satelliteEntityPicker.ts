import type { MapFeature } from "../api/map";

const WATER_CATEGORIES = new Set<MapFeature["category"]>([
  "reservoir", "lake", "river", "river_point",
]);

export type SatelliteLanguage = "ru" | "kk" | "en";

const KIND_LABELS: Record<SatelliteLanguage, Partial<Record<MapFeature["category"], string>>> = {
  ru: {
    reservoir: "Водохранилище",
    lake: "Озеро",
    river: "Река",
    river_point: "Река",
  },
  kk: {
    reservoir: "Су қоймасы",
    lake: "Көл",
    river: "Өзен",
    river_point: "Өзен",
  },
  en: {
    reservoir: "Reservoir",
    lake: "Lake",
    river: "River",
    river_point: "River",
  },
};

const FALLBACK_KIND: Record<SatelliteLanguage, string> = {
  ru: "Водный объект",
  kk: "Су нысаны",
  en: "Water object",
};

export function satelliteEntityKind(feature: MapFeature, language: SatelliteLanguage = "ru") {
  return KIND_LABELS[language][feature.category] ?? FALLBACK_KIND[language];
}

export function findSatelliteEntities(
  features: MapFeature[],
  query: string,
  limit = 12,
) {
  const normalized = query.trim().toLocaleLowerCase("ru-RU");
  return features
    .filter((feature) => Boolean(feature.iri) && WATER_CATEGORIES.has(feature.category))
    .filter((feature) => {
      if (!normalized) return true;
      const searchable = [
        feature.label,
        ...(feature.aliases ?? []),
        satelliteEntityKind(feature, "ru"),
        satelliteEntityKind(feature, "kk"),
        satelliteEntityKind(feature, "en"),
        feature.dataset_label,
      ].join(" ").toLocaleLowerCase("ru-RU");
      return searchable.includes(normalized);
    })
    .sort((left, right) => left.label.localeCompare(right.label, "ru"))
    .slice(0, Math.max(1, limit));
}
