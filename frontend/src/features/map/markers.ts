import type { MapFeature } from "../../api/map";
import { semanticFeatureSymbol } from "./semanticSymbols.ts";

interface FeatureSymbol {
  color: string;
  fillColor: string;
  shape: "dam" | "gauge" | "reservoir" | "line" | "reach" | "waterbody" | "structure";
  radius: number;
  weight: number;
  label: string | null;
}

export function featureSymbol(
  feature: Pick<MapFeature, "category" | "geometry_type">,
  selected: boolean,
): FeatureSymbol {
  const semantic = semanticFeatureSymbol(feature, selected);
  return {
    color: semantic.color,
    fillColor: semantic.fillColor,
    shape: semantic.kind === "river-line" ? "line" : semantic.kind,
    radius: Math.round(semantic.size[0] / 4),
    weight: selected ? (semantic.kind === "river-line" ? 6 : 3) : (semantic.kind === "river-line" ? 2 : 1.5),
    label: semantic.label,
  };
}
