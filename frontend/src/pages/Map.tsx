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
  eoPlanPayload,
  mapApi,
  type MapFeature,
  type MapEvidenceRelation,
  type MapNetworkLink,
  type QgisPublishedLayer,
  type EOArtifact,
  type EOComparison,
  type EOProviderStatus,
} from "../api/map";
import {
  blockerCode,
  canonicalEntityId,
  executionState,
  isReservoirSelection,
  selectionState,
  type EOPlanSummary,
} from "./eoSelection";
import { agentHubApi } from "../api/agentHub";
import { filterRenderedRelations, relationTouchesEntity } from "./mapRelations";

import "./Map.css";

type BasemapModeV25 =
  | "street"
  | "satellite"
  | "hybrid";

const BASEMAP_PANE = "energy-basemap";
const QGIS_PANE = "energy-qgis";
const BASIN_BORDER_PANE = "energy-basin-border";
const ENERGY_NETWORK_PANE = "energy-network";
const APP_GEOMETRIES_PANE = "energy-app-geometries";
const APP_GEOMETRY_HIT_PANE = "energy-app-geometry-hit";
const HYBRID_LABELS_PANE = "energy-hybrid-labels";
const APP_MARKERS_PANE = "energy-app-markers";
const APP_TOOLTIPS_PANE = "energy-app-tooltips";
const SELECTED_GEOMETRY_PANE = "energy-selected-geometry";

const RELATION_META: Record<MapNetworkLink["relation_type"], {
  label: string; color: string; dashArray?: string;
}> = {
  HPP_STATION: { label: "ГЭС ↔ гидрология", color: "#f59e0b", dashArray: "7 7" },
  HPP_RIVER: { label: "ГЭС → река", color: "#f97316", dashArray: "4 6" },
  HPP_RESERVOIR: { label: "ГЭС → водохранилище", color: "#a855f7", dashArray: "4 6" },
  STATION_RIVER: { label: "Пост → река", color: "#22c55e", dashArray: "3 6" },
  RIVER_TRIBUTARY: { label: "Приток → река", color: "#06b6d4" },
  RIVER_FLOWS_INTO: { label: "Река → водный объект", color: "#0ea5e9" },
};

type MapCategory = MapFeature["category"];

const CATEGORY_META: Record<
  MapCategory,
  { label: string; color: string }
> = {
  hpp: { label: "ГЭС", color: "#2563eb" },
  station: { label: "Гидропосты / станции", color: "#16a34a" },
  reservoir: { label: "Водохранилища", color: "#0891b2" },
  river: { label: "Реки", color: "#0ea5e9" },
  river_point: { label: "Реки — representative points", color: "#38bdf8" },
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

function networkTooltip(link: MapNetworkLink) {
  const content = document.createElement("span");
  const label = document.createElement("strong");
  label.textContent = `${link.source_label} → ${link.target_label}`;
  content.append(label, document.createElement("br"));
  content.append(document.createTextNode(
    `${RELATION_META[link.relation_type]?.label ?? link.relation_type} · ${link.evidence_type}`
  ));
  if (link.shared_river) {
    content.append(document.createElement("br"));
    content.append(document.createTextNode(`Общая река: ${link.shared_river}`));
  }
  content.append(document.createElement("br"));
  content.append(document.createTextNode(
    `${link.rendering_mode ?? "SEMANTIC_RELATION"} · не физическая инфраструктура`
  ));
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
    feature.canonical_entity_id,
    feature.iri,
    ...(feature.aliases ?? []),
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
  const workspaceRef = useRef<HTMLDivElement>(null);
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerLayerRef = useRef<L.LayerGroup | null>(null);
  const applicationGeometryLayerRef = useRef<L.LayerGroup | null>(null);
  const physicalLayerRef = useRef<L.GeoJSON | null>(null);
  const selectedMarkerLayerRef = useRef<L.CircleMarker | null>(null);
  const basinBoundsRef = useRef<L.LatLngBounds | null>(null);
  const markersRef = useRef<Map<string, L.CircleMarker>>(new Map());

  const [features, setFeatures] = useState<MapFeature[]>([]);
  const publishedSnapshot = useRef<string | null>(null);
  const [networkLinks, setNetworkLinks] = useState<MapNetworkLink[]>([]);
  const [relationInventory, setRelationInventory] = useState<MapEvidenceRelation[]>([]);
  const [networkLinksEnabled, setNetworkLinksEnabled] = useState(true);
  const [activeRelationTypes, setActiveRelationTypes] = useState<Set<string>>(
    new Set(Object.keys(RELATION_META))
  );
  const [selectedRelationId, setSelectedRelationId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedGeometryState, setSelectedGeometryState] = useState<
    "idle" | "loading" | "validated" | "unavailable" | "error"
  >("idle");
  const [selectedGeometryMessage, setSelectedGeometryMessage] = useState("");
  const [graphDetails, setGraphDetails] = useState<any>(null);

  const [query, setQuery] = useState("");
  const [objectTypeFilter, setObjectTypeFilter] = useState("");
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

  const [basinBoundary, setBasinBoundary] =
    useState<GeoJSON.FeatureCollection | null>(null);
  const [basinBorderEnabled, setBasinBorderEnabled] = useState(true);
  const [basinBorderError, setBasinBorderError] = useState("");
  const [mapFullscreen, setMapFullscreen] = useState(false);

  const [selectedQgisLayers, setSelectedQgisLayers] =
    useState<Set<string>>(new Set());

  const [cursorPositionV25, setCursorPositionV25] =
    useState("");
  const [eoArtifacts, setEoArtifacts] = useState<EOArtifact[]>([]);
  const [eoComparisons, setEoComparisons] = useState<EOComparison[]>([]);
  const [selectedEoArtifact, setSelectedEoArtifact] = useState<string | null>(null);
  const [eoGeojson, setEoGeojson] = useState<any>(null);
  const [eoDate, setEoDate] = useState("2025-05-15");
  const [eoMessage, setEoMessage] = useState("");
  const [eoPlan, setEoPlan] = useState<EOPlanSummary | null>(null);
  const [lastEoPlanRequest, setLastEoPlanRequest] = useState<ReturnType<typeof eoPlanPayload> | null>(null);
  const [eoPlanPending, setEoPlanPending] = useState(false);
  const eoPlanRequestRef = useRef(0);
  const [eoProvider, setEoProvider] = useState<EOProviderStatus | null>(null);
  const [eoStatusLoadError, setEoStatusLoadError] = useState(false);

  useEffect(() => {
    mapApi.eoStatus().then((response) => {
      setEoProvider(response.provider);
    }).catch(() => setEoStatusLoadError(true));
    mapApi.eoArtifacts().then((response) => setEoArtifacts(response.artifacts)).catch(() => {});
    mapApi.eoComparisons().then((response) => setEoComparisons(response.comparisons)).catch(() => {});
  }, []);

  useEffect(() => {
    if (!selectedEoArtifact) { setEoGeojson(null); return; }
    let active = true;
    mapApi.eoArtifact(selectedEoArtifact).then((data) => { if (active) setEoGeojson(data); })
      .catch((cause) => { if (active) setEoMessage(String(cause)); });
    return () => { active = false; };
  }, [selectedEoArtifact]);


  useEffect(() => {
    mapApi
      .features()
      .then((response) => {
        setFeatures(response.data?.features ?? []);
        setNetworkLinks(response.data?.network_links ?? []);
        setRelationInventory(response.data?.evidence_relation_inventory ?? []);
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
    const check = async () => {
      try {
        const snapshot = await agentHubApi.snapshot();
        if (!active || !snapshot.snapshot_id) return;
        const previous = publishedSnapshot.current;
        publishedSnapshot.current = snapshot.snapshot_id;
        if (!previous || previous === snapshot.snapshot_id) return;
        const response = await mapApi.features();
        if (!active) return;
        setFeatures(response.data?.features ?? []);
        setNetworkLinks(response.data?.network_links ?? []);
        setRelationInventory(response.data?.evidence_relation_inventory ?? []);
      } catch {
        // The existing map remains usable if snapshot polling is unavailable.
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), 15000);
    return () => { active = false; window.clearInterval(timer); };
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

  useEffect(() => {
    let active = true;
    mapApi.basinBoundary()
      .then((boundary) => {
        if (active) setBasinBoundary(boundary);
      })
      .catch(() => {
        if (active) setBasinBorderError("Граница бассейна недоступна.");
      });
    return () => { active = false; };
  }, []);

  const selected = useMemo(
    () => features.find((feature) => feature.id === selectedId) ?? null,
    [features, selectedId]
  );
  const selectedRelation = useMemo(
    () => networkLinks.find((link) => link.id === selectedRelationId) ?? null,
    [networkLinks, selectedRelationId]
  );
  const visibleNetworkLinks = useMemo(
    () => filterRenderedRelations(networkLinks, networkLinksEnabled, activeRelationTypes),
    [activeRelationTypes, networkLinks, networkLinksEnabled]
  );
  const selectedCanonicalId = selected?.canonical_entity_id
    ?? canonicalEntityId(selected?.iri);
  const selectedEntityIri = selected?.iri
    ?? (selectedCanonicalId
      ? `https://aiforenergy.kz/id/entity/${selectedCanonicalId}`
      : null);

  useEffect(() => {
    selectedMarkerLayerRef.current?.remove();
    selectedMarkerLayerRef.current = null;
    const map = mapRef.current;
    if (!map || !selected) return;
    selectedMarkerLayerRef.current = L.circleMarker(
      [selected.lat, selected.lon],
      {
        ...markerStyle(selected, true),
        pane: SELECTED_GEOMETRY_PANE,
        radius: 13,
        interactive: false,
      }
    ).addTo(map);
    return () => {
      selectedMarkerLayerRef.current?.remove();
      selectedMarkerLayerRef.current = null;
    };
  }, [selected]);

  useEffect(() => {
    const map = mapRef.current;
    physicalLayerRef.current?.remove();
    physicalLayerRef.current = null;
    setSelectedGeometryMessage("");
    if (!map || !selected) {
      setSelectedGeometryState("idle");
      return;
    }
    if (!selectedEntityIri) {
      setSelectedGeometryState("unavailable");
      setSelectedGeometryMessage("У объекта нет canonical entity ID для spatial lookup.");
      return;
    }
    setSelectedGeometryState("loading");
    let active = true;
    mapApi.physicalGeometry(selectedEntityIri).then((representation) => {
      if (!active || !mapRef.current || representation.geometry_role !== "PHYSICAL_GEOMETRY"
          || representation.validation_status !== "VALIDATED") return;
      const layer = L.geoJSON(representation.geometry as GeoJSON.GeoJsonObject, {
        pane: SELECTED_GEOMETRY_PANE,
        interactive: false,
        pointToLayer: (_feature, latlng) => L.circleMarker(latlng, {
          pane: SELECTED_GEOMETRY_PANE, radius: 13, color: "#111827", weight: 4,
          fillColor: categoryMeta(selected.category).color, fillOpacity: 1,
        }),
        style: { color: "#f97316", weight: 5, opacity: 1,
          fillColor: "#fb923c", fillOpacity: .3 },
      }).addTo(mapRef.current);
      physicalLayerRef.current = layer;
      setSelectedGeometryState("validated");
      setSelectedGeometryMessage(
        `${representation.geometry_type} · ${representation.spatial_id ?? representation.geometry_id ?? "validated"}`
      );
      const bounds = layer.getBounds();
      if (bounds.isValid()) mapRef.current.fitBounds(bounds.pad(.15), { maxZoom: 13 });
    }).catch((cause) => {
      if (!active) return;
      const message = cause instanceof Error ? cause.message : "MISSING_GEOMETRY";
      setSelectedGeometryState(
        message.includes("MISSING_GEOMETRY") ? "unavailable" : "error"
      );
      setSelectedGeometryMessage(
        message.includes("MISSING_GEOMETRY")
          ? "Validated source-backed geometry недоступна; выделен только representative point."
          : `Geometry lookup failed: ${message}`
      );
    });
    return () => { active = false; physicalLayerRef.current?.remove(); physicalLayerRef.current = null; };
  }, [selected, selectedEntityIri]);

  useEffect(() => {
    eoPlanRequestRef.current += 1;
    setEoPlan(null);
    setLastEoPlanRequest(null);
    setEoPlanPending(false);
    setEoMessage("");
  }, [selected?.id, eoDate]);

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
      .filter((feature) => (!objectTypeFilter || feature.type.toLowerCase() === objectTypeFilter.toLowerCase())
        && searchText(feature).includes(q))
      .slice(0, 20);
  }, [query, visibleFeatures, objectTypeFilter]);

  const selectedQgisLayerNames = useMemo(
    () => qgisLayers
      .filter((layer) => selectedQgisLayers.has(layer.name))
      .map((layer) => layer.name),
    [qgisLayers, selectedQgisLayers]
  );
  const selectedEoDetails = eoArtifacts.find((item) => item.artifact_id === selectedEoArtifact) ?? null;

  const focusFeature = useCallback((feature: MapFeature) => {
    setSelectedRelationId(null);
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

  const focusRelation = useCallback((link: MapNetworkLink) => {
    setSelectedId(null);
    setGraphDetails(null);
    setSelectedRelationId(link.id);
    const map = mapRef.current;
    if (!map) return;
    const bounds = L.latLngBounds([
      [link.source_lat, link.source_lon],
      [link.target_lat, link.target_lon],
    ]);
    if (bounds.isValid()) map.fitBounds(bounds.pad(.3), { animate: true, maxZoom: 12 });
  }, []);

  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = L.map(mapContainerRef.current, {
      zoomControl: false,
      preferCanvas: true,
    }).setView([44.5, 77.5], 6);

    configurePane(map, BASEMAP_PANE, 200, "none");
    configurePane(map, QGIS_PANE, 300, "none");
    configurePane(map, BASIN_BORDER_PANE, 390, "none");
    configurePane(map, "energy-eo-derived", 370);
    configurePane(map, HYBRID_LABELS_PANE, 350, "none");
    // Relation hit targets sit above physical geometries but below point
    // markers, so river-aligned evidence paths remain clickable without
    // stealing clicks from HPP/station markers.
    configurePane(map, ENERGY_NETWORK_PANE, 460);
    configurePane(map, APP_GEOMETRIES_PANE, 420);
    configurePane(map, APP_GEOMETRY_HIT_PANE, 440);
    configurePane(map, APP_MARKERS_PANE, 480);
    configurePane(map, APP_TOOLTIPS_PANE, 650, "none");
    configurePane(map, SELECTED_GEOMETRY_PANE, 700, "none");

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
    const geometryLayer = L.layerGroup().addTo(map);
    const markerRegistry = markersRef.current;

    mapRef.current = map;
    markerLayerRef.current = layer;
    applicationGeometryLayerRef.current = geometryLayer;

    return () => {
      map.remove();
      mapRef.current = null;
      markerLayerRef.current = null;
      applicationGeometryLayerRef.current = null;
      markerRegistry.clear();
    };
  }, []);

  useEffect(() => {
    const updateFullscreen = () => {
      setMapFullscreen(document.fullscreenElement === workspaceRef.current);
      window.requestAnimationFrame(() => mapRef.current?.invalidateSize());
    };
    document.addEventListener("fullscreenchange", updateFullscreen);
    return () => document.removeEventListener("fullscreenchange", updateFullscreen);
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
    if (!map || !basinBorderEnabled || !basinBoundary) return;

    const halo = L.geoJSON(basinBoundary, {
      pane: BASIN_BORDER_PANE,
      interactive: false,
      style: { color: "#0f172a", weight: 6, opacity: 0.9, fill: false },
    }).addTo(map);
    const outline = L.geoJSON(basinBoundary, {
      pane: BASIN_BORDER_PANE,
      interactive: false,
      style: { color: "#67e8f9", weight: 3, opacity: 1, fill: false },
    }).addTo(map);
    basinBoundsRef.current = outline.getBounds();

    return () => {
      basinBoundsRef.current = null;
      outline.remove();
      halo.remove();
    };
  }, [basinBoundary, basinBorderEnabled]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !eoGeojson) return;
    const layer = L.geoJSON(eoGeojson, {
      pane: "energy-eo-derived",
      style: { color: "#06b6d4", weight: 2, fillColor: "#22d3ee", fillOpacity: 0.45 },
    }).addTo(map);
    return () => { layer.remove(); };
  }, [eoGeojson]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || visibleNetworkLinks.length === 0) return;
    const layer = L.layerGroup().addTo(map);
    for (const link of visibleNetworkLinks) {
      if (!link.geometry) continue;
      const meta = RELATION_META[link.relation_type];
      const selectedLink = link.id === selectedRelationId;
      const relatedToObject = relationTouchesEntity(link, selected?.iri);
      const select = (event: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(event);
        focusRelation(link);
      };
      L.geoJSON(link.geometry as GeoJSON.GeoJsonObject, {
        pane: ENERGY_NETWORK_PANE,
        interactive: true,
        bubblingMouseEvents: false,
        style: {
          color: meta?.color ?? "#f59e0b",
          weight: selectedLink ? 6 : relatedToObject ? 4 : 2.5,
          opacity: selectedLink || relatedToObject ? 1 : .72,
          dashArray: meta?.dashArray,
        },
      })
        .bindTooltip(networkTooltip(link), {
          direction: "top",
          pane: APP_TOOLTIPS_PANE,
        })
        .on("click", select)
        .addTo(layer);
      L.geoJSON(link.geometry as GeoJSON.GeoJsonObject, {
        pane: ENERGY_NETWORK_PANE,
        interactive: true,
        bubblingMouseEvents: false,
        style: { color: meta?.color ?? "#f59e0b", weight: 15, opacity: .001 },
      }).on("click", select).addTo(layer);
      if (selectedLink || relatedToObject) {
        for (const [lat, lon] of [
          [link.source_lat, link.source_lon], [link.target_lat, link.target_lon],
        ]) {
          L.circleMarker([lat, lon], {
            pane: SELECTED_GEOMETRY_PANE, radius: selectedLink ? 11 : 9,
            color: meta?.color ?? "#f59e0b", weight: selectedLink ? 4 : 3,
            fillColor: "#fff", fillOpacity: .92, interactive: false,
          }).addTo(layer);
        }
      }
      if (selectedLink) {
        const contextIris = new Set([
          link.shared_river_iri,
          link.relation_type === "HPP_RIVER" || link.relation_type === "HPP_RESERVOIR"
            ? link.target_iri : undefined,
        ].filter(Boolean));
        for (const feature of features) {
          if (!feature.iri || !contextIris.has(feature.iri) || !feature.geometry
              || feature.geometry_role !== "PHYSICAL_GEOMETRY") continue;
          L.geoJSON(feature.geometry as GeoJSON.GeoJsonObject, {
            pane: SELECTED_GEOMETRY_PANE, interactive: false,
            style: { color: meta?.color ?? "#f59e0b", weight: 6, opacity: .95,
              fillColor: meta?.color ?? "#f59e0b", fillOpacity: .2 },
          }).addTo(layer);
        }
      }
    }
    return () => {
      layer.remove();
    };
  }, [features, focusRelation, selected?.iri, selectedRelationId, visibleNetworkLinks]);

  useEffect(() => {
    const map = mapRef.current;
    const layer = applicationGeometryLayerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();

    for (const feature of visibleFeatures) {
      if (
        feature.geometry_role !== "PHYSICAL_GEOMETRY"
        || !feature.geometry
        || !["LineString", "MultiLineString", "Polygon", "MultiPolygon"].includes(
          feature.geometry.type
        )
      ) continue;

      const color = categoryMeta(feature.category).color;
      const select = (event: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(event);
        focusFeature(feature);
      };

      // The visible geometry remains faithful to its physical role.  A second,
      // almost transparent layer supplies a usable hit target for thin river
      // lines and polygon interiors without changing the displayed geometry.
      L.geoJSON(feature.geometry as GeoJSON.GeoJsonObject, {
        pane: APP_GEOMETRIES_PANE,
        interactive: true,
        bubblingMouseEvents: false,
        style: {
          color,
          weight: feature.geometry.type.includes("Line") ? 3 : 2,
          opacity: .92,
          fillColor: color,
          fillOpacity: feature.geometry.type.includes("Polygon") ? .18 : 0,
        },
      }).on("click", select).addTo(layer);

      L.geoJSON(feature.geometry as GeoJSON.GeoJsonObject, {
        pane: APP_GEOMETRY_HIT_PANE,
        interactive: true,
        bubblingMouseEvents: false,
        style: {
          color,
          weight: feature.geometry.type.includes("Line") ? 16 : 8,
          opacity: .001,
          fillColor: color,
          fillOpacity: feature.geometry.type.includes("Polygon") ? .001 : 0,
        },
      }).on("click", select).addTo(layer);
    }

    return () => {
      layer.clearLayers();
    };
  }, [focusFeature, visibleFeatures]);


  useEffect(() => {
    const map = mapRef.current;
    const layer = markerLayerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();
    markersRef.current.clear();

    const bounds: L.LatLngExpression[] = [];

    for (const feature of visibleFeatures) {
      const select = (event: L.LeafletMouseEvent) => {
        L.DomEvent.stopPropagation(event);
        focusFeature(feature);
      };
      L.circleMarker([feature.lat, feature.lon], {
        pane: APP_MARKERS_PANE,
        radius: 15,
        stroke: false,
        fill: true,
        fillOpacity: .001,
        interactive: true,
        bubblingMouseEvents: false,
      }).on("click", select).addTo(layer);

      const marker = L.circleMarker(
        [feature.lat, feature.lon],
        {
          ...markerStyle(feature, feature.id === selectedId),
          interactive: true,
          bubblingMouseEvents: false,
        }
      );

      marker
        .bindTooltip(
          featureTooltip(feature),
          {
            direction: "top",
            pane: APP_TOOLTIPS_PANE,
          }
        )
        .on("click", select)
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

  function toggleRelationType(relationType: string) {
    setActiveRelationTypes((current) => {
      const next = new Set(current);
      if (next.has(relationType)) next.delete(relationType);
      else next.add(relationType);
      return next;
    });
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

  function focusBasinBoundary() {
    const map = mapRef.current;
    const bounds = basinBoundsRef.current;
    if (map && bounds?.isValid()) {
      map.fitBounds(bounds.pad(0.04), { animate: true, maxZoom: 8 });
    }
  }

  function focusVisibleFeatures() {
    const map = mapRef.current;
    if (!map || !visibleFeatures.length) return;
    const bounds = L.latLngBounds(visibleFeatures.map((feature) => [feature.lat, feature.lon]));
    if (bounds.isValid()) map.fitBounds(bounds.pad(0.06), { animate: true, maxZoom: 9 });
  }

  async function toggleMapFullscreen() {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    try {
      if (document.fullscreenElement === workspace) {
        await document.exitFullscreen();
      } else {
        await workspace.requestFullscreen();
      }
    } catch {
      // The browser may deny fullscreen; the map remains usable in-page.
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
  const relationCounts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const link of networkLinks) {
      result[link.relation_type] = (result[link.relation_type] ?? 0) + 1;
    }
    return result;
  }, [networkLinks]);
  const blockedRelations = useMemo(
    () => relationInventory.filter((link) => link.map_status === "RELATION_EXISTS_SPATIAL_RENDER_BLOCKED"),
    [relationInventory]
  );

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

  const eoProviderStatus = eoProvider?.state;
  const eoCredentialsConfigured = eoProvider?.credentials_configured ?? false;
  const eoAssetIssue = Boolean(eoProvider?.asset_access_issue);
  const eoStatusLabel = eoStatusLoadError ? "Статус EO недоступен"
    : eoAssetIssue ? "STAC доступен · растр не подтверждён"
      : eoProviderStatus === "ASSET_ACCESS_READY" ? "STAC и растр проверены"
        : eoProviderStatus === "STAC_REACHABLE" ? "STAC доступен · только метаданные"
          : eoProviderStatus === "CONFIGURED" ? "Настроен · проверка не выполнена"
            : eoProviderStatus === "DISABLED" ? "Провайдер выключен"
              : eoProviderStatus === "ERROR" ? "STAC недоступен по последней проверке"
                : "Проверяем статус EO…";
  const selectedGraphDetails = selected?.iri && graphDetails?.iri === selected.iri ? graphDetails : null;
  const selectedIsEoWaterEntity = isReservoirSelection(selected, selectedGraphDetails);
  const eoSelectionState = selectionState(selected, selectedGraphDetails, eoPlan);
  const eoExecutionState = executionState(eoSelectionState, eoPlan, eoProvider);
  const eoBlocker = blockerCode(eoSelectionState, eoExecutionState, eoPlan);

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
            <span>Доказанные связи</span>
            <strong>{visibleNetworkLinks.length}</strong>
          </div>
        </div>
      </header>

      {error && <div className="energy-map-error">{error}</div>}

      {basinBorderError && <div className="energy-map-warning">{basinBorderError}</div>}

      {graphWarning && (
        <div className="energy-map-warning">
          DWH-карта доступна, но GraphDB-слой вернул предупреждение:
          {" "}
          {graphWarning}
        </div>
      )}

      <div className="energy-map-toolbar">
        <label className="energy-map-type-filter">Object type
          <select value={objectTypeFilter} onChange={(event) => setObjectTypeFilter(event.target.value)}>
            <option value="">All types</option>
            {["HydropowerPlant", "HydrologicalStation", "Reservoir", "Lake", "River", "Dam", "Basin"].map((type) =>
              <option key={type} value={type}>{type}</option>)}
          </select>
        </label>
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
                    <small>{feature.source} · {feature.geometry_role ?? "REPRESENTATIVE_POINT"}/{feature.geometry_type ?? "Point"} · {feature.iri ? "AOI check available" : "No canonical IRI"}</small>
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
            <label className={networkLinksEnabled ? "active" : ""}>
              <input
                type="checkbox"
                checked={networkLinksEnabled}
                disabled={networkLinks.length === 0}
                onChange={(event) => setNetworkLinksEnabled(event.target.checked)}
              />
              <i style={{ background: "#f59e0b" }} />
              <span className="energy-map-filter-name">Доказанные связи</span>
              <b>{visibleNetworkLinks.length}</b>
            </label>
            {Object.entries(RELATION_META).map(([key, meta]) => (
              <label key={key} className={networkLinksEnabled && activeRelationTypes.has(key) ? "active" : ""}>
                <input type="checkbox" checked={activeRelationTypes.has(key)}
                  disabled={!networkLinksEnabled || !(relationCounts[key] ?? 0)}
                  onChange={() => toggleRelationType(key)} />
                <i style={{ background: meta.color }} />
                <span className="energy-map-filter-name">{meta.label}</span>
                <b>{relationCounts[key] ?? 0}</b>
              </label>
            ))}
            <small className="energy-map-semantic-note">
              Evidence-backed semantic overlays. Snapping задаёт только точную отрисовку и не выводит identity. Линии не являются физической инфраструктурой.
            </small>
            {!!blockedRelations.length && (
              <details className="energy-map-relation-blockers">
                <summary>Не отображены: {blockedRelations.length} · показать blockers</summary>
                <div>
                  {blockedRelations.map((link) => (
                    <span key={link.id}>
                      <b>{RELATION_META[link.relation_type]?.label ?? link.relation_type}</b>
                      {link.source_label} → {link.target_label}
                      <code>{link.blocker ?? "RELATION_EXISTS_SPATIAL_RENDER_BLOCKED"}</code>
                    </span>
                  ))}
                </div>
              </details>
            )}
            <label className={basinBorderEnabled && basinBoundary ? "active" : ""}>
              <input
                type="checkbox"
                checked={basinBorderEnabled && Boolean(basinBoundary)}
                disabled={!basinBoundary}
                onChange={(event) => setBasinBorderEnabled(event.target.checked)}
              />
              <i style={{ background: "#67e8f9" }} />
              <span className="energy-map-filter-name">Граница Иле–Балхашского бассейна</span>
              <b>SHP</b>
            </label>
            <button
              type="button"
              className={basinBoundary && basinBorderEnabled ? "active" : ""}
              disabled={!basinBoundary || !basinBorderEnabled}
              onClick={focusBasinBoundary}
            >
              Показать бассейн целиком
            </button>
          </div>
        </div>
      </div>

      <div ref={workspaceRef} className="energy-map-workspace">
        <main className="energy-map-canvas">
          <div className="energy-map-view-actions" aria-label="Управление видом карты">
            <button type="button" onClick={focusVisibleFeatures} disabled={!visibleFeatures.length} title="Показать все видимые объекты">Все объекты</button>
            <button type="button" onClick={focusBasinBoundary} disabled={!basinBoundary || !basinBorderEnabled} title="Показать Иле–Балхашский бассейн">Бассейн</button>
            <button type="button" onClick={toggleMapFullscreen} title={mapFullscreen ? "Выйти из полноэкранного режима" : "Развернуть карту на весь экран"}>{mapFullscreen ? "Свернуть" : "Во весь экран"}</button>
          </div>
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
                <details className="energy-map-gis-layers">
                  <summary className="energy-map-gis-layers-head">
                    <strong>Слои QGIS</strong>
                    <span>{selectedQgisLayerNames.length} из {qgisLayers.length} · настроить</span>
                  </summary>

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
                </details>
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
            <section className="energy-map-eo-panel">
              <div className="energy-map-eo-heading">
                <span>EARTH OBSERVATION</span>
                <strong>Sentinel-2 · Copernicus</strong>
              </div>
              <div className={`energy-map-eo-status ${eoAssetIssue ? "partial" : eoProviderStatus === "ASSET_ACCESS_READY" ? "ready" : eoProviderStatus === "ERROR" || eoStatusLoadError ? "error" : "neutral"}`} role="status">
                <i aria-hidden="true" />
                <span>{eoStatusLabel}</span>
              </div>
              {eoAssetIssue && (
                <p className="energy-map-eo-note">
                  Последний тест подтвердил STAC, но чтение растра завершилось неудачей.
                  {eoProvider?.last_probe?.error_code === "UNCLASSIFIED_PREVIOUS_FAILURE"
                    ? " Стадия старого запуска не сохранена."
                    : eoProvider?.last_probe?.error_code
                      ? ` ${eoProvider.last_probe.error_code}${eoProvider.last_probe.stage ? ` · ${eoProvider.last_probe.stage}` : ""}.`
                      : ""}
                </p>
              )}
              <div className="energy-map-eo-facts">
                <span>Ключи S3: <b>{eoCredentialsConfigured ? "заданы" : "не заданы"}</b></span>
                <span>AOI: <b>{eoSelectionState}</b></span>
                <span>Исполнение: <b>{eoExecutionState ?? "BLOCKED"}</b></span>
              </div>
              <div className="energy-map-eo-selection">
                <strong>{selected ? selected.label : "Объект не выбран"}</strong>
                {selected && (
                  <>
                    <span>canonical_entity_id: <code>{selectedCanonicalId ?? "—"}</code></span>
                    <span>entity_type: <code>{selectedGraphDetails?.type ?? selected.type}</code></span>
                    <span>source: <code>{selected.source}</code></span>
                    <span>geometry_type маркера: <code>Point</code></span>
                    {eoPlan?.aoi?.geometry_type && <span>geometry_type validated AOI: <code>{eoPlan.aoi.geometry_type}</code></span>}
                    {eoPlan?.aoi?.aoi_role && <span>AOI role: <code>{eoPlan.aoi.aoi_role}</code></span>}
                    {eoPlan?.aoi?.aoi_role === "EO_ANALYSIS_ZONE" && (
                      <span>Речной коридор — зона поиска воды, не физическая береговая линия и не полная площадь реки.</span>
                    )}
                    {selectedGraphDetails?.type && selectedGraphDetails.type !== selected.type && (
                      <span>Тип на карте: <code>{selected.type}</code> · тип GraphDB: <code>{selectedGraphDetails.type}</code></span>
                    )}
                  </>
                )}
              </div>
              {basinBoundary && basinBorderEnabled && (
                <div className="energy-map-eo-selection energy-map-eo-geometry-source">
                  <strong>Бирюзовая геометрия · не AOI водохранилища</strong>
                  <span>layer: <code>energy-basin-border</code>{qgisEnabledV25 && selectedQgisLayers.has("ile_balkhash_basin") ? <> / <code>ile_balkhash_basin (WMS)</code></> : null}</span>
                  <span>feature_id: <code>{basinBoundary.features[0]?.id ?? "—"}</code></span>
                  <span>source: <code>mapshape/basin_data.shp</code></span>
                  <span>geometry_type: <code>{basinBoundary.features[0]?.geometry?.type ?? "—"}</code></span>
                  <span>canonical_entity_id: <code>—</code></span>
                </div>
              )}
              <label>Дата наблюдения <input type="date" value={eoDate} onChange={(event) => setEoDate(event.target.value)} /></label>
              <button type="button" disabled={!selected?.iri || !selectedCanonicalId || !selectedIsEoWaterEntity || eoPlanPending}
                title={!selected ? "Сначала выберите объект" : !selectedIsEoWaterEntity ? "EO-план доступен для водохранилища, озера или реки" : !selectedCanonicalId ? "У объекта нет canonical IRI" : "Проверить canonical водный объект и его AOI"}
                onClick={() => {
                if (!selected?.iri || !selectedCanonicalId || !selectedIsEoWaterEntity) return;
                const requestId = ++eoPlanRequestRef.current;
                setEoPlanPending(true);
                setEoMessage("");
                setLastEoPlanRequest(eoPlanPayload(selected.iri, eoDate));
                mapApi.eoPlan(selected.iri, eoDate).then((plan: EOPlanSummary) => {
                  if (requestId !== eoPlanRequestRef.current) return;
                  setEoPlan(plan);
                  setEoMessage(plan.reason ? `EO: ${plan.reason}` : "AOI проверена; для запуска требуется отдельный operator preview.");
                }).catch((cause) => {
                  if (requestId === eoPlanRequestRef.current) setEoMessage(String(cause));
                }).finally(() => {
                  if (requestId === eoPlanRequestRef.current) setEoPlanPending(false);
                });
              }}>{eoPlanPending ? "Проверяем AOI…" : "План EO для выбранного объекта"}</button>
              {eoMessage && <p role="status">{eoMessage}</p>}
              <span>Derived water extent · GeoJSON</span>
              {eoArtifacts.length ? eoArtifacts.map((artifact) => (
                <label key={artifact.artifact_id} title={`${artifact.operation} · ${artifact.source_scene_ids.join(", ")} · ${artifact.crs}`}>
                  <input type="checkbox" checked={selectedEoArtifact === artifact.artifact_id}
                    onChange={(event) => setSelectedEoArtifact(event.target.checked ? artifact.artifact_id : null)} />
                  {artifact.artifact_id}
                </label>
              )) : <small>Нет проверенных EO-слоёв.</small>}
              {selectedEoDetails?.scientific_details && (
                <div className="energy-map-eo-science">
                  <b className="energy-map-eo-badge">SURFACE AREA · NOT VOLUME</b>
                  <span>Scene: {selectedEoDetails.scientific_details.scene_id}</span>
                  <span>Date: {selectedEoDetails.scientific_details.acquisition_datetime}</span>
                  <span>NDWI threshold: {fmt(selectedEoDetails.scientific_details.threshold)}</span>
                  <span>Valid AOI: {fmt(selectedEoDetails.scientific_details.valid_pixel_ratio * 100)}%</span>
                  <span>Surface area: {fmt(selectedEoDetails.scientific_details.surface_area_km2)} km²</span>
                  <span>Validation: {selectedEoDetails.scientific_details.reference_validation_status}</span>
                  {selectedEoDetails.scientific_details.validation_metrics &&
                    Object.entries(selectedEoDetails.scientific_details.validation_metrics).map(([key, value]) =>
                      <span key={key}>{key}: {fmt(value)}</span>)}
                  <span>Backend: {selectedEoDetails.scientific_details.processing_backend}</span>
                  <small>Provenance: {selectedEoDetails.artifact_id} · SHA-256 {selectedEoDetails.checksum_sha256.slice(0, 16)}…</small>
                </div>
              )}
              {eoComparisons.map((item) => (
                <div className="energy-map-eo-science" key={item.comparison_id}>
                  <b className="energy-map-eo-badge">SURFACE AREA · NOT VOLUME</b>
                  <strong>Surface-water extent change</strong>
                  {item.observations.map((observation, index) =>
                    <span key={observation.scene.scene_id}>Date {index ? "B" : "A"}: {observation.scene.datetime} · Area {index ? "B" : "A"}: {fmt(observation.area_m2 / 1_000_000)} km²</span>)}
                  <span>Delta: {fmt(item.comparison.delta_area_m2 / 1_000_000)} km²</span>
                  <span>Relative change: {item.comparison.relative_change === null ? "—" : `${fmt(item.comparison.relative_change * 100)}%`}</span>
                  {item.cross_store?.stations?.map((station, index) => station.association && (
                    <div key={index}>
                      <span>Association: {station.association.evidence_state} · N={station.association.sample_size}</span>
                      <span>Period: {station.association.time_range.join(" – ")}</span>
                      <span>Pearson: {fmt(station.association.metrics.pearson)} · Spearman: {fmt(station.association.metrics.spearman)}</span>
                      <span>Tolerance: {fmt(station.association.metrics.matching_tolerance_hours)} h</span>
                      <small>Статистическая связь не доказывает причинность.</small>
                    </div>
                  ))}
                </div>
              ))}
              <small>Площадь поверхности ≠ объём воды. Облака и порог NDWI влияют на результат.</small>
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
          {selectedRelation ? (
            <div className="energy-relation-card">
              <span className="energy-relation-kicker">EVIDENCE RELATION</span>
              <h2>{RELATION_META[selectedRelation.relation_type]?.label ?? selectedRelation.relation_type}</h2>
              <div className="energy-relation-endpoints">
                <strong>{selectedRelation.source_label}</strong>
                <span>→</span>
                <strong>{selectedRelation.target_label}</strong>
              </div>
              <dl>
                <dt>Relation type</dt><dd>{selectedRelation.relation_type}</dd>
                <dt>Predicate</dt><dd>{selectedRelation.predicate}</dd>
                <dt>Evidence</dt><dd>{selectedRelation.evidence_type}</dd>
                <dt>Shared river</dt><dd>{selectedRelation.shared_river ?? "—"}</dd>
                <dt>Station role</dt><dd>{selectedRelation.station_role ?? "—"}</dd>
                <dt>Parameters</dt><dd>{selectedRelation.available_parameters?.join(", ") || "—"}</dd>
                <dt>Temporal validity</dt><dd>{selectedRelation.temporal_start || selectedRelation.temporal_end
                  ? `${selectedRelation.temporal_start ?? "—"} – ${selectedRelation.temporal_end ?? "—"}` : "—"}</dd>
                <dt>Rendering</dt><dd>{selectedRelation.rendering_mode ?? "—"}</dd>
                <dt>Provenance</dt><dd><code>{typeof selectedRelation.provenance === "string"
                  ? selectedRelation.provenance : JSON.stringify(selectedRelation.provenance)}</code></dd>
              </dl>
              <p>Это semantic analytical connection, не физическая инфраструктура.</p>
            </div>
          ) : !selected ? (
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

              <details className="energy-map-eo-debug">
                <summary>Debug / EO diagnostics</summary>
                <dl>
                  <dt>selected feature ID</dt><dd>{selected.id}</dd>
                  <dt>canonical_entity_id</dt><dd>{selectedCanonicalId ?? "—"}</dd>
                  <dt>IRI</dt><dd>{selected.iri ?? "—"}</dd>
                  <dt>label</dt><dd>{selected.label}</dd>
                  <dt>entity_type</dt><dd>{selectedGraphDetails?.type ?? selected.type}</dd>
                  <dt>source</dt><dd>{selected.source} ({selected.source_kind})</dd>
                  <dt>geometry_type</dt><dd>{selected.geometry_type ?? "Point"} (map marker)</dd>
                  <dt>latitude / longitude</dt><dd>{selected.lat.toFixed(6)} / {selected.lon.toFixed(6)}</dd>
                  <dt>feature source / layer</dt><dd>{selected.dataset} / {APP_MARKERS_PANE}</dd>
                  <dt>canonical_water_entity (EO)</dt><dd>{eoPlan?.aoi || eoPlan?.reason === "MISSING_GEOMETRY" || eoPlan?.reason === "MISSING_ANALYSIS_ZONE" ? "true" : eoPlan?.reason === "CANONICAL_RESERVOIR_REQUIRED" || eoPlan?.reason === "CANONICAL_WATER_ENTITY_REQUIRED" || eoPlan?.reason === "CANONICAL_ENTITY_NOT_FOUND" || eoPlan?.reason === "INVALID_CANONICAL_ENTITY" ? "false" : `UNVERIFIED (map candidate: ${String(selectedIsEoWaterEntity && Boolean(selectedCanonicalId))})`}</dd>
                  <dt>physical_geometry</dt><dd>{eoPlan?.aoi ? `${eoPlan.aoi.geometry_type ?? "Polygon"} · ${eoPlan.aoi.geometry_id ?? "validated"}` : eoSelectionState === "MISSING_GEOMETRY" ? "MISSING" : "NOT_VERIFIED"}</dd>
                  <dt>selection_highlight</dt><dd>{selectedGeometryState}: {selectedGeometryMessage || "marker selected"}</dd>
                  <dt>aoi_status</dt><dd>{eoSelectionState}</dd>
                  <dt>execution_status</dt><dd>{eoExecutionState ?? "BLOCKED"}</dd>
                  <dt>exact EO blocker</dt><dd>{eoBlocker ?? "NONE"}</dd>
                  <dt>/api/eo/plan body</dt><dd><code>{lastEoPlanRequest ? JSON.stringify(lastEoPlanRequest) : "NOT_SENT"}</code></dd>
                  {selected.canonical_entity_id && selected.canonical_entity_id !== selectedCanonicalId && (
                    <><dt>canonical ID consistency</dt><dd>API_ID_MISMATCH</dd></>
                  )}
                </dl>
              </details>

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
