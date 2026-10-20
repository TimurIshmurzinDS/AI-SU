import type { CSSProperties, ReactNode } from "react";

import type { OperationalLayerGroup, OperationalLayerId } from "./operationalLayers";

export function OperationalLayerRail({ groups, onToggle, children }: {
  groups: OperationalLayerGroup[];
  onToggle: (layerId: OperationalLayerId, enabled: boolean) => void;
  children?: ReactNode;
}) {
  return (
    <aside className="operational-layer-rail" aria-label="Операционные слои карты">
      <header className="operational-layer-rail__header">
        <span>НАЦИОНАЛЬНЫЙ ОБЗОР</span>
        <div><strong>Рабочие слои</strong><small>Только доступные данные</small></div>
      </header>
      <div className="operational-layer-rail__groups">
        {groups.map((group) => (
          <section key={group.id} data-group={group.id}>
            <h2>{group.title}</h2>
            <div>
              {group.layers.map((layer) => (
                <label
                  key={layer.id}
                  className={`${layer.enabled ? "is-active" : ""} ${!layer.available ? "is-unavailable" : ""}`}
                  title={layer.available ? layer.description : layer.blocker}
                >
                  <input
                    type="checkbox"
                    aria-label={layer.title}
                    checked={layer.enabled}
                    disabled={!layer.available}
                    onChange={(event) => onToggle(layer.id, event.target.checked)}
                  />
                  <i data-symbol={layer.symbol} style={{ "--layer-color": layer.color } as CSSProperties} />
                  <span>
                    <strong>{layer.title}</strong>
                    <small>{layer.available ? layer.description : layer.blocker}</small>
                  </span>
                  <b>{layer.count || "—"}</b>
                </label>
              ))}
            </div>
          </section>
        ))}
      </div>
      {children && <div className="operational-layer-rail__modules">{children}</div>}
    </aside>
  );
}
