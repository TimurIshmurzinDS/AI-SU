import * as echarts from "echarts";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import {
  analyticsApi,
  type AnalyticsDataset,
} from "../api/analytics";
import { agentHubApi } from "../api/agentHub";
import { domainPredicates, doubleClickMode, egoNetwork, placeNewNeighbors, selectGraphNode, stablePosition, type GraphData, type Position } from "./graphLayout";
import { attachNodeDragPersistence, enableFullCanvasGraphRoam } from "./graphRoam";
import { graphCounter } from "./dataLakeCounters";
import SatelliteImportPanel from "./SatelliteImportPanel";
import { DataTable, DataTableBody, DataTableCell, DataTableHead, DataTableHeader, DataTableRow } from "../components/ui/DataTable";

import "./EnergyDataLake.css";

const DATASET_ACTION_COPY = {
  ru: { explore: "Исследовать в аналитике", swipe: "Проведите по таблице, чтобы увидеть остальные столбцы." },
  kk: { explore: "Аналитикада зерттеу", swipe: "Қалған бағандарды көру үшін кестені көлденең сырғытыңыз." },
  en: { explore: "Explore in Analytics", swipe: "Swipe across the table to see more columns." },
} as const;

function formatValue(value: unknown) {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (Number.isFinite(n)) {
    return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 3 }).format(n);
  }
  if (typeof value === "object") {
    try { return JSON.stringify(value); } catch { return String(value); }
  }
  return String(value);
}

function escapeTooltip(value: unknown) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character] ?? character);
}

function EChart({
  option,
  viewportKey,
  onClick,
  onDoubleClick,
  onNodeDrag,
}: {
  option: echarts.EChartsOption;
  viewportKey: string;
  onClick?: (params: any) => void;
  onDoubleClick?: (params: any) => void;
  onNodeDrag?: (id: string, position: Position) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const previousViewportKey = useRef<string | null>(null);
  const callbacks = useRef({ onClick, onDoubleClick, onNodeDrag });
  const ignoreClickUntil = useRef(0);
  const liveDragCleanup = useRef<() => void>(() => {});
  callbacks.current = { onClick, onDoubleClick, onNodeDrag };

  function installGraphInteractions(chart: echarts.ECharts) {
    liveDragCleanup.current();
    enableFullCanvasGraphRoam(chart);
    liveDragCleanup.current = attachNodeDragPersistence(chart, (id, position) => {
      ignoreClickUntil.current = performance.now() + 300;
      callbacks.current.onNodeDrag?.(id, position);
    });
  }

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current);
    chartRef.current = chart;
    let lastClick: { id: string; at: number } | null = null;
    chart.on("click", (params: any) => {
      const now = performance.now();
      if (now < ignoreClickUntil.current) return;
      const id = params.dataType === "node" ? params.data?.id : null;
      if (typeof id !== "string") return;
      if (lastClick?.id === id && now - lastClick.at <= 500) {
        lastClick = null;
        callbacks.current.onDoubleClick?.(params);
      } else {
        lastClick = { id, at: now };
        callbacks.current.onClick?.(params);
      }
    });

    const observer = new ResizeObserver(() => {
      chart.resize();
      installGraphInteractions(chart);
    });
    observer.observe(ref.current);

    return () => {
      observer.disconnect();
      liveDragCleanup.current();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const priorSeries = (chart as any).getModel()?.getSeriesByIndex?.(0);
    const keepViewport = previousViewportKey.current === viewportKey;
    const center = keepViewport ? priorSeries?.get?.("center") : null;
    const zoom = keepViewport ? priorSeries?.get?.("zoom") : null;
    const series = option.series;
    const updatedOption = center && Number.isFinite(zoom) && Array.isArray(series)
      ? { ...option, series: series.map((item) => ({ ...item, center, zoom })) }
      : option;
    liveDragCleanup.current();
    chart.setOption(updatedOption, true);
    previousViewportKey.current = viewportKey;
    installGraphInteractions(chart);
  }, [option, viewportKey]);

  return <div ref={ref} className="lake-graph" />;
}

function datasetGroup(name: string) {
  if (name.startsWith("fact_")) return "facts";
  if (name.startsWith("dim_")) return "dimensions";
  if (name.startsWith("bridge_")) return "bridges";
  if (name.startsWith("vw_")) return "views";
  return "system";
}

const LAKE_COPY = {
  ru: {
    title: "Каталог данных", description: "PostgreSQL DWH — каталог наборов данных, GraphDB — семантическая карта знаний.", tables: "Таблицы", views: "Представления", rowsDwh: "Строки DWH", rowsDwhHint: "Сумма строк физических таблиц DWH без учёта представлений", triples: "Триплеты",
    sourceRegistry: "Реестр источников", sources: "источников", loading: "Загрузка…", refreshSources: "Обновить источники", sourceScope: "Классификация охвата бассейна", scope: "охват", direct: "прямой", entityLinked: "через объект", national: "национальный", global: "глобальный", out: "вне охвата", unresolved: "не определён", last: "последняя попытка", never: "никогда", metricDetails: "Метрики", lifecycle: "жизненный цикл", raw: "сырьё", parsed: "разобрано", normalized: "нормализовано", canonical: "канонические объекты", created: "создано", linked: "связано", reference: "справочные", applicationEntities: "прикладные объекты", facts: "факты", observations: "наблюдения", specialized: "специализированные", relations: "связи", spatial: "геоданные", activeApplication: "активные прикладные",
    postgresCatalog: "Каталог PostgreSQL", knowledgeGraph: "Граф знаний", satelliteData: "Спутниковые данные", datasets: "Наборы данных", searchCatalog: "Поиск по каталогу…", datasetRows: "строк", selectTable: "Выберите таблицу в каталоге.", rows: "Строк", fields: "Поля", links: "Связи", structure: "Структура набора данных", structureHint: "Понятные названия и технические поля.", related: "Связанные наборы данных", relatedHint: "Переходы по внешним ключам и идентификаторам без графовой схемы.", noRelated: "Явных связей для этой таблицы не найдено.", inferred: "выведено", previewTitle: "Предпросмотр данных", previewRows: "Показаны первые {{count}} строк.", horizontalHint: "По горизонтали: Shift + колёсико мыши или нижняя полоса прокрутки", previewSearch: "Поиск в предпросмотре…", previewAria: "Предпросмотр данных с горизонтальной прокруткой",
    groups: { facts: "Факты", dimensions: "Справочники", bridges: "Связующие таблицы", views: "Представления", system: "Системные" },
    semanticMap: "Семантическая карта", semanticHint: "ГЭС, реки, регионы и организации в едином графе.", wholeGraph: "Весь граф", back: "Назад", classes: "Классы и типы", rebuild: "Перестроить граф", online: "GraphDB в сети", offline: "GraphDB недоступен", searchObject: "Поиск объекта…", searchAria: "Поиск объекта графа", objectType: "Тип объекта", allTypes: "Все типы", graphRelations: "Связи", graphHelpTitle: "Положение узлов служит только для визуального представления. Смысл имеют типы узлов и подтверждённые отношения.", graphHelp: "Один клик — сведения; двойной — раскрыть или свернуть связи. Перетаскивание двигает только выбранный узел. Положение узлов не означает расстояние или силу связи.", selectNodeRelations: "Выберите узел или найдите объект, чтобы открыть его связи.", showMore: "Показано {{count}} связей. Показать ещё", ontologyClass: "Класс онтологии", entity: "Сущность", selectNode: "Выберите узел графа, чтобы увидеть свойства и связи.", postgresObservations: "Наблюдения PostgreSQL", records: "записей", date: "Дата", parameter: "Параметр", value: "Значение", noObservations: "За последние три календарных года наблюдений нет.", incoming: "Входящие связи", ontologyTooltip: "Класс онтологии", instanceTooltip: "Экземпляр",
    updateError: "Не удалось обновить каталог Data Lake.", graphError: "GraphDB не ответил. PostgreSQL доступен.", searchError: "Поиск по графу недоступен.", tableError: "Не удалось открыть таблицу.", observationsError: "Не удалось загрузить наблюдения гидропоста.", graphDbError: "Ошибка GraphDB.", expandError: "Не удалось раскрыть связи.",
  },
  kk: {
    title: "Деректер каталогы", description: "PostgreSQL DWH — деректер жиынтығының каталогы, GraphDB — білімнің семантикалық картасы.", tables: "Кестелер", views: "Көріністер", rowsDwh: "DWH жолдары", rowsDwhHint: "Көріністерді есептемегендегі DWH физикалық кестелерінің жол саны", triples: "Триплеттер",
    sourceRegistry: "Дереккөздер тізілімі", sources: "дереккөз", loading: "Жүктелуде…", refreshSources: "Дереккөздерді жаңарту", sourceScope: "Алапты қамту жіктемесі", scope: "қамту", direct: "тікелей", entityLinked: "нысан арқылы", national: "ұлттық", global: "ғаламдық", out: "қамтудан тыс", unresolved: "анықталмаған", last: "соңғы әрекет", never: "ешқашан", metricDetails: "Метрикалар", lifecycle: "өмірлік цикл", raw: "бастапқы", parsed: "талданған", normalized: "қалыпқа келтірілген", canonical: "канондық нысандар", created: "құрылған", linked: "байланысқан", reference: "анықтамалық", applicationEntities: "қолданбалы нысандар", facts: "фактілер", observations: "бақылаулар", specialized: "арнайы", relations: "байланыстар", spatial: "кеңістіктік деректер", activeApplication: "белсенді қолданбалы",
    postgresCatalog: "PostgreSQL каталогы", knowledgeGraph: "Білім графы", satelliteData: "Спутниктік деректер", datasets: "Деректер жиынтықтары", searchCatalog: "Каталогтан іздеу…", datasetRows: "жол", selectTable: "Каталогтан кестені таңдаңыз.", rows: "Жолдар", fields: "Өрістер", links: "Байланыстар", structure: "Деректер жиынтығының құрылымы", structureHint: "Түсінікті атаулар мен техникалық өрістер.", related: "Байланысты деректер жиынтықтары", relatedHint: "Граф схемасынсыз сыртқы кілттер мен идентификаторлар арқылы өту.", noRelated: "Бұл кесте үшін айқын байланыстар табылмады.", inferred: "шығарылған", previewTitle: "Деректерді алдын ала қарау", previewRows: "Алғашқы {{count}} жол көрсетілді.", horizontalHint: "Көлденең жылжыту: Shift + тінтуір дөңгелегі немесе төменгі жолақ", previewSearch: "Алдын ала қараудан іздеу…", previewAria: "Көлденең жылжитын деректерді алдын ала қарау",
    groups: { facts: "Фактілер", dimensions: "Анықтамалықтар", bridges: "Байланыстырушы кестелер", views: "Көріністер", system: "Жүйелік" },
    semanticMap: "Семантикалық карта", semanticHint: "СЭС, өзендер, өңірлер мен ұйымдар бір графта.", wholeGraph: "Толық граф", back: "Артқа", classes: "Кластар мен түрлер", rebuild: "Графты қайта құру", online: "GraphDB желіде", offline: "GraphDB қолжетімсіз", searchObject: "Нысанды іздеу…", searchAria: "Граф нысанын іздеу", objectType: "Нысан түрі", allTypes: "Барлық түрлер", graphRelations: "Байланыстар", graphHelpTitle: "Түйіндердің орны тек көрнекі көрсетуге арналған. Мағынасы бар бөлігі — түйін түрлері мен расталған қатынастар.", graphHelp: "Бір рет басу — мәлімет; екі рет — байланыстарды ашу немесе жию. Сүйреу тек таңдалған түйінді жылжытады. Түйін орны қашықтықты немесе байланыс күшін білдірмейді.", selectNodeRelations: "Байланыстарын ашу үшін түйінді таңдаңыз немесе нысанды табыңыз.", showMore: "{{count}} байланыс көрсетілді. Тағы көрсету", ontologyClass: "Онтология класы", entity: "Мән", selectNode: "Қасиеттері мен байланыстарын көру үшін граф түйінін таңдаңыз.", postgresObservations: "PostgreSQL бақылаулары", records: "жазба", date: "Күні", parameter: "Параметр", value: "Мәні", noObservations: "Соңғы үш күнтізбелік жылда бақылаулар жоқ.", incoming: "Кіріс байланыстар", ontologyTooltip: "Онтология класы", instanceTooltip: "Дана",
    updateError: "Data Lake каталогын жаңарту мүмкін болмады.", graphError: "GraphDB жауап бермеді. PostgreSQL қолжетімді.", searchError: "Граф бойынша іздеу қолжетімсіз.", tableError: "Кестені ашу мүмкін болмады.", observationsError: "Гидробекет бақылауларын жүктеу мүмкін болмады.", graphDbError: "GraphDB қатесі.", expandError: "Байланыстарды ашу мүмкін болмады.",
  },
  en: {
    title: "Data Catalog", description: "PostgreSQL DWH is the dataset catalog; GraphDB is the semantic knowledge map.", tables: "Tables", views: "Views", rowsDwh: "DWH rows", rowsDwhHint: "Total rows in physical DWH tables, excluding views", triples: "Triples",
    sourceRegistry: "Source registry", sources: "sources", loading: "Loading…", refreshSources: "Refresh sources", sourceScope: "Basin scope classification", scope: "scope", direct: "direct", entityLinked: "entity-linked", national: "national", global: "global", out: "out of scope", unresolved: "unresolved", last: "last attempt", never: "never", metricDetails: "Metric details", lifecycle: "lifecycle", raw: "raw", parsed: "parsed", normalized: "normalized", canonical: "canonical", created: "created", linked: "linked", reference: "reference", applicationEntities: "application entities", facts: "facts", observations: "observations", specialized: "specialized", relations: "relations", spatial: "spatial", activeApplication: "active application",
    postgresCatalog: "PostgreSQL Catalog", knowledgeGraph: "Knowledge Graph", satelliteData: "Satellite data", datasets: "Datasets", searchCatalog: "Search catalog…", datasetRows: "rows", selectTable: "Select a table from the catalog.", rows: "Rows", fields: "Fields", links: "Relations", structure: "Dataset structure", structureHint: "Readable labels and technical field names.", related: "Related datasets", relatedHint: "Navigate through foreign keys and identifiers without a graph diagram.", noRelated: "No explicit relations were found for this table.", inferred: "inferred", previewTitle: "Data preview", previewRows: "First {{count}} rows.", horizontalHint: "Horizontal scroll: Shift + mouse wheel or the bottom scrollbar", previewSearch: "Search preview…", previewAria: "Horizontally scrollable data preview",
    groups: { facts: "Facts", dimensions: "Dimensions", bridges: "Bridge tables", views: "Views", system: "System" },
    semanticMap: "Semantic map", semanticHint: "Hydropower plants, rivers, regions, and organizations in one graph.", wholeGraph: "Whole graph", back: "Back", classes: "Classes and types", rebuild: "Rebuild graph", online: "GraphDB online", offline: "GraphDB offline", searchObject: "Search object…", searchAria: "Search graph object", objectType: "Object type", allTypes: "All types", graphRelations: "Relations", graphHelpTitle: "Node positions are only a visual aid. Node types and validated relations carry the meaning.", graphHelp: "Click for details; double-click to expand or collapse relations. Dragging moves only the selected node. Node position does not represent distance or relation strength.", selectNodeRelations: "Select a node or find an object to open its relations.", showMore: "{{count}} relations shown. Show more", ontologyClass: "Ontology class", entity: "Entity", selectNode: "Select a graph node to view its properties and relations.", postgresObservations: "PostgreSQL observations", records: "records", date: "Date", parameter: "Parameter", value: "Value", noObservations: "No observations are available for the last three calendar years.", incoming: "Incoming relations", ontologyTooltip: "Ontology class", instanceTooltip: "Instance",
    updateError: "Unable to refresh the Data Lake catalog.", graphError: "GraphDB did not respond. PostgreSQL is available.", searchError: "Graph search is unavailable.", tableError: "Unable to open the table.", observationsError: "Unable to load gauge observations.", graphDbError: "GraphDB error.", expandError: "Unable to expand relations.",
  },
} as const;

type LakeCopy = (typeof LAKE_COPY)[keyof typeof LAKE_COPY];

function groupLabel(group: string, copy: LakeCopy) {
  switch (group) {
    case "facts": return copy.groups.facts;
    case "dimensions": return copy.groups.dimensions;
    case "bridges": return copy.groups.bridges;
    case "views": return copy.groups.views;
    default: return copy.groups.system;
  }
}

const HIDDEN_SOURCE_IDS = new Set(["nisvr"]);

function groupIcon(group: string) {
  switch (group) {
    case "facts": return "▦";
    case "dimensions": return "◇";
    case "bridges": return "⇄";
    case "views": return "◫";
    default: return "⚙";
  }
}

export default function EnergyDataLake() {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const copy = LAKE_COPY[language];
  const [tab, setTab] = useState<"graph" | "postgres" | "satellite">("postgres");
  const [sources, setSources] = useState<Awaited<ReturnType<typeof analyticsApi.sources>>["sources"]>([]);
  const [sourcesError, setSourcesError] = useState("");
  const [sourcesLoading, setSourcesLoading] = useState(false);
  const [graphStats, setGraphStats] = useState<any>(null);
  const [graphStatsStatus, setGraphStatsStatus] = useState<"loading" | "ready" | "error">("loading");
  const [catalogStatus, setCatalogStatus] = useState<"loading" | "ready" | "error">("loading");
  const publishedSnapshot = useRef<string | null>(null);

  async function refreshGraphStats() {
    setGraphStatsStatus("loading");
    try {
      const response = await analyticsApi.graph();
      if (!response.data?.available) throw new Error("GraphDB unavailable");
      setGraphStats(response.data);
      setGraphStatsStatus("ready");
    } catch {
      setGraphStatsStatus("error");
    }
  }

  async function refreshSources() {
    setSourcesLoading(true);
    setSourcesError("");
    try {
      const response = await analyticsApi.sources();
      setSources(response.sources.filter((source) => !HIDDEN_SOURCE_IDS.has(source.source_id)));
    }
    catch (cause) { setSourcesError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setSourcesLoading(false); }
  }

  useEffect(() => { void refreshSources(); void refreshGraphStats(); }, []);

  useEffect(() => {
    const refresh = () => {
      void refreshSources();
      void refreshGraphStats();
      void Promise.all([analyticsApi.catalog(), analyticsApi.relationships()]).then(([catalogResult, relationshipsResult]) => {
        setCatalog(catalogResult.data);
        setCatalogStatus("ready");
        setRelationships(relationshipsResult.data);
        setGraph(null);
      }).catch(() => { setCatalogStatus("error"); setError(copy.updateError); });
    };
    window.addEventListener("ai-energy:data-refresh", refresh);
    return () => window.removeEventListener("ai-energy:data-refresh", refresh);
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
        const [catalogResult, relationshipResult] = await Promise.all([
          analyticsApi.catalog(), analyticsApi.relationships(),
        ]);
        if (!active) return;
        setCatalog(catalogResult.data);
        setCatalogStatus("ready");
        setRelationships(relationshipResult.data);
        setGraph(null);
        void refreshSources();
        void refreshGraphStats();
      } catch { /* Keep the last published view if polling fails. */ }
    };
    void check();
    const timer = window.setInterval(() => void check(), 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);
  const [catalog, setCatalog] = useState<any>(null);
  const [relationships, setRelationships] = useState<any>(null);
  const [graph, setGraph] = useState<any>(null);
  const [graphMode, setGraphMode] = useState<"overview" | "one" | "two">("overview");
  const [focusedGraph, setFocusedGraph] = useState<GraphData>({ nodes: [], edges: [] });
  const [selectedGraphId, setSelectedGraphId] = useState<string | null>(null);
  const [focusedGraphId, setFocusedGraphId] = useState<string | null>(null);
  const [graphHistory, setGraphHistory] = useState<string[]>([]);
  const [graphSearchText, setGraphSearchText] = useState("");
  const [graphSearchType, setGraphSearchType] = useState("");
  const [graphSearchResults, setGraphSearchResults] = useState<Array<{ iri: string; label: string; type: string; canonical_id: string }>>([]);
  const [hiddenPredicates, setHiddenPredicates] = useState<string[]>([]);
  const [expertGraph, setExpertGraph] = useState(false);
  const [positions, setPositions] = useState<Record<string, Position>>({});
  const positionsRef = useRef<Record<string, Position>>({});
  const [layoutRevision, setLayoutRevision] = useState(0);
  const requestController = useRef<AbortController | null>(null);
  const detailController = useRef<AbortController | null>(null);
  const [selectedDataset, setSelectedDataset] = useState("");
  const [datasetRows, setDatasetRows] = useState<any>(null);
  const [selectedEntity, setSelectedEntity] = useState<any>(null);
  const [stationObservations, setStationObservations] = useState<any>(null);
  const [stationObservationsLoading, setStationObservationsLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [tableSearch, setTableSearch] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.allSettled([
      analyticsApi.catalog(),
      analyticsApi.relationships(),
    ]).then(([catalogResult, relationshipResult]) => {
      if (catalogResult.status === "fulfilled") {
        const data = catalogResult.value.data;
        setCatalog(data);
        setCatalogStatus("ready");

        const preferred =
          data?.datasets?.find((item: AnalyticsDataset) =>
            item.name.includes("hydropower_generation")
          ) ??
          data?.datasets?.find((item: AnalyticsDataset) =>
            item.name.startsWith("fact_")
          ) ??
          data?.datasets?.[0];

        if (preferred) setSelectedDataset(preferred.name);
      }

      if (relationshipResult.status === "fulfilled") {
        setRelationships(relationshipResult.value.data);
      }

    });
  }, []);

  useEffect(() => {
    if (tab !== "graph" || graph) return;
    let active = true;
    // The current basin graph contains more than 250 asserted domain edges.
    // Request the endpoint's full bounded ABox page so Whole Graph does not
    // render artificial isolated components caused by LIMIT truncation.
    analyticsApi.graphExplorer(1000)
      .then((response) => { if (active) setGraph(response.data); })
      .catch(() => { if (active) setError(copy.graphError); });
    return () => { active = false; };
  }, [tab, graph]);

  useEffect(() => {
    if (!graph?.nodes?.length) return;
    const key = `graph-layout:${graph?.semantic_graph ?? "hydro-kg"}:${graph?.semantic_triples ?? "unknown"}`;
    let saved: Record<string, Position> = {};
    try { saved = JSON.parse(localStorage.getItem(key) || "{}"); } catch { saved = {}; }
    setPositions(() => {
      const next = { ...saved };
      (graph.nodes as Array<{ id: string }>).forEach((node, index) => { next[node.id] ??= stablePosition(node.id, index); });
      positionsRef.current = next;
      return next;
    });
  }, [graph]);

  useEffect(() => {
    if (!graph || !Object.keys(positions).length) return;
    const key = `graph-layout:${graph?.semantic_graph ?? "hydro-kg"}:${graph?.semantic_triples ?? "unknown"}`;
    localStorage.setItem(key, JSON.stringify(positionsRef.current));
  }, [graph, positions]);

  useEffect(() => {
    const query = graphSearchText.trim();
    if (query.length < 2) { setGraphSearchResults([]); return; }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      analyticsApi.graphSearch(query, graphSearchType || undefined, controller.signal)
        .then((response) => setGraphSearchResults(response.data?.results ?? []))
        .catch((cause) => { if (cause?.name !== "AbortError") setError(copy.searchError); });
    }, 300);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [graphSearchText, graphSearchType]);

  useEffect(() => {
    if (!selectedDataset) return;
    setDatasetRows(null);

    analyticsApi
      .rows(selectedDataset, 100, 0)
      .then((response) => setDatasetRows(response.data))
      .catch((cause) =>
        setError(
          cause instanceof Error ? cause.message : copy.tableError
        )
      );
  }, [selectedDataset]);

  const datasets: AnalyticsDataset[] = catalog?.datasets ?? [];

  const groupedDatasets = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = datasets.filter(
      (item) =>
        !q ||
        item.label.toLowerCase().includes(q) ||
        item.name.toLowerCase().includes(q)
    );

    const result: Record<string, AnalyticsDataset[]> = {
      facts: [],
      dimensions: [],
      bridges: [],
      views: [],
      system: [],
    };

    for (const item of filtered) {
      result[datasetGroup(item.name)].push(item);
    }
    return result;
  }, [datasets, search]);

  const selectedMeta = useMemo(
    () => datasets.find((item) => item.name === selectedDataset) ?? null,
    [datasets, selectedDataset]
  );

  const relatedTables = useMemo(() => {
    if (!selectedDataset) return [];

    const edges = relationships?.edges ?? [];
    const nodes = relationships?.nodes ?? [];
    const nodeMap = new Map(nodes.map((node: any) => [node.id, node]));

    return edges
      .filter(
        (edge: any) =>
          edge.source === selectedDataset || edge.target === selectedDataset
      )
      .map((edge: any) => {
        const other =
          edge.source === selectedDataset ? edge.target : edge.source;
        const node: any = nodeMap.get(other);

        return {
          name: other,
          label: node?.label ?? other,
          relation: edge.label,
          columns:
            edge.source === selectedDataset
              ? edge.source_columns
              : edge.target_columns,
          inferred: Boolean(edge.inferred),
        };
      });
  }, [relationships, selectedDataset]);

  const availableGraph = useMemo<GraphData>(() => {
    const nodes = new Map<string, any>();
    const edges = new Map<string, any>();
    for (const item of graph?.nodes ?? []) nodes.set(item.id, item);
    for (const item of focusedGraph.nodes ?? []) nodes.set(item.id, item);
    for (const item of [...(graph?.edges ?? []), ...(focusedGraph.edges ?? [])]) {
      edges.set(`${item.source}|${item.predicate}|${item.target}`, item);
    }
    return { nodes: [...nodes.values()], edges: [...edges.values()] };
  }, [graph, focusedGraph]);
  const relationVocabulary = useMemo(() => domainPredicates(availableGraph), [availableGraph]);
  const displayGraph = useMemo<GraphData>(() => {
    const base = graphMode === "overview" ? (graph ?? { nodes: [], edges: [] }) : availableGraph;
    const classFocus = availableGraph.nodes.some((node) => node.id === focusedGraphId && node.kind === "ONTOLOGY_CLASS");
    const ego = graphMode === "overview" ? base : egoNetwork(base, focusedGraphId, graphMode === "two" ? 2 : 1, expertGraph || classFocus);
    return {
      ...ego,
      nodes: (ego.nodes ?? []).filter((node: any) => expertGraph || node.kind !== "ONTOLOGY_CLASS").slice(0, 500),
      edges: (ego.edges ?? []).filter((edge: any) =>
        (expertGraph || edge.kind === "DOMAIN") && !hiddenPredicates.includes(edge.predicate)
      ),
    };
  }, [graphMode, graph, availableGraph, focusedGraphId, hiddenPredicates, expertGraph]);

  const graphOption = useMemo<echarts.EChartsOption>(() => {
    const nodes = displayGraph?.nodes ?? [];
    const edges = displayGraph?.edges ?? [];
    const categoryFor = (item: any) =>
      item.kind === "ONTOLOGY_CLASS"
          ? copy.ontologyTooltip
        : String(item.type ?? "Entity");
    const types: string[] = Array.from(
      new Set(nodes.map(categoryFor)),
    );

    return {
      animation: false,
      color: ["#2563eb", "#0891b2", "#16a34a", "#d97706", "#7c3aed", "#be185d", "#64748b", "#0f766e"],
      tooltip: {
        padding: 10,
        textStyle: { fontSize: 14 },
        formatter: (params: any) => {
          if (params.dataType === "edge") return escapeTooltip(params.data?.predicate ?? params.data?.label);
          const kind = params.data?.kind === "ONTOLOGY_CLASS" ? copy.ontologyTooltip : copy.instanceTooltip;
          return `<strong>${escapeTooltip(params.data?.name)}</strong><br/>${kind} · ${escapeTooltip(params.data?.type)}`;
        },
      },
      legend: [{
        data: types,
        type: "scroll",
        bottom: 0,
        itemWidth: 14,
        itemHeight: 10,
        textStyle: { fontSize: 14 },
      }],
      series: [
        {
          type: "graph",
          layout: "none",
          roam: true,
          draggable: true,
          center: focusedGraphId && graphMode !== "overview"
            ? [positionsRef.current[focusedGraphId]?.x ?? 0, positionsRef.current[focusedGraphId]?.y ?? 0]
            : undefined,
          label: { show: graphMode !== "overview", position: "right", formatter: "{b}", fontSize: 14 },
          edgeLabel: {
            show: graphMode !== "overview" && (edges.length <= 16),
            fontSize: 12,
            formatter: (params: any) =>
              params.data?.kind === "DOMAIN" ? params.data?.label ?? "" : "",
          },
          lineStyle: { opacity: 0.48, curveness: 0.08 },
          emphasis: { focus: "adjacency" },
          categories: types.map((type) => ({ name: type })),
          data: nodes.map((item: any) => ({
            id: item.id,
            x: positionsRef.current[item.id]?.x ?? stablePosition(item.id, nodes.indexOf(item)).x,
            y: positionsRef.current[item.id]?.y ?? stablePosition(item.id, nodes.indexOf(item)).y,
            name: item.label,
            type: item.type,
            kind: item.kind,
            label:
              item.type === "HydrologicalStation"
                ? { show: false }
                : undefined,
            emphasis: { label: { show: true, fontSize: 14, fontWeight: 700 } },
            category: Math.max(0, types.indexOf(categoryFor(item))),
            symbol: item.kind === "ONTOLOGY_CLASS" ? "diamond" : "circle",
            itemStyle:
              item.id === selectedGraphId
                ? { borderColor: "#f59e0b", borderWidth: 4 }
                : item.kind === "ONTOLOGY_CLASS"
                ? { borderColor: "#ffffff", borderWidth: 2 }
                : undefined,
            symbolSize:
              item.kind === "ONTOLOGY_CLASS"
                ? 48
                : item.type === "HydropowerPlant"
                ? 40
                : item.type === "River"
                  ? 34
                  : 28,
            value: item.id,
          })),
          links: edges.map((item: any) => ({
            source: item.source,
            target: item.target,
            label: item.label,
            kind: item.kind,
            lineStyle:
              item.kind === "INSTANCE_OF"
                ? { type: "dashed", opacity: 0.22, width: 1 }
                : item.kind === "SUBCLASS_OF"
                  ? { type: "dotted", opacity: 0.55, width: 1.5 }
                  : { opacity: 0.58, width: 2 },
          })),
        },
      ],
    };
  }, [displayGraph, positions, focusedGraphId, selectedGraphId, graphMode, layoutRevision, copy]);

  async function openEntity(iri: string, signal?: AbortSignal) {
    try {
      setStationObservations(null);
      setStationObservationsLoading(false);
      const response = await analyticsApi.graphEntity(iri, signal);
      if (signal?.aborted) return;
      const entity = response.data;
      setSelectedEntity(entity);
      if (entity.type === "HydrologicalStation") {
        setStationObservationsLoading(true);
        try {
          const observations = await analyticsApi.graphEntityObservations(iri);
          if (!signal?.aborted) setStationObservations(observations.data);
        } catch (cause) {
          if (signal?.aborted) return;
          setError(
            cause instanceof Error
              ? cause.message
              : copy.observationsError
          );
        } finally {
          if (!signal?.aborted) setStationObservationsLoading(false);
        }
      } else setCatalogStatus("error");
    } catch (cause) {
      if ((cause as Error)?.name === "AbortError") return;
      setError(cause instanceof Error ? cause.message : copy.graphDbError);
    }
  }

  function selectEntity(iri: string) {
    if (selectedGraphId === iri && selectedEntity?.iri === iri) return;
    detailController.current?.abort();
    const controller = new AbortController();
    detailController.current = controller;
    const knownNode = availableGraph.nodes.find((node) => node.id === iri);
    if (knownNode?.kind === "ONTOLOGY_CLASS") setExpertGraph(true);
    const next = selectGraphNode(graphMode, focusedGraphId, iri);
    setSelectedGraphId(next.selectedId);
    // Keep next.focusedId and next.mode: clicking for details never re-centers
    // a 1-hop or 2-hop view; double-click is the explicit navigation action.
    setSelectedEntity({
      iri,
      label: knownNode?.label ?? iri.split("/").at(-1) ?? iri,
      type: knownNode?.type ?? "Entity",
      kind: knownNode?.kind ?? "INSTANCE",
      properties: [],
      incoming: [],
    });
    void openEntity(iri, controller.signal);
  }

  async function focusEntity(iri: string, limit = 120, remember = true, depth: 1 | 2 = 1) {
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    detailController.current?.abort();
    const detailRequest = new AbortController();
    detailController.current = detailRequest;
    const knownNode = availableGraph.nodes.find((node) => node.id === iri);
    if (knownNode?.kind === "ONTOLOGY_CLASS" || iri.startsWith("https://aiforenergy.kz/ontology/")) setExpertGraph(true);
    if (remember && focusedGraphId && focusedGraphId !== iri && graphMode !== "overview") {
      setGraphHistory((history) => [...history.slice(-19), focusedGraphId]);
    }
    setSelectedGraphId(iri);
    setFocusedGraphId(iri);
    setGraphMode(depth === 2 ? "two" : "one");
    if (selectedGraphId !== iri || !selectedEntity) {
      setSelectedEntity({
        iri,
        label: knownNode?.label ?? iri.split("/").at(-1) ?? iri,
        type: knownNode?.type ?? "Entity",
        kind: knownNode?.kind ?? (iri.startsWith("https://aiforenergy.kz/ontology/") ? "ONTOLOGY_CLASS" : "INSTANCE"),
        properties: [],
        incoming: [],
      });
    }
    // Detail loading must not wait for the neighborhood query: the inspector
    // remains useful even when a dense node's neighborhood is slow or fails.
    const detailPromise = openEntity(iri, detailRequest.signal);
    try {
      const response = await analyticsApi.graphNeighborhood(iri, limit, controller.signal, depth);
      if (controller.signal.aborted) return;
      const neighborhood = response.data;
      setFocusedGraph((current: any) => {
        const nodes = new Map<string, any>();
        const edges = new Map<string, any>();
        for (const item of current?.nodes ?? []) nodes.set(item.id, item);
        for (const item of neighborhood?.nodes ?? []) nodes.set(item.id, item);
        for (const item of current?.edges ?? []) {
          edges.set(`${item.source}|${item.predicate}|${item.target}`, item);
        }
        for (const item of neighborhood?.edges ?? []) {
          edges.set(`${item.source}|${item.predicate}|${item.target}`, item);
        }
        return { ...neighborhood, nodes: [...nodes.values()], edges: [...edges.values()] };
      });
      setPositions(() => {
        const next = { ...positionsRef.current };
        next[iri] ??= { x: 0, y: 0 };
        const placed = placeNewNeighbors(next, iri, (neighborhood?.nodes ?? []).map((node: any) => node.id));
        positionsRef.current = placed;
        return placed;
      });
      await detailPromise;
    } catch (cause) {
      if ((cause as Error)?.name === "AbortError") return;
      setError(cause instanceof Error ? cause.message : copy.expandError);
    }
  }

  function backGraph() {
    const previous = graphHistory.at(-1);
    if (!previous) { setFocusedGraphId(null); setGraphMode("overview"); return; }
    setGraphHistory((history) => history.slice(0, -1));
    void focusEntity(previous, 120, false);
  }

  const filteredRows = useMemo(() => {
    const rows = datasetRows?.rows ?? [];
    const q = tableSearch.trim().toLowerCase();
    if (!q) return rows;

    return rows.filter((row: any) =>
      Object.values(row).some((value) =>
        String(value ?? "").toLowerCase().includes(q)
      )
    );
  }, [datasetRows, tableSearch]);

  return (
    <div className="lake-page">
      <header className="lake-header">
        <div>
          <h1>{copy.title}</h1>
          <p>{copy.description}</p>
        </div>

        <div className="lake-header-stats">
          <div><span>{copy.tables}</span><strong>{graphCounter(catalog?.table_count, catalogStatus, language)}</strong></div>
          <div><span>{copy.views}</span><strong>{graphCounter(catalog?.view_count, catalogStatus, language)}</strong></div>
          <div>
            <span title={copy.rowsDwhHint}>{copy.rowsDwh}</span>
            <strong>{graphCounter(catalog?.total_rows, catalogStatus, language)}</strong>
          </div>
          <div><span>Semantic</span><strong>{graphCounter(graphStats?.semantic_triples, graphStatsStatus, language)}</strong></div>
          <div><span>Provenance</span><strong>{graphCounter(graphStats?.provenance_triples, graphStatsStatus, language)}</strong></div>
          <div>
            <span title="All named GraphDB graphs; Semantic and Provenance are shown separately">{copy.triples}</span>
            <strong>
              {graphCounter(graphStats?.total_triples, graphStatsStatus, language)}
            </strong>
          </div>
        </div>
      </header>

      <details className="lake-source-inventory" aria-label={copy.sourceRegistry}>
        <summary className="lake-source-heading">
          <strong>{copy.sourceRegistry}</strong>
          <span>{sourcesLoading ? copy.loading : `${sources.length} ${copy.sources}`}</span>
        </summary>
        <div className="lake-source-body">
          <div className="lake-source-actions">
            <button type="button" onClick={() => void refreshSources()} disabled={sourcesLoading}>
              {sourcesLoading ? copy.loading : copy.refreshSources}
            </button>
          </div>
          {sourcesError && <div role="alert">{sourcesError}</div>}
          <div className="lake-source-list">
          {sources.map((source) => <div key={source.source_id} className="lake-source-item">
            <strong>{source.name}</strong>
            <span>{source.category} · Wave {source.wave}</span>
            <span>{source.status} · raw {source.asset_count} · normalized {source.normalized_records}</span>
            <span>basin-linked {source.basin_records} · application entities {source.application_entities} · facts {source.observations} · spatial {source.spatial_features}</span>
            <small>{source.blocker ?? source.scope} · {copy.last}: {source.last_attempt ?? copy.never}</small>
            <span title={copy.sourceScope}>
              {copy.scope}: {copy.direct} {source.scope_breakdown.BASIN_DIRECT} / {copy.entityLinked} {source.scope_breakdown.BASIN_ENTITY_LINKED}
              {source.scope_breakdown.NATIONAL_CONTEXT > 0 && <> / {copy.national} {source.scope_breakdown.NATIONAL_CONTEXT}</>}
              {source.scope_breakdown.GLOBAL_CONTEXT > 0 && <> / {copy.global} {source.scope_breakdown.GLOBAL_CONTEXT}</>}
              {source.scope_breakdown.OUT_OF_SCOPE > 0 && <> / {copy.out} {source.scope_breakdown.OUT_OF_SCOPE}</>}
              {source.scope_breakdown.UNRESOLVED_SCOPE > 0 && <> / {copy.unresolved} {source.scope_breakdown.UNRESOLVED_SCOPE}</>}
            </span>
            <details>
              <summary>{copy.metricDetails}</summary>
              <span>{copy.lifecycle}: {copy.raw} {source.asset_count} / {copy.parsed} {source.parsed_records} / {copy.normalized} {source.normalized_records}</span>
              <span>{copy.canonical}: {copy.created} {source.canonical_created_entities} / {copy.linked} {source.canonical_linked_entities} / {copy.reference} {source.reference_entities}</span>
              <span>{copy.applicationEntities}: {source.application_entities} · {copy.scope}: {source.scope_metric_unit}</span>
              <span>{copy.facts}: {copy.observations} {source.observations} / {copy.specialized} {source.specialized_facts} / {copy.relations} {source.relations}</span>
              <span>{copy.spatial}: {copy.reference} {source.reference_spatial_features} / {copy.linked} {source.canonical_spatial_links} / {copy.activeApplication} {source.active_application_geometries}</span>
              {source.eo_metrics && <span>
                EO: ready {source.eo_metrics.eo_ready_entities} / discoveries {source.eo_metrics.scene_discoveries}
                {" / scenes "}{source.eo_metrics.scene_assets} / artifacts {source.eo_metrics.derived_artifacts}
                {" / validated "}{source.eo_metrics.validated_results}
              </span>}
            </details>
            </div>)}
          </div>
        </div>
      </details>

      {error && <div className="lake-error">{error}</div>}

      <div className="lake-tabs">
<button
          className={tab === "postgres" ? "active" : ""}
          onClick={() => setTab("postgres")}
        >
          {copy.postgresCatalog}
        </button>
        <button
          className={tab === "graph" ? "active" : ""}
          onClick={() => setTab("graph")}
        >
          {copy.knowledgeGraph}
        </button>
        <button
          className={tab === "satellite" ? "active" : ""}
          onClick={() => setTab("satellite")}
        >
          {copy.satelliteData}
        </button>
      </div>

      {tab === "satellite" ? <SatelliteImportPanel /> : tab === "postgres" ? (
        <div className="catalog-workspace">
          <aside className="catalog-sidebar">
            <div className="catalog-sidebar-head">
              <strong>{copy.datasets}</strong>
              <span>{datasets.length}</span>
            </div>

            <input
              className="catalog-search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={copy.searchCatalog}
            />

            <div className="catalog-groups">
              {Object.entries(groupedDatasets).map(([group, items]) => {
                if (!items.length) return null;

                return (
                  <section key={group} className="catalog-group">
                    <div className="catalog-group-title">
                      <span>{groupIcon(group)}</span>
                      <strong>{groupLabel(group, copy)}</strong>
                      <small>{items.length}</small>
                    </div>

                    {items.map((item) => (
                      <button
                        key={item.name}
                        className={selectedDataset === item.name ? "active" : ""}
                        onClick={() => setSelectedDataset(item.name)}
                      >
                        <strong>{item.label}</strong>
                        <span>{item.name}</span>
                        <small>
                          {formatValue(item.row_count)} {copy.datasetRows} · {item.kind}
                        </small>
                      </button>
                    ))}
                  </section>
                );
              })}
            </div>
          </aside>

          <main className="dataset-workspace">
            {!selectedMeta ? (
              <div className="dataset-empty">{copy.selectTable}</div>
            ) : (
              <>
                <div className="dataset-titlebar">
                  <div>
                    <span className="dataset-kind">
                      {selectedMeta.kind === "view" ? "VIEW" : "TABLE"}
                    </span>
                    <h2>{selectedMeta.label}</h2>
                    <p>{selectedMeta.name}</p>
                    <Link className="dataset-explore-link" to={`/analytics?workbenchDataset=${encodeURIComponent(selectedMeta.name)}`}>
                      {DATASET_ACTION_COPY[language].explore}
                    </Link>
                  </div>

                  <div className="dataset-summary">
                    <div><span>{copy.rows}</span><strong>{formatValue(datasetRows?.total)}</strong></div>
                    <div><span>{copy.fields}</span><strong>{selectedMeta.columns.length}</strong></div>
                    <div><span>{copy.links}</span><strong>{relatedTables.length}</strong></div>
                  </div>
                </div>

                <div className="dataset-section dataset-preview-section">
                  <div className="section-heading preview-heading">
                    <div>
                      <strong>{copy.previewTitle}</strong>
                      <span>
                        {copy.previewRows.replace("{{count}}", String(datasetRows?.rows?.length ?? 0))}
                      </span>
                      <small className="dataset-scroll-hint">
                        {copy.horizontalHint}
                      </small>
                      <small className="dataset-scroll-hint-mobile">{DATASET_ACTION_COPY[language].swipe}</small>
                    </div>

                    <input
                      value={tableSearch}
                      onChange={(event) => setTableSearch(event.target.value)}
                      placeholder={copy.previewSearch}
                    />
                  </div>

                  <div
                    className="dataset-table-wrap"
                    role="region"
                    aria-label={copy.previewAria}
                    tabIndex={0}
                    onWheel={(event) => {
                      if (!event.shiftKey || event.deltaY === 0) return;
                      const scrollArea = event.currentTarget.querySelector<HTMLElement>(".hydro-table-scroll");
                      if (!scrollArea || scrollArea.scrollWidth <= scrollArea.clientWidth) return;
                      scrollArea.scrollLeft += event.deltaY;
                      event.preventDefault();
                    }}
                  >
                    <DataTable>
                      <DataTableHeader>
                        <DataTableRow>
                          {selectedMeta.columns.map((column) => (
                            <DataTableHead key={column.name}>
                              <strong>{column.label}</strong>
                              <small>{column.name}</small>
                            </DataTableHead>
                          ))}
                        </DataTableRow>
                      </DataTableHeader>

                      <DataTableBody>
                        {filteredRows.map((row: any, index: number) => (
                          <DataTableRow key={index}>
                            {selectedMeta.columns.map((column) => (
                              <DataTableCell key={column.name}>
                                {formatValue(row[column.name])}
                              </DataTableCell>
                            ))}
                          </DataTableRow>
                        ))}
                      </DataTableBody>
                    </DataTable>
                  </div>
                </div>

                <div className="dataset-section">
                  <div className="section-heading">
                    <div>
                      <strong>{copy.structure}</strong>
                      <span>{copy.structureHint}</span>
                    </div>
                  </div>

                  <div className="field-cards">
                    {selectedMeta.columns.map((column) => (
                      <div className="field-card" key={column.name}>
                        <div className={`field-type ${column.kind}`}>
                          {column.kind === "numeric"
                            ? "#"
                            : column.kind === "datetime"
                              ? "◷"
                              : column.kind === "boolean"
                                ? "✓"
                                : column.kind === "json"
                                  ? "{}"
                                  : "A"}
                        </div>

                        <div>
                          <strong>{column.label}</strong>
                          <span>{column.name}</span>
                          <small>
                            {column.type}
                            {column.nullable ? " · nullable" : ""}
                          </small>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="dataset-section">
                  <div className="section-heading">
                    <div>
                      <strong>{copy.related}</strong>
                      <span>{copy.relatedHint}</span>
                    </div>
                  </div>

                  <div className="relation-cards">
                    {!relatedTables.length && (
                      <div className="relation-empty">
                        {copy.noRelated}
                      </div>
                    )}

                    {relatedTables.map((item: any, index: number) => (
                      <button
                        key={`${item.name}-${index}`}
                        onClick={() => setSelectedDataset(item.name)}
                      >
                        <div>
                          <strong>{item.label}</strong>
                          <span>{item.name}</span>
                          <small>
                            {item.relation}
                            {item.columns?.length
                              ? ` · ${item.columns.join(", ")}`
                              : ""}
                            {item.inferred ? ` · ${copy.inferred}` : ""}
                          </small>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>


              </>
            )}
          </main>
        </div>
      ) : (
        <div className="graph-workspace">
          <main className="lake-main-card">
            <div className="lake-card-header">
              <div>
                <strong>{copy.semanticMap}</strong>
                <span>{copy.semanticHint}</span>
              </div>

              <div className="graph-header-actions">
                <div className="graph-mode-tabs">
                  <button
                    className={graphMode === "overview" ? "active" : ""}
                    onClick={() => setGraphMode("overview")}
                  >
                    {copy.wholeGraph}
                  </button>
                  <button
                    className={graphMode === "one" ? "active" : ""}
                    disabled={!focusedGraphId && !selectedGraphId}
                    onClick={() => {
                      const target = graphMode === "overview" ? selectedGraphId ?? focusedGraphId : focusedGraphId;
                      if (target && target !== focusedGraphId) void focusEntity(target);
                      else if (target) setGraphMode("one");
                    }}
                  >
                    1-hop
                  </button>
                  <button className={graphMode === "two" ? "active" : ""} disabled={!focusedGraphId && !selectedGraphId} onClick={() => {
                    const target = graphMode === "overview" ? selectedGraphId ?? focusedGraphId : focusedGraphId;
                    if (target) void focusEntity(target, 240, false, 2);
                  }}>2-hop</button>
                  <button disabled={graphMode === "overview" && !graphHistory.length} onClick={backGraph}>{copy.back}</button>
                  <button className={expertGraph ? "active" : ""} onClick={() => {
                    if (expertGraph && (selectedEntity?.kind === "ONTOLOGY_CLASS" || focusedGraphId?.startsWith("https://aiforenergy.kz/ontology/"))) {
                      setGraphMode("overview");
                      setSelectedGraphId(null);
                      setFocusedGraphId(null);
                      setSelectedEntity(null);
                    }
                    setExpertGraph((enabled) => !enabled);
                  }}>
                    {copy.classes}
                  </button>
                  <button onClick={() => {
                    setLayoutRevision((revision) => revision + 1);
                    const next = Object.fromEntries((graph?.nodes ?? []).map((node: any, index: number) => [node.id, stablePosition(node.id, index + (layoutRevision + 1) * 7)])) as Record<string, Position>;
                    positionsRef.current = next;
                    setPositions(next);
                  }}>{copy.rebuild}</button>
                </div>
                <span className={graph?.available ? "status-ok" : "status-off"}>
                  {graph?.available ? copy.online : copy.offline}
                </span>
              </div>
            </div>

            <div className="graph-toolbar">
              <div className="graph-search-box">
                <input value={graphSearchText} onChange={(event) => setGraphSearchText(event.target.value)} placeholder={copy.searchObject} aria-label={copy.searchAria} />
                <select value={graphSearchType} onChange={(event) => setGraphSearchType(event.target.value)} aria-label={copy.objectType}>
                  <option value="">{copy.allTypes}</option>
                  {[...new Set((availableGraph.nodes ?? []).map((node) => node.type))].sort().map((type) => <option key={type} value={type}>{type}</option>)}
                </select>
                {!!graphSearchResults.length && <div className="graph-search-results">
                  {graphSearchResults.map((item) => <button key={item.iri} onClick={() => {
                    setGraphSearchResults([]);
                    setGraphSearchText("");
                    void focusEntity(item.iri);
                  }}><strong>{item.label}</strong><span>{item.type} · {item.canonical_id}</span></button>)}
                </div>}
              </div>
              <details className="graph-relations-filter">
                <summary>{copy.graphRelations}</summary>
                {relationVocabulary.map((predicate) => <label key={predicate}>
                  <input type="checkbox" checked={!hiddenPredicates.includes(predicate)} onChange={() => setHiddenPredicates((hidden) => hidden.includes(predicate) ? hidden.filter((item) => item !== predicate) : [...hidden, predicate])} />
                  {predicate.split(/[\/#]/).at(-1)}
                </label>)}
              </details>
            </div>
            <small className="graph-science-help" title={copy.graphHelpTitle}>
              {copy.graphHelp}
            </small>

            {graphMode !== "overview" && !focusedGraphId ? (
              <div className="graph-focus-empty">
                {copy.selectNodeRelations}
              </div>
            ) : (
              <EChart
                option={graphOption}
                viewportKey={`${graphMode}:${focusedGraphId ?? "none"}:${layoutRevision}`}
                onNodeDrag={(id, position) => {
                  positionsRef.current = { ...positionsRef.current, [id]: position };
                  if (graph) {
                    const key = `graph-layout:${graph.semantic_graph ?? "hydro-kg"}:${graph.semantic_triples ?? "unknown"}`;
                    localStorage.setItem(key, JSON.stringify(positionsRef.current));
                  }
                }}
                onClick={(params) => {
                  if (
                    params.dataType === "node" &&
                    typeof params.data?.value === "string"
                  ) {
                    selectEntity(params.data.value);
                  }
                }}
                onDoubleClick={(params) => {
                  if (
                    params.dataType === "node" &&
                    typeof params.data?.value === "string"
                  ) {
                    const iri = params.data.value;
                    if (doubleClickMode(graphMode, focusedGraphId, iri) === "overview") {
                      setGraphMode("overview");
                    } else {
                      void focusEntity(iri);
                    }
                  }
                }}
              />
            )}
            {focusedGraph.has_more && focusedGraphId && graphMode !== "overview" && <button className="graph-show-more" onClick={() => void focusEntity(focusedGraphId, Math.min(500, (focusedGraph.relation_limit ?? 120) + 100), false, graphMode === "two" ? 2 : 1)}>
              {copy.showMore.replace("{{count}}", String(focusedGraph.shown_relations))}
            </button>}
          </main>

          <aside className="lake-inspector">
            <div className="lake-inspector-title">{selectedEntity?.kind === "ONTOLOGY_CLASS" ? copy.ontologyClass : copy.entity}</div>

            {!selectedEntity ? (
              <div className="lake-empty">
                {copy.selectNode}
              </div>
            ) : (
              <>
                <div className="entity-heading">
                  <strong>{selectedEntity.label}</strong>
                  <span>{selectedEntity.type}</span>
                  <small>{selectedEntity.iri?.split("/").at(-1)}</small>
                </div>

                <div className="property-list">
                  {selectedEntity.properties.map((item: any, index: number) => (
                    <div key={index}>
                      <span>{item.label}</span>
                      <strong>{formatValue(item.display_value)}</strong>
                    </div>
                  ))}
                </div>

                {selectedEntity.type === "HydrologicalStation" && (
                  <>
                    <div className="lake-inspector-title secondary">
                      {copy.postgresObservations}
                    </div>
                    {stationObservationsLoading ? (
                      <div className="station-observations-empty">{copy.loading}</div>
                    ) : stationObservations?.observations?.length ? (
                      <>
                        <div className="station-observation-summary">
                          <span>
                            {formatValue(stationObservations.earliest_date)} — {formatValue(stationObservations.latest_date)}
                          </span>
                          <strong>{formatValue(stationObservations.total)} {copy.records}</strong>
                        </div>
                        <div className="station-observations-table-wrap">
                          <table>
                            <thead>
                              <tr><th>{copy.date}</th><th>{copy.parameter}</th><th>{copy.value}</th></tr>
                            </thead>
                            <tbody>
                              {stationObservations.observations.map((item: any, index: number) => (
                                <tr key={`${item.observation_date}-${item.parameter_name}-${index}`}>
                                  <td>{formatValue(item.observation_date)}</td>
                                  <td>{formatValue(item.parameter_name)}</td>
                                  <td>
                                    {formatValue(item.value_numeric ?? item.value_text)}{" "}
                                    <small>{formatValue(item.unit)}</small>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </>
                    ) : (
                      <div className="station-observations-empty">
                        {copy.noObservations}
                      </div>
                    )}
                  </>
                )}

                {!!selectedEntity.incoming?.length && (
                  <>
                    <div className="lake-inspector-title secondary">
                      {copy.incoming}
                    </div>

                    <div className="incoming-list">
                      {selectedEntity.incoming.map(
                        (item: any, index: number) => (
                          <button
                            key={index}
                            onClick={() => void focusEntity(item.subject)}
                          >
                            <strong>{item.subject_label}</strong>
                            <span>{item.predicate_label}</span>
                          </button>
                        )
                      )}
                    </div>
                  </>
                )}
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
