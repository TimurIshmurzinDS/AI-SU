export const BASIN_IDS = [
  "ARAL_SYRDARYA",
  "BALKHASH_ALAKOL",
  "IRTYSH",
  "ISHIM",
  "NURA_SARYSU",
  "TOBOL_TORGAI",
  "ZHAYIK_CASPIAN",
  "SHU_TALAS",
] as const;

export type BasinId = typeof BASIN_IDS[number];

interface BasinDefinition {
  label: string;
  shortLabel: string;
  color: string;
}

export interface BasinVisual {
  id: string;
  label: string;
  shortLabel: string;
  color: string;
  fillColor: string;
  fillOpacity: number;
  opacity: number;
  weight: number;
  selected: boolean;
  known: boolean;
}

const DEFINITIONS: Record<BasinId, BasinDefinition> = {
  ARAL_SYRDARYA: { label: "Арало-Сырдарьинский", shortLabel: "Арал · Сырдарья", color: "#0284c7" },
  BALKHASH_ALAKOL: { label: "Балхаш-Алакольский", shortLabel: "Балхаш · Алаколь", color: "#0891b2" },
  IRTYSH: { label: "Иртышский", shortLabel: "Иртыш", color: "#2563eb" },
  ISHIM: { label: "Ишимский", shortLabel: "Ишим", color: "#0d9488" },
  NURA_SARYSU: { label: "Нура-Сарысуский", shortLabel: "Нура · Сарысу", color: "#4f46e5" },
  TOBOL_TORGAI: { label: "Тобол-Торгайский", shortLabel: "Тобол · Торгай", color: "#16a34a" },
  ZHAYIK_CASPIAN: { label: "Жайык-Каспийский", shortLabel: "Жайык · Каспий", color: "#d97706" },
  SHU_TALAS: { label: "Шу-Таласский", shortLabel: "Шу · Талас", color: "#06b6d4" },
};

export function basinVisual(id: string, selected: boolean): BasinVisual {
  const normalized = id.trim().toUpperCase();
  const definition = DEFINITIONS[normalized as BasinId];
  if (!definition) {
    return {
      id: normalized || "UNKNOWN",
      label: "Неизвестный бассейн",
      shortLabel: "Нет данных",
      color: "#64748b",
      fillColor: "#64748b",
      fillOpacity: selected ? 0.22 : 0.13,
      opacity: 0.88,
      weight: selected ? 3.5 : 1.5,
      selected,
      known: false,
    };
  }
  return {
    id: normalized,
    label: definition.label,
    shortLabel: definition.shortLabel,
    color: definition.color,
    fillColor: definition.color,
    fillOpacity: selected ? 0.3 : 0.15,
    opacity: selected ? 1 : 0.9,
    weight: selected ? 4 : 1.7,
    selected,
    known: true,
  };
}

