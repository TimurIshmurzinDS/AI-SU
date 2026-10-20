import L from "leaflet";
import { useEffect, useRef } from "react";

import type { MapFeature } from "../../api/map";
import { KAZAKHSTAN_BOUNDS } from "./mapBounds";
import { featureSymbol } from "./markers";

interface KazakhstanMapProps {
  features: MapFeature[];
  selectedId?: string | null;
  onFeatureSelect: (feature: MapFeature) => void;
  onRiverClick?: (lat: number, lon: number) => void;
  onViewportChange?: (bounds: [number, number, number, number], zoom: number) => void;
}

export function KazakhstanMap(props: KazakhstanMapProps) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);

  useEffect(() => {
    if (!container.current) return;
    const map = L.map(container.current, {
      preferCanvas: true,
      minZoom: 4,
      maxBounds: KAZAKHSTAN_BOUNDS,
      maxBoundsViscosity: 1,
    }).fitBounds(KAZAKHSTAN_BOUNDS, { animate: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18 }).addTo(map);
    const reportViewport = () => {
      const bounds = map.getBounds();
      props.onViewportChange?.(
        [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()],
        map.getZoom(),
      );
    };
    map.on("moveend zoomend", reportViewport);
    map.on("click", (event) => props.onRiverClick?.(event.latlng.lat, event.latlng.lng));
    mapRef.current = map;
    reportViewport();
    return () => { map.remove(); mapRef.current = null; };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const renderer = L.canvas({ padding: .3 });
    const group = L.layerGroup().addTo(map);
    for (const feature of props.features) {
      const symbol = featureSymbol(feature, feature.id === props.selectedId);
      const marker = L.circleMarker([feature.lat, feature.lon], {
        renderer,
        radius: symbol.radius,
        color: symbol.color,
        fillColor: symbol.fillColor,
        weight: symbol.weight,
        fillOpacity: .82,
      }).addTo(group);
      marker.bindTooltip(feature.label);
      marker.on("click", (event) => {
        L.DomEvent.stopPropagation(event);
        props.onFeatureSelect(feature);
      });
    }
    return () => { group.remove(); renderer.remove(); };
  }, [props.features, props.selectedId, props.onFeatureSelect]);

  return <div className="kazakhstan-map" ref={container} aria-label="Карта водных ресурсов Казахстана" />;
}
