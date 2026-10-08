import { ArrowRight } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { analyticsApi } from "../api/analytics";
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
};

const COPY: Record<"ru" | "kk" | "en", Copy> = {
  ru: {
    index: "Операционный контур / 01",
    eyebrow: "Гидроэнергетическая платформа Казахстана",
    title: "Вода становится энергией. Данные — решением.",
    subtitle:
      "Единая рабочая среда для гидрологии, энергетической аналитики, пространственных данных и проверяемых решений.",
    primary: "Открыть аналитику",
    secondary: "Перейти к карте",
    statusTitle: "Состояние данных",
    statusText: "Короткий срез подключённого слоя без декоративных метрик.",
    datasets: "Наборы данных",
    entities: "Сущности графа",
    relations: "Связи графа",
    connection: "Контур данных",
    online: "в сети",
    offline: "нет ответа",
    modulesTitle: "Рабочие модули",
    modulesText: "Шесть инструментов для исследования, проверки и принятия решений.",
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
  },
  kk: {
    index: "Операциялық контур / 01",
    eyebrow: "Қазақстанның гидроэнергетикалық платформасы",
    title: "Су энергияға айналады. Дерек — шешімге.",
    subtitle:
      "Гидрология, энергетикалық аналитика, кеңістіктік деректер және тексерілетін шешімдерге арналған бірыңғай жұмыс ортасы.",
    primary: "Аналитиканы ашу",
    secondary: "Картаға өту",
    statusTitle: "Деректер күйі",
    statusText: "Қосылған деректер қабатының қысқа әрі нақты көрінісі.",
    datasets: "Деректер жиынтығы",
    entities: "Граф нысандары",
    relations: "Граф байланыстары",
    connection: "Деректер контуры",
    online: "желіде",
    offline: "жауап жоқ",
    modulesTitle: "Жұмыс модульдері",
    modulesText: "Зерттеу, тексеру және шешім қабылдауға арналған алты құрал.",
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
  },
  en: {
    index: "Operational layer / 01",
    eyebrow: "Hydropower intelligence for Kazakhstan",
    title: "Water becomes power. Data becomes a decision.",
    subtitle:
      "One working environment for hydrology, energy analytics, spatial data and evidence-grounded decisions.",
    primary: "Open analytics",
    secondary: "View the map",
    statusTitle: "Data status",
    statusText: "A concise view of the connected layer, without decorative metrics.",
    datasets: "Datasets",
    entities: "Graph entities",
    relations: "Graph relations",
    connection: "Data layer",
    online: "online",
    offline: "no response",
    modulesTitle: "Working modules",
    modulesText: "Six tools for research, verification and decision-making.",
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
  },
};

function metric(payload: unknown, names: string[]): number | null {
  if (payload == null || typeof payload !== "object") return null;

  const object = payload as Record<string, unknown>;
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
  const [online, setOnline] = useState(false);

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
        setOnline(results.some((item) => item.status === "fulfilled"));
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
    { to: "/analytics", title: copy.analytics, text: copy.analyticsText, code: "ANL" },
    { to: "/data-lake", title: copy.lake, text: copy.lakeText, code: "DLK" },
    { to: "/agents", title: copy.agents, text: copy.agentsText, code: "AGT" },
    { to: "/automation", title: copy.automation, text: copy.automationText, code: "AUT" },
    { to: "/map", title: copy.map, text: copy.mapText, code: "MAP" },
    { to: "/data-lake", title: copy.reliability, text: copy.reliabilityText, code: "PRV" },
  ];

  const stats = [
    { label: copy.datasets, value: datasets },
    { label: copy.entities, value: entities },
    { label: copy.relations, value: relations },
  ];

  return (
    <div className="dashboard-page-v2">
      <header className="dashboard-intro-v2">
        <div className="dashboard-intro-bar-v2">
          <span>{copy.index}</span>
          <span>AI-SU / DASHBOARD</span>
        </div>

        <div className="dashboard-intro-grid-v2">
          <div className="dashboard-intro-copy-v2">
            <p className="dashboard-eyebrow-v2">{copy.eyebrow}</p>
            <h1>{copy.title}</h1>
            <p className="dashboard-lead-v2">{copy.subtitle}</p>

            <div className="dashboard-actions-v2">
              <Link className="dashboard-button-v2 dashboard-button-primary-v2" to="/analytics">
                {copy.primary}
                <ArrowRight size={16} />
              </Link>
              <Link className="dashboard-button-v2 dashboard-button-secondary-v2" to="/map">
                {copy.secondary}
              </Link>
            </div>
          </div>

          <aside className="dashboard-context-v2" aria-label={copy.liveData}>
            <div className="dashboard-context-status-v2">
              <span className={online ? "is-online" : ""} />
              <div>
                <strong>{online ? copy.online : copy.offline}</strong>
                <small>{copy.connection}</small>
              </div>
            </div>

            <div className="dashboard-context-row-v2">
              <span className="dashboard-context-code-v2">GEO</span>
              <div>
                <strong>{copy.liveData}</strong>
                <span>{copy.geography}</span>
              </div>
            </div>

            <div className="dashboard-context-row-v2">
              <span className="dashboard-context-code-v2">SYS</span>
              <div>
                <strong>Water / Power / Data</strong>
                <span>{copy.system}</span>
              </div>
            </div>
          </aside>
        </div>
      </header>

      <section className="dashboard-section-v2" aria-labelledby="data-status-title">
        <div className="dashboard-section-heading-v2">
          <span className="dashboard-section-index-v2">02</span>
          <div>
            <h2 id="data-status-title">{copy.statusTitle}</h2>
            <p>{copy.statusText}</p>
          </div>
        </div>

        <div className="dashboard-stats-v2">
          {stats.map((stat) => (
            <article key={stat.label} className="dashboard-stat-v2">
              <span>{stat.label}</span>
              <strong>{stat.value ?? "—"}</strong>
            </article>
          ))}
          <article className="dashboard-stat-v2 dashboard-connection-v2">
            <span>{copy.connection}</span>
            <strong>
              <i className={online ? "is-online" : ""} />
              {online ? copy.online : copy.offline}
            </strong>
          </article>
        </div>
      </section>

      <section className="dashboard-section-v2" aria-labelledby="modules-title">
        <div className="dashboard-section-heading-v2">
          <span className="dashboard-section-index-v2">03</span>
          <div>
            <h2 id="modules-title">{copy.modulesTitle}</h2>
            <p>{copy.modulesText}</p>
          </div>
        </div>

        <div className="dashboard-modules-v2">
          {modules.map((module, index) => {
            return (
              <Link to={module.to} className="dashboard-module-v2" key={`${module.code}-${module.title}`}>
                <div className="dashboard-module-meta-v2">
                  <span>{String(index + 1).padStart(2, "0")}</span>
                  <span>{module.code}</span>
                </div>
                <div className="dashboard-module-main-v2">
                  <div>
                    <h3>{module.title}</h3>
                    <p>{module.text}</p>
                  </div>
                </div>
                <ArrowRight className="dashboard-module-arrow-v2" size={18} />
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
