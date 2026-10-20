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

type LayerSeed = Pick<OperationalLayerEntry, "id" | "title" | "description" | "color" | "symbol">;

const seeds: Record<OperationalLayerGroup["id"], LayerSeed[]> = {
  water: [
    { id: "reference_rivers", title: "Реки и водотоки", description: "Национальная сеть HydroRIVERS", color: "#0284c7", symbol: "line" },
    { id: "reference_waterbodies", title: "Водохранилища и озёра", description: "Национальные полигоны HydroLAKES", color: "#0891b2", symbol: "area" },
    { id: "hpp", title: "Гидроэлектростанции", description: "ГЭС и подтверждённые связи с руслом", color: "#1d4ed8", symbol: "dam" },
    { id: "other_structures", title: "Гидросооружения", description: "Плотины, каналы и прочие объекты", color: "#475569", symbol: "structure" },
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

function countFor(id: OperationalLayerId, input: OperationalLayerInput) {
  if (id === "reference_rivers") {
    return input.referenceHydroCounts?.river_reach
      ?? (input.counts.river ?? 0) + (input.counts.river_point ?? 0);
  }
  if (id === "reference_waterbodies") {
    return (input.referenceHydroCounts?.lake_polygon ?? input.counts.lake ?? 0)
      + (input.referenceHydroCounts?.reservoir_polygon ?? input.counts.reservoir ?? 0);
  }
  if (id === "hpp") return input.counts.hpp ?? 0;
  if (id === "gauges" || id === "observations") return input.counts.station ?? 0;
  if (id === "other_structures") return input.counts.other ?? 0;
  if (id === "basins" || id === "basin_labels") return 8;
  if (id === "relations") return input.relationCount;
  if (id === "satellite_products") return input.satelliteCount;
  return 0;
}

export function buildOperationalLayerGroups(input: OperationalLayerInput): OperationalLayerGroup[] {
  return (Object.keys(seeds) as OperationalLayerGroup["id"][]).map((groupId) => ({
    id: groupId,
    title: groupTitles[groupId],
    layers: seeds[groupId].map((seed) => {
      const available = input.available[seed.id] ?? true;
      const desiredEnabled = input.enabled.has(seed.id);
      return {
        ...seed,
        count: countFor(seed.id, input),
        available,
        desiredEnabled,
        enabled: available && desiredEnabled,
        blocker: available ? undefined : input.blockers?.[seed.id] ?? "Слой сейчас недоступен",
      };
    }),
  }));
}

