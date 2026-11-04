import { Bot, ChartNoAxesCombined, Database, FileText, Info, MapPinned, Workflow } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { analyticsApi } from "../api/analytics";
import RecentActivity from "../features/navigation/RecentActivity";
import "./Dashboard.css";

type Copy = {
  index: string;
  eyebrow: string;
  title: string;
  subtitle: string;
  primary: string;
  secondary: string;
  statusTitle: string;
  statusText: string;
  datasets: string;
  entities: string;
  relations: string;
  connection: string;
  online: string;
  offline: string;
  loading: string;
  partial: string;
  modulesTitle: string;
  modulesText: string;
  analytics: string;
  analyticsText: string;
  lake: string;
  lakeText: string;
  agents: string;
  agentsText: string;
  automation: string;
  automationText: string;
  map: string;
  mapText: string;
  reliability: string;
  reliabilityText: string;
  liveData: string;
  geography: string;
  system: string;
  aboutTitle: string;
  aboutText: string;
  reportsTitle: string;
  reportsText: string;
};

const COPY: Record<"ru" | "kk" | "en", Copy> = {
  ru: {
    index: "Операционный контур / 01",
    eyebrow: "Гидроэнергетическая платформа Казахстана",
    title: "Обзор платформы",
    subtitle:
      "Гидрологические данные, карта и аналитика Казахстана.",
    primary: "Открыть аналитику",
    secondary: "Перейти к карте",
    statusTitle: "Состояние данных",
    statusText: "Доступность и объём подключённых данных.",
    datasets: "Наборы данных",
    entities: "Сущности графа",
    relations: "Связи графа",
    connection: "Контур данных",
    online: "в сети",
    offline: "Нет подключения",
    loading: "Загрузка…",
    partial: "Часть данных недоступна",
    modulesTitle: "Рабочие модули",
    modulesText: "Данные, расчёты и отчёты.",
    analytics: "Аналитика",
    analyticsText: "Сравнение показателей, графики и исследование данных.",
    lake: "Energy Data Lake",
    lakeText: "Источники, таблицы, профили и структура данных.",
    agents: "ИИ-агенты",
    agentsText: "Decision Agent и Data Digest с опорой на данные платформы.",
    automation: "Автоматизация",
    automationText: "Загрузка, обновление и обработка источников по расписанию.",
    map: "Карта",
    mapText: "Гидрообъекты и энергетическая инфраструктура в пространстве.",
    reliability: "Проверяемость",
    reliabilityText: "Происхождение данных и явные границы доступных фактов.",
    liveData: "Данные в реальном контексте",
    geography: "Казахстан / водно-энергетический контур",
    system: "AI-Su / Decision infrastructure",
    aboutTitle: "О проекте",
    aboutText: "AI-Su — исследовательская и прикладная платформа для работы с данными о водных ресурсах и энергетике Казахстана.",
    reportsTitle: "Отчёты",
    reportsText: "Сохранённые результаты анализа и доступные ссылки на источники.",
  },
  kk: {
    index: "Операциялық контур / 01",
    eyebrow: "Қазақстанның гидроэнергетикалық платформасы",
    title: "Платформаға шолу",
    subtitle:
      "Қазақстанның гидрологиялық деректері, картасы мен талдауы.",
    primary: "Аналитиканы ашу",
    secondary: "Картаға өту",
    statusTitle: "Деректер күйі",
    statusText: "Қосылған деректердің қолжетімділігі мен көлемі.",
    datasets: "Деректер жиынтығы",
    entities: "Граф нысандары",
    relations: "Граф байланыстары",
    connection: "Деректер контуры",
    online: "желіде",
    offline: "Байланыс жоқ",
    loading: "Жүктелуде…",
    partial: "Кейбір деректер қолжетімсіз",
    modulesTitle: "Жұмыс модульдері",
    modulesText: "Деректер, есептеулер мен есептер.",
    analytics: "Аналитика",
    analyticsText: "Көрсеткіштерді салыстыру, графиктер және деректерді зерттеу.",
    lake: "Energy Data Lake",
    lakeText: "Дереккөздер, кестелер, профильдер және деректер құрылымы.",
    agents: "AI агенттері",
    agentsText: "Платформа деректеріне сүйенетін Decision Agent және Data Digest.",
    automation: "Автоматтандыру",
    automationText: "Дереккөздерді кесте бойынша жүктеу, жаңарту және өңдеу.",
    map: "Карта",
    mapText: "Гидронысандар мен энергетикалық инфрақұрылым кеңістікте.",
    reliability: "Тексерілуі",
    reliabilityText: "Деректердің шығу тегі және қолжетімді фактілердің айқын шекарасы.",
    liveData: "Деректер нақты контексте",
    geography: "Қазақстан / су-энергетикалық контур",
    system: "AI-Su / Decision infrastructure",
    aboutTitle: "Жоба туралы",
    aboutText: "AI-Su — Қазақстанның су ресурстары мен энергетикасы туралы деректермен жұмыс істеуге арналған зерттеу және қолданбалы платформа.",
    reportsTitle: "Есептер",
    reportsText: "Сақталған талдау нәтижелері және қолжетімді дереккөз сілтемелері.",
  },
  en: {
    index: "Operational layer / 01",
    eyebrow: "Hydropower intelligence for Kazakhstan",
    title: "Platform overview",
    subtitle:
      "Hydrological data, maps and analysis for Kazakhstan.",
    primary: "Open analytics",
    secondary: "View the map",
    statusTitle: "Data status",
    statusText: "Availability and size of connected data.",
    datasets: "Datasets",
    entities: "Graph entities",
    relations: "Graph relations",
    connection: "Data layer",
    online: "online",
    offline: "No connection",
    loading: "Loading…",
    partial: "Some data unavailable",
    modulesTitle: "Working modules",
    modulesText: "Data, analysis and reports.",
    analytics: "Analytics",
    analyticsText: "Metric comparison, charts and structured data exploration.",
    lake: "Energy Data Lake",
    lakeText: "Sources, tables, profiles and data structure.",
    agents: "AI agents",
    agentsText: "Decision Agent and Data Digest grounded in platform evidence.",
    automation: "Automation",
    automationText: "Scheduled source ingestion, refresh and processing.",
    map: "Map",
    mapText: "Hydro assets and energy infrastructure in spatial context.",
    reliability: "Traceability",
    reliabilityText: "Data provenance and explicit boundaries of available evidence.",
    liveData: "Data in operational context",
    geography: "Kazakhstan / water-energy system",
    system: "AI-Su / Decision infrastructure",
    aboutTitle: "About the project",
    aboutText: "AI-Su is a research and applied platform for working with data on water resources and energy in Kazakhstan.",
    reportsTitle: "Reports",
    reportsText: "Saved analysis results and available source links.",
  },
};

function metric(payload: unknown, names: string[]): number | null {
  if (payload == null || typeof payload !== "object") return null;

  const object = payload as Record<string, unknown>;
  if (object.available === false || object.status === "UNAVAILABLE") return null;
  for (const name of names) {
    const value = object[name];
    if (typeof value === "number" && Number.isFinite(value)) return value;
    if (Array.isArray(value)) return value.length;
  }
  return null;
}

function unwrapDashboardAnalytics(value: unknown): unknown {
  if (value != null && typeof value === "object" && "data" in value) {
    const wrapped = value as { ok?: boolean; data?: unknown };
    if (wrapped.ok !== false) return wrapped.data;
  }
  return value;
}

export default function Dashboard() {
  const { i18n } = useTranslation();
  const lang = (i18n.resolvedLanguage || i18n.language || "ru")
    .slice(0, 2)
    .toLowerCase();
  const copy = COPY[lang === "kk" ? "kk" : lang === "en" ? "en" : "ru"];

  const [catalog, setCatalog] = useState<unknown>(null);
  const [graph, setGraph] = useState<unknown>(null);
  const [availability, setAvailability] = useState<"online" | "partial" | "offline">("offline");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;

    Promise.allSettled([analyticsApi.catalog(), analyticsApi.graph()]).then(
      (results) => {
        if (!active) return;
        if (results[0].status === "fulfilled") {
          setCatalog(unwrapDashboardAnalytics(results[0].value));
        }
        if (results[1].status === "fulfilled") {
          setGraph(unwrapDashboardAnalytics(results[1].value));
        }
        const catalogData = results[0].status === "fulfilled" ? unwrapDashboardAnalytics(results[0].value) : null;
        const graphData = results[1].status === "fulfilled" ? unwrapDashboardAnalytics(results[1].value) : null;
        const catalogReady = results[0].status === "fulfilled" && results[0].value?.ok !== false &&
          !!catalogData && typeof catalogData === "object" && Array.isArray((catalogData as { datasets?: unknown }).datasets);
        const graphReady = results[1].status === "fulfilled" && results[1].value?.ok !== false &&
          !!graphData && typeof graphData === "object" && (graphData as { available?: boolean }).available === true;
        setAvailability(catalogReady && graphReady ? "online" : catalogReady || graphReady ? "partial" : "offline");
        setLoading(false);
      },
    );

    return () => {
      active = false;
    };
  }, []);

  const datasets = useMemo(
    () => metric(catalog, ["datasets", "items", "catalog", "dataset_count", "datasets_count", "count"]),
    [catalog],
  );
  const entities = useMemo(
    () => metric(graph, ["entities", "entity_count", "nodes"]),
    [graph],
  );
  const relations = useMemo(
    () => metric(graph, ["relations", "relation_count", "edges"]),
    [graph],
  );

  const modules = [
    { to: "/map", title: copy.map, text: copy.mapText, icon: MapPinned },
    { to: "/analytics", title: copy.analytics, text: copy.analyticsText, icon: ChartNoAxesCombined },
    { to: "/data-lake", title: copy.lake, text: copy.lakeText, icon: Database },
    { to: "/agents", title: copy.agents, text: copy.agentsText, icon: Bot },
    { to: "/reports", title: copy.reportsTitle, text: copy.reportsText, icon: FileText },
    { to: "/automation", title: copy.automation, text: copy.automationText, icon: Workflow },
    { to: "/about", title: copy.aboutTitle, text: copy.aboutText, icon: Info },
  ];

  const stats = [
    { label: copy.datasets, value: datasets },
    { label: copy.entities, value: entities },
    { label: copy.relations, value: relations },
  ];

  return (
    <div className="dashboard-page-v2">
      <header className="dashboard-header">
        <div className="dashboard-header-copy"><h1>{copy.title}</h1><p>{copy.subtitle}</p></div>
        <div className="dashboard-header-actions">
          <Link to="/analytics" className="dashboard-primary-action">{copy.primary}</Link>
          <Link to="/map" className="dashboard-secondary-action">{copy.secondary}</Link>
        </div>
      </header>

      <div className="dashboard-summary-layout">
        <section className="dashboard-overview" aria-labelledby="data-status-title">
          <div className="dashboard-section-heading"><div><h2 id="data-status-title">{copy.statusTitle}</h2><p>{copy.statusText}</p></div>
            <span className={`dashboard-connection ${availability === "online" && !loading ? "is-online" : ""}`} role="status"><i />{loading ? copy.loading : availability === "online" ? copy.online : availability === "partial" ? copy.partial : copy.offline}</span>
          </div>
          <div className="dashboard-stats-v2">
            {stats.map((stat) => <div key={stat.label} className="dashboard-stat-v2"><span>{stat.label}</span><strong>{stat.value == null ? "\u2014" : stat.value.toLocaleString(lang)}</strong></div>)}
          </div>
        </section>
      </div>

      <section className="dashboard-workspaces" aria-labelledby="modules-title">
        <div className="dashboard-section-heading"><div><h2 id="modules-title">{copy.modulesTitle}</h2><p>{copy.modulesText}</p></div></div>
        <div className="dashboard-modules-v2">
          {modules.map((module) => { const Icon = module.icon; return (
            <Link to={module.to} className="dashboard-module-v2" key={module.title}>
              <span className="dashboard-module-icon"><Icon size={19} aria-hidden="true" /></span>
              <div><h3>{module.title}</h3><p>{module.text}</p></div>
            </Link>
          ); })}
        </div>
      </section>

      <RecentActivity />
    </div>
  );
}
