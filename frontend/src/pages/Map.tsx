import L from "leaflet";
import "leaflet/dist/leaflet.css";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import {
  QGIS_WMS_PROXY_URL,
  eoPlanPayload,
  mapApi,
  type MapFeature,
  type MapEvidenceRelation,
  type MapNetworkLink,
  type QgisPublishedLayer,
  type EOArtifact,
  type EOEntityBundle,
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
const COUNTRY_MASK_PANE = "energy-country-mask";
const QGIS_PANE = "energy-qgis";
const REFERENCE_HYDRO_PANE = "energy-reference-hydro";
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

const MAP_COPY = {
  ru: {
    title: "Карта энергетических и гидрологических объектов", description: "ГЭС, гидропосты, водохранилища, реки, озёра и другие объекты с подтверждёнными координатами из DWH или GraphDB.", objects: "Объекты", gauges: "Гидропосты", evidenceRelations: "Подтверждённые связи", graphWarning: "Карта DWH доступна, но слой GraphDB вернул предупреждение:", objectType: "Тип объекта", allTypes: "Все типы", search: "Найти ГЭС, гидропост, реку, регион или ID объекта…", aoiAvailable: "доступна проверка AOI", noIri: "нет канонического IRI",
    interactive: "Интерактивные объекты", selectedCount: "Выбрано {{selected}} из {{total}}", all: "Все", clearAll: "Снять все", semanticNote: "Семантические слои подтверждены данными. Привязка определяет только точность отрисовки и не устанавливает идентичность. Линии не являются физической инфраструктурой.", hiddenRelations: "Не отображено: {{count}} · показать причины", basinBorder: "Граница Иле–Балхашского бассейна", referenceHydro: "Полная референсная гидрография", showBasin: "Показать бассейн целиком",
    viewControls: "Управление видом карты", allObjects: "Все объекты", allObjectsTitle: "Показать все видимые объекты", basin: "Бассейн", basinTitle: "Показать Иле–Балхашский бассейн", exitFullscreen: "Выйти из полноэкранного режима", enterFullscreen: "Развернуть карту на весь экран", collapse: "Свернуть", fullscreen: "Во весь экран", basemap: "Картографическая основа", street: "Схема", satellite: "Спутник", hybrid: "Гибрид", imageryLabels: "Снимки + подписи",
    qgisChecking: "Проверка сервера…", qgisAvailable: "QGIS Server доступен", qgisUnavailable: "QGIS Server недоступен", selectGisLayer: "Выберите хотя бы один опубликованный GIS-слой", toggleOverlay: "Включить или выключить слой QGIS WMS", layers: "слоёв", qgisLayers: "Слои QGIS", configure: "настроить", noPublishedLayers: "Опубликованные слои не найдены.",
    eoUnavailable: "Статус EO недоступен", eoRasterUnverified: "STAC доступен · растр не подтверждён", eoReady: "STAC и растр проверены", eoMetadataOnly: "STAC доступен · только метаданные", eoConfigured: "Настроен · проверка не выполнена", providerDisabled: "Провайдер выключен", stacError: "STAC недоступен по последней проверке", eoChecking: "Проверяем статус EO…", rasterFailure: "Последний тест подтвердил STAC, но чтение растра завершилось неудачей.", oldStageMissing: "Стадия предыдущего запуска не сохранена.", s3Keys: "Ключи S3", set: "заданы", notSet: "не заданы", execution: "Исполнение", noObject: "Объект не выбран", markerGeometry: "Тип геометрии маркера", riverCorridor: "Речной коридор — зона поиска воды, а не физическая береговая линия или полная площадь реки.", mapType: "Тип на карте", graphType: "тип GraphDB", basinGeometry: "Бирюзовая геометрия · не AOI водохранилища", observationDate: "Дата наблюдения", selectFirst: "Сначала выберите объект", eoWaterOnly: "EO-план доступен для водохранилища, озера или реки", noCanonicalIri: "У объекта нет канонического IRI", validateWaterAoi: "Проверить канонический водный объект и его AOI", aoiValidated: "AOI проверена; для запуска требуется отдельный предварительный просмотр оператором.", checkingAoi: "Проверяем AOI…", eoPlan: "План EO для выбранного объекта", noEoLayers: "Нет проверенных EO-слоёв.", correlationCaution: "Статистическая связь не доказывает причинность.", areaCaution: "Площадь поверхности не равна объёму воды. Облака и порог NDWI влияют на результат.", loadingObjects: "Загрузка объектов…",
    relationCard: "ПОДТВЕРЖДЁННАЯ СВЯЗЬ", relationType: "Тип связи", predicate: "Предикат", evidence: "Основание", sharedRiver: "Общая река", stationRole: "Роль гидропоста", parameters: "Параметры", temporalValidity: "Период действия", rendering: "Отрисовка", provenance: "Происхождение", nonPhysical: "Это семантическая аналитическая связь, а не физическая инфраструктура.", selectObject: "Выберите объект", selectObjectHint: "Нажмите на маркер или найдите объект через поиск. Карта приблизится к нему и откроет карточку.", source: "Источник", dataset: "Набор данных", coordinates: "Координаты", objectInfo: "Информация об объекте", graphLinks: "Связи графа знаний", commonRiver: "Общая река", notPhysicalShort: "не физическая инфраструктура",
    mapLoadError: "Не удалось загрузить карту.", noWmsLayers: "GetCapabilities не содержит опубликованных WMS-слоёв.", qgisCheckError: "Не удалось проверить QGIS Server.", basinError: "Граница бассейна недоступна.", missingEntityId: "У объекта нет канонического ID для пространственного поиска.", representativeOnly: "Подтверждённая исходными данными геометрия недоступна; выделена только репрезентативная точка.",
    categories: { hpp: "ГЭС", station: "Гидропосты / станции", reservoir: "Водохранилища", river: "Реки", river_point: "Реки — репрезентативные точки", lake: "Озёра", other: "Другие объекты" },
    relations: { HPP_STATION: "ГЭС ↔ гидрология", HPP_RIVER: "ГЭС → река", HPP_RESERVOIR: "ГЭС → водохранилище", STATION_RIVER: "Пост → река", RIVER_TRIBUTARY: "Приток → река", RIVER_FLOWS_INTO: "Река → водный объект" },
  },
  kk: {
    title: "Энергетикалық және гидрологиялық нысандар картасы", description: "DWH немесе GraphDB жүйесінде расталған координаттары бар СЭС, гидробекеттер, су қоймалары, өзендер, көлдер және басқа нысандар.", objects: "Нысандар", gauges: "Гидробекеттер", evidenceRelations: "Расталған байланыстар", graphWarning: "DWH картасы қолжетімді, бірақ GraphDB қабаты ескерту қайтарды:", objectType: "Нысан түрі", allTypes: "Барлық түрлер", search: "СЭС, гидробекет, өзен, өңір немесе нысан ID іздеу…", aoiAvailable: "AOI тексеруге болады", noIri: "канондық IRI жоқ",
    interactive: "Интерактивті нысандар", selectedCount: "{{total}} нысанның {{selected}}-і таңдалды", all: "Барлығы", clearAll: "Барлығын алып тастау", semanticNote: "Семантикалық қабаттар деректермен расталған. Байлау тек сызу дәлдігін анықтайды және сәйкестікті белгілемейді. Сызықтар физикалық инфрақұрылым емес.", hiddenRelations: "Көрсетілмеді: {{count}} · себептерін ашу", basinBorder: "Іле–Балқаш алабының шекарасы", referenceHydro: "Толық анықтамалық гидрография", showBasin: "Алапты толық көрсету",
    viewControls: "Карта көрінісін басқару", allObjects: "Барлық нысандар", allObjectsTitle: "Көрінетін барлық нысанды көрсету", basin: "Алап", basinTitle: "Іле–Балқаш алабын көрсету", exitFullscreen: "Толық экраннан шығу", enterFullscreen: "Картаны толық экранға ашу", collapse: "Жию", fullscreen: "Толық экран", basemap: "Картографиялық негіз", street: "Сұлба", satellite: "Спутник", hybrid: "Аралас", imageryLabels: "Суреттер + жазулар",
    qgisChecking: "Сервер тексерілуде…", qgisAvailable: "QGIS Server қолжетімді", qgisUnavailable: "QGIS Server қолжетімсіз", selectGisLayer: "Кемінде бір жарияланған GIS қабатын таңдаңыз", toggleOverlay: "QGIS WMS қабатын қосу немесе өшіру", layers: "қабат", qgisLayers: "QGIS қабаттары", configure: "баптау", noPublishedLayers: "Жарияланған қабаттар табылмады.",
    eoUnavailable: "EO күйі қолжетімсіз", eoRasterUnverified: "STAC қолжетімді · растр расталмаған", eoReady: "STAC пен растр тексерілді", eoMetadataOnly: "STAC қолжетімді · тек метадеректер", eoConfigured: "Бапталған · тексерілмеген", providerDisabled: "Провайдер өшірулі", stacError: "Соңғы тексеруде STAC қолжетімсіз", eoChecking: "EO күйі тексерілуде…", rasterFailure: "Соңғы тексеру STAC қолжетімді екенін растады, бірақ растрды оқу сәтсіз аяқталды.", oldStageMissing: "Алдыңғы іске қосу кезеңі сақталмаған.", s3Keys: "S3 кілттері", set: "берілген", notSet: "берілмеген", execution: "Орындалу", noObject: "Нысан таңдалмаған", markerGeometry: "Маркер геометриясының түрі", riverCorridor: "Өзен дәлізі — суды іздеу аймағы; ол физикалық жағалау сызығы немесе өзеннің толық ауданы емес.", mapType: "Картадағы түрі", graphType: "GraphDB түрі", basinGeometry: "Көгілдір геометрия · су қоймасының AOI емес", observationDate: "Бақылау күні", selectFirst: "Алдымен нысанды таңдаңыз", eoWaterOnly: "EO жоспары су қоймасы, көл немесе өзен үшін қолжетімді", noCanonicalIri: "Нысанның канондық IRI-і жоқ", validateWaterAoi: "Канондық су нысаны мен оның AOI-ін тексеру", aoiValidated: "AOI тексерілді; іске қосу үшін оператордың бөлек алдын ала қарауы қажет.", checkingAoi: "AOI тексерілуде…", eoPlan: "Таңдалған нысанға арналған EO жоспары", noEoLayers: "Тексерілген EO қабаттары жоқ.", correlationCaution: "Статистикалық байланыс себептілікті дәлелдемейді.", areaCaution: "Су бетінің ауданы су көлеміне тең емес. Бұлттар мен NDWI шегі нәтижеге әсер етеді.", loadingObjects: "Нысандар жүктелуде…",
    relationCard: "РАСТАЛҒАН БАЙЛАНЫС", relationType: "Байланыс түрі", predicate: "Предикат", evidence: "Негіздеме", sharedRiver: "Ортақ өзен", stationRole: "Гидробекет рөлі", parameters: "Параметрлер", temporalValidity: "Жарамдылық кезеңі", rendering: "Көрсету", provenance: "Шығу тегі", nonPhysical: "Бұл — физикалық инфрақұрылым емес, семантикалық аналитикалық байланыс.", selectObject: "Нысанды таңдаңыз", selectObjectHint: "Маркерді басыңыз немесе нысанды іздеу арқылы табыңыз. Карта оны жақындатып, карточкасын ашады.", source: "Дереккөз", dataset: "Деректер жиынтығы", coordinates: "Координаттар", objectInfo: "Нысан туралы ақпарат", graphLinks: "Білім графының байланыстары", commonRiver: "Ортақ өзен", notPhysicalShort: "физикалық инфрақұрылым емес",
    mapLoadError: "Картаны жүктеу мүмкін болмады.", noWmsLayers: "GetCapabilities жарияланған WMS қабаттарын қамтымайды.", qgisCheckError: "QGIS Server тексеру мүмкін болмады.", basinError: "Алап шекарасы қолжетімсіз.", missingEntityId: "Нысанның кеңістіктік іздеуге арналған канондық ID-і жоқ.", representativeOnly: "Бастапқы деректермен расталған геометрия қолжетімсіз; тек репрезентативті нүкте белгіленді.",
    categories: { hpp: "СЭС", station: "Гидробекеттер / станциялар", reservoir: "Су қоймалары", river: "Өзендер", river_point: "Өзендер — репрезентативті нүктелер", lake: "Көлдер", other: "Басқа нысандар" },
    relations: { HPP_STATION: "СЭС ↔ гидрология", HPP_RIVER: "СЭС → өзен", HPP_RESERVOIR: "СЭС → су қоймасы", STATION_RIVER: "Бекет → өзен", RIVER_TRIBUTARY: "Сала → өзен", RIVER_FLOWS_INTO: "Өзен → су нысаны" },
  },
  en: {
    title: "Energy and Hydrology Map", description: "Hydropower plants, gauges, reservoirs, rivers, lakes, and other objects with validated coordinates in DWH or GraphDB.", objects: "Objects", gauges: "Gauges", evidenceRelations: "Validated relations", graphWarning: "The DWH map is available, but the GraphDB layer returned a warning:", objectType: "Object type", allTypes: "All types", search: "Find a plant, gauge, river, region, or object ID…", aoiAvailable: "AOI check available", noIri: "no canonical IRI",
    interactive: "Interactive objects", selectedCount: "{{selected}} of {{total}} selected", all: "All", clearAll: "Clear all", semanticNote: "Semantic overlays are evidence-backed. Snapping controls rendering precision only and does not establish identity. Lines do not represent physical infrastructure.", hiddenRelations: "Not shown: {{count}} · show reasons", basinBorder: "Ile–Balkhash basin boundary", referenceHydro: "Complete reference hydrography", showBasin: "Show entire basin",
    viewControls: "Map view controls", allObjects: "All objects", allObjectsTitle: "Show all visible objects", basin: "Basin", basinTitle: "Show the Ile–Balkhash basin", exitFullscreen: "Exit fullscreen", enterFullscreen: "Open map fullscreen", collapse: "Collapse", fullscreen: "Fullscreen", basemap: "Basemap", street: "Street", satellite: "Satellite", hybrid: "Hybrid", imageryLabels: "Imagery + labels",
    qgisChecking: "Checking server…", qgisAvailable: "QGIS Server is available", qgisUnavailable: "QGIS Server is unavailable", selectGisLayer: "Select at least one published GIS layer", toggleOverlay: "Enable or disable the QGIS WMS overlay", layers: "layers", qgisLayers: "QGIS layers", configure: "configure", noPublishedLayers: "No published layers found.",
    eoUnavailable: "EO status unavailable", eoRasterUnverified: "STAC available · raster not verified", eoReady: "STAC and raster verified", eoMetadataOnly: "STAC available · metadata only", eoConfigured: "Configured · not checked", providerDisabled: "Provider disabled", stacError: "STAC unavailable in the latest check", eoChecking: "Checking EO status…", rasterFailure: "The latest test reached STAC, but raster access failed.", oldStageMissing: "The previous run stage was not recorded.", s3Keys: "S3 keys", set: "configured", notSet: "not configured", execution: "Execution", noObject: "No object selected", markerGeometry: "Marker geometry type", riverCorridor: "The river corridor is a water-search zone, not a physical shoreline or the full river area.", mapType: "Map type", graphType: "GraphDB type", basinGeometry: "Cyan geometry · not a reservoir AOI", observationDate: "Observation date", selectFirst: "Select an object first", eoWaterOnly: "An EO plan is available for a reservoir, lake, or river", noCanonicalIri: "The object has no canonical IRI", validateWaterAoi: "Validate the canonical water object and its AOI", aoiValidated: "AOI validated; a separate operator preview is required before execution.", checkingAoi: "Checking AOI…", eoPlan: "EO plan for selected object", noEoLayers: "No validated EO layers.", correlationCaution: "Statistical association does not prove causation.", areaCaution: "Surface area is not water volume. Clouds and the NDWI threshold affect the result.", loadingObjects: "Loading objects…",
    relationCard: "EVIDENCE RELATION", relationType: "Relation type", predicate: "Predicate", evidence: "Evidence", sharedRiver: "Shared river", stationRole: "Station role", parameters: "Parameters", temporalValidity: "Temporal validity", rendering: "Rendering", provenance: "Provenance", nonPhysical: "This is a semantic analytical relation, not physical infrastructure.", selectObject: "Select an object", selectObjectHint: "Click a marker or find an object through search. The map will zoom to it and open its details.", source: "Source", dataset: "Dataset", coordinates: "Coordinates", objectInfo: "Object information", graphLinks: "Knowledge Graph relations", commonRiver: "Shared river", notPhysicalShort: "not physical infrastructure",
    mapLoadError: "Unable to load the map.", noWmsLayers: "GetCapabilities does not contain published WMS layers.", qgisCheckError: "Unable to check QGIS Server.", basinError: "The basin boundary is unavailable.", missingEntityId: "The object has no canonical entity ID for spatial lookup.", representativeOnly: "Validated source-backed geometry is unavailable; only the representative point is highlighted.",
    categories: { hpp: "Hydropower plants", station: "Gauges / stations", reservoir: "Reservoirs", river: "Rivers", river_point: "Rivers — representative points", lake: "Lakes", other: "Other objects" },
    relations: { HPP_STATION: "Plant ↔ hydrology", HPP_RIVER: "Plant → river", HPP_RESERVOIR: "Plant → reservoir", STATION_RIVER: "Gauge → river", RIVER_TRIBUTARY: "Tributary → river", RIVER_FLOWS_INTO: "River → water body" },
  },
} as const;

type MapCopy = (typeof MAP_COPY)[keyof typeof MAP_COPY];

function categoryLabel(category: string, copy: MapCopy) {
  return copy.categories[category as keyof typeof copy.categories] ?? copy.categories.other;
}

function relationLabel(relationType: string, copy: MapCopy) {
  return copy.relations[relationType as keyof typeof copy.relations] ?? relationType;
}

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

function featureTooltip(feature: MapFeature, copy: MapCopy) {
  const content = document.createElement("span");
  const label = document.createElement("strong");

  label.textContent = feature.label;
  content.append(label, document.createElement("br"));
  content.append(document.createTextNode(categoryLabel(feature.category, copy)));

  return content;
}

function networkTooltip(link: MapNetworkLink, copy: MapCopy) {
  const content = document.createElement("span");
  const label = document.createElement("strong");
  label.textContent = `${link.source_label} → ${link.target_label}`;
  content.append(label, document.createElement("br"));
  content.append(document.createTextNode(
    `${relationLabel(link.relation_type, copy)} · ${link.evidence_type}`
  ));
  if (link.shared_river) {
    content.append(document.createElement("br"));
    content.append(document.createTextNode(`${copy.commonRiver}: ${link.shared_river}`));
  }
  content.append(document.createElement("br"));
  content.append(document.createTextNode(
    `${link.rendering_mode ?? "SEMANTIC_RELATION"} · ${copy.notPhysicalShort}`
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
  const [searchParams] = useSearchParams();
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const copy = MAP_COPY[language];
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
  const [referenceHydrography, setReferenceHydrography] = useState<GeoJSON.FeatureCollection | null>(null);
  const [referenceHydroEnabled, setReferenceHydroEnabled] = useState(true);
  const [mapFullscreen, setMapFullscreen] = useState(false);

  const [selectedQgisLayers, setSelectedQgisLayers] =
    useState<Set<string>>(new Set());

  const [cursorPositionV25, setCursorPositionV25] =
    useState("");
  const [eoArtifacts, setEoArtifacts] = useState<EOArtifact[]>([]);
  const [eoEntityBundle, setEoEntityBundle] = useState<EOEntityBundle | null>(null);
  const [eoComparisons, setEoComparisons] = useState<EOComparison[]>([]);
  const [selectedEoArtifact, setSelectedEoArtifact] = useState<string | null>(
    searchParams.get("eo_artifact"),
  );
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
            : copy.mapLoadError
        );
      })
      .finally(() => setLoading(false));
  }, [copy.mapLoadError]);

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
              ? copy.noWmsLayers
              : available
                ? ""
                : copy.qgisUnavailable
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
            : copy.qgisCheckError
        );
      })
      .finally(() => {
        if (active) setQgisLoading(false);
      });

    return () => {
      active = false;
    };
  }, [copy.noWmsLayers, copy.qgisCheckError, copy.qgisUnavailable]);

  useEffect(() => {
    let active = true;
    mapApi.basinBoundary()
      .then((boundary) => {
        if (active) setBasinBoundary(boundary);
      })
      .catch(() => {
        if (active) setBasinBorderError(copy.basinError);
      });
    return () => { active = false; };
  }, [copy.basinError]);

  useEffect(() => {
    let active = true;
    mapApi.referenceHydrography()
      .then((response) => {
        if (active) setReferenceHydrography(response.data ?? null);
      })
      .catch(() => {
        if (active) setReferenceHydroEnabled(false);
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
    let active = true;
    setEoEntityBundle(null);
    setEoArtifacts([]);
    if (!selectedCanonicalId) {
      setSelectedEoArtifact(null);
      return () => { active = false; };
    }
    mapApi.eoEntity(selectedCanonicalId).then((bundle) => {
      if (!active) return;
      setEoEntityBundle(bundle);
      setEoArtifacts(bundle.artifacts);
      setSelectedEoArtifact((current) => {
        if (current && bundle.artifacts.some((item) => item.artifact_id === current)) {
          return current;
        }
        return bundle.artifacts[0]?.artifact_id ?? null;
      });
    }).catch((cause) => {
      if (!active) return;
      setSelectedEoArtifact(null);
      setEoMessage(`EO entity coverage: ${String(cause)}`);
    });
    return () => { active = false; };
  }, [selectedCanonicalId]);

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
      setSelectedGeometryMessage(copy.missingEntityId);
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
          ? copy.representativeOnly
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
      minZoom: 4,
      maxBounds: L.latLngBounds([39.8, 45.0], [56.3, 88.5]),
      maxBoundsViscosity: 1,
    }).setView([44.5, 77.5], 6);

    configurePane(map, BASEMAP_PANE, 200, "none");
    configurePane(map, QGIS_PANE, 300, "none");
    // The inverse country mask must sit above every data/EO/QGIS pane so no
    // geometry can leak outside Kazakhstan. It is non-interactive and has a
    // transparent country-shaped hole, so in-country objects remain clickable.
    configurePane(map, COUNTRY_MASK_PANE, 800, "none");
    configurePane(map, BASIN_BORDER_PANE, 390, "none");
    configurePane(map, REFERENCE_HYDRO_PANE, 400, "none");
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
    let countryMaskLayer: L.GeoJSON | null = null;
    let active = true;
    fetch("/data/kazakhstan-map-mask.geojson")
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json() as Promise<GeoJSON.FeatureCollection>;
      })
      .then((boundary) => {
        if (!active) return;
        countryMaskLayer = L.geoJSON(boundary, {
          pane: COUNTRY_MASK_PANE,
          interactive: false,
          style: (feature) => feature?.properties?.role === "OUTSIDE_KAZAKHSTAN_MASK"
            ? {
              stroke: false,
              fill: true,
              fillColor: "#071820",
              fillOpacity: 1,
              fillRule: "evenodd",
            }
            : {
              color: "#67e8f9",
              weight: 1.4,
              opacity: 0.9,
              fill: false,
            },
        }).addTo(map);
      })
      .catch(() => {
        // maxBounds still prevents navigation outside Kazakhstan when the
        // static mask asset is temporarily unavailable.
      });
    const markerRegistry = markersRef.current;

    mapRef.current = map;
    markerLayerRef.current = layer;
    applicationGeometryLayerRef.current = geometryLayer;

    return () => {
      active = false;
      countryMaskLayer?.remove();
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
    if (!map || !referenceHydroEnabled || !referenceHydrography) return;
    const renderer = L.canvas({ padding: 0.35, pane: REFERENCE_HYDRO_PANE });
    const layer = L.geoJSON(referenceHydrography, {
      pane: REFERENCE_HYDRO_PANE,
      interactive: false,
      style: (feature) => {
        const kind = String(feature?.properties?.feature_type ?? "");
        if (kind === "river_reach") {
          return { color: "#38bdf8", weight: 1, opacity: 0.62, fill: false, renderer };
        }
        return {
          color: "#22d3ee", weight: 0.8, opacity: 0.75,
          fillColor: "#0284c7", fillOpacity: kind === "reservoir_polygon" ? 0.32 : 0.2,
          renderer,
        };
      },
    }).addTo(map);
    return () => { layer.remove(); renderer.remove(); };
  }, [referenceHydroEnabled, referenceHydrography]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !eoGeojson) return;
    const layer = L.geoJSON(eoGeojson, {
      pane: "energy-eo-derived",
      style: { color: "#06b6d4", weight: 2, fillColor: "#22d3ee", fillOpacity: 0.45 },
    }).addTo(map);
    const bounds = layer.getBounds();
    if (bounds.isValid()) map.fitBounds(bounds.pad(0.12), { animate: false, maxZoom: 13 });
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
        .bindTooltip(networkTooltip(link, copy), {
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
  }, [features, focusRelation, selected?.iri, selectedRelationId, visibleNetworkLinks, copy]);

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
          featureTooltip(feature, copy),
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
  }, [focusFeature, visibleFeatures, selectedId, copy]);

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
    ? copy.qgisChecking
    : !qgisAvailable
      ? qgisError || copy.qgisUnavailable
      : selectedQgisLayerNames.length === 0
        ? copy.selectGisLayer
        : copy.toggleOverlay;

  const eoProviderStatus = eoProvider?.state;
  const eoCredentialsConfigured = eoProvider?.credentials_configured ?? false;
  const eoAssetIssue = Boolean(eoProvider?.asset_access_issue);
  const eoStatusLabel = eoStatusLoadError ? copy.eoUnavailable
    : eoAssetIssue ? copy.eoRasterUnverified
      : eoProviderStatus === "ASSET_ACCESS_READY" ? copy.eoReady
        : eoProviderStatus === "STAC_REACHABLE" ? copy.eoMetadataOnly
          : eoProviderStatus === "CONFIGURED" ? copy.eoConfigured
            : eoProviderStatus === "DISABLED" ? copy.providerDisabled
              : eoProviderStatus === "ERROR" ? copy.stacError
                : copy.eoChecking;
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
          <h1>{copy.title}</h1>
          <p>{copy.description}</p>
        </div>

        <div className="energy-map-summary">
          <div>
            <span>{copy.objects}</span>
            <strong>{features.length}</strong>
          </div>
          <div>
            <span>ГЭС</span>
            <strong>{categoryCounts.hpp ?? 0}</strong>
          </div>
          <div>
            <span>{copy.gauges}</span>
            <strong>{categoryCounts.station ?? 0}</strong>
          </div>
          <div>
            <span>{copy.evidenceRelations}</span>
            <strong>{visibleNetworkLinks.length}</strong>
          </div>
        </div>
      </header>

      {error && <div className="energy-map-error">{error}</div>}

      {basinBorderError && <div className="energy-map-warning">{basinBorderError}</div>}

      {graphWarning && (
        <div className="energy-map-warning">
          {copy.graphWarning}
          {" "}
          {graphWarning}
        </div>
      )}

      <div className="energy-map-toolbar">
        <label className="energy-map-type-filter">{copy.objectType}
          <select value={objectTypeFilter} onChange={(event) => setObjectTypeFilter(event.target.value)}>
            <option value="">{copy.allTypes}</option>
            {["HydropowerPlant", "HydrologicalStation", "Reservoir", "Lake", "River", "Dam", "Basin"].map((type) =>
              <option key={type} value={type}>{type}</option>)}
          </select>
        </label>
        <div className="energy-map-search">
          <span>⌕</span>
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={copy.search}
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
                      {categoryLabel(feature.category, copy)}
                      {" · "}
                      {feature.dataset_label}
                    </span>
                    <small>{feature.source} · {feature.geometry_role ?? "REPRESENTATIVE_POINT"}/{feature.geometry_type ?? "Point"} · {feature.iri ? copy.aoiAvailable : copy.noIri}</small>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <details className="energy-map-layer-selector">
          <summary className="energy-map-layer-head">
            <div>
              <small>APP DATA</small>
              <strong>{copy.interactive}</strong>
              <span>
                {copy.selectedCount.replace("{{selected}}", String(activeCategories.size)).replace("{{total}}", String(Object.keys(CATEGORY_META).length))}
              </span>
            </div>
          </summary>

          <div className="energy-map-layer-body">
            <div className="energy-map-layer-actions">
              <button type="button" onClick={selectAllCategories}>
                {copy.all}
              </button>
              <button type="button" onClick={clearCategories}>
                {copy.clearAll}
              </button>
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
                <span className="energy-map-filter-name">{categoryLabel(key, copy)}</span>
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
              <span className="energy-map-filter-name">{copy.evidenceRelations}</span>
              <b>{visibleNetworkLinks.length}</b>
            </label>
            {Object.entries(RELATION_META).map(([key, meta]) => (
              <label key={key} className={networkLinksEnabled && activeRelationTypes.has(key) ? "active" : ""}>
                <input type="checkbox" checked={activeRelationTypes.has(key)}
                  disabled={!networkLinksEnabled || !(relationCounts[key] ?? 0)}
                  onChange={() => toggleRelationType(key)} />
                <i style={{ background: meta.color }} />
                <span className="energy-map-filter-name">{relationLabel(key, copy)}</span>
                <b>{relationCounts[key] ?? 0}</b>
              </label>
            ))}
            <small className="energy-map-semantic-note">
              {copy.semanticNote}
            </small>
            {!!blockedRelations.length && (
              <details className="energy-map-relation-blockers">
                <summary>{copy.hiddenRelations.replace("{{count}}", String(blockedRelations.length))}</summary>
                <div>
                  {blockedRelations.map((link) => (
                    <span key={link.id}>
                      <b>{relationLabel(link.relation_type, copy)}</b>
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
              <span className="energy-map-filter-name">{copy.basinBorder}</span>
              <b>SHP</b>
            </label>
            <label className={referenceHydroEnabled && referenceHydrography ? "active" : ""}>
              <input
                type="checkbox"
                checked={referenceHydroEnabled && Boolean(referenceHydrography)}
                disabled={!referenceHydrography}
                onChange={(event) => setReferenceHydroEnabled(event.target.checked)}
              />
              <i style={{ background: "#38bdf8" }} />
              <span className="energy-map-filter-name">{copy.referenceHydro}</span>
              <b>{(referenceHydrography as any)?.metadata?.source_feature_count ?? 0}</b>
            </label>
            <button
              type="button"
              className={basinBoundary && basinBorderEnabled ? "active" : ""}
              disabled={!basinBoundary || !basinBorderEnabled}
              onClick={focusBasinBoundary}
            >
              {copy.showBasin}
            </button>
            </div>
          </div>
        </details>
      </div>

      <div ref={workspaceRef} className="energy-map-workspace">
        <main className="energy-map-canvas">
          <div className="energy-map-view-actions" aria-label={copy.viewControls}>
            <button type="button" onClick={focusVisibleFeatures} disabled={!visibleFeatures.length} title={copy.allObjectsTitle}>{copy.allObjects}</button>
            <button type="button" onClick={focusBasinBoundary} disabled={!basinBoundary || !basinBorderEnabled} title={copy.basinTitle}>{copy.basin}</button>
            <button type="button" onClick={toggleMapFullscreen} title={mapFullscreen ? copy.exitFullscreen : copy.enterFullscreen}>{mapFullscreen ? copy.collapse : copy.fullscreen}</button>
          </div>
          <div className="energy-map-gis-controls">
            <div className="energy-map-gis-title">
              <div>
                <span>GIS VIEW</span>
                <strong>{copy.basemap}</strong>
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
                  <strong>{copy.street}</strong>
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
                  <strong>{copy.satellite}</strong>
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
                  <strong>{copy.hybrid}</strong>
                  <small>{copy.imageryLabels}</small>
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
                  title={qgisError || copy.qgisAvailable}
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
                      ? copy.qgisChecking
                      : qgisAvailable
                        ? `${selectedQgisLayerNames.length} / ${qgisLayers.length} ${copy.layers}`
                        : copy.qgisUnavailable}
                  </small>
                </div>
              </label>

              {qgisAvailable && (
                <details className="energy-map-gis-layers">
                  <summary className="energy-map-gis-layers-head">
                    <strong>{copy.qgisLayers}</strong>
                    <span>{selectedQgisLayerNames.length} / {qgisLayers.length} · {copy.configure}</span>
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
                      {copy.noPublishedLayers}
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
                  {copy.rasterFailure}
                  {eoProvider?.last_probe?.error_code === "UNCLASSIFIED_PREVIOUS_FAILURE"
                    ? ` ${copy.oldStageMissing}`
                    : eoProvider?.last_probe?.error_code
                      ? ` ${eoProvider.last_probe.error_code}${eoProvider.last_probe.stage ? ` · ${eoProvider.last_probe.stage}` : ""}.`
                      : ""}
                </p>
              )}
              <div className="energy-map-eo-facts">
                <span>{copy.s3Keys}: <b>{eoCredentialsConfigured ? copy.set : copy.notSet}</b></span>
                <span>AOI: <b>{eoSelectionState}</b></span>
                <span>{copy.execution}: <b>{eoExecutionState ?? "BLOCKED"}</b></span>
              </div>
              <div className="energy-map-eo-selection">
                <strong>{selected ? selected.label : copy.noObject}</strong>
                {selected && (
                  <>
                    <span>canonical_entity_id: <code>{selectedCanonicalId ?? "—"}</code></span>
                    <span>entity_type: <code>{selectedGraphDetails?.type ?? selected.type}</code></span>
                    <span>source: <code>{selected.source}</code></span>
                    <span>{copy.markerGeometry}: <code>Point</code></span>
                    {eoPlan?.aoi?.geometry_type && <span>geometry_type validated AOI: <code>{eoPlan.aoi.geometry_type}</code></span>}
                    {eoPlan?.aoi?.aoi_role && <span>AOI role: <code>{eoPlan.aoi.aoi_role}</code></span>}
                    {eoPlan?.aoi?.aoi_role === "EO_ANALYSIS_ZONE" && (
                      <span>{copy.riverCorridor}</span>
                    )}
                    {selectedGraphDetails?.type && selectedGraphDetails.type !== selected.type && (
                      <span>{copy.mapType}: <code>{selected.type}</code> · {copy.graphType}: <code>{selectedGraphDetails.type}</code></span>
                    )}
                  </>
                )}
              </div>
              {basinBoundary && basinBorderEnabled && (
                <div className="energy-map-eo-selection energy-map-eo-geometry-source">
                  <strong>{copy.basinGeometry}</strong>
                  <span>layer: <code>energy-basin-border</code>{qgisEnabledV25 && selectedQgisLayers.has("ile_balkhash_basin") ? <> / <code>ile_balkhash_basin (WMS)</code></> : null}</span>
                  <span>feature_id: <code>{basinBoundary.features[0]?.id ?? "—"}</code></span>
                  <span>source: <code>mapshape/basin_data.shp</code></span>
                  <span>geometry_type: <code>{basinBoundary.features[0]?.geometry?.type ?? "—"}</code></span>
                  <span>canonical_entity_id: <code>—</code></span>
                </div>
              )}
              <label>{copy.observationDate} <input type="date" value={eoDate} onChange={(event) => setEoDate(event.target.value)} /></label>
              <button type="button" disabled={!selected?.iri || !selectedCanonicalId || !selectedIsEoWaterEntity || eoPlanPending}
                title={!selected ? copy.selectFirst : !selectedIsEoWaterEntity ? copy.eoWaterOnly : !selectedCanonicalId ? copy.noCanonicalIri : copy.validateWaterAoi}
                onClick={() => {
                if (!selected?.iri || !selectedCanonicalId || !selectedIsEoWaterEntity) return;
                const requestId = ++eoPlanRequestRef.current;
                setEoPlanPending(true);
                setEoMessage("");
                setLastEoPlanRequest(eoPlanPayload(selected.iri, eoDate));
                mapApi.eoPlan(selected.iri, eoDate).then((plan: EOPlanSummary) => {
                  if (requestId !== eoPlanRequestRef.current) return;
                  setEoPlan(plan);
                  setEoMessage(plan.reason ? `EO: ${plan.reason}` : copy.aoiValidated);
                }).catch((cause) => {
                  if (requestId === eoPlanRequestRef.current) setEoMessage(String(cause));
                }).finally(() => {
                  if (requestId === eoPlanRequestRef.current) setEoPlanPending(false);
                });
              }}>{eoPlanPending ? copy.checkingAoi : copy.eoPlan}</button>
              {eoMessage && <p role="status">{eoMessage}</p>}
              {eoEntityBundle && (
                <div className="energy-map-eo-science" data-testid="eo-entity-coverage">
                  <strong>EO coverage · {eoEntityBundle.entity.canonical_name}</strong>
                  <span>Scenes: {eoEntityBundle.coverage.scene_count}</span>
                  <span>Runs: {eoEntityBundle.coverage.processing_run_count}</span>
                  <span>Current observations: {eoEntityBundle.coverage.observation_count}</span>
                  <span>Derived layers: {eoEntityBundle.coverage.artifact_count}</span>
                  <span>Latest acquisition: {eoEntityBundle.coverage.latest_acquisition_datetime ?? "—"}</span>
                  <span>Metrics: {eoEntityBundle.coverage.metrics.join(", ") || "—"}</span>
                  {eoEntityBundle.blockers.length > 0 && (
                    <small>Blockers: {eoEntityBundle.blockers.join(", ")}</small>
                  )}
                </div>
              )}
              <span>Derived water extent · GeoJSON</span>
              {eoArtifacts.length ? eoArtifacts.map((artifact) => (
                <label key={artifact.artifact_id} title={`${artifact.operation} · ${artifact.source_scene_ids.join(", ")} · ${artifact.crs}`}>
                  <input type="checkbox" checked={selectedEoArtifact === artifact.artifact_id}
                    onChange={(event) => setSelectedEoArtifact(event.target.checked ? artifact.artifact_id : null)} />
                  {artifact.artifact_id}
                </label>
              )) : <small>{copy.noEoLayers}</small>}
              {selectedEoArtifact && <span data-testid="eo-layer-state">
                Layer: {eoGeojson?.features?.length ? `RENDERED · ${eoGeojson.features.length} feature(s)` : "LOADING"}
              </span>}
              {selectedEoDetails?.scientific_details && (
                <div className="energy-map-eo-science">
                  <b className="energy-map-eo-badge">SURFACE AREA · NOT VOLUME</b>
                  <span>Scene: {selectedEoDetails.scientific_details.scene_id}</span>
                  <span>Canonical entity: {selectedEoDetails.canonical_entity}</span>
                  <span>Date: {selectedEoDetails.scientific_details.acquisition_datetime}</span>
                  <span>NDWI threshold: {fmt(selectedEoDetails.scientific_details.threshold)}</span>
                  <span>Valid AOI: {fmt(selectedEoDetails.scientific_details.valid_pixel_ratio * 100)}%</span>
                  <span>Surface area: {fmt(selectedEoDetails.scientific_details.surface_area_km2)} km²</span>
                  <span>Validation: {selectedEoDetails.scientific_details.reference_validation_status}</span>
                  <span>Processing: {selectedEoDetails.quality_status ?? "—"} · {selectedEoDetails.method_version ?? "—"}</span>
                  <span>Scientific status: {selectedEoDetails.scientific_validation_status ?? "COMPUTED_UNVALIDATED"}</span>
                  <span>Scope: {selectedEoDetails.measurement_scope ?? "—"}</span>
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
                      <small>{copy.correlationCaution}</small>
                    </div>
                  ))}
                </div>
              ))}
              <small>{copy.areaCaution}</small>
            </section>
          </div>

          <div className="energy-map-coordinate-readout">
            <span>EPSG:4326</span>
            <strong>{cursorPositionV25 || "—"}</strong>
          </div>
          {loading && (
            <div className="energy-map-loading">
              {copy.loadingObjects}
            </div>
          )}
          <div ref={mapContainerRef} className="leaflet-map" />
        </main>

        <aside className="energy-object-panel">
          {selectedRelation ? (
            <div className="energy-relation-card">
              <span className="energy-relation-kicker">{copy.relationCard}</span>
              <h2>{relationLabel(selectedRelation.relation_type, copy)}</h2>
              <div className="energy-relation-endpoints">
                <strong>{selectedRelation.source_label}</strong>
                <span>→</span>
                <strong>{selectedRelation.target_label}</strong>
              </div>
              <dl>
                <dt>{copy.relationType}</dt><dd>{selectedRelation.relation_type}</dd>
                <dt>{copy.predicate}</dt><dd>{selectedRelation.predicate}</dd>
                <dt>{copy.evidence}</dt><dd>{selectedRelation.evidence_type}</dd>
                <dt>{copy.sharedRiver}</dt><dd>{selectedRelation.shared_river ?? "—"}</dd>
                <dt>{copy.stationRole}</dt><dd>{selectedRelation.station_role ?? "—"}</dd>
                <dt>{copy.parameters}</dt><dd>{selectedRelation.available_parameters?.join(", ") || "—"}</dd>
                <dt>{copy.temporalValidity}</dt><dd>{selectedRelation.temporal_start || selectedRelation.temporal_end
                  ? `${selectedRelation.temporal_start ?? "—"} – ${selectedRelation.temporal_end ?? "—"}` : "—"}</dd>
                <dt>{copy.rendering}</dt><dd>{selectedRelation.rendering_mode ?? "—"}</dd>
                <dt>{copy.provenance}</dt><dd><code>{typeof selectedRelation.provenance === "string"
                  ? selectedRelation.provenance : JSON.stringify(selectedRelation.provenance)}</code></dd>
              </dl>
              <p>{copy.nonPhysical}</p>
            </div>
          ) : !selected ? (
            <div className="energy-object-empty">
              <span>⌖</span>
              <strong>{copy.selectObject}</strong>
              <p>{copy.selectObjectHint}</p>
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
                  <span>{categoryLabel(selected.category, copy)}</span>
                  <h2>{selected.label}</h2>
                  <p>{selected.type}</p>
                </div>
              </div>

              <div className="energy-object-meta">
                <div>
                  <span>{copy.source}</span>
                  <strong>{selected.source}</strong>
                </div>
                <div>
                  <span>{copy.dataset}</span>
                  <strong>{selected.dataset_label}</strong>
                </div>
                <div>
                  <span>{copy.coordinates}</span>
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
                {copy.objectInfo}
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
                    {copy.graphLinks}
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
