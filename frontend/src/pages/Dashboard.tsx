
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  Bot,
  CalendarClock,
  Database,
  Droplets,
  MapPinned,
  Network,
  ShieldCheck,
} from "lucide-react";

import {
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  Link,
} from "react-router-dom";

import {
  useTranslation,
} from "react-i18next";

import {
  analyticsApi,
} from "../api/analytics";

import "./Dashboard.css";


type Copy = {
  eyebrow: string;
  title: string;
  subtitle: string;
  primary: string;
  secondary: string;
  flowTitle: string;
  water: string;
  turbine: string;
  power: string;
  light: string;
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
};


const COPY: Record<"ru" | "kk" | "en", Copy> = {
  ru: {
    eyebrow: "AI Energy KZ · гидроэнергетическая платформа",
    title: "Энергия воды. Данные для решений.",
    subtitle:
      "Единая рабочая среда для гидрологических данных, энергетической аналитики, карты, графа знаний и автоматизации.",
    primary: "Открыть аналитику",
    secondary: "Перейти к карте",
    flowTitle: "Гидроэнергетический контур",
    water: "Поток воды",
    turbine: "Турбина",
    power: "Электроэнергия",
    light: "Потребление",
    statusTitle: "Состояние платформы",
    statusText: "Короткий технический срез подключённого слоя данных.",
    datasets: "Наборы данных",
    entities: "Сущности графа",
    relations: "Связи графа",
    connection: "Data layer",
    online: "в сети",
    offline: "нет ответа",
    modulesTitle: "Инструменты платформы",
    modulesText: "Основные рабочие пространства без дублирования аналитики на главной.",
    analytics: "Аналитика",
    analyticsText: "EDA, графики, сравнение показателей и исследование данных.",
    lake: "Energy Data Lake",
    lakeText: "Источники, PostgreSQL, таблицы, профили и структура данных.",
    agents: "AI-агенты",
    agentsText: "Decision Agent и Data Digest с RAG по данным платформы.",
    automation: "Автоматизация",
    automationText: "Расписание загрузки, обновления и обработки источников.",
    map: "Карта",
    mapText: "Гидрообъекты, энергетическая инфраструктура и пространственный слой.",
    reliability: "Надёжность данных",
    reliabilityText: "Проверяемые источники, provenance и явные границы доступных фактов.",
  },
  kk: {
    eyebrow: "AI Energy KZ · гидроэнергетикалық платформа",
    title: "Су энергиясы. Шешімдерге арналған деректер.",
    subtitle:
      "Гидрологиялық деректер, энергетикалық аналитика, карта, білім графы және автоматтандыруға арналған бірыңғай орта.",
    primary: "Аналитиканы ашу",
    secondary: "Картаға өту",
    flowTitle: "Гидроэнергетикалық контур",
    water: "Су ағыны",
    turbine: "Турбина",
    power: "Электр энергиясы",
    light: "Тұтыну",
    statusTitle: "Платформа күйі",
    statusText: "Қосылған деректер қабатының қысқаша техникалық көрінісі.",
    datasets: "Деректер жиынтығы",
    entities: "Граф нысандары",
    relations: "Граф байланыстары",
    connection: "Data layer",
    online: "желіде",
    offline: "жауап жоқ",
    modulesTitle: "Платформа құралдары",
    modulesText: "Басты бетте аналитиканы қайталамайтын негізгі жұмыс кеңістіктері.",
    analytics: "Аналитика",
    analyticsText: "EDA, графиктер, көрсеткіштерді салыстыру және деректерді зерттеу.",
    lake: "Energy Data Lake",
    lakeText: "Дереккөздер, PostgreSQL, кестелер және деректер құрылымы.",
    agents: "AI агенттері",
    agentsText: "Decision Agent және Data Digest платформалық RAG-пен.",
    automation: "Автоматтандыру",
    automationText: "Жүктеу, жаңарту және өңдеу кестесі.",
    map: "Карта",
    mapText: "Гидронысандар, энергетикалық инфрақұрылым және кеңістіктік қабат.",
    reliability: "Деректер сенімділігі",
    reliabilityText: "Тексерілетін дереккөздер, provenance және нақты фактілер шекарасы.",
  },
  en: {
    eyebrow: "AI Energy KZ · hydropower platform",
    title: "Water to power. Data to decisions.",
    subtitle:
      "A unified workspace for hydrological data, energy analytics, maps, knowledge graphs and automation.",
    primary: "Open analytics",
    secondary: "Open map",
    flowTitle: "Hydropower flow",
    water: "Water flow",
    turbine: "Turbine",
    power: "Electric power",
    light: "Consumption",
    statusTitle: "Platform status",
    statusText: "A compact technical view of the connected data layer.",
    datasets: "Datasets",
    entities: "Graph entities",
    relations: "Graph relations",
    connection: "Data layer",
    online: "online",
    offline: "no response",
    modulesTitle: "Platform tools",
    modulesText: "Core workspaces without duplicating the analytics experience on the home page.",
    analytics: "Analytics",
    analyticsText: "EDA, charts, metric comparisons and data exploration.",
    lake: "Energy Data Lake",
    lakeText: "Sources, PostgreSQL, tables, profiles and data structure.",
    agents: "AI agents",
    agentsText: "Decision Agent and Data Digest with platform-grounded RAG.",
    automation: "Automation",
    automationText: "Scheduled ingestion, refresh and source processing.",
    map: "Map",
    mapText: "Hydro assets, energy infrastructure and spatial context.",
    reliability: "Data reliability",
    reliabilityText: "Traceable sources, provenance and explicit evidence boundaries.",
  },
};


function metric(
  payload: unknown,
  names: string[],
): number | null {
  if (
    payload == null
    || typeof payload !== "object"
  ) {
    return null;
  }

  const obj = payload as Record<string, unknown>;

  for (const name of names) {
    const value = obj[name];

    if (
      typeof value === "number"
      && Number.isFinite(value)
    ) {
      return value;
    }

    if (Array.isArray(value)) {
      return value.length;
    }
  }

  return null;
}


// V22.3 DASHBOARD LOCAL UNWRAP
function unwrapDashboardAnalytics(
  value: unknown,
): unknown {
  if (
    value != null
    && typeof value === "object"
    && "data" in value
  ) {
    const wrapped =
      value as {
        ok?: boolean;
        data?: unknown;
      };

    if (wrapped.ok !== false) {
      return wrapped.data;
    }
  }

  return value;
}

export default function Dashboard() {
  const { i18n } = useTranslation();

  const lang = (
    i18n.resolvedLanguage
    || i18n.language
    || "ru"
  )
    .slice(0, 2)
    .toLowerCase();

  const copy = COPY[
    lang === "kk"
      ? "kk"
      : lang === "en"
        ? "en"
        : "ru"
  ];

  const [catalog, setCatalog] = useState<unknown>(null);
  const [graph, setGraph] = useState<unknown>(null);
  const [online, setOnline] = useState(false);

  useEffect(() => {
    let active = true;

    Promise.allSettled([
      analyticsApi.catalog(),
      analyticsApi.graph(),
    ]).then((results) => {
      if (!active) {
        return;
      }

      if (results[0].status === "fulfilled") {
        setCatalog(unwrapDashboardAnalytics(results[0].value));
      }

      if (results[1].status === "fulfilled") {
        setGraph(unwrapDashboardAnalytics(results[1].value));
      }

      setOnline(
        results.some(
          (item) => item.status === "fulfilled",
        ),
      );
    });

    return () => {
      active = false;
    };
  }, []);

  const datasets = useMemo(
    () => metric(
      catalog,
      [
        "datasets",
        "items",
        "catalog",
        "dataset_count",
        "datasets_count",
        "count",
      ],
    ),
    [catalog],
  );

  const entities = useMemo(
    () => metric(
      graph,
      ["entities", "entity_count", "nodes"],
    ),
    [graph],
  );

  const relations = useMemo(
    () => metric(
      graph,
      ["relations", "relation_count", "edges"],
    ),
    [graph],
  );

  const modules = [
    {
      to: "/analytics",
      icon: BarChart3,
      title: copy.analytics,
      text: copy.analyticsText,
      tone: "blue",
    },
    {
      to: "/data-lake",
      icon: Database,
      title: copy.lake,
      text: copy.lakeText,
      tone: "cyan",
    },
    {
      to: "/agents",
      icon: Bot,
      title: copy.agents,
      text: copy.agentsText,
      tone: "amber",
    },
    {
      to: "/automation",
      icon: CalendarClock,
      title: copy.automation,
      text: copy.automationText,
      tone: "green",
    },
    {
      to: "/map",
      icon: MapPinned,
      title: copy.map,
      text: copy.mapText,
      tone: "blue",
    },
    {
      to: "/data-lake",
      icon: ShieldCheck,
      title: copy.reliability,
      text: copy.reliabilityText,
      tone: "slate",
    },
  ];

  return (
    <div className="energy-home-v15">
      <section className="energy-hero-v15">
        <div className="energy-hero-copy-v15">
          <span className="energy-eyebrow-v15">
            {copy.eyebrow}
          </span>

          <h1>
            {copy.title}
          </h1>

          <p>
            {copy.subtitle}
          </p>

          <div className="energy-hero-actions-v15">
            <Link
              className="energy-btn-v15 energy-btn-primary-v15"
              to="/analytics"
            >
              {copy.primary}
              <ArrowUpRight size={16} />
            </Link>

            <Link
              className="energy-btn-v15 energy-btn-secondary-v15"
              to="/map"
            >
              {copy.secondary}
            </Link>
          </div>

          <div className="energy-hero-meta-v15">
            <span>
              <Droplets size={15} />
              Hydro data
            </span>
            <span>
              <Network size={15} />
              Knowledge graph
            </span>
            <span>
              <Activity size={15} />
              Decision support
            </span>
          </div>
        </div>

        <div className="energy-hero-visual-v15 energy-flow-v17">
          <div className="v17-sky-glow" />
          <div className="v17-mountain v17-mountain-a" />
          <div className="v17-mountain v17-mountain-b" />

          <div className="v17-water">
            <i className="v17-wave v17-wave-a" />
            <i className="v17-wave v17-wave-b" />
            <i className="v17-wave v17-wave-c" />

          </div>

          <div className="v17-hpp">
            <div className="v17-hpp-house">
              <span className="v17-hpp-window" />
              <span className="v17-hpp-window second" />
            </div>

            <div className="v17-wheel">
              <span className="v17-wheel-spoke sp1" />
              <span className="v17-wheel-spoke sp2" />
              <span className="v17-wheel-spoke sp3" />
              <span className="v17-wheel-spoke sp4" />
              <span className="v17-wheel-spoke sp5" />
              <span className="v17-wheel-spoke sp6" />
              <span className="v17-wheel-hub" />
            </div>

            <div className="v17-generator-box">
              <span className="v17-bolt">ϟ</span>
            </div>

          </div>

          <div className="v17-feeder">
            <i className="v17-current feeder-current-1" />
            <i className="v17-current feeder-current-2" />
          </div>

          <div className="v17-grid">
            <div className="v17-tower v17-tower-1">
              <span className="v17-tower-leg left" />
              <span className="v17-tower-leg right" />
              <span className="v17-tower-cross top" />
              <span className="v17-tower-cross middle" />
              <span className="v17-tower-cross lower" />
              <span className="v17-tower-brace b1" />
              <span className="v17-tower-brace b2" />
            </div>

            <div className="v17-tower v17-tower-2">
              <span className="v17-tower-leg left" />
              <span className="v17-tower-leg right" />
              <span className="v17-tower-cross top" />
              <span className="v17-tower-cross middle" />
              <span className="v17-tower-cross lower" />
              <span className="v17-tower-brace b1" />
              <span className="v17-tower-brace b2" />
            </div>

            <div className="v17-tower v17-tower-3">
              <span className="v17-tower-leg left" />
              <span className="v17-tower-leg right" />
              <span className="v17-tower-cross top" />
              <span className="v17-tower-cross middle" />
              <span className="v17-tower-cross lower" />
              <span className="v17-tower-brace b1" />
              <span className="v17-tower-brace b2" />
            </div>

            <div className="v17-span v17-span-12 v17-line-top">
              <i className="v17-grid-pulse gp1" />
            </div>
            <div className="v17-span v17-span-12 v17-line-mid">
              <i className="v17-grid-pulse gp2" />
            </div>
            <div className="v17-span v17-span-12 v17-line-low">
              <i className="v17-grid-pulse gp3" />
            </div>

            <div className="v17-span v17-span-23 v17-line-top">
              <i className="v17-grid-pulse gp4" />
            </div>
            <div className="v17-span v17-span-23 v17-line-mid">
              <i className="v17-grid-pulse gp5" />
            </div>
            <div className="v17-span v17-span-23 v17-line-low">
              <i className="v17-grid-pulse gp6" />
            </div>

          </div>

          <div className="v17-lamp">
            <div className="v17-lamp-glow" />
            <div className="v17-lamp-glass">
              <span className="v17-filament" />
            </div>
            <div className="v17-lamp-neck" />
            <div className="v17-lamp-base" />

          </div>

        </div>
      </section>

      <section className="energy-status-section-v15">
        <div className="energy-section-heading-v15">
          <div>
            <span>01</span>
            <h2>{copy.statusTitle}</h2>
          </div>
          <p>{copy.statusText}</p>
        </div>

        <div className="energy-status-grid-v15">
          <article>
            <span>{copy.datasets}</span>
            <strong>{datasets ?? "—"}</strong>
          </article>

          <article>
            <span>{copy.entities}</span>
            <strong>{entities ?? "—"}</strong>
          </article>

          <article>
            <span>{copy.relations}</span>
            <strong>{relations ?? "—"}</strong>
          </article>

          <article>
            <span>{copy.connection}</span>
            <strong className="energy-online-v15">
              <i className={online ? "online" : ""} />
              {online ? copy.online : copy.offline}
            </strong>
          </article>
        </div>
      </section>

      <section className="energy-modules-section-v15">
        <div className="energy-section-heading-v15">
          <div>
            <span>02</span>
            <h2>{copy.modulesTitle}</h2>
          </div>
          <p>{copy.modulesText}</p>
        </div>

        <div className="energy-modules-grid-v15">
          {modules.map((module) => {
            const Icon = module.icon;

            return (
              <Link
                to={module.to}
                className={`energy-module-card-v15 tone-${module.tone}`}
                key={`${module.to}-${module.title}`}
              >
                <div className="energy-module-icon-v15">
                  <Icon size={21} />
                </div>

                <div className="energy-module-copy-v15">
                  <strong>{module.title}</strong>
                  <span>{module.text}</span>
                </div>

                <ArrowUpRight
                  className="energy-module-arrow-v15"
                  size={17}
                />
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
