import type { ReactNode } from "react";

interface MapDrawersProps {
  catalogue: ReactNode;
  inspector: ReactNode;
  catalogueOpen: boolean;
  inspectorOpen: boolean;
  onCatalogueToggle: () => void;
  onInspectorToggle: () => void;
}

export function MapDrawers(props: MapDrawersProps) {
  return (
    <div className="map-drawers">
      <div className="map-drawers__actions">
        <button type="button" aria-expanded={props.catalogueOpen} onClick={props.onCatalogueToggle}>Слои</button>
        <button type="button" aria-expanded={props.inspectorOpen} onClick={props.onInspectorToggle}>Объект</button>
      </div>
      <aside className={props.catalogueOpen ? "is-open" : ""} aria-label="Слои карты">{props.catalogue}</aside>
      <aside className={props.inspectorOpen ? "is-open" : ""} aria-label="Выбранный объект">{props.inspector}</aside>
    </div>
  );
}
