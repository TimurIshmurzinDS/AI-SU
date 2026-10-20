import L from "leaflet";
import { useEffect } from "react";

export function ForecastRasterLayer({ map, url, opacity = .66 }: { map: L.Map | null; url: string | null; opacity?: number }) {
  useEffect(() => {
    if (!map || !url) return;
    const layer = L.tileLayer(url, { pane: "energy-forecast", opacity, maxZoom: 12, updateWhenIdle: true }).addTo(map);
    return () => { layer.remove(); };
  }, [map, opacity, url]);
  return null;
}
