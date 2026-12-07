import L from "leaflet";
import "leaflet/dist/leaflet.css";

import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import {
  QGIS_WMS_PROXY_URL,
  mapApi,
  type HydroMapCatalog,
  type HydroMapFeatureCollection,
  type HydroSearchFeatureCollection,
  type MapFeature,
  type MapEvidenceRelation,
  type MapNetworkLink,
  type QgisPublishedLayer,
  type RiverAtPointResponse,
  type SatelliteComparison,
} from "../api/map";
import { canonicalEntityId } from "./eoSelection";
import { agentHubApi } from "../api/agentHub";
import { filterRenderedRelations, relationArrowRotationDegrees, relationTouchesEntity } from "./mapRelations";
import { SatelliteProducts } from "../features/map/SatellitePanel";
import {
  activatableSatelliteLayers,
  selectSatelliteProductForTime,
  type SatelliteProductCatalog,
} from "../features/map/satelliteProducts";
import { MapWorkbench } from "../features/map/MapWorkbench";
import { MapToolbar } from "../features/map/MapToolbar";
import {
  KAZAKHSTAN_BOUNDS,
  WORLD_MAP_BOUNDS,
} from "../features/map/mapBounds";
import { ObjectInspector } from "../features/map/ObjectInspector";
import { MapObjectAnalyticsCard } from "../features/map/MapObjectAnalyticsCard";
import { MapObjectAnalyticsPanel } from "../features/map/MapObjectAnalyticsPanel";
import { ObjectRelationsPanel } from "../features/map/ObjectRelationsPanel";
import { stationPresentation } from "../features/map/stationPresentation";
import { resolvedReferenceEntityId } from "../features/map/referenceIdentity";
import {
  buildReferenceReachInspector,
  buildReferenceWaterbodyInspector,
  type InspectorBundle,
} from "../features/map/inspector";
import { ForecastTimeline } from "../features/map/ForecastTimeline";
import { ForecastLegend } from "../features/map/ForecastLegend";
import { ForecastRasterLayer, type ForecastRasterStatus } from "../features/map/ForecastRasterLayer";
import { WindParticleLayer, type WindVector } from "../features/map/WindParticleLayer";
import { WeatherToolbox } from "../features/map/WeatherToolbox";
import type { WeatherThemeId } from "../features/weather/themes";
import { AskAiSu } from "../features/map/AskAiSu";
import { OperationalLayerRail } from "../features/map/OperationalLayerRail";
import {
  buildOperationalLayerGroups,
  type OperationalLayerId,
} from "../features/map/operationalLayers";
import { BASIN_IDS, basinVisual } from "../features/map/basinVisuals";
import { basinFilterQuery, toggleBasin } from "../features/map/basinSelection";
import {
  semanticFeatureSymbol,
  semanticSymbolHtml,
} from "../features/map/semanticSymbols";
import { buildWaterAgentContext } from "../features/map/agentContext";
import {
  clearAgentGeoJsonOverlay,
  readAgentGeoJsonOverlay,
  type AgentGeoJsonOverlay,
} from "../features/map/agentGeoJsonBridge";
import { pluralize } from "../utils/formatters";
import { findReferenceRiverAtPoint, findReferenceWaterbodyAtPoint } from "../features/map/hydroHitTesting";
import {
  createMapWorkbenchState,
  effectiveSelectionTime,
  mapWorkbenchReducer,
  selectedRun,
} from "../features/map/state";
import {
  buildDisplayItems,
  selectRenderableFeatures,
  type ViewportBounds,
} from "../features/map/renderBudget";
import { hydroObjectBrowserMetrics } from "../features/map/hydroObjectBrowser";
import {
  applicationCatalogueResults,
  featureMatchesBasins,
} from "../features/map/objectCatalogue";

import "./Map.css";

type BasemapModeV25 =
  | "street"
  | "satellite"
  | "hybrid";

type OperationalMapPresetId = "water" | "hpp" | "monitoring" | "satellite" | "forecast";
type MapPresetId = OperationalMapPresetId | "custom";
type CatalogueKind = "all" | "hpp" | "station" | "river" | "waterbody";

const BASEMAP_PANE = "energy-basemap";
const COUNTRY_MASK_PANE = "energy-country-mask";
const QGIS_PANE = "energy-qgis";
const REFERENCE_HYDRO_PANE = "energy-reference-hydro";
const BASIN_BORDER_PANE = "energy-basin-border";
const BASIN_LABEL_PANE = "energy-basin-label";
const REGION_BORDER_PANE = "energy-region-border";
const WEATHER_OBSERVATION_PANE = "energy-weather-observations";
const ENERGY_NETWORK_PANE = "energy-network";
const APP_GEOMETRIES_PANE = "energy-app-geometries";
const APP_GEOMETRY_HIT_PANE = "energy-app-geometry-hit";
const HYBRID_LABELS_PANE = "energy-hybrid-labels";
const APP_MARKERS_PANE = "energy-app-markers";
const APP_TOOLTIPS_PANE = "energy-app-tooltips";
const SELECTED_GEOMETRY_PANE = "energy-selected-geometry";

function basinExteriorRings(geometry: GeoJSON.Geometry): GeoJSON.Position[][] {
  if (geometry.type === "Polygon") return geometry.coordinates.length ? [geometry.coordinates[0]] : [];
  if (geometry.type === "MultiPolygon") {
    return geometry.coordinates.flatMap((polygon) => polygon.length ? [polygon[0]] : []);
  }
  return [];
}

function projectedBasinCenter(
  map: L.Map,
  feature: GeoJSON.Feature,
): L.LatLng | null {
  const geometry = feature.geometry;
  if (!geometry) return null;
  const zoom = map.getZoom();
  let best: { area: number; center: L.Point } | null = null;
  for (const ring of basinExteriorRings(geometry)) {
    const points = ring.map(([lng, lat]) => map.project(L.latLng(lat, lng), zoom));
    if (points.length < 3) continue;
    let twiceArea = 0;
    let x = 0;
    let y = 0;
    for (let index = 0; index < points.length; index += 1) {
      const current = points[index];
      const next = points[(index + 1) % points.length];
      const cross = current.x * next.y - next.x * current.y;
      twiceArea += cross;
      x += (current.x + next.x) * cross;
      y += (current.y + next.y) * cross;
    }
    const area = Math.abs(twiceArea / 2);
    if (area < 1e-6) continue;
    const center = L.point(x / (3 * twiceArea), y / (3 * twiceArea));
    if (!best || area > best.area) best = { area, center };
  }
  return best ? map.unproject(best.center, zoom) : null;
}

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
    hydrography: "Гидрография", hydrographyDetail: "реки, озёра и водохранилища", hppDetail: "национальный каталог", gaugeDetail: "национальная сеть Казгидромета", basins: "Бассейны", basinsDetail: "водохозяйственные",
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
    hydrography: "Гидрография", hydrographyDetail: "өзендер, көлдер және су қоймалары", hppDetail: "ұлттық каталог", gaugeDetail: "Қазгидрометтің ұлттық желісі", basins: "Алаптар", basinsDetail: "су шаруашылығы",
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
    hydrography: "Hydrography", hydrographyDetail: "rivers, lakes, and reservoirs", hppDetail: "national catalogue", gaugeDetail: "Kazhydromet national network", basins: "Basins", basinsDetail: "water-management",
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

const PROPERTY_LABELS = {
  ru: {
    name: "Название", station_type: "Тип поста", basin_id: "Бассейн",
    observation_date: "Дата публикации показателей",
    observation_date_semantics: "Статус даты",
    dangerous_level_cm: "Опасный уровень", adverse_level_cm: "Неблагоприятный уровень",
    water_level_cm: "Уровень воды", discharge_m3_s: "Расход воды",
    water_temperature_c: "Температура воды", water_state_code: "Код состояния воды",
    has_current_measurement: "Показатели опубликованы", source_name: "Источник",
    source_url: "Исходная публикация",
  },
  kk: {
    name: "Атауы", station_type: "Бекет түрі", basin_id: "Алап",
    observation_date: "Көрсеткіштер жарияланған күн",
    observation_date_semantics: "Күн мәртебесі",
    dangerous_level_cm: "Қауіпті деңгей", adverse_level_cm: "Қолайсыз деңгей",
    water_level_cm: "Су деңгейі", discharge_m3_s: "Су шығыны",
    water_temperature_c: "Су температурасы", water_state_code: "Су күйінің коды",
    has_current_measurement: "Көрсеткіштер жарияланды", source_name: "Дереккөз",
    source_url: "Бастапқы жарияланым",
  },
  en: {
    name: "Name", station_type: "Gauge type", basin_id: "Basin",
    observation_date: "Indicator publication date", observation_date_semantics: "Date status",
    dangerous_level_cm: "Danger level", adverse_level_cm: "Adverse level",
    water_level_cm: "Water level", discharge_m3_s: "Discharge",
    water_temperature_c: "Water temperature", water_state_code: "Water-state code",
    has_current_measurement: "Indicators published", source_name: "Source",
    source_url: "Source publication",
  },
} as const;

function propertyLabel(language: keyof typeof PROPERTY_LABELS, key: string, fallback: string) {
  return PROPERTY_LABELS[language][key as keyof typeof PROPERTY_LABELS.ru] ?? fallback;
}

function propertyValue(language: keyof typeof PROPERTY_LABELS, key: string, value: unknown) {
  if (key === "basin_id" && typeof value === "string") return basinVisual(value, true, language).label;
  if (key === "observation_date_semantics" && value === "PUBLICATION_RETRIEVAL_DATE") {
    return language === "kk" ? "Ресми жарияланымды алу күні"
      : language === "en" ? "Official publication retrieval date"
        : "Дата получения официальной публикации";
  }
  if (key === "station_type" && value === "hydrological_station") {
    return language === "kk" ? "Гидрологиялық бекет"
      : language === "en" ? "Hydrological gauge" : "Гидрологический пост";
  }
  if (key === "station_type" && value === "meteorological_station") {
    return language === "kk" ? "Метеостанция" : language === "en" ? "Meteorological station" : "Метеостанция";
  }
  if (key === "has_current_measurement") {
    return value
      ? (language === "kk" ? "Иә" : language === "en" ? "Yes" : "Да")
      : (language === "kk" ? "Жоқ" : language === "en" ? "No" : "Нет");
  }
  const rendered = fmt(value);
  if (["water_level_cm", "dangerous_level_cm", "adverse_level_cm"].includes(key) && rendered !== "—") return `${rendered} см`;
  if (key === "discharge_m3_s" && rendered !== "—") return `${rendered} м³/с`;
  if (key === "water_temperature_c" && rendered !== "—") return `${rendered} °C`;
  return rendered;
}

function categoryLabel(category: string, copy: MapCopy) {
  return copy.categories[category as keyof typeof copy.categories] ?? copy.categories.other;
}

function relationLabel(relationType: string, copy: MapCopy) {
  return copy.relations[relationType as keyof typeof copy.relations] ?? relationType;
}

function categoryMeta(category: string) {
  return CATEGORY_META[category as MapCategory] ?? CATEGORY_META.other;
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
  const [searchParams, setSearchParams] = useSearchParams();
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const copy = MAP_COPY[language];
  const workspaceRef = useRef<HTMLDivElement>(null);
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerLayerRef = useRef<L.LayerGroup | null>(null);
  const applicationGeometryLayerRef = useRef<L.LayerGroup | null>(null);
  const physicalLayerRef = useRef<L.GeoJSON | null>(null);
  const agentOverlayLayerRef = useRef<L.GeoJSON | null>(null);
  const basinBoundsRef = useRef<L.LatLngBounds | null>(null);
  const windLayerRef = useRef<WindParticleLayer | null>(null);
  const riverResolutionSequence = useRef(0);
  const [mapReady, setMapReady] = useState(false);
  const [agentOverlay, setAgentOverlay] = useState<AgentGeoJsonOverlay | null>(() => readAgentGeoJsonOverlay());
  const [forecastState, forecastDispatch] = useReducer(
    mapWorkbenchReducer,
    undefined,
    () => createMapWorkbenchState(),
  );

  const [features, setFeatures] = useState<MapFeature[]>([]);
  const [viewportBounds, setViewportBounds] = useState<ViewportBounds>([46.5, 40.5, 87.5, 55.8]);
  const [mapZoom, setMapZoom] = useState(5);
  const publishedSnapshot = useRef<string | null>(null);
  const [networkLinks, setNetworkLinks] = useState<MapNetworkLink[]>([]);
  const [relationInventory, setRelationInventory] = useState<MapEvidenceRelation[]>([]);
  const [networkLinksEnabled, setNetworkLinksEnabled] = useState(false);
  const [activeRelationTypes, setActiveRelationTypes] = useState<Set<string>>(
    new Set(Object.keys(RELATION_META))
  );
  const [selectedRelationId, setSelectedRelationId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [, setSelectedGeometryState] = useState<
    "idle" | "loading" | "validated" | "unavailable" | "error"
  >("idle");
  const [, setSelectedGeometryMessage] = useState("");
  const [graphDetails, setGraphDetails] = useState<any>(null);
  const [riverInspector, setRiverInspector] = useState<InspectorBundle | null>(null);
  const [riverInspectorLoading, setRiverInspectorLoading] = useState(false);
  const [riverInspectorError, setRiverInspectorError] = useState("");
  const [riverInspectorBlockers, setRiverInspectorBlockers] = useState<string[]>([]);
  const [selectedEntityBundle, setSelectedEntityBundle] = useState<InspectorBundle | null>(null);
  const [selectedEntityLoading, setSelectedEntityLoading] = useState(false);
  const [selectedEntityError, setSelectedEntityError] = useState("");
  const [riverMapSelection, setRiverMapSelection] = useState<RiverAtPointResponse | null>(null);

  const [query, setQuery] = useState("");
  const [objectTypeFilter, setObjectTypeFilter] = useState("");
  const [activeCategories, setActiveCategories] = useState<Set<string>>(
    new Set(["river", "river_point", "reservoir", "lake"])
  );
  const [loading, setLoading] = useState(true);
  const [graphWarning, setGraphWarning] = useState("");
  const [catalogUnavailable, setCatalogUnavailable] = useState(false);

  const [basemapV25, setBasemapV25] =
    useState<BasemapModeV25>("street");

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

  const [nationalBasins, setNationalBasins] = useState<GeoJSON.FeatureCollection | null>(null);
  const [regionBoundaries, setRegionBoundaries] = useState<GeoJSON.FeatureCollection | null>(null);
  const [selectedBasinIds, setSelectedBasinIds] = useState<Set<string>>(
    () => new Set(BASIN_IDS),
  );
  const [selectedRegionId, setSelectedRegionId] = useState<string | null>(null);
  const [selectionMode, setSelectionMode] = useState<"objects" | "territories">("objects");
  const [basinBorderEnabled, setBasinBorderEnabled] = useState(true);
  const [basinLabelsEnabled, setBasinLabelsEnabled] = useState(true);
  const [regionBoundariesEnabled, setRegionBoundariesEnabled] = useState(true);
  const [basinBorderError, setBasinBorderError] = useState("");
  const [basinReloadKey, setBasinReloadKey] = useState(0);
  const [regionReloadKey, setRegionReloadKey] = useState(0);
  const [referenceHydrography, setReferenceHydrography] = useState<HydroMapFeatureCollection | null>(null);
  const [hydroCatalog, setHydroCatalog] = useState<HydroMapCatalog | null>(null);
  const [hydroCatalogLoading, setHydroCatalogLoading] = useState(true);
  const [hydroCatalogError, setHydroCatalogError] = useState(false);
  const [referenceHydroReloadKey, setReferenceHydroReloadKey] = useState(0);
  const [hydroSearchResult, setHydroSearchResult] = useState<HydroSearchFeatureCollection | null>(null);
  const [referenceRiverEnabled, setReferenceRiverEnabled] = useState(true);
  const [referenceWaterbodyEnabled, setReferenceWaterbodyEnabled] = useState(true);
  const referenceHydroEnabled = referenceRiverEnabled || referenceWaterbodyEnabled;
  const [hydroObjectQuery, setHydroObjectQuery] = useState("");
  const [catalogueKind, setCatalogueKind] = useState<CatalogueKind>("all");
  const [selectedReferenceId, setSelectedReferenceId] = useState<string | null>(null);
  const [mapFullscreen, setMapFullscreen] = useState(false);
  const [mobileLayersOpen, setMobileLayersOpen] = useState(false);
  const [layersPanelCollapsed, setLayersPanelCollapsed] = useState(false);
  const initialForecastWorkspace = searchParams.get("workspace") === "forecast";
  const initialSatelliteWorkspace = searchParams.get("workspace") === "satellite";
  const [mapPreset, setMapPreset] = useState<MapPresetId>(() => {
    if (initialForecastWorkspace) return "forecast";
    if (initialSatelliteWorkspace) return "satellite";
    return searchParams.get("satellite_product") || searchParams.get("eo_artifact") ? "custom" : "water";
  });
  const [forecastLayerEnabled, setForecastLayerEnabled] = useState(initialForecastWorkspace);
  const [forecastRasterStatus, setForecastRasterStatus] = useState<ForecastRasterStatus>("idle");
  const [forecastWindStatus, setForecastWindStatus] = useState<ForecastRasterStatus>("idle");
  const [windFieldEnabled, setWindFieldEnabled] = useState(true);
  const [activeWeatherTheme, setActiveWeatherTheme] = useState<WeatherThemeId>("weather");
  const [activeObservationLayer, setActiveObservationLayer] = useState<string | null>(null);
  const [weatherObservationError, setWeatherObservationError] = useState("");

  const [selectedQgisLayers, setSelectedQgisLayers] =
    useState<Set<string>>(new Set());

  const [cursorPositionV25, setCursorPositionV25] =
    useState("");
  const [satelliteCatalogue, setSatelliteCatalogue] = useState<SatelliteProductCatalog | null>(null);
  const [selectedSatelliteProduct, setSelectedSatelliteProduct] = useState<string | null>(
    searchParams.get("satellite_product") ?? searchParams.get("eo_artifact"),
  );
  const [satelliteGeojson, setSatelliteGeojson] = useState<GeoJSON.FeatureCollection | null>(null);
  const [satelliteComparison, setSatelliteComparison] = useState<SatelliteComparison | null>(null);
  const [satelliteDate, setSatelliteDate] = useState(
    searchParams.get("satellite_date") ?? new Date().toISOString().slice(0, 10),
  );
  const [satelliteLoading, setSatelliteLoading] = useState(false);
  const [satelliteError, setSatelliteError] = useState("");
  const [satelliteReloadKey, setSatelliteReloadKey] = useState(0);
  const [satelliteLayerEnabled, setSatelliteLayerEnabled] = useState(
    initialSatelliteWorkspace || Boolean(
      searchParams.get("satellite_product") ?? searchParams.get("eo_artifact"),
    ),
  );
  const selectedBasinQuery = basinFilterQuery(selectedBasinIds, BASIN_IDS);
  const focusedBasinId = selectedBasinIds.size === 1
    ? [...selectedBasinIds][0]
    : null;
  const activatableSatelliteProducts = useMemo(
    () => satelliteCatalogue
      ? activatableSatelliteLayers(satelliteCatalogue).map((layer) => layer.product)
      : [],
    [satelliteCatalogue],
  );
  const satellitePresetProduct = useMemo(
    () => selectSatelliteProductForTime(
      activatableSatelliteProducts,
      `${satelliteDate}T12:00:00Z`,
    ),
    [activatableSatelliteProducts, satelliteDate],
  );

  useEffect(() => {
    let active = true;
    let controller: AbortController | null = null;
    let requestSequence = 0;
    const refreshCapabilities = () => {
      controller?.abort();
      controller = new AbortController();
      const sequence = ++requestSequence;
      return mapApi.forecastCapabilities(controller.signal)
      .then((capabilities) => {
        if (active && sequence === requestSequence && Array.isArray(capabilities?.models)) {
          forecastDispatch({ type: "CAPABILITIES_REFRESH", capabilities });
        }
      })
      .catch(() => {});
    };
    void refreshCapabilities();
    const refreshTimer = window.setInterval(() => void refreshCapabilities(), 60_000);
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const updateMotion = () => forecastDispatch({ type: "SET_REDUCED_MOTION", reduced: media.matches });
    updateMotion();
    media.addEventListener("change", updateMotion);
    return () => {
      active = false;
      controller?.abort();
      window.clearInterval(refreshTimer);
      media.removeEventListener("change", updateMotion);
    };
  }, []);

  useEffect(() => {
    const product = satelliteCatalogue?.items.find(
      (item) => item.product_id === selectedSatelliteProduct,
    );
    if (!product) {
      setSatelliteGeojson(null);
      setSatelliteComparison(null);
      return;
    }
    let active = true;
    setSatelliteError("");
    mapApi.eoArtifact(product.artifact.artifact_id)
      .then((data) => { if (active) setSatelliteGeojson(data); })
      .catch(() => { if (active) setSatelliteError("Спутниковый слой временно недоступен."); });
    mapApi.satelliteComparison(product.product_id)
      .then((data) => { if (active) setSatelliteComparison(data); })
      .catch(() => { if (active) setSatelliteComparison(null); });
    return () => { active = false; };
  }, [satelliteCatalogue, selectedSatelliteProduct]);


  useEffect(() => {
    const controller = new AbortController();
    mapApi
      .features(7000, controller.signal)
      .then((response) => {
        setCatalogUnavailable(false);
        setFeatures(response.data?.features ?? []);
        setNetworkLinks(response.data?.network_links ?? []);
        setRelationInventory(response.data?.evidence_relation_inventory ?? []);
        if (response.data?.graph_error) {
          setGraphWarning(response.data.graph_error);
        }
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        // The basin and administrative publications remain useful when an
        // optional object catalogue is unavailable. Raw transport errors do
        // not belong above the operational map.
        setFeatures([]);
        setNetworkLinks([]);
        setRelationInventory([]);
        setCatalogUnavailable(true);
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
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
    setHydroCatalogLoading(true);
    setHydroCatalogError(false);
    mapApi.hydroCatalog()
      .then((response) => {
        if (active) setHydroCatalog(response.data);
      })
      .catch(() => {
        if (active) setHydroCatalogError(true);
      })
      .finally(() => { if (active) setHydroCatalogLoading(false); });
    return () => { active = false; };
  }, [referenceHydroReloadKey]);

  useEffect(() => {
    let active = true;
    mapApi.basinBoundaries()
      .then((collection) => {
        if (!active) return;
        setNationalBasins(collection);
        setBasinBorderError("");
      })
      .catch(() => {
        if (!active) return;
        setNationalBasins(null);
        setBasinBorderError(copy.basinError);
      });
    return () => { active = false; };
  }, [basinReloadKey, copy.basinError]);

  useEffect(() => {
    let active = true;
    mapApi.regionBoundaries()
      .then((collection) => { if (active) setRegionBoundaries(collection); })
      .catch(() => { if (active) setRegionBoundaries(null); });
    return () => { active = false; };
  }, [regionReloadKey]);

  useEffect(() => {
    if (!referenceHydroEnabled || selectedBasinQuery === null) {
      setReferenceHydrography(null);
      return;
    }
    const controller = new AbortController();
    let active = true;
    mapApi.hydroFeatures({
      bbox: viewportBounds,
      zoom: mapZoom,
      categories: [
        ...(referenceRiverEnabled ? ["river_reach"] : []),
        ...(referenceWaterbodyEnabled ? ["lake_polygon", "reservoir_polygon"] : []),
      ],
      basinId: selectedBasinQuery,
      limit: 5_000,
    }, controller.signal)
      .then((response) => {
        if (active) setReferenceHydrography(response.data);
      })
      .catch(() => {
        // Keep the previous frame while a new viewport request fails. Removing
        // it produces a visible flash and makes wheel zoom feel asynchronous.
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [copy.mapLoadError, mapZoom, referenceHydroEnabled, referenceHydroReloadKey,
    referenceRiverEnabled, referenceWaterbodyEnabled, selectedBasinQuery, viewportBounds]);

  useEffect(() => {
    const controller = new AbortController();
    const categories = [
      ...(referenceRiverEnabled && (catalogueKind === "all" || catalogueKind === "river")
        ? ["river_reach"] : []),
      ...(referenceWaterbodyEnabled && (catalogueKind === "all" || catalogueKind === "waterbody")
        ? ["lake_polygon", "reservoir_polygon"] : []),
    ];
    if (!categories.length || selectedBasinQuery === null) {
      setHydroSearchResult(null);
      return () => controller.abort();
    }
    const timer = window.setTimeout(() => {
      mapApi.hydroSearch({
        q: hydroObjectQuery.trim(),
        categories,
        basinId: selectedBasinQuery,
        limit: 80,
      }, controller.signal)
        .then((response) => setHydroSearchResult(response.data))
        .catch(() => {
          if (!controller.signal.aborted) setHydroSearchResult(null);
        });
    }, 180);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [hydroObjectQuery, referenceHydroReloadKey, referenceRiverEnabled,
    referenceWaterbodyEnabled, selectedBasinQuery, catalogueKind]);

  const selected = useMemo(
    () => features.find((feature) => feature.id === selectedId) ?? null,
    [features, selectedId]
  );
  const selectedRegion = useMemo(
    () => regionBoundaries?.features.find((feature) =>
      String(feature.id ?? feature.properties?.region_id ?? "") === selectedRegionId,
    ) ?? null,
    [regionBoundaries, selectedRegionId],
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
    setSelectedEntityBundle(null);
    setSelectedEntityError("");
    if (!selected || !selectedCanonicalId) {
      setSelectedEntityLoading(false);
      return () => { active = false; };
    }
    setSelectedEntityLoading(true);
    Promise.all([
      mapApi.hydroEntityProfile<Record<string, unknown>>(selectedCanonicalId),
      mapApi.hydroEntityNetwork<Record<string, unknown>>(selectedCanonicalId),
      mapApi.hydroEntityObservations<Record<string, unknown>>(selectedCanonicalId),
    ]).then(([profile, network, observations]) => {
      if (!active) return;
      setSelectedEntityBundle({
        profile: profile.data,
        network: network.data,
        observations: observations.data,
      });
    }).catch((cause) => {
      if (active) setSelectedEntityError(cause instanceof Error ? cause.message : String(cause));
    }).finally(() => {
      if (active) setSelectedEntityLoading(false);
    });
    return () => { active = false; };
  }, [selected, selectedCanonicalId]);

  const resolveRiverAtPoint = useCallback(async (lat: number, lon: number, referenceFeatureId?: string) => {
    const sequence = ++riverResolutionSequence.current;
    setRiverInspectorLoading(true);
    setRiverInspectorError("");
    setRiverInspectorBlockers([]);
    setRiverInspector(null);
    setSelectedId(null);
    setSelectedRelationId(null);
    setSelectedRegionId(null);
    setRiverMapSelection(null);
    try {
      const resolved = (await mapApi.riverAtPoint(lat, lon, referenceFeatureId ? 50_000 : 1_500, referenceFeatureId)).data;
      if (sequence !== riverResolutionSequence.current) return;
      if (!resolved.reference_feature_id) {
        setRiverInspectorError("В выбранной точке водоток не найден.");
        return;
      }
      setRiverMapSelection(resolved);
      const entityId = resolved.canonical_entity_id;
      if (!entityId) {
        setRiverInspector(buildReferenceReachInspector(resolved));
        setRiverInspectorBlockers([]);
        return;
      }
      const [profile, network, observations] = await Promise.all([
        mapApi.hydroEntityProfile<Record<string, unknown>>(entityId),
        mapApi.hydroEntityNetwork<Record<string, unknown>>(entityId),
        mapApi.hydroEntityObservations<Record<string, unknown>>(entityId),
      ]);
      if (sequence !== riverResolutionSequence.current) return;
      setRiverInspector({
        profile: profile.data,
        network: network.data,
        observations: observations.data,
      });
    } catch (cause) {
      if (sequence === riverResolutionSequence.current) setRiverInspectorError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      if (sequence === riverResolutionSequence.current) setRiverInspectorLoading(false);
    }
  }, []);

  const selectReferenceWaterbody = useCallback((
    properties: HydroMapFeatureCollection["features"][number]["properties"],
  ) => {
    if (properties.feature_type !== "lake_polygon"
      && properties.feature_type !== "reservoir_polygon") return;
    const sequence = ++riverResolutionSequence.current;
    setSelectedReferenceId(String(properties.reference_feature_id));
    setSelectedId(null);
    setSelectedRelationId(null);
    setSelectedRegionId(null);
    setRiverMapSelection(null);
    setRiverInspectorLoading(false);
    setRiverInspectorError("");
    setRiverInspectorBlockers([]);
    setRiverInspector(buildReferenceWaterbodyInspector({
      ...properties,
      feature_type: properties.feature_type,
    }));
    const entityId = resolvedReferenceEntityId(properties);
    if (entityId) {
      setRiverInspectorLoading(true);
      Promise.all([
        mapApi.hydroEntityProfile<Record<string, unknown>>(entityId),
        mapApi.hydroEntityNetwork<Record<string, unknown>>(entityId),
        mapApi.hydroEntityObservations<Record<string, unknown>>(entityId),
      ]).then(([profile, network, observations]) => {
        if (sequence !== riverResolutionSequence.current) return;
        setRiverInspector({ profile: profile.data, network: network.data, observations: observations.data });
      }).catch((cause) => {
        if (sequence === riverResolutionSequence.current) setRiverInspectorError(String(cause));
      }).finally(() => {
        if (sequence === riverResolutionSequence.current) setRiverInspectorLoading(false);
      });
    }
  }, []);

  useEffect(() => {
    let active = true;
    setSatelliteLoading(true);
    setSatelliteError("");
    setSatelliteCatalogue(null);
    setSatelliteComparison(null);
    const entityId = selectedCanonicalId ?? undefined;
    const loadCatalogue = async () => {
      try {
        const scoped = await mapApi.satelliteProducts(entityId);
        if (Array.isArray(scoped?.items) && (scoped.items.length > 0 || !entityId)) return scoped;
      } catch {
        // A selected object must not make the national satellite catalogue
        // disappear. Retry the independently published operational catalogue.
      }
      return mapApi.satelliteProducts();
    };
    loadCatalogue().then((catalogue) => {
      if (!active) return;
      if (!Array.isArray(catalogue?.items)) {
        throw new Error("INVALID_SATELLITE_PRODUCT_CATALOGUE");
      }
      setSatelliteCatalogue(catalogue);
      const activatableProducts = activatableSatelliteLayers(catalogue).map((layer) => layer.product);
      if (satelliteLayerEnabled && activatableProducts.length === 0) {
        setSatelliteLayerEnabled(false);
        setMapPreset((current) => current === "satellite" ? "custom" : current);
      }
      setSelectedSatelliteProduct((current) => {
        if (!satelliteLayerEnabled) return null;
        if (current && activatableProducts.some((item) => item.product_id === current)) {
          return current;
        }
        return selectSatelliteProductForTime(
          activatableProducts,
          `${satelliteDate}T12:00:00Z`,
        )?.product_id ?? null;
      });
    }).catch(() => {
      if (!active) return;
      setSelectedSatelliteProduct(null);
      setSatelliteError("Каталог спутниковых продуктов временно недоступен.");
    }).finally(() => {
      if (active) setSatelliteLoading(false);
    });
    return () => { active = false; };
  }, [selectedCanonicalId, satelliteDate, satelliteLayerEnabled, satelliteReloadKey]);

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
        pointToLayer: (_feature, latlng) => {
          const symbol = semanticFeatureSymbol(selected, true);
          return L.marker(latlng, {
            pane: SELECTED_GEOMETRY_PANE,
            interactive: false,
            icon: L.divIcon({
              className: "ai-su-semantic-icon",
              html: semanticSymbolHtml(symbol),
              iconSize: symbol.size,
              iconAnchor: symbol.anchor,
            }),
          });
        },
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

  const basinScopedFeatures = useMemo(
    () => features.filter((feature) => featureMatchesBasins(
      feature,
      selectedBasinIds,
      BASIN_IDS.length,
    )),
    [features, selectedBasinIds],
  );
  const visibleFeatures = useMemo(
    () => basinScopedFeatures.filter((feature) => activeCategories.has(feature.category)),
    [basinScopedFeatures, activeCategories]
  );
  const renderableFeatures = useMemo(
    () => selectRenderableFeatures(visibleFeatures, activeCategories, viewportBounds, {
      maxPoints: 2_000,
      selectedId,
    }),
    [visibleFeatures, activeCategories, viewportBounds, selectedId]
  );
  const displayItems = useMemo(
    () => buildDisplayItems(visibleFeatures, activeCategories, viewportBounds, mapZoom, {
      maxPoints: 1_200,
      selectedId,
    }),
    [visibleFeatures, activeCategories, viewportBounds, mapZoom, selectedId],
  );

  const searchResults = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];

    return basinScopedFeatures
      .filter((feature) => (!objectTypeFilter || feature.type.toLowerCase() === objectTypeFilter.toLowerCase())
        && searchText(feature).includes(q))
      .slice(0, 20);
  }, [query, basinScopedFeatures, objectTypeFilter]);

  const selectedQgisLayerNames = useMemo(
    () => qgisLayers
      .filter((layer) => selectedQgisLayers.has(layer.name))
      .map((layer) => layer.name),
    [qgisLayers, selectedQgisLayers]
  );
  const focusFeature = useCallback((feature: MapFeature) => {
    riverResolutionSequence.current += 1;
    setRiverInspectorLoading(false);
    setSelectedReferenceId(null);
    setRiverMapSelection(null);
    setRiverInspector(null);
    setRiverInspectorError("");
    setRiverInspectorBlockers([]);
    setSelectedRelationId(null);
    setSelectedRegionId(null);
    setGraphDetails(null);
    setSelectedId(feature.id);
    if (!activeCategories.has(feature.category)) {
      setMapPreset("custom");
      setActiveCategories((current) => new Set(current).add(feature.category));
    }

    const map = mapRef.current;
    if (map) {
      map.flyTo(
        [feature.lat, feature.lon],
        Math.max(map.getZoom(), 12),
        { duration: 0.7 }
      );
    }

  }, [activeCategories]);

  const focusRelation = useCallback((link: MapNetworkLink) => {
    riverResolutionSequence.current += 1;
    setRiverInspector(null);
    setRiverInspectorError("");
    setRiverInspectorBlockers([]);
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
      zoomAnimation: false,
      fadeAnimation: false,
      markerZoomAnimation: false,
      minZoom: 2,
      maxBounds: L.latLngBounds(WORLD_MAP_BOUNDS),
      maxBoundsViscosity: .82,
    }).fitBounds(L.latLngBounds(KAZAKHSTAN_BOUNDS).pad(.12), { animate: false });

    configurePane(map, BASEMAP_PANE, 200, "none");
    configurePane(map, QGIS_PANE, 300, "none");
    // Keep Kazakhstan visually dominant; the mask never intercepts map clicks.
    configurePane(map, COUNTRY_MASK_PANE, 800, "none");
    configurePane(map, REGION_BORDER_PANE, 395);
    configurePane(map, WEATHER_OBSERVATION_PANE, 620);
    configurePane(map, BASIN_BORDER_PANE, 390);
    configurePane(map, BASIN_LABEL_PANE, 455, "none");
    configurePane(map, REFERENCE_HYDRO_PANE, 400);
    configurePane(map, "energy-eo-derived", 370);
    configurePane(map, "energy-forecast", 365, "none");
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

    const publishViewport = () => {
      const bounds = map.getBounds();
      const nextBounds: ViewportBounds = [
        bounds.getWest(),
        bounds.getSouth(),
        bounds.getEast(),
        bounds.getNorth(),
      ];
      setViewportBounds((current) => current.every((value, index) =>
        Math.abs(value - nextBounds[index]) < 0.00001) ? current : nextBounds);
      setMapZoom((current) => current === map.getZoom() ? current : map.getZoom());
    };
    map.on("moveend", publishViewport);
    publishViewport();

    const layer = L.layerGroup().addTo(map);
    const geometryLayer = L.layerGroup().addTo(map);
    const countryMaskRenderer = L.svg({
      pane: COUNTRY_MASK_PANE,
      padding: .5,
    }).addTo(map);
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
          onEachFeature: (feature, featureLayer) => {
            (featureLayer as L.Path).options.className =
              feature?.properties?.role === "OUTSIDE_KAZAKHSTAN_MASK"
                ? "ai-su-country-mask"
                : "ai-su-country-outline";
          },
          style: (feature) => feature?.properties?.role === "OUTSIDE_KAZAKHSTAN_MASK"
            ? {
              stroke: false,
              fill: true,
              fillColor: "var(--map-outside-fill)",
              fillOpacity: .7,
              fillRule: "evenodd",
              renderer: countryMaskRenderer,
            }
            : {
              color: "var(--map-country-outline)",
              weight: 2.5,
              opacity: .96,
              fill: false,
              renderer: countryMaskRenderer,
            },
        }).addTo(map);
      })
      .catch(() => {
        // The basemap remains usable if the static emphasis asset is missing.
      });
    mapRef.current = map;
    markerLayerRef.current = layer;
    applicationGeometryLayerRef.current = geometryLayer;
    setMapReady(true);

    return () => {
      active = false;
      map.off("moveend", publishViewport);
      agentOverlayLayerRef.current?.remove();
      agentOverlayLayerRef.current = null;
      countryMaskLayer?.remove();
      countryMaskRenderer.remove();
      map.remove();
      mapRef.current = null;
      markerLayerRef.current = null;
      applicationGeometryLayerRef.current = null;
      setMapReady(false);
    };
  }, []);

  useEffect(() => {
    if (searchParams.get("overlay") === "agent") {
      setAgentOverlay(readAgentGeoJsonOverlay());
    }
  }, [searchParams]);

  useEffect(() => {
    const map = mapRef.current;
    agentOverlayLayerRef.current?.remove();
    agentOverlayLayerRef.current = null;
    if (!map || !mapReady || !agentOverlay?.geojson?.features?.length) return;

    const escapeHtml = (s: unknown) =>
      String(s ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");

    const layer = L.geoJSON(agentOverlay.geojson, {
      pane: APP_MARKERS_PANE,
      pointToLayer: (_feature, latlng) =>
        L.circleMarker(latlng, {
          pane: APP_MARKERS_PANE,
          radius: 7,
          fillColor: "#1d4ed8",
          color: "#ffffff",
          weight: 2,
          fillOpacity: 0.92,
        }),
      style: {
        color: "#1d4ed8",
        weight: 3,
        fillOpacity: 0.2,
      },
      onEachFeature: (feature, featureLayer) => {
        const props = (feature.properties || {}) as Record<string, unknown>;
        const lines = [
          `<strong>${escapeHtml(props.name || props.site_id || "Створ")}</strong>`,
          props.river_name ? `Река: ${escapeHtml(props.river_name)}` : "",
          props.installed_capacity_mw != null ? `Мощность: ${escapeHtml(props.installed_capacity_mw)} МВт` : "",
          props.head_m != null ? `Напор: ${escapeHtml(props.head_m)} м` : "",
          props.sustainable_gwh_yr != null ? `Выработка (Т4): ${escapeHtml(props.sustainable_gwh_yr)} ГВт·ч/год` : "",
          props.lcoe_usd_kwh != null ? `LCOE: $${escapeHtml(props.lcoe_usd_kwh)}/кВт·ч` : "",
          props.intake_type ? `Схема: ${escapeHtml(props.intake_type)}` : "",
        ].filter(Boolean);
        featureLayer.bindPopup(`<div style="font-size:12px;line-height:1.45">${lines.join("<br/>")}</div>`);
      },
    }).addTo(map);

    agentOverlayLayerRef.current = layer;
    const bounds = layer.getBounds();
    if (bounds.isValid() && searchParams.get("overlay") === "agent") {
      map.fitBounds(bounds.pad(0.18), { maxZoom: 10 });
    }

    return () => {
      layer.remove();
      if (agentOverlayLayerRef.current === layer) {
        agentOverlayLayerRef.current = null;
      }
    };
  }, [agentOverlay, mapReady, searchParams]);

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
    if (!map || !nationalBasins || !basinBorderEnabled || selectedBasinIds.size === 0) return;
    const visibleBasins: GeoJSON.FeatureCollection = {
      ...nationalBasins,
      features: nationalBasins.features.filter((feature) => {
        const id = String(feature.properties?.basin_id ?? feature.id ?? "");
        return selectedBasinIds.has(id);
      }),
    };
    const renderer = L.svg({ padding: 0.25, pane: BASIN_BORDER_PANE }).addTo(map);
    const layer = L.geoJSON(visibleBasins, {
      pane: BASIN_BORDER_PANE,
      interactive: selectionMode === "territories",
      bubblingMouseEvents: false,
      style: (feature) => {
        const id = String(feature?.properties?.basin_id ?? "");
        const visual = basinVisual(id, selectedBasinIds.size < BASIN_IDS.length, language);
        return {
          renderer,
          className: `ai-su-basin-boundary basin-${id.toLowerCase().replaceAll("_", "-")}`,
          color: visual.color,
          weight: visual.weight,
          opacity: visual.opacity,
          fillColor: visual.fillColor,
          fillOpacity: forecastLayerEnabled ? 0 : visual.fillOpacity,
        };
      },
      onEachFeature: (feature, featureLayer) => {
        const properties = feature.properties ?? {};
        const id = String(properties.basin_id ?? "");
        const visual = basinVisual(id, selectedBasinIds.size < BASIN_IDS.length, language);
        const bounds = (featureLayer as L.Polygon).getBounds();
        featureLayer.bindTooltip(visual.label, { sticky: true, pane: APP_TOOLTIPS_PANE });
        featureLayer.on("click", (event) => {
          if (selectionMode !== "territories") return;
          L.DomEvent.stopPropagation(event);
          setSelectedRegionId(null);
          setSelectedBasinIds(new Set([id]));
          if (bounds.isValid()) map.fitBounds(bounds.pad(.08), { maxZoom: 8 });
        });
      },
    }).addTo(map);
    basinBoundsRef.current = layer.getBounds();
    return () => {
      basinBoundsRef.current = null;
      layer.remove();
      renderer.remove();
    };
  }, [basinBorderEnabled, forecastLayerEnabled, language, nationalBasins, selectedBasinIds, selectionMode]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !nationalBasins || !basinLabelsEnabled) return;
    const labels = L.layerGroup().addTo(map);
    for (const feature of nationalBasins.features) {
      const id = String(feature.properties?.basin_id ?? feature.id ?? "");
      if (!selectedBasinIds.has(id)) continue;
      const center = projectedBasinCenter(map, feature);
      if (!id || !center) continue;
      const visual = basinVisual(id, selectedBasinIds.size < BASIN_IDS.length, language);
      L.marker(center, {
        pane: BASIN_LABEL_PANE,
        interactive: false,
        keyboard: false,
        icon: L.divIcon({
          className: "ai-su-basin-label-wrap",
          html: `<span class="ai-su-basin-label${selectedBasinIds.size < BASIN_IDS.length ? " is-selected" : ""}" data-basin-id="${id}" style="--basin-color:${visual.color}">${visual.shortLabel}</span>`,
          iconSize: [150, 32],
          iconAnchor: [75, 16],
        }),
        title: visual.label,
      }).addTo(labels);
    }
    return () => {
      labels.remove();
    };
  }, [basinLabelsEnabled, language, mapZoom, nationalBasins, selectedBasinIds]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !regionBoundariesEnabled || !regionBoundaries) return;
    const renderer = L.svg({ padding: 0.25, pane: REGION_BORDER_PANE }).addTo(map);
    const layer = L.geoJSON(regionBoundaries, {
      pane: REGION_BORDER_PANE,
      interactive: selectionMode === "territories",
      bubblingMouseEvents: false,
      style: (feature) => {
        const id = String(feature?.id ?? feature?.properties?.region_id ?? "");
        const active = id === selectedRegionId;
        return {
          className: `ai-su-region-boundary${active ? " is-selected" : ""}`,
          color: active ? "#0f766e" : "#64748b",
          weight: active ? 2.4 : 1,
          opacity: active ? .95 : .58,
          fill: true,
          fillColor: active ? "#14b8a6" : "#94a3b8",
          fillOpacity: active ? .12 : .012,
          dashArray: active ? undefined : "5 5",
          renderer,
        };
      },
      onEachFeature: (feature, featureLayer) => {
        const properties = feature.properties ?? {};
        const id = String(feature.id ?? properties.region_id ?? "");
        const name = String(properties.name ?? properties.ADM1_RU ?? id);
        const bounds = (featureLayer as L.Polygon).getBounds();
        featureLayer.bindTooltip(name, { sticky: true, pane: APP_TOOLTIPS_PANE });
        featureLayer.on("click", (event) => {
          if (selectionMode !== "territories") return;
          L.DomEvent.stopPropagation(event);
          setSelectedRegionId(id);
          setSelectedId(null);
          setSelectedRelationId(null);
          setRiverInspector(null);
          setRiverInspectorError("");
          setRiverInspectorBlockers([]);
          setRiverMapSelection(null);
          if (bounds.isValid()) map.fitBounds(bounds.pad(.06), { maxZoom: 8 });
        });
      },
    }).addTo(map);
    return () => {
      layer.remove();
      renderer.remove();
    };
  }, [regionBoundaries, regionBoundariesEnabled, selectedRegionId, selectionMode]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !referenceHydroEnabled || !referenceHydrography) return;
    const renderer = L.canvas({ padding: 0.35, pane: REFERENCE_HYDRO_PANE });
    const layer = L.geoJSON(referenceHydrography, {
      pane: REFERENCE_HYDRO_PANE,
      interactive: selectionMode === "objects",
      bubblingMouseEvents: false,
      filter: (feature) => feature?.properties?.feature_type === "river_reach"
        ? referenceRiverEnabled
        : referenceWaterbodyEnabled,
      style: (feature) => {
        const kind = String(feature?.properties?.feature_type ?? "");
        if (kind === "river_reach") {
          const discharge = Number(feature?.properties?.hydrology?.discharge_m3_s ?? 0);
          const width = Math.min(3.4, .9 + Math.log10(Math.max(1, discharge)) * .72);
          return {
            color: discharge >= 25 ? "#0369a1" : "#0284c7",
            weight: width,
            opacity: discharge >= 5 ? .84 : .62,
            fill: false,
            renderer,
          };
        }
        return {
          color: "#22d3ee", weight: 0.8, opacity: 0.75,
          fillColor: "#0284c7", fillOpacity: kind === "reservoir_polygon" ? 0.32 : 0.2,
          renderer,
        };
      },
      onEachFeature: (feature, featureLayer) => {
        featureLayer.on("click", (event: L.LeafletMouseEvent) => {
          L.DomEvent.stopPropagation(event);
          if (feature?.properties?.feature_type === "river_reach") {
            void resolveRiverAtPoint(event.latlng.lat, event.latlng.lng, String(feature.properties.reference_feature_id));
          } else if (feature?.properties?.feature_type === "lake_polygon"
            || feature?.properties?.feature_type === "reservoir_polygon") {
            selectReferenceWaterbody(feature.properties);
          }
        });
      },
    }).addTo(map);
    return () => { layer.remove(); renderer.remove(); };
  }, [referenceHydroEnabled, referenceHydrography, referenceRiverEnabled,
    referenceWaterbodyEnabled, resolveRiverAtPoint, selectReferenceWaterbody, selectionMode]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const handle = (event: L.LeafletMouseEvent) => {
      if (selectionMode !== "objects") return;
      const waterbody = findReferenceWaterbodyAtPoint(
        referenceWaterbodyEnabled ? referenceHydrography?.features ?? [] : [],
        event.latlng.lat,
        event.latlng.lng,
      );
      if (waterbody) {
        selectReferenceWaterbody(waterbody.properties);
        return;
      }
      const river = findReferenceRiverAtPoint(
        referenceRiverEnabled ? referenceHydrography?.features ?? [] : [],
        event.latlng.lat, event.latlng.lng,
        (lat, lon) => map.latLngToContainerPoint([lat, lon]),
      );
      if (river) {
        void resolveRiverAtPoint(event.latlng.lat, event.latlng.lng, String(river.properties.reference_feature_id));
        return;
      }
      riverResolutionSequence.current += 1;
      setRiverInspector(null);
      setRiverMapSelection(null);
      setRiverInspectorLoading(false);
      setRiverInspectorError("");
      setRiverInspectorBlockers([]);
      setSelectedId(null);
      setSelectedRelationId(null);
      setSelectedReferenceId(null);
      const popup = document.createElement("div");
      popup.className = "energy-map-nearby-popup";
      const message = document.createElement("p");
      message.textContent = language === "kk" ? "Бұл нүктеде көрінетін су нысаны жоқ."
        : language === "en" ? "No visible water object at this point." : "В этой точке нет видимого водного объекта.";
      popup.append(message);
      const nearby = document.createElement("button");
      nearby.type = "button";
      nearby.textContent = language === "kk" ? "Жақын су ағынын іздеу (1,5 км)"
        : language === "en" ? "Find nearest watercourse (1.5 km)" : "Найти ближайший водоток (до 1,5 км)";
      nearby.onclick = () => { map.closePopup(); void resolveRiverAtPoint(event.latlng.lat, event.latlng.lng); };
      popup.append(nearby);
      L.DomEvent.disableClickPropagation(popup);
      L.DomEvent.disableScrollPropagation(popup);
      L.popup().setLatLng(event.latlng).setContent(popup).openOn(map);
    };
    map.on("click", handle);
    return () => { map.off("click", handle); };
  }, [language, referenceHydrography, referenceRiverEnabled, referenceWaterbodyEnabled, resolveRiverAtPoint, selectReferenceWaterbody, selectionMode]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !satelliteGeojson) return;
    const layer = L.geoJSON(satelliteGeojson, {
      pane: "energy-eo-derived",
      style: { color: "#06b6d4", weight: 2, fillColor: "#22d3ee", fillOpacity: 0.45 },
    }).addTo(map);
    const bounds = layer.getBounds();
    if (bounds.isValid()) map.fitBounds(bounds.pad(0.12), { animate: false, maxZoom: 13 });
    return () => { layer.remove(); };
  }, [satelliteGeojson]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !forecastLayerEnabled || activeObservationLayer !== "active_fire_observations") return;
    let layer: L.GeoJSON | null = null;
    let active = true;
    setWeatherObservationError("");
    mapApi.activeFireObservations().then((collection) => {
      if (!active) return;
      layer = L.geoJSON(collection, {
        pane: WEATHER_OBSERVATION_PANE,
        pointToLayer: (_feature, location) => L.marker(location, {
          pane: WEATHER_OBSERVATION_PANE,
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
          marker.bindTooltip(`Наблюдаемый очаг · ${observed} · достоверность ${String(properties.confidence ?? "—")}`);
        },
      }).addTo(map);
    }).catch((cause) => {
      if (active) setWeatherObservationError(cause instanceof Error ? cause.message : "ACTIVE_FIRE_LAYER_UNAVAILABLE");
    });
    return () => {
      active = false;
      layer?.remove();
    };
  }, [activeObservationLayer, forecastLayerEnabled]);

  const activeForecastRun = selectedRun(forecastState);
  const activeForecastTime = effectiveSelectionTime(forecastState);
  const activeForecastVariable = forecastState.forecast.selectedVariableId;

  useEffect(() => {
    if (forecastLayerEnabled && forecastState.capabilities && !activeForecastRun && !activeObservationLayer) {
      setForecastLayerEnabled(false);
    }
  }, [activeForecastRun, activeObservationLayer, forecastLayerEnabled, forecastState.capabilities]);
  const forecastTileUrl = forecastLayerEnabled && !activeObservationLayer
    && activeForecastRun && activeForecastVariable && activeForecastTime
    && (activeForecastVariable !== "wind_10m" || windFieldEnabled)
    ? mapApi.forecastTileUrl(activeForecastRun.run_id, activeForecastVariable, activeForecastTime)
    : null;
  const waterAgentContext = useMemo(() => {
    const mapSelection = riverMapSelection ? {
      kind: "river",
      id: riverMapSelection.canonical_entity_id ?? riverMapSelection.reference_feature_id ?? "",
      canonicalEntityId: riverMapSelection.canonical_entity_id,
      referenceFeatureId: riverMapSelection.reference_feature_id,
      label: riverMapSelection.feature_name,
    } : selected ? {
      kind: selected.category === "river_point" ? "river" : selected.category,
      id: selectedCanonicalId ?? selected.id,
      canonicalEntityId: selectedCanonicalId,
      label: selected.label,
    } : null;
    return buildWaterAgentContext({
      selection: mapSelection,
      basinId: focusedBasinId ?? riverMapSelection?.basin_ids?.[0],
      forecast: activeForecastRun && activeForecastVariable && activeForecastTime ? {
        modelId: forecastState.forecast.selectedModelId,
        runId: activeForecastRun.run_id,
        variableId: activeForecastVariable,
        validTime: activeForecastTime,
      } : null,
      satelliteProductId: selectedSatelliteProduct,
      activeLayerIds: [
        ...(basinBorderEnabled ? ["water_basins"] : []),
        ...(basinLabelsEnabled ? ["water_basin_labels"] : []),
        ...(referenceRiverEnabled ? ["reference_rivers"] : []),
        ...(referenceWaterbodyEnabled ? ["reference_waterbodies"] : []),
        ...(selectedSatelliteProduct ? [`satellite:${selectedSatelliteProduct}`] : []),
        ...(activeForecastVariable ? [`forecast:${activeForecastVariable}`] : []),
        ...selectedQgisLayerNames.map((name) => `qgis:${name}`),
      ],
    });
  }, [activeForecastRun, activeForecastTime, activeForecastVariable, basinBorderEnabled, basinLabelsEnabled,
    forecastState.forecast.selectedModelId, referenceRiverEnabled, referenceWaterbodyEnabled,
    riverMapSelection, selected,
    focusedBasinId, selectedCanonicalId, selectedQgisLayerNames, selectedSatelliteProduct]);

  useEffect(() => {
    windLayerRef.current?.destroy();
    windLayerRef.current = null;
    const map = mapRef.current;
    if (!map || !forecastLayerEnabled || activeObservationLayer || !activeForecastRun
        || activeForecastVariable !== "wind_10m" || !activeForecastTime) return;
    const controller = new WindParticleLayer(map);
    const requestController = new AbortController();
    setForecastWindStatus("loading");
    controller.setReducedMotion(forecastState.reducedMotion);
    windLayerRef.current = controller;
    const bounds = map.getBounds();
    let active = true;
    mapApi.forecastVectors(
      activeForecastRun.run_id,
      activeForecastVariable,
      activeForecastTime,
      [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()],
      34,
      requestController.signal,
    ).then((payload) => {
      if (!active) return;
      const vectors = Array.isArray(payload.vectors) ? payload.vectors as WindVector[] : [];
      controller.setField(vectors);
      controller.start();
      setForecastWindStatus(vectors.length ? "ready" : "error");
    }).catch(() => { if (active) setForecastWindStatus("error"); });
    return () => { active = false; requestController.abort(); controller.destroy(); if (windLayerRef.current === controller) windLayerRef.current = null; };
  }, [activeForecastRun, activeForecastTime, activeForecastVariable, activeObservationLayer,
    forecastLayerEnabled, forecastState.reducedMotion, viewportBounds]);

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
      const flowColor = meta?.color ?? "#f59e0b";
      const flowBearing = relationArrowRotationDegrees(
        link.source_lat, link.source_lon, link.target_lat, link.target_lon,
      );
      L.marker([link.target_lat, link.target_lon], {
        pane: SELECTED_GEOMETRY_PANE,
        interactive: false,
        icon: L.divIcon({
          className: "ai-su-flow-arrow-wrap",
          html: `<span class="ai-su-flow-arrow${selectedLink ? " is-selected" : ""}" style="--flow-color:${flowColor};--flow-angle:${flowBearing}deg" aria-hidden="true"><i></i></span>`,
          iconSize: [26, 26],
          iconAnchor: [13, 13],
        }),
      }).addTo(layer);
      if (selectedLink || relatedToObject) {
        L.marker([link.source_lat, link.source_lon], {
          pane: SELECTED_GEOMETRY_PANE,
          interactive: false,
          icon: L.divIcon({
            className: "ai-su-flow-origin-wrap",
            html: `<span class="ai-su-flow-origin" style="--flow-color:${flowColor}" aria-hidden="true"></span>`,
            iconSize: [18, 18],
            iconAnchor: [9, 9],
          }),
        }).addTo(layer);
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

    for (const feature of renderableFeatures) {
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
        interactive: selectionMode === "objects",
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
        interactive: selectionMode === "objects",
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
  }, [focusFeature, renderableFeatures, selectionMode]);


  useEffect(() => {
    const map = mapRef.current;
    const layer = markerLayerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();

    for (const item of displayItems) {
      const feature = item.feature;
      const selectedFeature = feature.id === selectedId;
      const symbol = semanticFeatureSymbol(feature, selectedFeature);
      const marker = L.marker([feature.lat, feature.lon], {
        pane: APP_MARKERS_PANE,
        bubblingMouseEvents: false,
        riseOnHover: true,
        zIndexOffset: selectedFeature ? 1000 : 0,
        icon: L.divIcon({
          className: "ai-su-semantic-icon",
          html: semanticSymbolHtml(symbol),
          iconSize: symbol.size,
          iconAnchor: symbol.anchor,
        }),
      });
      marker
        .bindTooltip(featureTooltip(feature, copy), {
          direction: "top",
          pane: APP_TOOLTIPS_PANE,
        })
        .on("click", (event) => {
          L.DomEvent.stopPropagation(event);
          focusFeature(feature);
        })
        .addTo(layer);
    }
  }, [copy, displayItems, focusFeature, selectedId]);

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
    setMapPreset("custom");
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

  function setCategoryVisibility(categories: string[], enabled: boolean) {
    setActiveCategories((current) => {
      const next = new Set(current);
      for (const category of categories) {
        if (enabled) next.add(category);
        else next.delete(category);
      }
      return next;
    });
  }

  function toggleOperationalLayer(layerId: OperationalLayerId, enabled: boolean) {
    setMapPreset("custom");
    if (layerId === "basins") {
      setBasinBorderEnabled(enabled);
      if (enabled && !nationalBasins) setBasinReloadKey((current) => current + 1);
    } else if (layerId === "basin_labels") {
      setBasinLabelsEnabled(enabled);
      if (enabled && !nationalBasins) setBasinReloadKey((current) => current + 1);
    } else if (layerId === "regions") {
      setRegionBoundariesEnabled(enabled);
      if (enabled && !regionBoundaries) setRegionReloadKey((current) => current + 1);
    } else if (layerId === "reference_rivers") {
      setReferenceRiverEnabled(enabled);
      setCategoryVisibility(["river", "river_point"], enabled);
      if (enabled && !referenceHydrography) setReferenceHydroReloadKey((current) => current + 1);
    } else if (layerId === "reference_waterbodies") {
      setReferenceWaterbodyEnabled(enabled);
      setCategoryVisibility(["reservoir", "lake"], enabled);
      if (enabled && !referenceHydrography) setReferenceHydroReloadKey((current) => current + 1);
    } else if (layerId === "hpp") setCategoryVisibility(["hpp"], enabled);
    else if (layerId === "gauges" || layerId === "observations") {
      setCategoryVisibility(["station"], enabled);
    } else if (layerId === "other_structures") setCategoryVisibility(["other"], enabled);
    else if (layerId === "relations") setNetworkLinksEnabled(enabled);
    else if (layerId === "satellite_products") {
      if (enabled && !satellitePresetProduct) {
        setSatelliteLayerEnabled(true);
        setSatelliteReloadKey((current) => current + 1);
        return;
      }
      setSatelliteLayerEnabled(enabled);
      if (!enabled) setSelectedSatelliteProduct(null);
      else setSelectedSatelliteProduct(satellitePresetProduct?.product_id ?? null);
    }
  }

  function applyMapPreset(preset: OperationalMapPresetId) {
    if (preset === "satellite" && !satellitePresetProduct) return;
    setMapPreset(preset);
    setBasinBorderEnabled(true);
    setRegionBoundariesEnabled(true);

    if (preset === "forecast") {
      setActiveCategories(new Set(["river", "river_point", "reservoir", "lake"]));
      setReferenceRiverEnabled(true);
      setReferenceWaterbodyEnabled(true);
      setNetworkLinksEnabled(false);
      setSatelliteLayerEnabled(false);
      setSelectedSatelliteProduct(null);
      setForecastLayerEnabled(Boolean(activeForecastRun || activeObservationLayer));
      return;
    }

    setForecastLayerEnabled(false);
    setActiveObservationLayer(null);

    if (preset === "water") {
      setActiveCategories(new Set(["river", "river_point", "reservoir", "lake"]));
      setReferenceRiverEnabled(true);
      setReferenceWaterbodyEnabled(true);
      setNetworkLinksEnabled(false);
      setSatelliteLayerEnabled(false);
      setSelectedSatelliteProduct(null);
      return;
    }
    if (preset === "hpp") {
      setActiveCategories(new Set(["river", "river_point", "reservoir", "lake", "hpp", "other"]));
      setReferenceRiverEnabled(true);
      setReferenceWaterbodyEnabled(true);
      setNetworkLinksEnabled(true);
      setSatelliteLayerEnabled(false);
      setSelectedSatelliteProduct(null);
      return;
    }
    if (preset === "monitoring") {
      setActiveCategories(new Set(["river", "river_point", "station"]));
      setReferenceRiverEnabled(true);
      setReferenceWaterbodyEnabled(false);
      setNetworkLinksEnabled(false);
      setSatelliteLayerEnabled(false);
      setSelectedSatelliteProduct(null);
      return;
    }

    setActiveCategories(new Set(["river", "river_point", "reservoir", "lake"]));
    setReferenceRiverEnabled(true);
    setReferenceWaterbodyEnabled(true);
    setNetworkLinksEnabled(false);
    setSatelliteLayerEnabled(true);
    setSelectedSatelliteProduct(satellitePresetProduct?.product_id ?? null);
  }

  function selectAllCategories() {
    setMapPreset("custom");
    setActiveCategories(
      new Set(Object.keys(CATEGORY_META))
    );
  }

  function clearCategories() {
    setMapPreset("custom");
    setActiveCategories(new Set());
  }

  function toggleRelationType(relationType: string) {
    setMapPreset("custom");
    setActiveRelationTypes((current) => {
      const next = new Set(current);
      if (next.has(relationType)) next.delete(relationType);
      else next.add(relationType);
      return next;
    });
  }

  function toggleQgisLayer(layerName: string) {
    setMapPreset("custom");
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
    const bounds = basinBoundsRef.current
      ?? (nationalBasins ? L.geoJSON(nationalBasins).getBounds() : null);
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

  function focusReferenceObject(feature: HydroMapFeatureCollection["features"][number]) {
    const id = String(feature.id ?? feature.properties.reference_feature_id);
    setSelectedReferenceId(id);
    setSelectedId(null);
    setSelectedRelationId(null);
    setSelectedRegionId(null);
    const layer = L.geoJSON(feature as GeoJSON.Feature);
    const bounds = layer.getBounds();
    if (mapRef.current && bounds.isValid()) {
      mapRef.current.fitBounds(bounds.pad(.22), { animate: true, maxZoom: 11 });
    }
    if (feature.properties.feature_type === "river_reach" && bounds.isValid()) {
      const geometry = feature.geometry;
      const anchor = geometry.type === "LineString" ? geometry.coordinates[0]
        : geometry.type === "MultiLineString" ? geometry.coordinates[0]?.[0] : null;
      const center = bounds.getCenter();
      void resolveRiverAtPoint(anchor ? Number(anchor[1]) : center.lat,
        anchor ? Number(anchor[0]) : center.lng, id);
    } else if (feature.properties.feature_type === "lake_polygon"
      || feature.properties.feature_type === "reservoir_polygon") {
      selectReferenceWaterbody(feature.properties);
    }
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
      label: propertyLabel(language, property.key, property.label),
      value: propertyValue(language, property.key, property.value),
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
  }, [selected, graphDetails, language]);
  const selectedStationSummary = useMemo(
    () => selected?.category === "station" ? stationPresentation(selected.properties) : null,
    [selected],
  );

  const categoryCounts = useMemo(() => {
    const result: Record<string, number> = {};
    for (const feature of basinScopedFeatures) {
      result[feature.category] =
        (result[feature.category] ?? 0) + 1;
    }
    return result;
  }, [basinScopedFeatures]);
  const referenceHydroCounts = useMemo(
    () => referenceHydrography?.metadata?.scope_counts ?? {},
    [referenceHydrography],
  );
  const referenceHydroCoverageCount = (
    (referenceHydroCounts.river_reach ?? 0)
    + (referenceHydroCounts.lake_polygon ?? 0)
    + (referenceHydroCounts.reservoir_polygon ?? 0)
  ) || referenceHydrography?.matched_count || 0;
  const referenceObjectBrowser = useMemo(() => {
    if (catalogueKind === "hpp" || catalogueKind === "station") {
      return { total: 0, items: [] };
    }
    if (hydroSearchResult) {
      return { total: hydroSearchResult.total, items: hydroSearchResult.features };
    }
    const query = hydroObjectQuery.trim().toLocaleLowerCase("ru-RU");
    const matches = (referenceHydrography?.features ?? []).filter((feature) => {
      const properties = feature.properties;
      const searchable = [
        properties.feature_name,
        properties.source_feature_id,
        properties.reference_feature_id,
        properties.feature_type,
        ...(properties.basin_ids ?? []),
      ].filter(Boolean).join(" ").toLocaleLowerCase("ru-RU");
      const categoryMatch = catalogueKind === "all"
        || (catalogueKind === "river" && properties.feature_type === "river_reach")
        || (catalogueKind === "waterbody" && properties.feature_type !== "river_reach");
      return categoryMatch && (!query || searchable.includes(query));
    });
    return { total: matches.length, items: matches.slice(0, 80) };
  }, [catalogueKind, hydroObjectQuery, hydroSearchResult, referenceHydrography]);
  const applicationObjectBrowser = useMemo(
    () => applicationCatalogueResults(
      features,
      hydroObjectQuery,
      selectedBasinIds,
      BASIN_IDS.length,
      catalogueKind === "all"
        ? new Set()
        : new Set(catalogueKind === "waterbody" ? ["lake", "reservoir"] : [catalogueKind]),
    ),
    [catalogueKind, features, hydroObjectQuery, selectedBasinIds],
  );
  const referenceObjectMetrics = hydroObjectBrowserMetrics({
    mapCount: referenceHydrography?.count ?? 0,
    scopeCount: referenceHydroCoverageCount,
    searchTotal: referenceObjectBrowser.total,
    rowCount: referenceObjectBrowser.items.length,
  });
  const selectedRegionSummary = useMemo(() => {
    if (!selectedRegion) return null;
    const bounds = L.geoJSON(selectedRegion as GeoJSON.Feature).getBounds();
    const inRegion = bounds.isValid()
      ? features.filter((feature) => bounds.contains([feature.lat, feature.lon]))
      : [];
    const counts: Record<string, number> = {};
    for (const feature of inRegion) counts[feature.category] = (counts[feature.category] ?? 0) + 1;
    return {
      id: String(selectedRegion.id ?? selectedRegion.properties?.region_id ?? selectedRegionId ?? ""),
      name: String(selectedRegion.properties?.name ?? selectedRegionId ?? "Регион"),
      counts,
      total: inRegion.length,
    };
  }, [features, selectedRegion, selectedRegionId]);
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
  const operationalLayerGroups = useMemo(() => {
    const enabled = new Set<string>();
    if (referenceRiverEnabled) enabled.add("reference_rivers");
    if (referenceWaterbodyEnabled) enabled.add("reference_waterbodies");
    if (activeCategories.has("hpp")) enabled.add("hpp");
    if (activeCategories.has("station")) {
      enabled.add("gauges");
      enabled.add("observations");
    }
    if (activeCategories.has("other")) enabled.add("other_structures");
    if (basinBorderEnabled) enabled.add("basins");
    if (basinLabelsEnabled) enabled.add("basin_labels");
    if (regionBoundariesEnabled) enabled.add("regions");
    if (networkLinksEnabled) enabled.add("relations");
    if (satelliteLayerEnabled) enabled.add("satellite_products");
    return buildOperationalLayerGroups({
      counts: categoryCounts,
      referenceHydroCounts,
      enabled,
      available: {
        basins: (nationalBasins?.features.length ?? 0) === BASIN_IDS.length,
        basin_labels: (nationalBasins?.features.length ?? 0) === BASIN_IDS.length,
        regions: (regionBoundaries?.features.length ?? 0) > 0,
        reference_rivers: (referenceHydroCounts.river_reach ?? 0) > 0,
        reference_waterbodies: ((referenceHydroCounts.lake_polygon ?? 0)
          + (referenceHydroCounts.reservoir_polygon ?? 0)) > 0,
        satellite_products: activatableSatelliteProducts.length > 0,
        relations: networkLinks.length > 0,
        observations: (categoryCounts.station ?? 0) > 0,
      },
      blockers: {
        ...(basinBorderError ? { basins: basinBorderError, basin_labels: basinBorderError } : {}),
        ...(satelliteError ? { satellite_products: satelliteError } : {}),
      },
      relationCount: networkLinks.length,
      satelliteCount: activatableSatelliteProducts.length,
    }, language);
  }, [activeCategories, basinBorderEnabled, basinLabelsEnabled, basinBorderError, categoryCounts, nationalBasins,
    networkLinks.length, networkLinksEnabled, referenceHydroCounts,
    referenceRiverEnabled, referenceWaterbodyEnabled,
    regionBoundaries, regionBoundariesEnabled, satelliteError,
    activatableSatelliteProducts.length,
    satelliteLayerEnabled, visibleNetworkLinks.length, language]);

  const fitSelectedBasins = useCallback((basinIds: ReadonlySet<string>) => {
    if (!mapRef.current || !nationalBasins || basinIds.size === 0) return;
    const selectedFeatures = nationalBasins.features.filter((feature) => {
      const id = String(feature.properties?.basin_id ?? feature.id ?? "");
      return basinIds.has(id);
    });
    if (!selectedFeatures.length) return;
    const bounds = L.geoJSON({
      type: "FeatureCollection",
      features: selectedFeatures,
    } as GeoJSON.FeatureCollection).getBounds();
    if (bounds.isValid()) mapRef.current.fitBounds(bounds.pad(.06), { maxZoom: 8 });
  }, [nationalBasins]);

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
  const stationUi = language === "kk" ? {
    title: "Гидробекет бойынша жиынтық", published: "Ресми дерек жарияланды",
    unavailable: "Ағымдағы көрсеткіштер жарияланбаған", level: "Су деңгейі",
    discharge: "Су шығыны", temperature: "Су температурасы", normal: "Жарияланған шектерде",
    adverse: "Қолайсыз деңгейге жетті", dangerous: "Қауіпті деңгейге жетті",
    unknown: "Шекті бағалау үшін дерек жеткіліксіз", margin: "Қауіпті деңгейге дейін",
    exceeded: "Қауіпті деңгейден жоғары", method: "AI-SU пайызы: деңгей / қауіпті шек. Бұл болжам емес.",
  } : language === "en" ? {
    title: "Gauge summary", published: "Official indicators published",
    unavailable: "Current indicators are not published", level: "Water level",
    discharge: "Discharge", temperature: "Water temperature", normal: "Within published thresholds",
    adverse: "Adverse threshold reached", dangerous: "Danger threshold reached",
    unknown: "Insufficient data for threshold assessment", margin: "Margin to danger level",
    exceeded: "Above danger level", method: "AI-SU percentage = level / danger threshold. This is not a forecast.",
  } : {
    title: "Сводка по гидропосту", published: "Официальные показатели опубликованы",
    unavailable: "Текущие показатели не опубликованы", level: "Уровень воды",
    discharge: "Расход воды", temperature: "Температура воды", normal: "В пределах опубликованных порогов",
    adverse: "Достигнут неблагоприятный уровень", dangerous: "Достигнут опасный уровень",
    unknown: "Недостаточно данных для оценки порогов", margin: "До опасного уровня",
    exceeded: "Выше опасного уровня", method: "Процент AI-SU = уровень / опасный порог. Это не прогноз.",
  };
  const stationEvidenceUi = language === "kk"
    ? { date: "Бақылау күні", source: "Дереккөз", openSource: "Жарияланымды ашу" }
    : language === "en"
      ? { date: "Observation date", source: "Source", openSource: "Open publication" }
      : { date: "Дата наблюдения", source: "Источник", openSource: "Открыть публикацию" };

  return (
    <MapWorkbench counts={[
      {
        label: copy.hydrography,
        value: hydroCatalog?.total_features ?? (hydroCatalogLoading ? "…" : "—"),
        detail: copy.hydrographyDetail,
      },
      {
        label: copy.categories.hpp,
        value: features.filter((feature) => feature.category === "hpp").length,
        detail: copy.hppDetail,
      },
      {
        label: copy.gauges,
        value: features.filter((feature) => (
          feature.dataset === "kazhydromet_national_hydroposts"
          || feature.publication_dataset === "kazhydromet_national_hydroposts"
        )).length,
        detail: copy.gaugeDetail,
      },
      {
        label: copy.basins,
        value: nationalBasins?.features.length ?? 0,
        detail: copy.basinsDetail,
      },
    ]}>

      {basinBorderError && <div className="energy-map-warning">{basinBorderError}</div>}

      {hydroCatalogError && (
        <div className="energy-map-warning" role="alert">
          <span>{language === "kk"
            ? "Өзендер мен көлдер каталогын жүктеу мүмкін болмады. Сервермен байланысты тексеріп, қайталаңыз."
            : language === "en"
              ? "The river and lake catalogue could not be loaded. Check the server connection and retry."
              : "Не удалось загрузить каталог рек и озёр. Проверьте соединение с сервером и повторите загрузку."}</span>
          <button type="button" onClick={() => setReferenceHydroReloadKey((value) => value + 1)}>
            {language === "kk" ? "Қайталау" : language === "en" ? "Retry" : "Повторить"}
          </button>
        </div>
      )}

      {catalogUnavailable && (
        <div className="energy-map-warning" role="status">
          {language === "ru"
            ? "Каталог ГЭС и гидропостов временно недоступен. Национальная гидрография продолжает работать."
            : language === "kk"
              ? "СЭС және гидробекеттер каталогы уақытша қолжетімсіз. Ұлттық гидрография жұмысын жалғастырады."
              : "The plant and gauge catalogue is temporarily unavailable. National hydrography remains available."}
        </div>
      )}

      {graphWarning && (
        <div className="energy-map-warning">
          {copy.graphWarning}
          {" "}
          {graphWarning}
        </div>
      )}

      {agentOverlay && (
        <div
          className="energy-map-warning"
          role="status"
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            background: "var(--surface-card, #ffffff)",
            borderColor: "var(--border-strong, #cbd5e1)",
            color: "var(--text-primary, #0f172a)",
          }}
        >
          <span>
            <strong>
              {language === "kk"
                ? "Агент сұрауының қабаты"
                : language === "en"
                  ? "Agent query layer"
                  : "Слой запроса агента"}
            </strong>
            {` · `}
            {language === "kk"
              ? `${agentOverlay.geojson.features.length} нысан`
              : language === "en"
                ? `${agentOverlay.geojson.features.length} ${agentOverlay.geojson.features.length === 1 ? "site" : "sites"}`
                : pluralize(agentOverlay.geojson.features.length, ["объект", "объекта", "объектов"])}
            {agentOverlay.title ? ` · ${agentOverlay.title}` : ""}
          </span>
          <span style={{ display: "inline-flex", gap: 8 }}>
            <button
              type="button"
              onClick={() => {
                const bounds = agentOverlayLayerRef.current?.getBounds();
                if (bounds?.isValid() && mapRef.current) {
                  mapRef.current.fitBounds(bounds.pad(0.18), { maxZoom: 10 });
                }
              }}
            >
              {language === "kk" ? "Жақындату" : language === "en" ? "Zoom to layer" : "Приблизить"}
            </button>
            <button
              type="button"
              onClick={() => {
                clearAgentGeoJsonOverlay();
                setAgentOverlay(null);
                if (searchParams.get("overlay") === "agent") {
                  const next = new URLSearchParams(searchParams);
                  next.delete("overlay");
                  setSearchParams(next, { replace: true });
                }
              }}
            >
              {language === "kk" ? "Жасыру" : language === "en" ? "Clear" : "Скрыть"}
            </button>
          </span>
        </div>
      )}

      <MapToolbar>
        <div className="energy-map-toolbar-group">
          <div className="energy-map-selection-mode" role="group"
            aria-label={language === "kk" ? "Картада таңдау" : language === "en" ? "Map selection" : "Выбор на карте"}>
            <button type="button" data-testid="map-select-objects" aria-pressed={selectionMode === "objects"}
              onClick={() => { setSelectionMode("objects"); setSelectedRegionId(null); mapRef.current?.closePopup(); }}>
              {language === "kk" ? "Нысандар" : language === "en" ? "Objects" : "Объекты"}
            </button>
            <button type="button" data-testid="map-select-territories" aria-pressed={selectionMode === "territories"}
              onClick={() => { setSelectionMode("territories"); mapRef.current?.closePopup(); }}>
              {language === "kk" ? "Аумақтар" : language === "en" ? "Territories" : "Территории"}
            </button>
          </div>
          <label className="energy-map-type-filter">
            <span className="energy-map-type-filter__label">{copy.objectType}</span>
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
              onChange={(event) => {
                setQuery(event.target.value);
                setHydroObjectQuery(event.target.value);
              }}
              placeholder={copy.search}
            />

            {query && (
              <button onClick={() => { setQuery(""); setHydroObjectQuery(""); }}>×</button>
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
                        {feature.type === "meteorological_station" ? (language === "en" ? "Meteorological station" : "Метеостанция") : categoryLabel(feature.category, copy)}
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
        </div>

        <details className="energy-map-layer-selector">
          <summary className="energy-map-layer-head">
            <div>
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
                onChange={(event) => {
                  setMapPreset("custom");
                  setNetworkLinksEnabled(event.target.checked);
                }}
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
            <label className={basinBorderEnabled ? "active" : ""}>
              <input
                type="checkbox"
                checked={basinBorderEnabled}
                onChange={(event) => {
                  setBasinBorderEnabled(event.target.checked);
                  if (event.target.checked && !nationalBasins) {
                    setBasinReloadKey((current) => current + 1);
                  }
                }}
              />
              <i style={{ background: "#67e8f9" }} />
              <span className="energy-map-filter-name">{copy.basinBorder}</span>
              <b>SHP</b>
            </label>
            <label className={referenceHydroEnabled ? "active" : ""}>
              <input
                type="checkbox"
                checked={referenceHydroEnabled}
                onChange={(event) => {
                  setReferenceRiverEnabled(event.target.checked);
                  setReferenceWaterbodyEnabled(event.target.checked);
                  if (event.target.checked && !referenceHydrography) {
                    setReferenceHydroReloadKey((current) => current + 1);
                  }
                }}
              />
              <i style={{ background: "#38bdf8" }} />
              <span className="energy-map-filter-name">{copy.referenceHydro}</span>
              <b>{referenceHydroCoverageCount}</b>
            </label>
            <button
              type="button"
              className={nationalBasins && (basinBorderEnabled || basinLabelsEnabled) ? "active" : ""}
              disabled={!nationalBasins}
              onClick={focusBasinBoundary}
            >
              {copy.showBasin}
            </button>
            </div>
          </div>
        </details>
      </MapToolbar>

      <div
        ref={workspaceRef}
        className={`energy-map-workspace ${
          riverInspectorLoading || riverInspector || riverInspectorError || riverInspectorBlockers.length
            || selectedRelation || selected || selectedRegionSummary ? "has-inspector" : ""
        }`}
      >
        <main className="energy-map-canvas">
          <button
            type="button"
            className="energy-map-mobile-layers"
            aria-expanded={mobileLayersOpen}
            aria-controls="map-layer-catalogue"
            onClick={() => setMobileLayersOpen((value) => !value)}
          >
            {mobileLayersOpen ? "Закрыть слои" : "Слои"}
          </button>
          <div className="energy-map-view-actions" aria-label={copy.viewControls}>
            <button type="button" onClick={focusVisibleFeatures} disabled={!visibleFeatures.length} title={copy.allObjectsTitle} aria-label={copy.allObjectsTitle}>
              <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5M8 12h8" /></svg>
            </button>
            <button type="button" onClick={focusBasinBoundary} disabled={!nationalBasins} title={copy.basinTitle} aria-label={copy.basinTitle}>
              <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 8c3-2 5 2 8 0s5-2 10 0M3 13c3-2 5 2 8 0s5-2 10 0M3 18c3-2 5 2 8 0s5-2 10 0" /></svg>
            </button>
            <button type="button" onClick={toggleMapFullscreen} title={mapFullscreen ? copy.exitFullscreen : copy.enterFullscreen} aria-label={mapFullscreen ? copy.exitFullscreen : copy.enterFullscreen}>
              {mapFullscreen ? (
                <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" /></svg>
              ) : (
                <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" /></svg>
              )}
            </button>
          </div>
          <div className="energy-map-scale-context" data-testid="map-scale-context">
            <strong>{mapZoom < 7 ? "Национальный обзор" : "Региональный масштаб"}</strong>
            <span>{mapZoom < 7
              ? "Контуры бассейнов и русла · для объектов приблизьте карту"
              : `${renderableFeatures.length} объектов в текущем окне`}</span>
          </div>
          <div id="map-layer-catalogue" className={`energy-map-gis-controls ${mobileLayersOpen ? "is-open" : ""} ${layersPanelCollapsed ? "is-collapsed" : ""}`}>
            <div className="energy-map-layer-panel-head">
              <div><strong>{layersPanelCollapsed ? "Слои" : "Центр управления"}</strong></div>
              <button
                type="button"
                data-testid="map-layer-panel-toggle"
                aria-expanded={!layersPanelCollapsed}
                aria-label={layersPanelCollapsed ? "Открыть панель слоёв" : "Свернуть панель слоёв"}
                onClick={() => setLayersPanelCollapsed((value) => !value)}
              >
                <span aria-hidden="true">{layersPanelCollapsed ? "→" : "←"}</span>
              </button>
            </div>
            <div className="energy-map-layer-panel-body">
            <section className="energy-map-presets energy-map-presets--clean" aria-label="Режим карты">
              <div className="energy-map-presets__title"><strong>Режим просмотра</strong></div>
              <div className="energy-map-presets__pills">
                {([
                  ["water", "Водный баланс"],
                  ["hpp", "ГЭС и каскады"],
                  ["monitoring", "Мониторинг"],
                  ["forecast", "Прогноз"],
                  ["satellite", "Спутник"],
                ] as const).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    data-testid={`map-preset-${id}`}
                    aria-pressed={mapPreset === id}
                    disabled={id === "satellite" && !satellitePresetProduct}
                    title={id === "satellite" && !satellitePresetProduct
                      ? "Спутниковые продукты пока недоступны"
                      : undefined}
                    onClick={() => applyMapPreset(id)}
                  >
                    <i aria-hidden="true" />
                    {label}
                  </button>
                ))}
              </div>
            </section>
            <section className="energy-map-basin-catalogue" aria-label="Водохозяйственные бассейны Казахстана">
              <div className="energy-map-basin-head">
                <strong>Бассейны ({selectedBasinIds.size}/{BASIN_IDS.length})</strong>
                <div className="energy-map-basin-links">
                  <button
                    type="button"
                    data-testid="all-basins-button"
                    className={selectedBasinIds.size === BASIN_IDS.length ? "active" : ""}
                    onClick={() => {
                      const all = new Set(BASIN_IDS);
                      setSelectedBasinIds(all);
                      fitSelectedBasins(all);
                    }}
                  >
                    Все
                  </button>
                  <span aria-hidden="true">·</span>
                  <button
                    type="button"
                    disabled={selectedBasinIds.size === 0}
                    onClick={() => setSelectedBasinIds(new Set())}
                  >
                    Сбросить
                  </button>
                </div>
              </div>
              <div className="energy-map-basin-checklist">
                {(nationalBasins?.features ?? []).map((feature) => {
                  const id = String(feature.properties?.basin_id ?? feature.id ?? "");
                  const selected = selectedBasinIds.has(id);
                  return (
                    <div key={id} className={`energy-map-basin-row ${selected ? "active" : ""}`}>
                      <label>
                        <input
                          type="checkbox"
                          checked={selected}
                          onChange={() => setSelectedBasinIds((current) => toggleBasin(current, id))}
                        />
                        <span>{basinVisual(id, selected, language).label}</span>
                      </label>
                      <button
                        type="button"
                        className="energy-map-basin-only"
                        aria-label={`${language === "kk" ? "Тек осы алапты көрсету" : language === "en" ? "Show only basin" : "Показать только бассейн"} ${basinVisual(id, true, language).label}`}
                        onClick={() => {
                          const only = new Set([id]);
                          setSelectedBasinIds(only);
                          fitSelectedBasins(only);
                        }}
                      >
                        только
                      </button>
                    </div>
                  );
                })}
              </div>
            </section>
            <section className="energy-map-object-browser" data-testid="hydro-object-browser">
              <div className="energy-map-object-browser__head">
                <div>
                  <strong>Каталог объектов</strong>
                  <small>
                    {(referenceObjectMetrics.catalogueTotal + basinScopedFeatures.length).toLocaleString("ru-RU")} в выбранных бассейнах
                    {hydroObjectQuery.trim() ? ` · найдено ${applicationObjectBrowser.length + referenceObjectBrowser.items.length}` : ""}
                  </small>
                </div>
                <b title="Отрисовано в текущем окне">На карте {referenceObjectMetrics.visibleOnMap.toLocaleString("ru-RU")}</b>
              </div>
              <div className="energy-map-object-kinds" aria-label="Тип объектов в каталоге">
                {([
                  ["all", "Все"],
                  ["river", "Реки"],
                  ["waterbody", "Озёра и водохранилища"],
                  ["hpp", "ГЭС"],
                  ["station", "Гидропосты"],
                ] as const).map(([id, label]) => (
                  <button
                    type="button"
                    key={id}
                    className={catalogueKind === id ? "active" : ""}
                    aria-pressed={catalogueKind === id}
                    onClick={() => setCatalogueKind(id)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <div className="energy-map-object-table" role="table" aria-label="Объекты карты">
                {applicationObjectBrowser.map((feature) => (
                  <button
                    type="button"
                    role="row"
                    key={feature.id}
                    className={selectedId === feature.id ? "active" : ""}
                    aria-label={`${feature.label}, ${categoryLabel(feature.category, copy)}`}
                    onClick={() => focusFeature(feature)}
                    onDoubleClick={() => focusFeature(feature)}
                  >
                    <span role="cell"><strong>{feature.label}</strong><small>{feature.dataset_label}</small></span>
                    <span role="cell"><b>{categoryLabel(feature.category, copy)}</b><small>Открыть карточку</small></span>
                  </button>
                ))}
                {referenceObjectBrowser.items.map((feature) => {
                  const properties = feature.properties;
                  const id = String(feature.id ?? properties.reference_feature_id);
                  const kind = properties.feature_type === "river_reach"
                    ? "Река"
                    : properties.feature_type === "reservoir_polygon" ? "Водохранилище" : "Озеро";
                  const label = properties.feature_name || `${kind} · ${properties.source_feature_id}`;
                  return (
                    <button
                      type="button"
                      role="row"
                      key={id}
                      className={selectedReferenceId === id ? "active" : ""}
                      aria-label={`${label}, ${kind}, ${(properties.basin_ids ?? []).join(", ")}`}
                      onClick={() => focusReferenceObject(feature)}
                      onDoubleClick={() => focusReferenceObject(feature)}
                    >
                      <span role="cell"><strong>{label}</strong><small>{properties.source_feature_id}</small></span>
                      <span role="cell"><b>{kind}</b><small>{(properties.basin_ids ?? []).map((basinId) => basinVisual(basinId, false, language).label).join(", ") || (language === "kk" ? "Алап анықталмаған" : language === "en" ? "Basin not identified" : "Бассейн не определён")}</small></span>
                    </button>
                  );
                })}
                {!applicationObjectBrowser.length && !referenceObjectBrowser.items.length && <p>Объекты по запросу не найдены.</p>}
              </div>
            </section>
            <OperationalLayerRail
              groups={operationalLayerGroups}
              onToggle={toggleOperationalLayer}
              toolsOpen={mapPreset === "forecast"}
            >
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

            <details className="energy-map-advanced-sources">
              <summary>
                <span>Расширенные источники</span>
                <small>WMS и служебные слои</small>
              </summary>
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
                  onChange={(event) => {
                    setMapPreset("custom");
                    setQgisEnabledV25(event.target.checked);
                  }}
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
            </details>
            <SatelliteProducts
              catalogue={satelliteCatalogue}
              activeProductId={selectedSatelliteProduct}
              comparison={satelliteComparison}
              timelineDate={satelliteDate}
              loading={satelliteLoading}
              error={satelliteError}
              onRetry={() => setSatelliteReloadKey((current) => current + 1)}
              onTimelineDateChange={setSatelliteDate}
              onActivate={(productId) => {
                setMapPreset("custom");
                setSatelliteLayerEnabled(Boolean(productId));
                setSelectedSatelliteProduct(productId);
              }}
            />
            <WeatherToolbox
              state={forecastState}
              dispatch={forecastDispatch}
              catalogue={satelliteCatalogue}
              enabled={forecastLayerEnabled}
              activeTheme={activeWeatherTheme}
              activeObservationLayer={activeObservationLayer}
              error={weatherObservationError}
              onEnabledChange={(enabled) => {
                if (enabled && !activeForecastRun && !activeObservationLayer) return;
                setMapPreset(enabled ? "forecast" : "custom");
                setForecastLayerEnabled(enabled);
                if (!enabled) setActiveObservationLayer(null);
              }}
              onThemeChange={(theme) => {
                setActiveWeatherTheme(theme);
              }}
              onObservationLayerChange={setActiveObservationLayer}
            />
            </OperationalLayerRail>
            </div>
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
          <ForecastRasterLayer map={mapRef.current} url={forecastTileUrl} onStatusChange={setForecastRasterStatus} />
          {forecastLayerEnabled && !activeObservationLayer && activeForecastRun && activeForecastVariable && activeForecastTime && (
            <ForecastLegend
              variableId={activeForecastVariable}
              modelId={forecastState.forecast.selectedModelId}
              status={activeForecastVariable === "wind_10m" && !windFieldEnabled ? forecastWindStatus : forecastRasterStatus}
              windFieldEnabled={windFieldEnabled}
              onWindFieldChange={setWindFieldEnabled}
            />
          )}
          {forecastLayerEnabled && !activeObservationLayer && activeForecastRun && activeForecastTime && (
            <ForecastTimeline state={forecastState} dispatch={forecastDispatch} />
          )}
        </main>

        <aside className="energy-object-panel">
          {riverInspectorLoading || riverInspector || riverInspectorError || riverInspectorBlockers.length ? (
            <ObjectInspector
              bundle={riverInspector}
              loading={riverInspectorLoading}
              error={riverInspectorError}
              unresolvedBlockers={riverInspectorBlockers}
              agentContext={waterAgentContext}
            />
          ) : selectedRelation ? (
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
          ) : !selected && selectedRegionSummary ? (
            <section className="energy-region-analysis" data-testid="region-analysis">
              <span className="energy-region-analysis__kicker">РЕГИОНАЛЬНЫЙ КОНТЕКСТ</span>
              <h2>{selectedRegionSummary.name}</h2>
              <p>{selectedRegionSummary.id} · инструменты карты применяются к выбранной области и текущему окну.</p>
              <div className="energy-region-analysis__facts">
                <div><span>Объекты</span><strong>{selectedRegionSummary.total}</strong></div>
                <div><span>ГЭС</span><strong>{selectedRegionSummary.counts.hpp ?? 0}</strong></div>
                <div><span>Гидропосты</span><strong>{selectedRegionSummary.counts.station ?? 0}</strong></div>
                <div><span>Водные объекты</span><strong>{referenceHydroCoverageCount}</strong></div>
              </div>
              <div className="energy-region-analysis__tools">
                <button type="button" data-testid="region-tool-water" onClick={() => applyMapPreset("water")}>
                  <strong>Водные ресурсы</strong><span>Реки, озёра и бассейны</span>
                </button>
                <button type="button" data-testid="region-tool-forecast" onClick={() => applyMapPreset("forecast")}>
                  <strong>Прогноз погоды</strong><span>Модель, слой и временная шкала</span>
                </button>
                <button type="button" data-testid="region-tool-hpp" onClick={() => applyMapPreset("hpp")}>
                  <strong>ГЭС и каскады</strong><span>Инфраструктура и связи</span>
                </button>
                <button type="button" data-testid="region-tool-monitoring" onClick={() => applyMapPreset("monitoring")}>
                  <strong>Мониторинг</strong><span>Посты и наблюдения</span>
                </button>
              </div>
              {activeForecastRun && forecastLayerEnabled && (
                <div className="energy-region-analysis__forecast">
                  <span>Активный прогноз</span>
                  <strong>{forecastState.forecast.selectedModelId?.toUpperCase() ?? "MODEL"} · {activeForecastVariable}</strong>
                  <small>{activeForecastTime ? new Date(activeForecastTime).toLocaleString("ru-RU", { timeZone: "UTC" }) : "Срок не выбран"} UTC</small>
                </div>
              )}
              <button type="button" className="energy-region-analysis__close" onClick={() => setSelectedRegionId(null)}>Закрыть контекст</button>
            </section>
          ) : !selected ? (
            <div className="energy-object-empty">
              <span>⌖</span>
              <strong>{copy.selectObject}</strong>
              <p>{copy.selectObjectHint}</p>
            </div>
          ) : (
            <>
              {waterAgentContext && <AskAiSu context={waterAgentContext} />}
              <div className="energy-object-head">
                <div
                  className="energy-object-dot"
                  style={{
                    background: categoryMeta(selected.category).color,
                  }}
                />
                <div>
                  <span>{selected.type === "meteorological_station" ? (language === "en" ? "Meteorological station" : "Метеостанция") : categoryLabel(selected.category, copy)}</span>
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

              {selectedStationSummary && (
                <section className={`energy-station-summary is-${selectedStationSummary.status}`}>
                  <div className="energy-station-summary__head">
                    <div><span>{stationUi.title}</span><strong>{stationUi[selectedStationSummary.status]}</strong></div>
                    <b>{selectedStationSummary.hasMeasurement ? stationUi.published : stationUi.unavailable}</b>
                  </div>
                  <div className="energy-station-summary__metrics">
                    <div><span>{stationUi.level}</span><strong>{selectedStationSummary.levelCm === null ? "—" : `${fmt(selectedStationSummary.levelCm)} см`}</strong></div>
                    <div><span>{stationUi.discharge}</span><strong>{selectedStationSummary.dischargeM3s === null ? "—" : `${fmt(selectedStationSummary.dischargeM3s)} м³/с`}</strong></div>
                    <div><span>{stationUi.temperature}</span><strong>{selectedStationSummary.temperatureC === null ? "—" : `${fmt(selectedStationSummary.temperatureC)} °C`}</strong></div>
                  </div>
                  {selectedStationSummary.marginToDangerCm !== null && (
                    <p><strong>{selectedStationSummary.marginToDangerCm >= 0 ? stationUi.margin : stationUi.exceeded}:</strong> {fmt(Math.abs(selectedStationSummary.marginToDangerCm))} см
                      {selectedStationSummary.dangerUtilizationPercent !== null && ` · ${fmt(selectedStationSummary.dangerUtilizationPercent)}%`}
                    </p>
                  )}
                  <div className="energy-station-summary__provenance">
                    <span><b>{stationEvidenceUi.date}:</b> {selectedStationSummary.observationDate ?? "—"}</span>
                    <span><b>{stationEvidenceUi.source}:</b> {selectedStationSummary.sourceName ?? "—"}</span>
                    {selectedStationSummary.sourceUrl && (
                      <a href={selectedStationSummary.sourceUrl} target="_blank" rel="noreferrer">{stationEvidenceUi.openSource} ↗</a>
                    )}
                  </div>
                  <small>{stationUi.method}</small>
                </section>
              )}

              <MapObjectAnalyticsPanel feature={selected} />

              <MapObjectAnalyticsCard feature={selected} language={language} />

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
                        </th>
                        <td>{property.technical === "source_url" && typeof property.value === "string"
                          ? <a href={property.value} target="_blank" rel="noreferrer">{property.label} ↗</a>
                          : String(property.value)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {(selectedEntityLoading || selectedEntityBundle || selectedEntityError) && (
                <div className="energy-object-live-data">
                  <div className="energy-object-section-title">DWH · измерения и связи</div>
                  <ObjectInspector
                    bundle={selectedEntityBundle}
                    loading={selectedEntityLoading}
                    error={selectedEntityError}
                  />
                </div>
              )}

              {!selectedEntityBundle && !selectedEntityLoading && selected && (
                <ObjectRelationsPanel key={selected.id} identity={selectedCanonicalId ?? selected.id} />
              )}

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
    </MapWorkbench>
  );
}
