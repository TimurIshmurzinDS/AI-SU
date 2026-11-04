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
  ARAL_SYRDARYA: { label: "Арал — Сырдарья", shortLabel: "Арал · Сырдарья", color: "#0284c7" },
  BALKHASH_ALAKOL: { label: "Балхаш — Алаколь", shortLabel: "Балхаш · Алаколь", color: "#0891b2" },
  IRTYSH: { label: "Иртыш", shortLabel: "Иртыш", color: "#2563eb" },
  ISHIM: { label: "Ишим (Есиль)", shortLabel: "Ишим", color: "#0d9488" },
  NURA_SARYSU: { label: "Нура — Сарысу", shortLabel: "Нура · Сарысу", color: "#4f46e5" },
  TOBOL_TORGAI: { label: "Тобол — Торгай", shortLabel: "Тобол · Торгай", color: "#16a34a" },
  ZHAYIK_CASPIAN: { label: "Жайык — Каспий", shortLabel: "Жайык · Каспий", color: "#d97706" },
  SHU_TALAS: { label: "Шу — Талас", shortLabel: "Шу · Талас", color: "#06b6d4" },
};

type BasinLanguage = "ru" | "kk" | "en";

const LOCALIZED_LABELS: Record<Exclude<BasinLanguage, "ru">, Record<BasinId, Pick<BasinDefinition, "label" | "shortLabel">>> = {
  kk: {
    ARAL_SYRDARYA: { label: "Арал — Сырдария", shortLabel: "Арал · Сырдария" },
    BALKHASH_ALAKOL: { label: "Балқаш — Алакөл", shortLabel: "Балқаш · Алакөл" },
    IRTYSH: { label: "Ертіс", shortLabel: "Ертіс" },
    ISHIM: { label: "Есіл", shortLabel: "Есіл" },
    NURA_SARYSU: { label: "Нұра — Сарысу", shortLabel: "Нұра · Сарысу" },
    TOBOL_TORGAI: { label: "Тобыл — Торғай", shortLabel: "Тобыл · Торғай" },
    ZHAYIK_CASPIAN: { label: "Жайық — Каспий", shortLabel: "Жайық · Каспий" },
    SHU_TALAS: { label: "Шу — Талас", shortLabel: "Шу · Талас" },
  },
  en: {
    ARAL_SYRDARYA: { label: "Aral — Syr Darya", shortLabel: "Aral · Syr Darya" },
    BALKHASH_ALAKOL: { label: "Balkhash — Alakol", shortLabel: "Balkhash · Alakol" },
    IRTYSH: { label: "Irtysh", shortLabel: "Irtysh" },
    ISHIM: { label: "Ishim", shortLabel: "Ishim" },
    NURA_SARYSU: { label: "Nura — Sarysu", shortLabel: "Nura · Sarysu" },
    TOBOL_TORGAI: { label: "Tobol — Torgai", shortLabel: "Tobol · Torgai" },
    ZHAYIK_CASPIAN: { label: "Ural — Caspian", shortLabel: "Ural · Caspian" },
    SHU_TALAS: { label: "Shu — Talas", shortLabel: "Shu · Talas" },
  },
};

export function basinVisual(
  id: string,
  selected: boolean,
  language: BasinLanguage = "ru",
): BasinVisual {
  const normalized = id.trim().toUpperCase();
  const definition = DEFINITIONS[normalized as BasinId];
  if (!definition) {
    return {
      id: normalized || "UNKNOWN",
      label: language === "kk" ? "Белгісіз алап" : language === "en" ? "Unknown basin" : "Неизвестный бассейн",
      shortLabel: language === "kk" ? "Дерек жоқ" : language === "en" ? "No data" : "Нет данных",
      color: "#64748b",
      fillColor: "#64748b",
      fillOpacity: selected ? 0.3 : 0.2,
      opacity: 0.88,
      weight: selected ? 4 : 2,
      selected,
      known: false,
    };
  }
  const labels = language === "ru" ? definition : LOCALIZED_LABELS[language][normalized as BasinId];
  return {
    id: normalized,
    label: labels.label,
    shortLabel: labels.shortLabel,
    color: definition.color,
    fillColor: definition.color,
    fillOpacity: selected ? 0.36 : 0.22,
    opacity: selected ? 1 : 0.9,
    weight: selected ? 4.4 : 2.2,
    selected,
    known: true,
  };
}

