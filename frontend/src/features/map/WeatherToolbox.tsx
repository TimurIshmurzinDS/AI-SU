import type { CSSProperties, Dispatch } from "react";
import { useTranslation } from "react-i18next";

import type { SatelliteProductCatalog } from "./satelliteProducts";
import { layerAvailability } from "./satelliteProducts";
import { weatherThemesForRun, type WeatherThemeId } from "../weather/themes";
import { ForecastControls } from "./ForecastControls";
import { selectedRun } from "./state";
import type { MapWorkbenchAction, MapWorkbenchState } from "./types";


export function WeatherToolbox({
  state,
  dispatch,
  catalogue,
  enabled,
  activeTheme,
  activeObservationLayer,
  error,
  onEnabledChange,
  onThemeChange,
  onObservationLayerChange,
}: {
  state: MapWorkbenchState;
  dispatch: Dispatch<MapWorkbenchAction>;
  catalogue: SatelliteProductCatalog | null;
  enabled: boolean;
  activeTheme: WeatherThemeId;
  activeObservationLayer: string | null;
  error?: string;
  onEnabledChange: (enabled: boolean) => void;
  onThemeChange: (theme: WeatherThemeId) => void;
  onObservationLayerChange: (layerId: string | null) => void;
}) {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const copy = {
    ru: { eyebrow: "МЕТЕОРОЛОГИЯ", title: "Прогноз и наблюдения", onMap: "На карте", off: "Выключено", noData: "Нет данных", themes: "Тематические слои погоды", noDataSuffix: " · нет данных" },
    kk: { eyebrow: "МЕТЕОРОЛОГИЯ", title: "Болжам және бақылаулар", onMap: "Картада", off: "Өшірулі", noData: "Дерек жоқ", themes: "Ауа райының тақырыптық қабаттары", noDataSuffix: " · дерек жоқ" },
    en: { eyebrow: "METEOROLOGY", title: "Forecast and observations", onMap: "On map", off: "Off", noData: "No data", themes: "Weather thematic layers", noDataSuffix: " · no data" },
  }[language];
  const run = selectedRun(state);
  const fireAvailability = layerAvailability(catalogue, "active_fire_observations");
  const activeFireProduct = catalogue?.items.find((product) =>
    product.product_type === "SATELLITE_ACTIVE_FIRE" && product.blockers.length === 0,
  );
  const activeFireAvailable = fireAvailability?.state === "AVAILABLE" && Boolean(activeFireProduct);
  const themes = weatherThemesForRun(run, {
    activeFireObservations: activeFireAvailable,
    activeFireBlocker: fireAvailability?.blockers[0],
  }, language);
  const selectedTheme = themes.find((theme) => theme.id === activeTheme) ?? themes[0];
  const hasAvailableLayer = themes.some((theme) => theme.layers.some((layer) => layer.available));

  return (
    <section className={`map-weather-tools ${enabled ? "is-enabled" : ""}`} data-testid="weather-toolbox">
      <header>
        <div><span>{copy.eyebrow}</span><strong>{copy.title}</strong></div>
        <label className="map-weather-tools__switch">
          <input
            type="checkbox"
            checked={enabled}
            disabled={!hasAvailableLayer}
            onChange={(event) => onEnabledChange(event.target.checked)}
          />
          <span>{enabled ? copy.onMap : hasAvailableLayer ? copy.off : copy.noData}</span>
        </label>
      </header>

      <div className="map-weather-tools__themes" aria-label={copy.themes}>
        {themes.map((theme) => (
          <button
            type="button"
            key={theme.id}
            data-testid={`weather-theme-${theme.id}`}
            className={theme.id === activeTheme ? "active" : ""}
            onClick={() => onThemeChange(theme.id)}
            style={{ "--weather-theme": theme.color } as CSSProperties}
          >
            <i />
            <span><strong>{theme.title}</strong><small>{theme.description}</small></span>
          </button>
        ))}
      </div>

      <ForecastControls state={state} dispatch={dispatch} />

      <div className="map-weather-tools__layers">
        <div>
          <span>{selectedTheme.title}</span>
          <b>
            {selectedTheme.layers.filter((layer) => layer.available).length}/{selectedTheme.layers.length}
            {!selectedTheme.layers.some((layer) => layer.available) ? copy.noDataSuffix : ""}
          </b>
        </div>
        {selectedTheme.layers.map((layer) => {
          const active = layer.kind === "observation"
            ? activeObservationLayer === layer.id
            : enabled && layer.variableId === state.forecast.selectedVariableId;
          return (
            <button
              type="button"
              key={layer.id}
              className={active ? "active" : ""}
              disabled={!layer.available || (layer.kind !== "observation" && !layer.variableId)}
              title={layer.available ? layer.description : layer.blocker}
              onClick={() => {
                if (layer.kind === "observation") {
                  onEnabledChange(true);
                  onObservationLayerChange(active ? null : layer.id);
                  return;
                }
                if (!layer.variableId) return;
                onObservationLayerChange(null);
                onEnabledChange(true);
                dispatch({ type: "SET_VARIABLE", variableId: layer.variableId });
              }}
            >
              <i style={{ background: layer.color }} />
              <span>
                <strong>{layer.title}</strong>
                <small>{layer.description}</small>
                {!layer.available && <em>{layer.blocker}</em>}
              </span>
              <b>{layer.kind === "forecast" ? "FCST" : layer.kind === "derived" ? "CALC" : "OBS"}</b>
            </button>
          );
        })}
      </div>
      {error && <p className="map-weather-tools__error" role="status">{error}</p>}
    </section>
  );
}
