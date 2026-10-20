import type { MapFeature } from "../../api/map";

interface FeatureSymbol {
  color: string;
  fillColor: string;
  shape: "circle" | "square" | "diamond" | "line";
  radius: number;
  weight: number;
  label: string | null;
}

const SYMBOLS: Record<MapFeature["category"], Omit<FeatureSymbol, "weight">> = {
  hpp: { color: "#1d4ed8", fillColor: "#3b82f6", shape: "square", radius: 7, label: null },
  station: { color: "#15803d", fillColor: "#22c55e", shape: "diamond", radius: 6, label: null },
  reservoir: { color: "#0e7490", fillColor: "#06b6d4", shape: "circle", radius: 7, label: null },
  river: { color: "#0284c7", fillColor: "#38bdf8", shape: "line", radius: 5, label: null },
  river_point: { color: "#0284c7", fillColor: "#7dd3fc", shape: "circle", radius: 4, label: "Репрезентативная точка" },
  lake: { color: "#4338ca", fillColor: "#818cf8", shape: "circle", radius: 7, label: null },
  other: { color: "#475569", fillColor: "#94a3b8", shape: "circle", radius: 5, label: null },
};

export function featureSymbol(
  feature: Pick<MapFeature, "category" | "geometry_type">,
  selected: boolean,
): FeatureSymbol {
  const base = SYMBOLS[feature.category] ?? SYMBOLS.other;
  return { ...base, weight: selected ? (base.shape === "line" ? 6 : 3) : (base.shape === "line" ? 2 : 1.5) };
}
