import L from "leaflet";
import { useEffect } from "react";

export type ForecastRasterStatus = "idle" | "loading" | "ready" | "error";

export function ForecastRasterLayer({
  map,
  url,
  opacity = .74,
  onStatusChange,
}: {
  map: L.Map | null;
  url: string | null;
  opacity?: number;
  onStatusChange?: (status: ForecastRasterStatus) => void;
}) {
  useEffect(() => {
    if (!map || !url) {
      onStatusChange?.("idle");
      return;
    }
    onStatusChange?.("loading");
    const layer = L.tileLayer(url, {
      pane: "energy-forecast",
      opacity,
      maxZoom: 12,
      updateWhenIdle: false,
      updateWhenZooming: true,
      keepBuffer: 3,
    });
    layer.on("load", () => onStatusChange?.("ready"));
    layer.on("tileerror", () => onStatusChange?.("error"));
    layer.addTo(map);
    return () => {
      layer.remove();
      onStatusChange?.("idle");
    };
  }, [map, onStatusChange, opacity, url]);
  return null;
}
