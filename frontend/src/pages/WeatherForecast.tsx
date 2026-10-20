import L from "leaflet";
import "leaflet/dist/leaflet.css";

import { useEffect, useMemo, useReducer, useRef, useState, type CSSProperties } from "react";

import { mapApi, type SatelliteProductCatalog } from "../api/map";
import { ForecastControls } from "../features/map/ForecastControls";
import { ForecastLegend } from "../features/map/ForecastLegend";
import { ForecastRasterLayer } from "../features/map/ForecastRasterLayer";
import { ForecastTimeline } from "../features/map/ForecastTimeline";
import { KAZAKHSTAN_BOUNDS } from "../features/map/mapBounds";
import { basinVisual } from "../features/map/basinVisuals";
import { layerAvailability } from "../features/map/satelliteProducts";
import {
  createMapWorkbenchState,
  effectiveSelectionTime,
  mapWorkbenchReducer,
  selectedRun,
} from "../features/map/state";
import { WindParticleLayer, type WindVector } from "../features/map/WindParticleLayer";
import { weatherThemesForRun, type WeatherThemeId } from "../features/weather/themes";

import "./WeatherForecast.css";

const FORECAST_PANE = "energy-forecast";
const BASIN_PANE = "weather-basin-context";
const MASK_PANE = "weather-country-mask";
const OBSERVATION_PANE = "weather-observations";

function pane(map: L.Map, name: string, zIndex: number) {
  const target = map.getPane(name) ?? map.createPane(name);
  target.style.zIndex = String(zIndex);
  target.style.pointerEvents = "none";
}

function modelHorizon(run: ReturnType<typeof selectedRun>) {
  return run?.lead_hours.length ? Math.max(...run.lead_hours) : 0;
}

export default function WeatherForecast() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const windRef = useRef<WindParticleLayer | null>(null);
  const [map, setMap] = useState<L.Map | null>(null);
  const [state, dispatch] = useReducer(mapWorkbenchReducer, undefined, () => createMapWorkbenchState());
  const [activeTheme, setActiveTheme] = useState<WeatherThemeId>("weather");
  const [capabilityError, setCapabilityError] = useState("");
  const [satelliteCatalogue, setSatelliteCatalogue] = useState<SatelliteProductCatalog | null>(null);
  const [activeObservationLayer, setActiveObservationLayer] = useState<string | null>(null);
  const [observationError, setObservationError] = useState("");

  useEffect(() => {
    let active = true;
    mapApi.forecastCapabilities()
      .then((capabilities) => {
        if (active) dispatch({ type: "CAPABILITIES_REFRESH", capabilities });
      })
      .catch((error) => {
        if (active) setCapabilityError(error instanceof Error ? error.message : "FORECAST_CAPABILITIES_UNAVAILABLE");
      });
    mapApi.satelliteProducts()
      .then((catalogue) => { if (active) setSatelliteCatalogue(catalogue); })
      .catch(() => { if (active) setSatelliteCatalogue(null); });
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const updateMotion = () => dispatch({ type: "SET_REDUCED_MOTION", reduced: media.matches });
    updateMotion();
    media.addEventListener("change", updateMotion);
    return () => {
      active = false;
      media.removeEventListener("change", updateMotion);
    };
  }, []);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const instance = L.map(containerRef.current, {
      zoomControl: false,
      minZoom: 4,
      maxZoom: 12,
      preferCanvas: true,
      maxBounds: L.latLngBounds(KAZAKHSTAN_BOUNDS),
      maxBoundsViscosity: 1,
    }).fitBounds(KAZAKHSTAN_BOUNDS, { animate: false });
    pane(instance, FORECAST_PANE, 360);
    pane(instance, BASIN_PANE, 430);
    pane(instance, OBSERVATION_PANE, 620);
    pane(instance, MASK_PANE, 760);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "© OpenStreetMap contributors",
      maxZoom: 12,
    }).addTo(instance);
    L.control.zoom({ position: "topright" }).addTo(instance);
    L.control.scale({ position: "bottomleft", metric: true, imperial: false }).addTo(instance);

    let mask: L.GeoJSON | null = null;
    let live = true;
    fetch("/data/kazakhstan-map-mask.geojson")
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json() as Promise<GeoJSON.FeatureCollection>;
      })
      .then((collection) => {
        if (!live) return;
        mask = L.geoJSON(collection, {
          pane: MASK_PANE,
          interactive: false,
          style: (feature) => feature?.properties?.role === "OUTSIDE_KAZAKHSTAN_MASK"
            ? { stroke: false, fill: true, fillColor: "#071820", fillOpacity: .96, fillRule: "evenodd" }
            : { color: "#cbd5e1", weight: 1.1, opacity: .75, fill: false },
        }).addTo(instance);
      })
      .catch(() => {});

    mapRef.current = instance;
    setMap(instance);
    return () => {
      live = false;
      mask?.remove();
      windRef.current?.destroy();
      windRef.current = null;
      instance.remove();
      mapRef.current = null;
      setMap(null);
    };
  }, []);

  useEffect(() => {
    if (!map) return;
    let layer: L.GeoJSON | null = null;
    let live = true;
    mapApi.basinBoundaries().then((collection) => {
      if (!live) return;
      layer = L.geoJSON(collection, {
        pane: BASIN_PANE,
        interactive: false,
        style: (feature) => {
          const id = String(feature?.properties?.basin_id ?? "");
          const visual = basinVisual(id, false);
          return { color: visual.color, weight: 1.15, opacity: .82, fillColor: visual.color, fillOpacity: .035 };
        },
      }).addTo(map);
    }).catch(() => {});
    return () => {
      live = false;
      layer?.remove();
    };
  }, [map]);

  const run = selectedRun(state);
  const validTime = effectiveSelectionTime(state);
  const variable = state.forecast.selectedVariableId;
  const fireAvailability = layerAvailability(satelliteCatalogue, "active_fire_observations");
  const activeFireProduct = satelliteCatalogue?.items.find((product) =>
    product.product_type === "SATELLITE_ACTIVE_FIRE" && product.blockers.length === 0) ?? null;
  const activeFireAvailable = fireAvailability?.state === "AVAILABLE" && Boolean(activeFireProduct);
  const effectiveObservationLayer = activeFireAvailable ? activeObservationLayer : null;
  const themes = useMemo(
    () => weatherThemesForRun(run, {
      activeFireObservations: activeFireAvailable,
      activeFireBlocker: fireAvailability?.blockers[0],
    }),
    [activeFireAvailable, fireAvailability?.blockers, run],
  );
  const selectedTheme = themes.find((theme) => theme.id === activeTheme) ?? themes[0];
  const tileUrl = !effectiveObservationLayer && run && validTime && variable && variable !== "wind_10m"
    ? mapApi.forecastTileUrl(run.run_id, variable, validTime)
    : null;

  useEffect(() => {
    if (!map || effectiveObservationLayer !== "active_fire_observations") return;
    let layer: L.GeoJSON | null = null;
    let live = true;
    mapApi.activeFireObservations().then((collection) => {
      if (!live) return;
      layer = L.geoJSON(collection, {
        pane: OBSERVATION_PANE,
        pointToLayer: (_feature, location) => L.marker(location, {
          pane: OBSERVATION_PANE,
          icon: L.divIcon({
            className: "weather-fire-observation",
            html: "<span aria-hidden=\"true\"></span>",
            iconSize: [20, 24],
            iconAnchor: [10, 20],
          }),
        }),
        onEachFeature: (feature, marker) => {
          const properties = feature.properties ?? {};
          const observed = String(properties.observed_at ?? properties.acq_date ?? "Время не указано");
          const confidence = String(properties.confidence ?? "—");
          marker.bindTooltip(`Наблюдаемый очаг · ${observed} · достоверность ${confidence}`);
        },
      }).addTo(map);
    }).catch((error) => {
      if (live) setObservationError(error instanceof Error ? error.message : "ACTIVE_FIRE_LAYER_UNAVAILABLE");
    });
    return () => {
      live = false;
      layer?.remove();
    };
  }, [effectiveObservationLayer, map]);

  useEffect(() => {
    windRef.current?.destroy();
    windRef.current = null;
    if (!map || !run || effectiveObservationLayer || variable !== "wind_10m" || !validTime) return;
    const controller = new WindParticleLayer(map);
    const request = new AbortController();
    controller.setReducedMotion(state.reducedMotion);
    windRef.current = controller;
    const bounds = map.getBounds();
    let live = true;
    mapApi.forecastVectors(
      run.run_id,
      variable,
      validTime,
      [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()],
      36,
      request.signal,
    ).then((payload) => {
      if (!live) return;
      const vectors = Array.isArray(payload.vectors) ? payload.vectors as WindVector[] : [];
      controller.setField(vectors);
      controller.start();
    }).catch(() => {});
    return () => {
      live = false;
      request.abort();
      controller.destroy();
      if (windRef.current === controller) windRef.current = null;
    };
  }, [effectiveObservationLayer, map, run, state.reducedMotion, validTime, variable]);

  return (
    <section className="weather-forecast-page">
      <header className="weather-forecast-header">
        <div>
          <span>AI-SU · Казахстан</span>
          <h1>Weather forecast</h1>
          <p>Оперативные метеополя для водного баланса, паводкового и энергетического анализа.</p>
        </div>
        <div className="weather-model-summary" aria-label="Сводка выбранной модели">
          <span>{state.capabilities?.models.find((item) => item.model_id === state.forecast.selectedModelId)?.provider ?? "—"}</span>
          <strong>{state.capabilities?.models.find((item) => item.model_id === state.forecast.selectedModelId)?.label ?? "Нет данных"}</strong>
          <small className="weather-model-horizon">Горизонт +{modelHorizon(run)} ч · {run?.valid_times.length ?? 0} сроков</small>
        </div>
      </header>

      <div className="weather-forecast-workbench">
        <aside className="weather-theme-rail" aria-label="Тематические слои прогноза">
          <div className="weather-theme-tabs">
            {themes.map((theme) => (
              <button
                type="button"
                key={theme.id}
                className={theme.id === activeTheme ? "active" : ""}
                onClick={() => setActiveTheme(theme.id)}
                style={{ "--theme-color": theme.color } as CSSProperties}
              >
                <i />
                <span><strong>{theme.title}</strong><small>{theme.description}</small></span>
              </button>
            ))}
          </div>

          <ForecastControls state={state} dispatch={dispatch} />

          <section className="weather-layer-list">
            <header><span>{selectedTheme.title}</span><b>{selectedTheme.layers.filter((layer) => layer.available).length}/{selectedTheme.layers.length}</b></header>
            {selectedTheme.layers.map((layer) => {
              const active = layer.kind === "observation"
                ? effectiveObservationLayer === layer.id
                : Boolean(layer.variableId && layer.variableId === variable);
              const activatable = Boolean(layer.variableId || layer.kind === "observation");
              return (
                <button
                  type="button"
                  key={layer.id}
                  className={active ? "active" : ""}
                  disabled={!layer.available || !activatable}
                  onClick={() => {
                    if (layer.kind === "observation") {
                      setObservationError("");
                      setActiveObservationLayer(active ? null : layer.id);
                    } else if (layer.variableId) {
                      setActiveObservationLayer(null);
                      dispatch({ type: "SET_VARIABLE", variableId: layer.variableId });
                    }
                  }}
                  title={layer.available ? layer.description : layer.blocker}
                >
                  <i style={{ background: layer.color }} />
                  <span><strong>{layer.title}</strong><small>{layer.description}</small>{!layer.available && <em className="weather-layer-blocker">{layer.blocker}</em>}</span>
                  <b>{layer.kind === "forecast" ? "FCST" : layer.kind === "derived" ? "CALC" : "OBS"}</b>
                </button>
              );
            })}
          </section>
          {capabilityError && <p className="weather-forecast-error" role="status">{capabilityError}</p>}
          {observationError && <p className="weather-forecast-error" role="status">{observationError}</p>}
        </aside>

        <main className="weather-map-stage">
          <div className="weather-map-caption">
            <span>{selectedTheme.title}</span>
            <strong>{effectiveObservationLayer
              ? "Наблюдаемые активные очаги"
              : selectedTheme.layers.find((layer) => layer.variableId === variable)?.title ?? variable ?? "Слой не выбран"}</strong>
            <small>{effectiveObservationLayer && activeFireProduct
              ? `${new Date(activeFireProduct.acquisition_datetime).toLocaleString("ru-RU", { timeZone: "UTC" })} UTC · ${activeFireProduct.provenance.provider ?? "источник не указан"}`
              : validTime ? `${new Date(validTime).toLocaleString("ru-RU", { timeZone: "UTC" })} UTC` : "Нет доступного срока"}</small>
          </div>
          <div ref={containerRef} className="weather-forecast-map" />
          <ForecastRasterLayer map={map} url={tileUrl} opacity={.72} />
          <ForecastLegend variableId={variable} />
          <ForecastTimeline state={state} dispatch={dispatch} />
        </main>
      </div>
    </section>
  );
}
