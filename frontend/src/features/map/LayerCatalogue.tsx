import type { LayerDefinition, LayerState } from "./types";

interface LayerCatalogueProps {
  layers: LayerDefinition[];
  state: Record<string, LayerState>;
  onToggle: (layerId: string, enabled: boolean) => void;
  onOpacity?: (layerId: string, opacity: number) => void;
}

const GROUP_LABELS: Record<LayerDefinition["group"], string> = {
  boundaries: "Территории",
  water: "Водные объекты",
  infrastructure: "Инфраструктура",
  satellite: "Спутниковые продукты",
  forecast: "Прогноз погоды",
  context: "Контекст",
};

export function LayerCatalogue({ layers, state, onToggle, onOpacity }: LayerCatalogueProps) {
  const groups = layers.reduce<Partial<Record<LayerDefinition["group"], LayerDefinition[]>>>(
    (result, layer) => ({ ...result, [layer.group]: [...(result[layer.group] ?? []), layer] }),
    {},
  );
  return (
    <nav className="layer-catalogue" aria-label="Каталог слоёв">
      {Object.entries(groups).map(([group, items]) => items && (
        <section key={group}>
          <h2>{GROUP_LABELS[group as LayerDefinition["group"]]}</h2>
          {items.map((layer) => {
            const layerState = state[layer.id];
            return (
              <div className="layer-catalogue__item" key={layer.id}>
                <label title={layer.available ? layer.title : layer.unavailableReason}>
                  <input
                    type="checkbox"
                    checked={Boolean(layerState?.enabled)}
                    disabled={!layer.available}
                    onChange={(event) => onToggle(layer.id, event.target.checked)}
                  />
                  <span><strong>{layer.title}</strong>{!layer.available && <small>{layer.unavailableReason}</small>}</span>
                </label>
                {onOpacity && layerState?.enabled && (
                  <input
                    aria-label={`Прозрачность: ${layer.title}`}
                    type="range" min="0" max="1" step="0.05"
                    value={layerState.opacity}
                    onChange={(event) => onOpacity(layer.id, Number(event.target.value))}
                  />
                )}
              </div>
            );
          })}
        </section>
      ))}
    </nav>
  );
}
