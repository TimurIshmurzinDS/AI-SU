import L from "leaflet";
import "leaflet/dist/leaflet.css";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import {
  QGIS_WMS_PROXY_URL,
  mapApi,
  type MapFeature,
  type QgisPublishedLayer,
} from "../api/map";

import "./Map.css";

type BasemapModeV25 =
  | "street"
  | "satellite"
  | "hybrid";

const BASEMAP_PANE = "energy-basemap";
const QGIS_PANE = "energy-qgis";
const HYBRID_LABELS_PANE = "energy-hybrid-labels";
const APP_MARKERS_PANE = "energy-app-markers";
const APP_TOOLTIPS_PANE = "energy-app-tooltips";

type MapCategory = MapFeature["category"];

const CATEGORY_META: Record<
  MapCategory,
  { label: string; color: string }
> = {
  hpp: { label: "ГЭС", color: "#2563eb" },
  station: { label: "Гидропосты / станции", color: "#16a34a" },
  reservoir: { label: "Водохранилища", color: "#0891b2" },
  river: { label: "Реки", color: "#0ea5e9" },
  lake: { label: "Озёра", color: "#6366f1" },
  other: { label: "Другие объекты", color: "#64748b" },
};

function categoryMeta(category: string) {
  return CATEGORY_META[category as MapCategory] ?? CATEGORY_META.other;
}

function markerStyle(
  feature: MapFeature,
  selectedMarker = false
): L.CircleMarkerOptions {
  const meta = categoryMeta(feature.category);

  return {
    pane: APP_MARKERS_PANE,
    radius: selectedMarker ? 12 : 7,
    color: selectedMarker ? "#111827" : meta.color,
    weight: selectedMarker ? 4 : 2,
    fillColor: meta.color,
    fillOpacity: selectedMarker ? 1 : 0.82,
  };
}

function featureTooltip(feature: MapFeature) {
  const content = document.createElement("span");
  const label = document.createElement("strong");

  label.textContent = feature.label;
  content.append(label, document.createElement("br"));
  content.append(document.createTextNode(feature.category_label));

  return content;
}

function configurePane(
  map: L.Map,
  name: string,
  zIndex: number,
  pointerEvents?: "none"
) {
  const pane = map.getPane(name) ?? map.createPane(name);
  pane.style.zIndex = String(zIndex);
  if (pointerEvents) pane.style.pointerEvents = pointerEvents;
}

function fmt(value: unknown) {
  if (value === null || value === undefined || value === "") {
    return "—";
  }

  const numeric = Number(value);
  if (
    typeof value !== "boolean" &&
    Number.isFinite(numeric)
  ) {
    return new Intl.NumberFormat("ru-RU", {
      maximumFractionDigits: 5,
    }).format(numeric);
  }

  return String(value);
}

function searchText(feature: MapFeature) {
  return [
    feature.label,
    feature.type,
    feature.category_label,
    feature.dataset_label,
    feature.dataset,
    ...feature.properties.flatMap((property) => [
      property.label,
      property.key,
      property.value,
    ]),
  ]
    .map((value) => String(value ?? "").toLowerCase())
    .join(" ");
}

export default function MapPage() {
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerLayerRef = useRef<L.LayerGroup | null>(null);
  const markersRef = useRef<Map<string, L.CircleMarker>>(new Map());

  const [features, setFeatures] = useState<MapFeature[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [graphDetails, setGraphDetails] = useState<any>(null);

  const [query, setQuery] = useState("");
  const [activeCategories, setActiveCategories] = useState<Set<string>>(
    new Set(Object.keys(CATEGORY_META))
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [graphWarning, setGraphWarning] = useState("");

  const [basemapV25, setBasemapV25] =
    useState<BasemapModeV25>("satellite");

  const [qgisEnabledV25, setQgisEnabledV25] =
    useState(false);

  const [qgisLoading, setQgisLoading] =
    useState(true);

  const [qgisAvailable, setQgisAvailable] =
    useState(false);

  const [qgisError, setQgisError] =
    useState("");

  const [qgisLayers, setQgisLayers] =
    useState<QgisPublishedLayer[]>([]);

  const [qgisVersion, setQgisVersion] =
    useState("1.3.0");

  const [selectedQgisLayers, setSelectedQgisLayers] =
    useState<Set<string>>(new Set());

  const [cursorPositionV25, setCursorPositionV25] =
    useState("");


  useEffect(() => {
    mapApi
      .features()
      .then((response) => {
        setFeatures(response.data?.features ?? []);
        if (response.data?.graph_error) {
          setGraphWarning(response.data.graph_error);
        }
      })
      .catch((cause) => {
        setError(
          cause instanceof Error
            ? cause.message
            : "Не удалось загрузить карту"
        );
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    let active = true;

    mapApi
      .qgisStatus()
      .then((status) => {
        if (!active) return;

        const seen = new Set<string>();
        const publishedLayers = (status.layers ?? []).filter((layer) => {
          const name = layer?.name?.trim();
          if (!name || seen.has(name)) return false;
          seen.add(name);
          return true;
        });

        const available = Boolean(status.available);
        const diagnostic = status.error?.trim() ?? "";

        setQgisAvailable(available);
        setQgisVersion(status.wms_version?.trim() || "1.3.0");
        setQgisLayers(publishedLayers);
        setSelectedQgisLayers(
          new Set(publishedLayers.map((layer) => layer.name))
        );
        setQgisError(
          diagnostic || (
            available && publishedLayers.length === 0
              ? "GetCapabilities не содержит опубликованных WMS-слоёв."
              : available
                ? ""
                : "QGIS Server недоступен."
          )
        );

        if (!available) {
          setQgisEnabledV25(false);
        }
      })
      .catch((cause) => {
        if (!active) return;

        setQgisAvailable(false);
        setQgisLayers([]);
        setSelectedQgisLayers(new Set());
        setQgisEnabledV25(false);
        setQgisError(
          cause instanceof Error
            ? cause.message
            : "Не удалось проверить QGIS Server."
        );
      })
      .finally(() => {
        if (active) setQgisLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const selected = useMemo(
    () => features.find((feature) => feature.id === selectedId) ?? null,
    [features, selectedId]
  );

  const visibleFeatures = useMemo(
    () =>
      features.filter((feature) =>
        activeCategories.has(feature.category)
      ),
    [features, activeCategories]
  );

  const searchResults = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];

    return visibleFeatures
      .filter((feature) => searchText(feature).includes(q))
      .slice(0, 20);
  }, [query, visibleFeatures]);

  const selectedQgisLayerNames = useMemo(
    () => qgisLayers
      .filter((layer) => selectedQgisLayers.has(layer.name))
      .map((layer) => layer.name),
    [qgisLayers, selectedQgisLayers]
  );

  const focusFeature = useCallback((feature: MapFeature) => {
    setGraphDetails(null);
    setSelectedId(feature.id);

    const map = mapRef.current;
    if (map) {
      map.flyTo(
        [feature.lat, feature.lon],
        Math.max(map.getZoom(), 12),
        { duration: 0.7 }
      );
    }

    for (const candidate of features) {
      const marker = markersRef.current.get(candidate.id);
      if (!marker) continue;
      marker.setStyle(
        markerStyle(candidate, candidate.id === feature.id)
      );
    }
  }, [features]);

  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = L.map(mapContainerRef.current, {
      zoomControl: false,
      preferCanvas: true,
    }).setView([44.5, 77.5], 6);

    configurePane(map, BASEMAP_PANE, 200, "none");
    configurePane(map, QGIS_PANE, 300, "none");
    configurePane(map, HYBRID_LABELS_PANE, 350, "none");
    configurePane(map, APP_MARKERS_PANE, 450);
    configurePane(map, APP_TOOLTIPS_PANE, 650, "none");

    // V25 basemap switching owns the tile layer.

    L.control
      .zoom({ position: "topright" })
      .addTo(map);

    L.control
      .scale({
        imperial: false,
        metric: true,
        position: "bottomleft",
      })
      .addTo(map);

    map.on("mousemove", (event) => {
      setCursorPositionV25(
        `${event.latlng.lat.toFixed(5)}, `
        + `${event.latlng.lng.toFixed(5)}`
      );
    });

    map.on("mouseout", () => {
      setCursorPositionV25("");
    });

    const layer = L.layerGroup().addTo(map);
    const markerRegistry = markersRef.current;

    mapRef.current = map;
    markerLayerRef.current = layer;

    return () => {
      map.remove();
      mapRef.current = null;
      markerLayerRef.current = null;
      markerRegistry.clear();
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const baseLayer = basemapV25 === "street"
      ? L.tileLayer(
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
          attribution:
            '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
          maxZoom: 19,
          pane: BASEMAP_PANE,
        }
      )
      : L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/"
        + "World_Imagery/MapServer/tile/{z}/{y}/{x}",
        {
          attribution:
            "Tiles &copy; Esri — Source: Esri, Maxar, "
            + "Earthstar Geographics, and the GIS User Community",
          maxZoom: 19,
          pane: BASEMAP_PANE,
        }
      );

    baseLayer.addTo(map);

    const labelsLayer = basemapV25 === "hybrid"
      ? L.tileLayer(
        "https://{s}.basemaps.cartocdn.com/"
        + "light_only_labels/{z}/{x}/{y}{r}.png",
        {
          attribution:
            '&copy; <a href="https://www.openstreetmap.org/copyright">'
            + "OpenStreetMap</a> "
            + '&copy; <a href="https://carto.com/attributions">CARTO</a>',
          subdomains: "abcd",
          maxZoom: 20,
          pane: HYBRID_LABELS_PANE,
        }
      ).addTo(map)
      : null;

    return () => {
      baseLayer.remove();
      labelsLayer?.remove();
    };
  }, [basemapV25]);

  useEffect(() => {
    const map = mapRef.current;
    if (
      !map
      || !qgisEnabledV25
      || !qgisAvailable
      || selectedQgisLayerNames.length === 0
    ) {
      return;
    }

    const qgisLayer = L.tileLayer.wms(
      QGIS_WMS_PROXY_URL,
      {
        layers: selectedQgisLayerNames.join(","),
        format: "image/png",
        transparent: true,
        version: qgisVersion,
        opacity: 0.88,
        pane: QGIS_PANE,
      }
    ).addTo(map);

    return () => {
      qgisLayer.remove();
    };
  }, [qgisAvailable, qgisEnabledV25, qgisVersion, selectedQgisLayerNames]);


  useEffect(() => {
    const map = mapRef.current;
    const layer = markerLayerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();
    markersRef.current.clear();

    const bounds: L.LatLngExpression[] = [];

    for (const feature of visibleFeatures) {
      const marker = L.circleMarker(
        [feature.lat, feature.lon],
        markerStyle(feature, feature.id === selectedId)
      );

      marker
        .bindTooltip(
          featureTooltip(feature),
          {
            direction: "top",
            pane: APP_TOOLTIPS_PANE,
          }
        )
        .on("click", () => focusFeature(feature))
        .addTo(layer);

      markersRef.current.set(feature.id, marker);
      bounds.push([feature.lat, feature.lon]);
    }

    if (bounds.length && !selectedId) {
      map.fitBounds(bounds as L.LatLngBoundsExpression, {
        padding: [40, 40],
        maxZoom: 9,
      });
    }
  }, [focusFeature, visibleFeatures, selectedId]);

  useEffect(() => {
    if (!selected?.iri) return;

    let active = true;

    mapApi
      .graphEntity(selected.iri)
      .then((response) => {
        if (active) setGraphDetails(response.data);
      })
      .catch(() => {
        if (active) setGraphDetails(null);
      });

    return () => {
      active = false;
    };
  }, [selected?.iri]);

  function toggleCategory(category: string) {
    setActiveCategories((current) => {
      const next = new Set(current);

      if (next.has(category)) {
        next.delete(category);
      } else {
        next.add(category);
      }

      return next;
    });
  }

  function selectAllCategories() {
    setActiveCategories(
      new Set(Object.keys(CATEGORY_META))
    );
  }

  function clearCategories() {
    setActiveCategories(new Set());
  }

  function toggleQgisLayer(layerName: string) {
    const next = new Set(selectedQgisLayers);

    if (next.has(layerName)) {
      next.delete(layerName);
    } else {
      next.add(layerName);
    }

    setSelectedQgisLayers(next);

    if (next.size === 0) {
      setQgisEnabledV25(false);
    }
  }

  const propertyRows = useMemo(() => {
    if (!selected) return [];

    const base = selected.properties.map((property) => ({
      label: property.label,
      value: property.value,
      technical: property.key,
    }));

    if (!graphDetails?.properties) return base;

    const existing = new Set(
      base.map((item) =>
        `${item.label}:${String(item.value)}`
      )
    );

    for (const property of graphDetails.properties) {
      const candidate = {
        label: property.label,
        value: property.display_value,
        technical: property.predicate,
      };

      const key =
        `${candidate.label}:${String(candidate.value)}`;

      if (!existing.has(key)) {
        base.push(candidate);
        existing.add(key);
      }
    }

    return base;
  }, [selected, graphDetails]);

  const categoryCounts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const feature of features) {
      result[feature.category] =
        (result[feature.category] ?? 0) + 1;
    }
    return result;
  }, [features]);

  const qgisMasterDisabled =
    qgisLoading
    || !qgisAvailable
    || selectedQgisLayerNames.length === 0;

  const qgisMasterTitle = qgisLoading
    ? "Проверяем доступность QGIS Server"
    : !qgisAvailable
      ? qgisError || "QGIS Server недоступен"
      : selectedQgisLayerNames.length === 0
        ? "Выберите хотя бы один опубликованный GIS-слой"
        : "Включить или выключить QGIS WMS overlay";

  return (
    <div className="energy-map-page">
      <header className="energy-map-header">
        <div>
          <span className="energy-map-kicker">ENERGY MAP</span>
          <h1>Карта энергетических и гидрологических объектов</h1>
          <p>
            ГЭС, гидропосты, водохранилища, реки, озёра и другие
            объекты, для которых в DWH или GraphDB есть реальные координаты.
          </p>
        </div>

        <div className="energy-map-summary">
          <div>
            <span>Объектов</span>
            <strong>{features.length}</strong>
          </div>
          <div>
            <span>ГЭС</span>
            <strong>{categoryCounts.hpp ?? 0}</strong>
          </div>
          <div>
            <span>Гидропосты</span>
            <strong>{categoryCounts.station ?? 0}</strong>
          </div>
          <div>
            <span>Водоёмы</span>
            <strong>
              {(categoryCounts.reservoir ?? 0) +
                (categoryCounts.lake ?? 0)}
            </strong>
          </div>
        </div>
      </header>

      {error && <div className="energy-map-error">{error}</div>}

      {graphWarning && (
        <div className="energy-map-warning">
          DWH-карта доступна, но GraphDB-слой вернул предупреждение:
          {" "}
          {graphWarning}
        </div>
      )}

      <div className="energy-map-toolbar">
        <div className="energy-map-search">
          <span>⌕</span>
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Найти ГЭС, гидропост, реку, регион, ID объекта…"
          />

          {query && (
            <button onClick={() => setQuery("")}>×</button>
          )}

          {!!searchResults.length && (
            <div className="energy-map-search-results">
              {searchResults.map((feature) => (
                <button
                  key={feature.id}
                  onClick={() => {
                    focusFeature(feature);
                    setQuery(feature.label);
                  }}
                >
                  <i style={{ background: categoryMeta(feature.category).color }} />
                  <div>
                    <strong>{feature.label}</strong>
                    <span>
                      {feature.category_label}
                      {" · "}
                      {feature.dataset_label}
                    </span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="energy-map-layer-selector">
          <div className="energy-map-layer-head">
            <div>
              <small>APP DATA</small>
              <strong>Интерактивные объекты</strong>
              <span>
                Выбрано {activeCategories.size} из{" "}
                {Object.keys(CATEGORY_META).length}
              </span>
            </div>

            <div className="energy-map-layer-actions">
              <button type="button" onClick={selectAllCategories}>
                Все
              </button>
              <button type="button" onClick={clearCategories}>
                Снять все
              </button>
            </div>
          </div>

          <div className="energy-map-filters">
            {Object.entries(CATEGORY_META).map(([key, meta]) => (
              <label
                key={key}
                className={activeCategories.has(key) ? "active" : ""}
              >
                <input
                  type="checkbox"
                  checked={activeCategories.has(key)}
                  onChange={() => toggleCategory(key)}
                />
                <i style={{ background: meta.color }} />
                <span className="energy-map-filter-name">{meta.label}</span>
                <b>{categoryCounts[key] ?? 0}</b>
              </label>
            ))}
          </div>
        </div>
      </div>

      <div className="energy-map-workspace">
        <main className="energy-map-canvas">
          <div className="energy-map-gis-controls">
            <div className="energy-map-gis-title">
              <div>
                <span>GIS VIEW</span>
                <strong>Картографическая основа</strong>
              </div>

              <b>
                {basemapV25 === "street"
                  ? "OSM"
                  : basemapV25 === "satellite"
                    ? "SAT"
                    : "HYBRID"}
              </b>
            </div>

            <div className="energy-map-basemap-buttons">
              <button
                type="button"
                className={basemapV25 === "street" ? "active" : ""}
                onClick={() => setBasemapV25("street")}
              >
                <span className="gis-icon street">▦</span>
                <div>
                  <strong>Схема</strong>
                  <small>OpenStreetMap</small>
                </div>
              </button>

              <button
                type="button"
                className={basemapV25 === "satellite" ? "active" : ""}
                onClick={() => setBasemapV25("satellite")}
              >
                <span className="gis-icon satellite">◉</span>
                <div>
                  <strong>Спутник</strong>
                  <small>World imagery</small>
                </div>
              </button>

              <button
                type="button"
                className={basemapV25 === "hybrid" ? "active" : ""}
                onClick={() => setBasemapV25("hybrid")}
              >
                <span className="gis-icon hybrid">⌗</span>
                <div>
                  <strong>Гибрид</strong>
                  <small>Снимки + подписи</small>
                </div>
              </button>
            </div>

            <section className="energy-map-qgis-panel">
              <div className="energy-map-qgis-status-row">
                <div className="energy-map-qgis-identity">
                  <span className="qgis-mark">Q</span>
                  <div>
                    <small>QGIS SERVER</small>
                    <strong>WMS {qgisVersion}</strong>
                  </div>
                </div>

                <span
                  className={
                    `energy-map-qgis-badge ${
                      qgisLoading
                        ? "checking"
                        : qgisAvailable
                          ? "ready"
                          : "offline"
                    }`
                  }
                  title={qgisError || "QGIS Server доступен"}
                >
                  {qgisLoading
                    ? "CHECKING"
                    : qgisAvailable
                      ? "READY"
                      : "OFFLINE"}
                </span>
              </div>

              <label
                className={
                  `energy-map-qgis-master ${
                    qgisMasterDisabled ? "disabled" : "ready"
                  }`
                }
                title={qgisMasterTitle}
              >
                <input
                  type="checkbox"
                  checked={qgisEnabledV25}
                  disabled={qgisMasterDisabled}
                  onChange={(event) =>
                    setQgisEnabledV25(event.target.checked)
                  }
                />

                <div>
                  <strong>QGIS overlay</strong>
                  <small>
                    {qgisLoading
                      ? "Проверка сервера…"
                      : qgisAvailable
                        ? `${selectedQgisLayerNames.length} из ${qgisLayers.length} слоёв`
                        : "Сервер недоступен"}
                  </small>
                </div>
              </label>

              {qgisAvailable && (
                <div className="energy-map-gis-layers">
                  <div className="energy-map-gis-layers-head">
                    <strong>GIS LAYERS</strong>
                    <span>GetCapabilities</span>
                  </div>

                  {qgisLayers.length ? (
                    <div className="energy-map-gis-layer-list">
                      {qgisLayers.map((layer) => (
                        <label
                          key={layer.name}
                          className={
                            selectedQgisLayers.has(layer.name) ? "active" : ""
                          }
                          title={layer.name}
                        >
                          <input
                            type="checkbox"
                            checked={selectedQgisLayers.has(layer.name)}
                            onChange={() => toggleQgisLayer(layer.name)}
                          />
                          <span>
                            <strong>{layer.title || layer.name}</strong>
                            <small>{layer.name}</small>
                          </span>
                        </label>
                      ))}
                    </div>
                  ) : (
                    <div className="energy-map-gis-layers-empty">
                      Опубликованные слои не найдены.
                    </div>
                  )}
                </div>
              )}

              {!qgisLoading && qgisError && (
                <div
                  className={
                    `energy-map-qgis-diagnostic ${
                      qgisAvailable ? "warning" : "error"
                    }`
                  }
                  role="status"
                  title={qgisError}
                >
                  {qgisError}
                </div>
              )}
            </section>
          </div>

          <div className="energy-map-coordinate-readout">
            <span>EPSG:4326</span>
            <strong>{cursorPositionV25 || "—"}</strong>
          </div>
          {loading && (
            <div className="energy-map-loading">
              Загрузка объектов…
            </div>
          )}
          <div ref={mapContainerRef} className="leaflet-map" />
        </main>

        <aside className="energy-object-panel">
          {!selected ? (
            <div className="energy-object-empty">
              <span>⌖</span>
              <strong>Выберите объект</strong>
              <p>
                Нажмите на маркер или найдите объект через поиск.
                Карта автоматически приблизится к нему и откроет карточку.
              </p>
            </div>
          ) : (
            <>
              <div className="energy-object-head">
                <div
                  className="energy-object-dot"
                  style={{
                    background: categoryMeta(selected.category).color,
                  }}
                />
                <div>
                  <span>{selected.category_label}</span>
                  <h2>{selected.label}</h2>
                  <p>{selected.type}</p>
                </div>
              </div>

              <div className="energy-object-meta">
                <div>
                  <span>Источник</span>
                  <strong>{selected.source}</strong>
                </div>
                <div>
                  <span>Dataset</span>
                  <strong>{selected.dataset_label}</strong>
                </div>
                <div>
                  <span>Координаты</span>
                  <strong>
                    {selected.lat.toFixed(5)}, {selected.lon.toFixed(5)}
                  </strong>
                </div>
              </div>

              <div className="energy-object-section-title">
                Информация об объекте
              </div>

              <div className="energy-object-table-wrap">
                <table className="energy-object-table">
                  <tbody>
                    {propertyRows.map((property, index) => (
                      <tr key={`${property.technical}-${index}`}>
                        <th>
                          <strong>{property.label}</strong>
                          <small>{property.technical}</small>
                        </th>
                        <td>{fmt(property.value)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {!!graphDetails?.incoming?.length && (
                <>
                  <div className="energy-object-section-title">
                    Связи Knowledge Graph
                  </div>

                  <div className="energy-object-links">
                    {graphDetails.incoming.slice(0, 30).map(
                      (item: any, index: number) => (
                        <div key={index}>
                          <strong>{item.subject_label}</strong>
                          <span>{item.predicate_label}</span>
                        </div>
                      )
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
