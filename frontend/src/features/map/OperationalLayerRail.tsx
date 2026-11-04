import type { CSSProperties, ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { OperationalLayerGroup, OperationalLayerId } from "./operationalLayers";

export function OperationalLayerRail({ groups, onToggle, children, toolsOpen = false }: {
  groups: OperationalLayerGroup[];
  onToggle: (layerId: OperationalLayerId, enabled: boolean) => void;
  children?: ReactNode;
  toolsOpen?: boolean;
}) {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const locale = language === "kk" ? "kk-KZ" : language === "en" ? "en-GB" : "ru-RU";
  const copy = {
    ru: { aria: "Операционные слои карты", title: "Слои карты", active: "активно · подтверждённые данные", tools: "Источники и параметры", toolsDetail: "WMS · спутник · прогноз" },
    kk: { aria: "Картаның операциялық қабаттары", title: "Карта қабаттары", active: "белсенді · расталған деректер", tools: "Дереккөздер мен параметрлер", toolsDetail: "WMS · спутник · болжам" },
    en: { aria: "Operational map layers", title: "Map layers", active: "active · source-backed data", tools: "Sources and parameters", toolsDetail: "WMS · satellite · forecast" },
  }[language];
  const enabledCount = groups.flatMap((group) => group.layers).filter((layer) => layer.enabled).length;

  return (
    <aside className="operational-layer-rail" aria-label={copy.aria}>
      <header className="operational-layer-rail__header">
        <span aria-hidden="true" />
        <div><strong>{copy.title}</strong><small>{enabledCount} {copy.active}</small></div>
      </header>
      <div className="operational-layer-rail__groups">
        {groups.map((group) => (
          <details key={group.id} data-group={group.id} open={group.id === "water"}>
            <summary>
              <span>{group.title}</span>
              <small>{group.layers.filter((layer) => layer.enabled).length} / {group.layers.length}</small>
            </summary>
            <div>
              {group.layers.map((layer) => (
                <label
                  key={layer.id}
                  data-layer-id={layer.id}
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
                  <b>{layer.count.toLocaleString(locale)}</b>
                </label>
              ))}
            </div>
          </details>
        ))}
      </div>
      {children && (
        <details className="operational-layer-rail__tools" open={toolsOpen || undefined}>
          <summary><span>{copy.tools}</span><small>{copy.toolsDetail}</small></summary>
          <div className="operational-layer-rail__modules">{children}</div>
        </details>
      )}
    </aside>
  );
}
