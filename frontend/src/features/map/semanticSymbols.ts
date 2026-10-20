import type { MapFeature } from "../../api/map";

export const SEMANTIC_SYMBOL_KINDS = [
  "dam",
  "gauge",
  "reservoir",
  "river-line",
  "reach",
  "waterbody",
  "structure",
] as const;

export type SemanticSymbolKind = typeof SEMANTIC_SYMBOL_KINDS[number];

export interface SemanticSymbol {
  kind: SemanticSymbolKind;
  className: string;
  svg: string;
  color: string;
  fillColor: string;
  size: [number, number];
  anchor: [number, number];
  label: string;
}

type SymbolDefinition = Omit<SemanticSymbol, "className">;

const svg = (body: string) => (
  `<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg">${body}</svg>`
);

const SYMBOLS: Record<MapFeature["category"], SymbolDefinition> = {
  hpp: {
    kind: "dam",
    color: "#0f4c81",
    fillColor: "#dbeafe",
    size: [30, 34],
    anchor: [15, 30],
    label: "Гидроэлектростанция",
    svg: svg('<path d="M5 4v15M19 4v15M5 8h14M8 8v7l4 4 4-4V8"/><path d="M2 21c3-2 5 2 8 0s5 2 8 0 3 0 4 0"/>'),
  },
  station: {
    kind: "gauge",
    color: "#166534",
    fillColor: "#dcfce7",
    size: [28, 32],
    anchor: [14, 29],
    label: "Гидрологический пост",
    svg: svg('<path d="M7 20V5h10v15M4 20h16M10 8h4M10 11h4M10 14h4"/><path d="M2 23c3-2 5 2 8 0s5 2 8 0 3 0 4 0"/>'),
  },
  reservoir: {
    kind: "reservoir",
    color: "#0e7490",
    fillColor: "#cffafe",
    size: [30, 32],
    anchor: [15, 29],
    label: "Водохранилище",
    svg: svg('<path d="M4 7h16v11H4z"/><path d="M4 12c2-2 4 2 6 0s4 2 6 0 3 0 4 0M2 22c3-2 5 2 8 0s5 2 8 0 3 0 4 0"/>'),
  },
  river: {
    kind: "river-line",
    color: "#0369a1",
    fillColor: "#e0f2fe",
    size: [30, 30],
    anchor: [15, 15],
    label: "Река",
    svg: svg('<path d="M3 4c7 0 3 6 10 6s3 6 8 6M3 10c4 0 4 4 8 4s4 4 10 4M3 19c5-2 7 3 11 1s5 1 7 0"/>'),
  },
  river_point: {
    kind: "reach",
    color: "#0284c7",
    fillColor: "#e0f2fe",
    size: [26, 30],
    anchor: [13, 27],
    label: "Репрезентативная точка",
    svg: svg('<path d="M7 21V4M7 5h10l-3 4 3 4H7"/><path d="M2 23c3-2 5 2 8 0s5 2 8 0 3 0 4 0"/>'),
  },
  lake: {
    kind: "waterbody",
    color: "#4338ca",
    fillColor: "#e0e7ff",
    size: [30, 30],
    anchor: [15, 27],
    label: "Озеро",
    svg: svg('<path d="M4 7c4-3 12-3 16 0v10c-4 3-12 3-16 0z"/><path d="M5 12c3-2 5 2 8 0s4 1 6 0"/>'),
  },
  other: {
    kind: "structure",
    color: "#475569",
    fillColor: "#f1f5f9",
    size: [28, 32],
    anchor: [14, 29],
    label: "Водохозяйственный объект",
    svg: svg('<path d="M5 20V9l7-5 7 5v11M9 20v-6h6v6M3 20h18"/>'),
  },
};

export function semanticFeatureSymbol(
  feature: Pick<MapFeature, "category" | "geometry_type">,
  selected: boolean,
): SemanticSymbol {
  let base = SYMBOLS[feature.category] ?? SYMBOLS.other;
  if (feature.category === "reservoir" && feature.geometry_type?.includes("Polygon")) {
    base = { ...base, kind: "waterbody", label: "Геометрия водохранилища" };
  }
  if (feature.category === "lake" && feature.geometry_type?.includes("Polygon")) {
    base = { ...base, kind: "waterbody", label: "Геометрия озера" };
  }
  const categoryClass = feature.category.replaceAll("_", "-");
  return {
    ...base,
    className: `ai-su-map-symbol ${categoryClass}${selected ? " is-selected" : ""}`,
  };
}

export function semanticSymbolHtml(symbol: SemanticSymbol, badge?: number): string {
  const count = badge && badge > 1 ? `<b aria-hidden="true">${badge > 999 ? "999+" : badge}</b>` : "";
  return `<span class="${symbol.className}" style="--symbol-color:${symbol.color};--symbol-fill:${symbol.fillColor}">${symbol.svg}${count}</span>`;
}

