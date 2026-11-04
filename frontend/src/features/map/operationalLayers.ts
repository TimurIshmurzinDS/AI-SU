import type { MapFeature } from "../../api/map";

export type OperationalLayerId =
  | "reference_rivers"
  | "reference_waterbodies"
  | "hpp"
  | "gauges"
  | "other_structures"
  | "basins"
  | "basin_labels"
  | "regions"
  | "observations"
  | "satellite_products"
  | "relations";

export interface OperationalLayerEntry {
  id: OperationalLayerId;
  title: string;
  description: string;
  color: string;
  symbol: "line" | "area" | "label" | "dam" | "gauge" | "structure" | "raster" | "relation";
  count: number;
  available: boolean;
  enabled: boolean;
  desiredEnabled: boolean;
  blocker?: string;
}

export interface OperationalLayerGroup {
  id: "water" | "boundaries" | "observations" | "satellite" | "relations";
  title: string;
  layers: OperationalLayerEntry[];
}

export interface OperationalLayerInput {
  counts: Partial<Record<MapFeature["category"], number>>;
  referenceHydroCounts?: Partial<Record<"river_reach" | "lake_polygon" | "reservoir_polygon", number>>;
  enabled: ReadonlySet<string>;
  available: Partial<Record<OperationalLayerId, boolean>>;
  blockers?: Partial<Record<OperationalLayerId, string>>;
  relationCount: number;
  satelliteCount: number;
}

export type OperationalLayerLanguage = "ru" | "kk" | "en";

type LayerSeed = Pick<OperationalLayerEntry, "id" | "title" | "description" | "color" | "symbol">;

const seeds: Record<OperationalLayerGroup["id"], LayerSeed[]> = {
  water: [
    { id: "reference_rivers", title: "Реки и водотоки", description: "Национальная сеть HydroRIVERS", color: "#0284c7", symbol: "line" },
    { id: "reference_waterbodies", title: "Водохранилища и озёра", description: "Национальные полигоны HydroLAKES", color: "#0891b2", symbol: "area" },
    { id: "hpp", title: "Гидроэлектростанции", description: "ГЭС и подтверждённые связи с руслом", color: "#1d4ed8", symbol: "dam" },
    { id: "other_structures", title: "Плотинные гидроузлы", description: "Подтверждённые плотинные комплексы при ГЭС", color: "#475569", symbol: "structure" },
  ],
  boundaries: [
    { id: "basins", title: "Границы бассейнов", description: "Контуры 8 водохозяйственных бассейнов", color: "#06b6d4", symbol: "area" },
    { id: "basin_labels", title: "Названия бассейнов", description: "Центрированные подписи независимо от границ", color: "#0f766e", symbol: "label" },
    { id: "regions", title: "Области Казахстана", description: "Административные границы", color: "#64748b", symbol: "line" },
  ],
  observations: [
    { id: "gauges", title: "Гидропосты", description: "Станции с наблюдениями и качеством данных", color: "#16a34a", symbol: "gauge" },
    { id: "observations", title: "Доступные измерения", description: "Уровень, расход и состав воды", color: "#15803d", symbol: "raster" },
  ],
  satellite: [
    { id: "satellite_products", title: "Спутниковые продукты", description: "Водная поверхность, изменения и качество сцен", color: "#0e7490", symbol: "raster" },
  ],
  relations: [
    { id: "relations", title: "Связи и направление стока", description: "Река → водохранилище → ГЭС → нижний бьеф", color: "#d97706", symbol: "relation" },
  ],
};

const groupTitles: Record<OperationalLayerGroup["id"], string> = {
  water: "Водные ресурсы",
  boundaries: "Границы",
  observations: "Наблюдения",
  satellite: "Спутниковые данные",
  relations: "Гидрологические связи",
};

const localizedCatalogue: Record<Exclude<OperationalLayerLanguage, "ru">, {
  groups: Record<OperationalLayerGroup["id"], string>;
  layers: Record<OperationalLayerId, Pick<OperationalLayerEntry, "title" | "description">>;
  unavailable: string;
}> = {
  en: {
    groups: { water: "Water resources", boundaries: "Boundaries", observations: "Monitoring", satellite: "Satellite data", relations: "Hydrological links" },
    layers: {
      reference_rivers: { title: "Rivers and streams", description: "National HydroRIVERS network" },
      reference_waterbodies: { title: "Reservoirs and lakes", description: "National HydroLAKES polygons" },
      hpp: { title: "Hydropower plants", description: "HPPs and source-backed river links" },
      other_structures: { title: "Dam complexes", description: "Confirmed dam complexes associated with HPPs" },
      basins: { title: "Basin boundaries", description: "Boundaries of 8 water-management basins" },
      basin_labels: { title: "Basin names", description: "Centered labels controlled separately from boundaries" },
      regions: { title: "Regions of Kazakhstan", description: "Administrative boundaries" },
      gauges: { title: "Hydrological gauges", description: "Stations with observations and data-quality status" },
      observations: { title: "Available measurements", description: "Water level, discharge and water composition" },
      satellite_products: { title: "Satellite products", description: "Water extent, changes and scene quality" },
      relations: { title: "Flow links and direction", description: "River → reservoir → HPP → downstream reach" },
    },
    unavailable: "Layer is currently unavailable",
  },
  kk: {
    groups: { water: "Су ресурстары", boundaries: "Шекаралар", observations: "Бақылаулар", satellite: "Спутниктік деректер", relations: "Гидрологиялық байланыстар" },
    layers: {
      reference_rivers: { title: "Өзендер мен су ағындары", description: "Ұлттық HydroRIVERS желісі" },
      reference_waterbodies: { title: "Су қоймалары мен көлдер", description: "Ұлттық HydroLAKES полигондары" },
      hpp: { title: "Су электр станциялары", description: "СЭС және дереккөзбен расталған арна байланыстары" },
      other_structures: { title: "Бөгет тораптары", description: "СЭС жанындағы расталған бөгет кешендері" },
      basins: { title: "Алап шекаралары", description: "8 су шаруашылығы алабының контурлары" },
      basin_labels: { title: "Алап атаулары", description: "Шекаралардан бөлек басқарылатын орталық белгілер" },
      regions: { title: "Қазақстан облыстары", description: "Әкімшілік шекаралар" },
      gauges: { title: "Гидрологиялық бекеттер", description: "Бақылаулары және дерек сапасы бар бекеттер" },
      observations: { title: "Қолжетімді өлшемдер", description: "Су деңгейі, шығыны және құрамы" },
      satellite_products: { title: "Спутниктік өнімдер", description: "Су айдыны, өзгерістер және көрініс сапасы" },
      relations: { title: "Ағын байланыстары мен бағыты", description: "Өзен → су қоймасы → СЭС → төменгі арна" },
    },
    unavailable: "Қабат қазір қолжетімсіз",
  },
};

function countFor(id: OperationalLayerId, input: OperationalLayerInput) {
  if (id === "reference_rivers") {
    return input.referenceHydroCounts?.river_reach ?? 0;
  }
  if (id === "reference_waterbodies") {
    return (input.referenceHydroCounts?.lake_polygon ?? 0)
      + (input.referenceHydroCounts?.reservoir_polygon ?? 0);
  }
  if (id === "hpp") return input.counts.hpp ?? 0;
  if (id === "gauges" || id === "observations") return input.counts.station ?? 0;
  if (id === "other_structures") return input.counts.other ?? 0;
  if (id === "basins" || id === "basin_labels") return 8;
  if (id === "relations") return input.relationCount;
  if (id === "satellite_products") return input.satelliteCount;
  return 0;
}

export function buildOperationalLayerGroups(
  input: OperationalLayerInput,
  language: OperationalLayerLanguage = "ru",
): OperationalLayerGroup[] {
  const translation = language === "ru" ? null : localizedCatalogue[language];
  return (Object.keys(seeds) as OperationalLayerGroup["id"][]).map((groupId) => ({
    id: groupId,
    title: translation?.groups[groupId] ?? groupTitles[groupId],
    layers: seeds[groupId].map((seed) => {
      const count = countFor(seed.id, input);
      const available = input.available[seed.id] ?? count > 0;
      const desiredEnabled = input.enabled.has(seed.id);
      return {
        ...seed,
        ...(translation?.layers[seed.id] ?? {}),
        count,
        available,
        desiredEnabled,
        enabled: available && desiredEnabled,
        blocker: available ? undefined : input.blockers?.[seed.id] ?? translation?.unavailable ?? "Слой сейчас недоступен",
      };
    }),
  }));
}

