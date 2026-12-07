import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Bar,
  BarChart,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";

import { agentHubApi, type AgentReport } from "../api/agentHub";
import { analyticsApi } from "../api/analytics";
import { mapApi, type HydroMapCatalog, type MapFeature } from "../api/map";
import { BASIN_IDS, basinVisual } from "../features/map/basinVisuals";
import { formatReportDisplayTitle, isReportError } from "./AgentWorkspace";
import {
  formatDateTime,
  formatForecastProbability,
  formatShortDate,
  normalizeUiLang,
  pluralize,
  type UiLang,
} from "../utils/formatters";
import {
  findDuplicateStationNames,
  normalizeStationDisplay,
} from "../utils/stationNormalizer";
import "./Dashboard.css";

interface DashboardCopy {
  title: string;
  primary: string;
  secondary: string;
  online: string;
  partial: string;
  offline: string;
  loadingStatus: string;
  kpiSustainableTitle: string;
  kpiSustainableSub: string;
  kpiForecastTitle: string;
  kpiForecastSub: string;
  kpiFirmTitle: string;
  kpiFirmSub: string;
  kpiLcoeTitle: string;
  kpiLcoeSub: string;
  kpiWeatherTitle: string;
  kpiWeatherSub: string;
  unitGwh: string;
  unitTwh: string;
  unitMw: string;
  unitMwh: string;
  unitKwh: string;
  unitKtYr: string;
  hydroPanelTitle: string;
  hydroPanelLink: string;
  cascadePanelTitle: string;
  cascadePanelSub: string;
  cascadePanelLink: string;
  forecast72Title: string;
  forecast72TotalLabel: string;
  co2AvoidedLabel: string;
  cmip6Link: string;
  colPlant: string;
  colInstalled: string;
  colObserved: string;
  colT4: string;
  colForecast24: string;
  colRegime: string;
  kpiFactPrefix: string;
  kpiForecastDatePrefix: string;
  riverPrefix: string;
  openMap: string;
  weatherPanelTitle: string;
  weatherPanelLink: string;
  weatherNoAlerts: string;
  weatherForecastDate: string;
  minTempShort: string;
  riskFrost: string;
  riskPrecip: string;
  riskWind: string;
  basinsPanelTitle: string;
  basinsPanelSub: string;
  basinsPanelLink: string;
  basinsObjectsUnit: string;
  reportsPanelTitle: string;
  reportsPanelLink: string;
  reportsEmpty: string;
  reportsAskAgent: string;
  quickAskPlaceholder: string;
  quickAskSubmit: string;
  digestFallback: string;
  typeDecision: string;
  typeDigest: string;
  typeIngestion: string;
  footerDataLake: string;
  footerGraphDb: string;
  footerWeatherRun: string;
  footerAutomationLink: string;
  loadingData: string;
  unavailableData: string;
}

const COPY: Record<UiLang, DashboardCopy> = {
  ru: {
    title: "Обзор платформы",
    primary: "Открыть аналитику",
    secondary: "Перейти к карте",
    online: "В сети",
    partial: "Частично доступно",
    offline: "Нет подключения",
    loadingStatus: "Проверка контура данных…",
    kpiSustainableTitle: "Годовой потенциал (Т4)",
    kpiSustainableSub: "Устойчивый потенциал Или-Балхаша",
    kpiForecastTitle: "Прогноз выработки (+24 ч)",
    kpiForecastSub: "ML-модель · +48/+72 ч в динамике",
    kpiFirmTitle: "Гарантированная мощность (P90)",
    kpiFirmSub: "Обеспеченность ≥90% дней (Вейбулл)",
    kpiLcoeTitle: "Себестоимость генерации (LCOE)",
    kpiLcoeSub: "Сценарий Теннанта 20%",
    kpiWeatherTitle: "Погодные риски и охват (ML)",
    kpiWeatherSub: "из 119 станций РК",
    unitGwh: "ГВт·ч",
    unitTwh: "ТВт·ч/год",
    unitMw: "МВт",
    unitMwh: "МВт·ч",
    unitKwh: "кВт·ч",
    unitKtYr: "тыс. т/год",
    hydroPanelTitle: "Гидроэнергетика Или-Балхашского бассейна",
    hydroPanelLink: "Подробный расчёт",
    cascadePanelTitle: "Каскад потенциала (Т1–Т4) и прогноз 72 ч",
    cascadePanelSub: "HydroRIVERS (19 408 участков) vs действующие ГЭС РК",
    cascadePanelLink: "Аналитика Т1–Т4",
    forecast72Title: "Прогноз выработки флота ГЭС (72 ч)",
    forecast72TotalLabel: "Суммарно 72 ч",
    co2AvoidedLabel: "Снижение CO₂",
    cmip6Link: "Сценарии CMIP6",
    colPlant: "ГЭС / река",
    colInstalled: "Мощность, МВт",
    colObserved: "Факт, ГВт·ч",
    colT4: "Потенциал Т4, ГВт·ч/год",
    colForecast24: "Прогноз +24 ч",
    colRegime: "Режим работы",
    kpiFactPrefix: "факт",
    kpiForecastDatePrefix: "прогноз на",
    riverPrefix: "р.",
    openMap: "Открыть карту",
    weatherPanelTitle: "Сигналы погодных рисков (ML)",
    weatherPanelLink: "Все прогнозы",
    weatherNoAlerts: "Активных сигналов рисков с вероятностью ≥ 25% не зафиксировано.",
    weatherForecastDate: "прогноз на",
    minTempShort: "мин.",
    riskFrost: "Заморозки",
    riskPrecip: "Осадки",
    riskWind: "Ветер",
    basinsPanelTitle: "Водохозяйственные бассейны Казахстана",
    basinsPanelSub: "Распределение водных объектов по 8 бассейнам",
    basinsPanelLink: "Интерактивная карта",
    basinsObjectsUnit: "объектов",
    reportsPanelTitle: "Последние отчёты и быстрый анализ",
    reportsPanelLink: "Все отчёты",
    reportsEmpty: "Сохранённых аналитических отчётов пока нет.",
    reportsAskAgent: "Задать вопрос агенту",
    quickAskPlaceholder: "Спросить Decision Agent…",
    quickAskSubmit: "Спросить",
    digestFallback: "Сводка состояния данных",
    typeDecision: "Решение",
    typeDigest: "Сводка данных",
    typeIngestion: "Загрузка данных",
    footerDataLake: "Energy Data Lake",
    footerGraphDb: "GraphDB",
    footerWeatherRun: "ML-погода",
    footerAutomationLink: "Настроить расписание",
    loadingData: "Загрузка данных…",
    unavailableData: "Данные временно недоступны.",
  },
  kk: {
    title: "Платформаға шолу",
    primary: "Аналитиканы ашу",
    secondary: "Картаға өту",
    online: "Желіде",
    partial: "Ішінара қолжетімді",
    offline: "Байланыс жоқ",
    loadingStatus: "Деректер контуры тексерілуде…",
    kpiSustainableTitle: "Жылдық әлеует (Т4)",
    kpiSustainableSub: "Іле-Балқаштың тұрақты әлеуеті",
    kpiForecastTitle: "Өндіріс болжамы (+24 сағ)",
    kpiForecastSub: "ML-модель · +48/+72 сағ динамикада",
    kpiFirmTitle: "Кепілдендірілген қуат (P90)",
    kpiFirmSub: "Қамтамасыз ету ≥90% күн (Вейбулл)",
    kpiLcoeTitle: "Өндірістің өзіндік құны (LCOE)",
    kpiLcoeSub: "Теннант сценарийі 20%",
    kpiWeatherTitle: "Ауа райы қауіптері (ML)",
    kpiWeatherSub: "ҚР 119 станциясынан",
    unitGwh: "ГВт·сағ",
    unitTwh: "ТВт·сағ/жыл",
    unitMw: "МВт",
    unitMwh: "МВт·сағ",
    unitKwh: "кВт·сағ",
    unitKtYr: "мың т/жыл",
    hydroPanelTitle: "Іле-Балқаш алабының гидроэнергетикасы",
    hydroPanelLink: "Толық есептеу",
    cascadePanelTitle: "Әлеует каскады (Т1–Т4) және 72 сағ болжам",
    cascadePanelSub: "HydroRIVERS (19 408 учаске) vs ҚР жұмыс істеп тұрған СЭС",
    cascadePanelLink: "Т1–Т4 аналитикасы",
    forecast72Title: "СЭС флотының өндіріс болжамы (72 сағ)",
    forecast72TotalLabel: "Жиыны 72 сағ",
    co2AvoidedLabel: "CO₂ төмендеуі",
    cmip6Link: "CMIP6 сценарийлері",
    colPlant: "СЭС / өзен",
    colInstalled: "Қуаты, МВт",
    colObserved: "Факт, ГВт·сағ",
    colT4: "Т4 әлеуеті, ГВт·сағ/жыл",
    colForecast24: "Болжам +24 сағ",
    colRegime: "Жұмыс режимі",
    kpiFactPrefix: "факт",
    kpiForecastDatePrefix: "болжам күні:",
    riverPrefix: "өз.",
    openMap: "Картаны ашу",
    weatherPanelTitle: "Ауа райы қауіп сигналдары (ML)",
    weatherPanelLink: "Барлық болжамдар",
    weatherNoAlerts: "Ықтималдығы ≥ 25% белсенді қауіп сигналдары тіркелмеген.",
    weatherForecastDate: "болжам күні:",
    minTempShort: "мин.",
    riskFrost: "Үсік",
    riskPrecip: "Жауын-шашын",
    riskWind: "Жел",
    basinsPanelTitle: "Қазақстанның су шаруашылығы алаптары",
    basinsPanelSub: "8 алап бойынша су нысандарының үлестірілуі",
    basinsPanelLink: "Интерактивті карта",
    basinsObjectsUnit: "нысан",
    reportsPanelTitle: "Соңғы есептер және жылдам талдау",
    reportsPanelLink: "Барлық есептер",
    reportsEmpty: "Әзірге сақталған аналитикалық есептер жоқ.",
    reportsAskAgent: "Агентке сұрақ қою",
    quickAskPlaceholder: "Decision Agent-ке сұрақ қою…",
    quickAskSubmit: "Сұрау",
    digestFallback: "Деректер күйінің қорытындысы",
    typeDecision: "Шешім",
    typeDigest: "Деректер қорытындысы",
    typeIngestion: "Деректерді жүктеу",
    footerDataLake: "Energy Data Lake",
    footerGraphDb: "GraphDB",
    footerWeatherRun: "ML-ауа райы",
    footerAutomationLink: "Кестені баптау",
    loadingData: "Деректер жүктелуде…",
    unavailableData: "Деректер уақытша қолжетімсіз.",
  },
  en: {
    title: "Platform overview",
    primary: "Open analytics",
    secondary: "Open map",
    online: "Online",
    partial: "Partially available",
    offline: "Offline",
    loadingStatus: "Checking data contour…",
    kpiSustainableTitle: "Annual potential (T4)",
    kpiSustainableSub: "Ili-Balkhash sustainable potential",
    kpiForecastTitle: "Generation forecast (+24h)",
    kpiForecastSub: "ML model · +48/+72h outlook",
    kpiFirmTitle: "Firm capacity (P90)",
    kpiFirmSub: "Guaranteed ≥90% days (Weibull)",
    kpiLcoeTitle: "Generation cost (LCOE)",
    kpiLcoeSub: "Tennant 20% env. flow scenario",
    kpiWeatherTitle: "Weather risks & coverage (ML)",
    kpiWeatherSub: "of 119 KZ stations",
    unitGwh: "GWh",
    unitTwh: "TWh/yr",
    unitMw: "MW",
    unitMwh: "MWh",
    unitKwh: "kWh",
    unitKtYr: "kt/yr",
    hydroPanelTitle: "Ili-Balkhash Basin Hydropower",
    hydroPanelLink: "Detailed calculation",
    cascadePanelTitle: "Potential Cascade (T1–T4) & 72h Forecast",
    cascadePanelSub: "HydroRIVERS (19,408 reaches) vs operational KZ fleet",
    cascadePanelLink: "T1–T4 analytics",
    forecast72Title: "Fleet generation forecast (72h)",
    forecast72TotalLabel: "72h total",
    co2AvoidedLabel: "Avoided CO₂",
    cmip6Link: "CMIP6 scenarios",
    colPlant: "HPP / river",
    colInstalled: "Capacity, MW",
    colObserved: "Observed, GWh",
    colT4: "Potential T4, GWh/yr",
    colForecast24: "+24h forecast",
    colRegime: "Regime",
    kpiFactPrefix: "obs.",
    kpiForecastDatePrefix: "forecast for",
    riverPrefix: "r.",
    openMap: "Open map",
    weatherPanelTitle: "Weather Risk Signals (ML)",
    weatherPanelLink: "All forecasts",
    weatherNoAlerts: "No active hazard signals with probability ≥ 25%.",
    weatherForecastDate: "forecast for",
    minTempShort: "min",
    riskFrost: "Frost",
    riskPrecip: "Precip",
    riskWind: "Wind",
    basinsPanelTitle: "Kazakhstan Water Basins",
    basinsPanelSub: "Hydrological objects across all 8 national basins",
    basinsPanelLink: "Interactive map",
    basinsObjectsUnit: "objects",
    reportsPanelTitle: "Recent Reports & Quick Analysis",
    reportsPanelLink: "All reports",
    reportsEmpty: "No saved analytical reports yet.",
    reportsAskAgent: "Ask Decision Agent",
    quickAskPlaceholder: "Ask Decision Agent…",
    quickAskSubmit: "Ask",
    digestFallback: "Data status digest",
    typeDecision: "Decision",
    typeDigest: "Data digest",
    typeIngestion: "Data ingestion",
    footerDataLake: "Energy Data Lake",
    footerGraphDb: "GraphDB",
    footerWeatherRun: "ML Weather",
    footerAutomationLink: "Configure schedule",
    loadingData: "Loading data…",
    unavailableData: "Data temporarily unavailable.",
  },
};

function metric(payload: unknown, names: string[]): number | null {
  if (payload == null || typeof payload !== "object") return null;
  const obj = payload as Record<string, unknown>;
  if (obj.available === false || obj.status === "UNAVAILABLE") return null;
  for (const name of names) {
    const value = obj[name];
    if (typeof value === "number" && Number.isFinite(value)) return value;
    if (Array.isArray(value)) return value.length;
  }
  return null;
}

function unwrapPayload(value: unknown): unknown {
  if (value != null && typeof value === "object" && "data" in value) {
    const wrapped = value as { ok?: boolean; data?: unknown };
    if (wrapped.ok !== false) return wrapped.data;
  }
  return value;
}

function shortenDispatchRegime(raw: string | null | undefined, lang: UiLang): string {
  if (!raw) return "—";
  const s = raw.toLowerCase();
  if (s.includes("зимн") || s.includes("шуг") || s.includes("лед")) {
    return lang === "en" ? "Winter ice derating" : lang === "kk" ? "Қысқы шектеу" : "Зимнее ограничение";
  }
  if (s.includes("предпавод") || s.includes("сработк")) {
    return lang === "en" ? "Pre-flood drawdown" : lang === "kk" ? "Тасқын алды реттеу" : "Предпаводковый режим";
  }
  if (s.includes("повышен") || s.includes("талый")) {
    return lang === "en" ? "Elevated inflow" : lang === "kk" ? "Жоғары ағын" : "Повышенный приток";
  }
  if (s.includes("маловод")) {
    return lang === "en" ? "Low-water conservation" : lang === "kk" ? "Су аз режим" : "Маловодье";
  }
  if (s.includes("штатн") || s.includes("оптимальн")) {
    return lang === "en" ? "Normal operation" : lang === "kk" ? "Қалыпты режим" : "Штатный режим";
  }
  return raw.replace(/\s*\([^)]*\)\s*/g, "").trim();
}

function shortenHazardLabel(raw: string | null | undefined, lang: UiLang): string {
  const s = String(raw || "");
  if (lang === "en") {
    if (s.includes("Заморозки")) return "Frost (Tmin ≤ 0 °C)";
    if (s.includes("Сильные осадки")) return "Heavy precip (≥ 5 mm)";
    if (s.includes("Осадки")) return "Precipitation (≥ 0.1 mm)";
    if (s.includes("Сильный ветер")) return "Strong wind (≥ 10 m/s)";
    if (s.includes("Штормовой ветер")) return "Gale wind (≥ 15 m/s)";
    if (s.includes("Метель")) return "Blizzard";
    if (s.includes("Гололёд")) return "Icing / 0 °C transition";
    if (s.includes("Туман")) return "Fog";
    if (s.includes("Сильный мороз")) return "Severe frost (≤ −20 °C)";
    if (s.includes("Экстремальный мороз")) return "Extreme frost (≤ −25 °C)";
    if (s.includes("Жара")) return "Heat (≥ +30 °C)";
  }
  return s;
}

function formatNumber(val: number | null | undefined, lang: UiLang, digits = 0): string {
  if (val == null || !Number.isFinite(val)) return "—";
  const locale = lang === "en" ? "en-US" : "ru-RU";
  return val.toLocaleString(locale, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export default function Dashboard() {
  const { i18n } = useTranslation();
  const navigate = useNavigate();
  const lang = normalizeUiLang(i18n.resolvedLanguage || i18n.language);
  const copy = COPY[lang];

  const [catalog, setCatalog] = useState<unknown>(null);
  const [graph, setGraph] = useState<unknown>(null);
  const [availability, setAvailability] = useState<"online" | "partial" | "offline">("offline");
  const [statusLoading, setStatusLoading] = useState(true);

  const [hydroSummary, setHydroSummary] = useState<any>(null);
  const [hydroLoading, setHydroLoading] = useState(true);

  const [weatherSummary, setWeatherSummary] = useState<any>(null);
  const [weatherAlerts, setWeatherAlerts] = useState<any[]>([]);
  const [weatherLoading, setWeatherLoading] = useState(true);

  const [reports, setReports] = useState<AgentReport[]>([]);
  const [reportsLoading, setReportsLoading] = useState(true);

  const [basinCounts, setBasinCounts] = useState<Record<string, number>>({});
  const [spatialCounts, setSpatialCounts] = useState<{
    basins: number | null;
    hpps: number | null;
    gauges: number | null;
    waterObjects: number | null;
  }>({ basins: null, hpps: null, gauges: null, waterObjects: null });

  const [quickPrompt, setQuickPrompt] = useState("");

  useEffect(() => {
    let active = true;
    const withTimeout = <T,>(promise: Promise<T>, ms = 12_000): Promise<T> =>
      new Promise<T>((resolve, reject) => {
        const timer = window.setTimeout(() => reject(new Error("Request timed out")), ms);
        promise.then(
          (val) => {
            window.clearTimeout(timer);
            resolve(val);
          },
          (err) => {
            window.clearTimeout(timer);
            reject(err);
          },
        );
      });

    // 1. Live DWH + GraphDB status contour
    Promise.allSettled([
      withTimeout(analyticsApi.catalog()),
      withTimeout(analyticsApi.graph()),
    ]).then((results) => {
      if (!active) return;
      const catalogData = results[0].status === "fulfilled" ? unwrapPayload(results[0].value) : null;
      const graphData = results[1].status === "fulfilled" ? unwrapPayload(results[1].value) : null;
      if (catalogData) setCatalog(catalogData);
      if (graphData) setGraph(graphData);
      const catalogReady =
        results[0].status === "fulfilled" &&
        results[0].value?.ok !== false &&
        !!catalogData &&
        typeof catalogData === "object" &&
        Array.isArray((catalogData as { datasets?: unknown }).datasets);
      const graphReady =
        results[1].status === "fulfilled" &&
        results[1].value?.ok !== false &&
        !!graphData &&
        typeof graphData === "object" &&
        (graphData as { available?: boolean }).available === true;
      setAvailability(catalogReady && graphReady ? "online" : catalogReady || graphReady ? "partial" : "offline");
      setStatusLoading(false);
    });

    // 2. Basin hydropower potential, HydroRIVERS T1-T4 cascade & 72h ML forecast
    withTimeout(analyticsApi.hydropowerPotentialBasinSummary({ include_live_weather: true }), 15_000)
      .then((res) => {
        if (active) setHydroSummary(unwrapPayload(res));
      })
      .catch(() => {})
      .finally(() => {
        if (active) setHydroLoading(false);
      });

    // 3. ML weather risk alerts & summary
    Promise.allSettled([
      withTimeout(mapApi.weatherMlSummary(), 10_000),
      withTimeout(mapApi.weatherMlAlerts({ min_prob: 0.25, limit: 150 }), 10_000),
    ]).then((results) => {
      if (!active) return;
      if (results[0].status === "fulfilled") setWeatherSummary(results[0].value);
      if (results[1].status === "fulfilled") {
        setWeatherAlerts(Array.isArray(results[1].value?.items) ? results[1].value.items : []);
      }
      setWeatherLoading(false);
    });

    // 4. Recent analytical reports
    withTimeout(agentHubApi.reports(), 10_000)
      .then((list) => {
        if (active && Array.isArray(list)) setReports(list);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setReportsLoading(false);
      });

    // 5. National spatial coverage & per-basin distribution (non-blocking)
    Promise.allSettled([
      withTimeout(mapApi.hydroCatalog(), 10_000),
      withTimeout(mapApi.features(7000), 12_000),
    ]).then((results) => {
      if (!active) return;
      let basins: number | null = null;
      let waterObjects: number | null = null;
      let hpps: number | null = null;
      let gauges: number | null = null;

      if (results[0].status === "fulfilled") {
        const hc = unwrapPayload(results[0].value) as HydroMapCatalog | null;
        if (hc) {
          if (typeof hc.total_features === "number") waterObjects = hc.total_features;
          if (hc.basin_counts && typeof hc.basin_counts === "object") {
            basins = Object.keys(hc.basin_counts).length;
            const normalized: Record<string, number> = {};
            for (const [key, val] of Object.entries(hc.basin_counts)) {
              if (typeof val === "number" && Number.isFinite(val)) {
                normalized[key.trim().toUpperCase()] = val;
              }
            }
            setBasinCounts(normalized);
          }
        }
      }
      if (results[1].status === "fulfilled") {
        const featPayload = results[1].value as { features?: MapFeature[] } | null;
        const feats = Array.isArray(featPayload?.features) ? featPayload.features : [];
        if (feats.length > 0) {
          hpps = feats.filter((f) => f.category === "hpp").length;
          gauges = feats.filter(
            (f) =>
              f.dataset === "kazhydromet_national_hydroposts" ||
              f.publication_dataset === "kazhydromet_national_hydroposts",
          ).length;
        }
      }
      setSpatialCounts({ basins, hpps, gauges, waterObjects });
    });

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

  // Top 6 operational HPPs sorted by installed capacity descending
  const topPlants = useMemo(() => {
    const raw: any[] = Array.isArray(hydroSummary?.plants) ? hydroSummary.plants : [];
    const operational = raw.filter((p) => p.status === "OPERATIONAL");
    const source = operational.length > 0 ? operational : raw;
    return [...source]
      .sort((a, b) => Number(b.installed_capacity_mw || 0) - Number(a.installed_capacity_mw || 0))
      .slice(0, 6);
  }, [hydroSummary]);

  const maxPlantT4 = useMemo(
    () => Math.max(1, ...topPlants.map((p) => Number(p.annual_sustainable_energy_gwh || 0))),
    [topPlants],
  );

  const fleet = hydroSummary?.fleet_summary_operational_kz;
  const liveForecast = hydroSummary?.live_weather_driven_forecast;
  const riverNet = hydroSummary?.basin_river_network_potential;

  // HydroRIVERS 4-tier cascade chart data (real API values in TWh/yr)
  const cascadeData = useMemo(() => {
    if (!riverNet || riverNet.status === "HYDRORIVERS_FILE_MISSING") return [];
    const t1 = Number(riverNet.tier1_gross_theoretical_twh_yr);
    const t2 = Number(riverNet.tier2_technical_non_overlapping_twh_yr);
    const t3 = Number(riverNet.tier3_economic_lcoe_le_010_twh_yr);
    const t4 = Number(riverNet.tier4_ecological_sustainable_twh_yr);
    const realized = fleet?.tier4_annual_sustainable_energy_gwh != null
      ? Number(fleet.tier4_annual_sustainable_energy_gwh) / 1000
      : null;

    if (![t1, t2, t3, t4].every((v) => Number.isFinite(v) && v >= 0)) return [];

    const labels =
      lang === "en"
        ? ["T1 Gross", "T2 Technical", "T3 Economic", "T4 Sustainable", "KZ Fleet"]
        : lang === "kk"
          ? ["Т1 Жалпы", "Т2 Техн.", "Т3 Эконом.", "Т4 Тұрақты", "ҚР игерілген"]
          : ["Т1 Валовой", "Т2 Техн.", "Т3 Эконом.", "Т4 Устойч.", "Освоено РК"];

    const rows = [
      { id: "t1", label: labels[0], value: Number(t1.toFixed(2)), fill: "#94a3b8" },
      { id: "t2", label: labels[1], value: Number(t2.toFixed(2)), fill: "#64748b" },
      { id: "t3", label: labels[2], value: Number(t3.toFixed(2)), fill: "#38bdf8" },
      { id: "t4", label: labels[3], value: Number(t4.toFixed(2)), fill: "#0284c7" },
    ];
    if (realized != null && Number.isFinite(realized)) {
      rows.push({ id: "kz", label: labels[4], value: Number(realized.toFixed(2)), fill: "#0d9488" });
    }
    return rows;
  }, [riverNet, fleet, lang]);

  // 72-hour ML generation forecast mini-bar strip (+24h / +48h / +72h)
  const forecast72Bars = useMemo(() => {
    if (!liveForecast) return [];
    const p24 = liveForecast.fleet_power_24h_mw;
    const p48 = liveForecast.fleet_power_48h_mw;
    const p72 = liveForecast.fleet_power_72h_mw;
    if (p24 == null && p48 == null && p72 == null) return [];
    const items = [
      {
        horizon: lang === "en" ? "+24h" : lang === "kk" ? "+24 сағ" : "+24 ч",
        mw: p24 != null ? Number(p24) : 0,
        p10: liveForecast.fleet_power_24h_p10_mw,
        p90: liveForecast.fleet_power_24h_p90_mw,
      },
      {
        horizon: lang === "en" ? "+48h" : lang === "kk" ? "+48 сағ" : "+48 ч",
        mw: p48 != null ? Number(p48) : 0,
        p10: liveForecast.fleet_power_48h_p10_mw,
        p90: liveForecast.fleet_power_48h_p90_mw,
      },
      {
        horizon: lang === "en" ? "+72h" : lang === "kk" ? "+72 сағ" : "+72 ч",
        mw: p72 != null ? Number(p72) : 0,
        p10: liveForecast.fleet_power_72h_p10_mw,
        p90: liveForecast.fleet_power_72h_p90_mw,
      },
    ];
    const maxMw = Math.max(1, ...items.map((it) => it.mw));
    return items.map((it) => ({ ...it, pct: Math.round((it.mw / maxMw) * 100) }));
  }, [liveForecast, lang]);

  // Top 6 weather risk signals: normalize names, deduplicate by station, mix hazards cleanly
  const topAlerts = useMemo(() => {
    if (!weatherAlerts.length) return [];
    const dupes = findDuplicateStationNames(weatherAlerts, lang);
    const seenStations = new Set<string>();
    const nonFrost: any[] = [];
    const frost: any[] = [];
    for (const al of weatherAlerts) {
      const sid = String(al.station_id || al.station_name || "");
      if (seenStations.has(sid)) continue;
      seenStations.add(sid);
      const display = normalizeStationDisplay(al, lang, dupes);
      const enriched = { ...al, _display: display };
      if (al.hazard_id === "frost_0c_24h") frost.push(enriched);
      else nonFrost.push(enriched);
    }
    const picked = [...frost.slice(0, 3), ...nonFrost.slice(0, 3)];
    if (picked.length < 6) {
      const rest = [...frost.slice(3), ...nonFrost.slice(3)];
      picked.push(...rest.slice(0, 6 - picked.length));
    }
    return picked.slice(0, 6);
  }, [weatherAlerts, lang]);

  // Risk breakdown counts by type from live weatherAlerts
  const riskBreakdownText = useMemo(() => {
    if (!weatherAlerts.length) return "";
    let frostCount = 0;
    let precipCount = 0;
    let windCount = 0;
    for (const al of weatherAlerts) {
      const hid = String(al.hazard_id || "");
      if (hid.includes("frost") || hid.includes("cold") || hid.includes("icing")) frostCount += 1;
      else if (hid.includes("precip") || hid.includes("fog")) precipCount += 1;
      else if (hid.includes("wind") || hid.includes("gale") || hid.includes("blizzard")) windCount += 1;
    }
    const parts: string[] = [];
    if (frostCount > 0) parts.push(`${copy.riskFrost}: ${frostCount}`);
    if (precipCount > 0) parts.push(`${copy.riskPrecip}: ${precipCount}`);
    if (windCount > 0) parts.push(`${copy.riskWind}: ${windCount}`);
    return parts.join(" · ");
  }, [weatherAlerts, copy]);

  // 8 Kazakhstan water basins sorted by real hydrological object counts
  const basinRows = useMemo(() => {
    const rows = BASIN_IDS.map((id) => {
      const vis = basinVisual(id, false, lang);
      const count = basinCounts[id] ?? 0;
      return { id, label: vis.label, color: vis.color, count };
    });
    const hasRealCounts = rows.some((r) => r.count > 0);
    if (hasRealCounts) {
      rows.sort((a, b) => b.count - a.count);
    }
    const maxCount = Math.max(1, ...rows.map((r) => r.count));
    return rows.map((r) => ({
      ...r,
      pct: hasRealCounts ? Math.max(6, Math.round((r.count / maxCount) * 100)) : 0,
      hasRealCounts,
    }));
  }, [basinCounts, lang]);

  // Last 5 real saved reports (preferring non-error reports first)
  const recentReports = useMemo(() => {
    if (!reports.length) return [];
    const clean = reports.filter((r) => !isReportError(r));
    const list = clean.length > 0 ? clean : reports;
    return [...list]
      .sort((a, b) => new Date(b.generated_at).getTime() - new Date(a.generated_at).getTime())
      .slice(0, 5);
  }, [reports]);

  const fleetInstalledMw = useMemo(() => {
    if (typeof fleet?.installed_capacity_operational_mw === "number") {
      return Math.round(fleet.installed_capacity_operational_mw);
    }
    if (typeof fleet?.total_installed_capacity_mw === "number") {
      return Math.round(fleet.total_installed_capacity_mw);
    }
    const raw: any[] = Array.isArray(hydroSummary?.plants) ? hydroSummary.plants : [];
    const op = raw.filter((p) => p.status === "OPERATIONAL");
    const list = op.length ? op : raw;
    const sum = list.reduce((acc, p) => acc + Number(p.installed_capacity_mw || 0), 0);
    return sum > 0 ? Math.round(sum) : null;
  }, [fleet, hydroSummary]);

  const observedFleetTotalGwh = useMemo(() => {
    const raw: any[] = Array.isArray(hydroSummary?.plants) ? hydroSummary.plants : [];
    const sum = raw.reduce(
      (acc, p) => (p.observed_mean_generation_gwh != null ? acc + Number(p.observed_mean_generation_gwh) : acc),
      0,
    );
    return sum > 0 ? Math.round(sum) : null;
  }, [hydroSummary]);

  const forecastLoadPct = useMemo(() => {
    if (liveForecast?.fleet_power_24h_mw == null || !fleetInstalledMw) return null;
    return Math.round((Number(liveForecast.fleet_power_24h_mw) / fleetInstalledMw) * 100);
  }, [liveForecast, fleetInstalledMw]);

  const statusLineParts = useMemo(() => {
    const parts: string[] = [];
    if (datasets != null) {
      parts.push(
        `${formatNumber(datasets, lang)} ${pluralize(
          datasets,
          lang === "en"
            ? ["dataset", "datasets"]
            : lang === "kk"
              ? ["деректер жиынтығы"]
              : ["набор данных", "набора данных", "наборов данных"],
          lang,
        )}`,
      );
    }
    if (entities != null) {
      parts.push(
        `${formatNumber(entities, lang)} ${pluralize(
          entities,
          lang === "en"
            ? ["graph entity", "graph entities"]
            : lang === "kk"
              ? ["граф нысаны"]
              : ["сущность графа", "сущности графа", "сущностей графа"],
          lang,
        )}`,
      );
    }
    if (relations != null) {
      parts.push(
        `${formatNumber(relations, lang)} ${pluralize(
          relations,
          lang === "en"
            ? ["relation", "relations"]
            : lang === "kk"
              ? ["байланыс"]
              : ["связь", "связи", "связей"],
          lang,
        )}`,
      );
    }
    return parts;
  }, [datasets, entities, relations, lang]);

  const spatialSummaryLine = useMemo(() => {
    const basinsN = spatialCounts.basins ?? 8;
    const hppsN = spatialCounts.hpps ?? 48;
    const gaugesN = spatialCounts.gauges ?? 442;
    const waterN = spatialCounts.waterObjects ?? 10496;

    const basinsTxt = `${formatNumber(basinsN, lang)} ${pluralize(
      basinsN,
      lang === "en" ? ["basin", "basins"] : lang === "kk" ? ["алап"] : ["бассейн", "бассейна", "бассейнов"],
      lang,
    )}`;
    const hppsTxt = `${formatNumber(hppsN, lang)} ${lang === "en" ? "HPPs" : lang === "kk" ? "СЭС" : "ГЭС"}`;
    const gaugesTxt = `${formatNumber(gaugesN, lang)} ${pluralize(
      gaugesN,
      lang === "en" ? ["gauge", "gauges"] : lang === "kk" ? ["гидробекет"] : ["гидропост", "гидропоста", "гидропостов"],
      lang,
    )}`;
    const waterTxt = `${formatNumber(waterN, lang)} ${pluralize(
      waterN,
      lang === "en"
        ? ["water object", "water objects"]
        : lang === "kk"
          ? ["су нысаны"]
          : ["водный объект", "водных объекта", "водных объектов"],
      lang,
    )}`;
    return `${basinsTxt} · ${hppsTxt} · ${gaugesTxt} · ${waterTxt}`;
  }, [spatialCounts, lang]);

  const reportTypeLabel = (report: AgentReport) => {
    if (report.report_type === "decision") return copy.typeDecision;
    if (report.report_type === "data_digest") return copy.typeDigest;
    return copy.typeIngestion;
  };

  const stationsWithAlerts = weatherSummary?.active_alert_summary?.stations_with_alerts ?? null;
  const totalActiveSignals =
    weatherSummary?.active_alert_summary?.total_active_alerts ?? (weatherAlerts.length || null);
  const totalMlStations = weatherSummary?.active_stations_count ?? 119;
  const latestAlertDate = weatherAlerts[0]?.valid_date_24h ?? weatherSummary?.latest_run?.run_time?.slice(0, 10);
  const weatherRunTime = weatherSummary?.latest_run?.run_time ?? null;

  function handleQuickAsk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = quickPrompt.trim();
    if (trimmed) {
      navigate(`/agents?prompt=${encodeURIComponent(trimmed)}`);
    } else {
      navigate("/agents");
    }
  }

  return (
    <div className="dash-page">
      {/* Compact Page Header Row */}
      <header className="dash-header">
        <div className="dash-header__left">
          <h1>{copy.title}</h1>
          <div className="dash-status-bar" role="status">
            <span
              className={`dash-status-dot ${
                statusLoading
                  ? "is-loading"
                  : availability === "online"
                    ? "is-online"
                    : availability === "partial"
                      ? "is-partial"
                      : "is-offline"
              }`}
              aria-hidden="true"
            />
            <span className="dash-status-label">
              {statusLoading
                ? copy.loadingStatus
                : availability === "online"
                  ? copy.online
                  : availability === "partial"
                    ? copy.partial
                    : copy.offline}
            </span>
            {!statusLoading && statusLineParts.length > 0 && (
              <>
                <span className="dash-sep" aria-hidden="true">·</span>
                <Link to="/data-lake" className="dash-status-link">
                  {statusLineParts.join(" · ")}
                </Link>
              </>
            )}
          </div>
        </div>
        <div className="dash-header__actions">
          <Link to="/map" className="dash-btn dash-btn--secondary">
            {copy.secondary}
          </Link>
          <Link to="/analytics" className="dash-btn dash-btn--primary">
            {copy.primary}
          </Link>
        </div>
      </header>

      {/* Row 1: 5-Column Single-Metric KPI Strip */}
      <section className="dash-kpi-grid" aria-label={copy.title}>
        <Link
          to="/analytics?tab=hydro"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={lang === "en" ? "Open Ili-Balkhash Tier-4 hydropower potential" : "Открыть расчёт устойчивого гидропотенциала (Т4) Или-Балхаша"}
        >
          <span className="dash-kpi-card__label">{copy.kpiSustainableTitle}</span>
          <strong className="dash-kpi-card__value">
            {hydroLoading && !fleet ? (
              <span className="dash-skeleton-val" />
            ) : fleet?.tier4_annual_sustainable_energy_gwh != null ? (
              `${formatNumber(Math.round(fleet.tier4_annual_sustainable_energy_gwh), lang)} ${copy.unitGwh}`
            ) : (
              "—"
            )}
          </strong>
          <span className="dash-kpi-card__sub">
            {copy.kpiSustainableSub}
            {observedFleetTotalGwh != null
              ? ` · ${copy.kpiFactPrefix} ${formatNumber(observedFleetTotalGwh, lang)}`
              : ""}
          </span>
        </Link>

        <Link
          to="/analytics?tab=hydro"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={lang === "en" ? "Open +24/+48/+72h ML-driven HPP generation forecast" : "Открыть прогноз выработки ГЭС на +24/+48/+72 ч"}
        >
          <span className="dash-kpi-card__label">{copy.kpiForecastTitle}</span>
          <strong className="dash-kpi-card__value">
            {hydroLoading && !liveForecast ? (
              <span className="dash-skeleton-val" />
            ) : liveForecast?.fleet_power_24h_mw != null ? (
              `${formatNumber(Math.round(liveForecast.fleet_power_24h_mw), lang)} ${copy.unitMw}`
            ) : (
              "—"
            )}
          </strong>
          <span className="dash-kpi-card__sub">
            {forecastLoadPct != null && fleetInstalledMw != null
              ? `${lang === "en" ? "Load" : lang === "kk" ? "Жүктеме" : "Загрузка"} ${forecastLoadPct}% · ${copy.kpiForecastSub}`
              : copy.kpiForecastSub}
          </span>
        </Link>

        <Link
          to="/analytics?tab=hydro"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={lang === "en" ? "Guaranteed basin HPP capacity at 90% flow exceedance (Weibull)" : "Гарантированная мощность ГЭС бассейна при обеспеченности стока 90% (Вейбулл)"}
        >
          <span className="dash-kpi-card__label">{copy.kpiFirmTitle}</span>
          <strong className="dash-kpi-card__value">
            {hydroLoading && !fleet ? (
              <span className="dash-skeleton-val" />
            ) : fleet?.firm_power_p90_mw != null ? (
              `${formatNumber(Math.round(fleet.firm_power_p90_mw), lang)} ${copy.unitMw}`
            ) : (
              "—"
            )}
          </strong>
          <span className="dash-kpi-card__sub">{copy.kpiFirmSub}</span>
        </Link>

        <Link
          to="/analytics?tab=hydro"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={
            lang === "en"
              ? "LCOE = (CAPEX·CRF + OPEX) / Tier-4 annual output (WACC 8%, 40 yr, Gernaat et al. 2017). Calculated generation cost, not retail tariff."
              : "LCOE = (CAPEX·CRF + OPEX) / годовая выработка Т4 (WACC 8%, 40 лет, Gernaat et al. 2017) — расчётная себестоимость генерации, не розничный тариф"
          }
        >
          <span className="dash-kpi-card__label">{copy.kpiLcoeTitle}</span>
          <strong className="dash-kpi-card__value">
            {hydroLoading && !fleet ? (
              <span className="dash-skeleton-val" />
            ) : fleet?.fleet_weighted_lcoe_usd_kwh != null ? (
              `$${formatNumber(Number(fleet.fleet_weighted_lcoe_usd_kwh), lang, 4)} / ${copy.unitKwh}`
            ) : (
              "—"
            )}
          </strong>
          <span className="dash-kpi-card__sub">{copy.kpiLcoeSub}</span>
        </Link>

        <Link
          to="/analytics?tab=weather"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={lang === "en" ? "Open All-Kazakhstan AI-SU Weather Fusion v4.0 forecasts & alerts" : "Открыть ML-прогноз погоды и калиброванные риски по 119 станциям РК"}
        >
          <span className="dash-kpi-card__label">{copy.kpiWeatherTitle}</span>
          <strong className="dash-kpi-card__value">
            {weatherLoading && stationsWithAlerts == null ? (
              <span className="dash-skeleton-val" />
            ) : stationsWithAlerts != null ? (
              `${formatNumber(stationsWithAlerts, lang)} ${lang === "en" ? "st." : "ст."}${
                totalActiveSignals != null ? ` / ${formatNumber(totalActiveSignals, lang)}` : ""
              }`
            ) : (
              "—"
            )}
          </strong>
          <span className="dash-kpi-card__sub">
            {`${lang === "en" ? "of" : lang === "kk" ? "барлығы" : "из"} ${formatNumber(totalMlStations, lang)} ${
              lang === "en" ? "KZ stations" : lang === "kk" ? "станция" : "станций РК"
            } · ±1,29 °C`}
          </span>
        </Link>
      </section>

      {/* Row 2 (12 columns): Left 7-col HPP Table + Right 5-col Cascade & 72h Chart */}
      <div className="dash-grid-12 dash-row-2">
        <section className="dash-panel dash-col-7" aria-labelledby="dash-hydro-heading">
          <div className="dash-panel__head">
            <h2 id="dash-hydro-heading">{copy.hydroPanelTitle}</h2>
            <Link to="/analytics?tab=hydro" className="dash-panel__link">
              {copy.hydroPanelLink}
            </Link>
          </div>

          <div className="dash-panel__body dash-panel__body--table">
            {hydroLoading && topPlants.length === 0 ? (
              <div className="dash-empty-state" role="status">
                {copy.loadingData}
              </div>
            ) : topPlants.length === 0 ? (
              <div className="dash-empty-state">{copy.unavailableData}</div>
            ) : (
              <div className="dash-table-scroll">
                <table className="dash-table">
                  <thead>
                    <tr>
                      <th>{copy.colPlant}</th>
                      <th
                        className="is-num"
                        title={
                          lang === "en"
                            ? "Installed turbine nameplate capacity (max instantaneous power, MW)"
                            : "Установленная паспортная мощность турбин (максимум в моменте, МВт)"
                        }
                      >
                        {copy.colInstalled}
                      </th>
                      <th
                        className="is-num"
                        title={
                          lang === "en"
                            ? "Historical mean annual electricity generation from DWH archives (GWh/yr)"
                            : "Реальная среднегодовая выработка электроэнергии за год по архивам DWH (ГВт·ч/год)"
                        }
                      >
                        {copy.colObserved}
                      </th>
                      <th
                        className="is-num"
                        title={
                          lang === "en"
                            ? "Modeled Tier-4 sustainable annual generation (20% environmental flow)"
                            : "Расчётная устойчивая годовая выработка физической модели Т4 (с учётом 20% экостока)"
                        }
                      >
                        {copy.colT4}
                      </th>
                      <th className="is-num">{copy.colForecast24}</th>
                      <th>{copy.colRegime}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {topPlants.map((plant) => {
                      const t4Val = Number(plant.annual_sustainable_energy_gwh || 0);
                      const sharePct = Math.max(4, Math.round((t4Val / maxPlantT4) * 100));
                      return (
                        <tr
                          key={plant.plant_id || plant.slug}
                          className="dash-table__row-link"
                          tabIndex={0}
                          onClick={() => navigate(`/analytics?tab=hydro&plant=${encodeURIComponent(plant.slug)}`)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              navigate(`/analytics?tab=hydro&plant=${encodeURIComponent(plant.slug)}`);
                            }
                          }}
                        >
                          <td>
                            <div className="dash-plant-name">{plant.name_ru}</div>
                            <div className="dash-cell-sub">
                              {copy.riverPrefix} {plant.river_name}
                            </div>
                          </td>
                          <td className="is-num">{formatNumber(plant.installed_capacity_mw, lang, 1)}</td>
                          <td className="is-num">
                            {plant.observed_mean_generation_gwh != null ? (
                              <>
                                <div>{formatNumber(plant.observed_mean_generation_gwh, lang, 0)}</div>
                                {plant.validation_error_pct != null && (
                                  <div className="dash-cell-sub">
                                    {plant.validation_error_pct >= 0 ? "+" : ""}
                                    {formatNumber(plant.validation_error_pct, lang, 1)}%
                                  </div>
                                )}
                              </>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="is-num is-strong">
                            <div>{formatNumber(plant.annual_sustainable_energy_gwh, lang, 1)}</div>
                            <div className="dash-inline-bar" aria-hidden="true">
                              <span className="dash-inline-bar__fill" style={{ width: `${sharePct}%` }} />
                            </div>
                          </td>
                          <td className="is-num">
                            {plant.live_24h_power_mw != null
                              ? `${formatNumber(plant.live_24h_power_mw, lang, 1)} ${copy.unitMw}`
                              : "—"}
                          </td>
                          <td className="dash-regime-cell">
                            {shortenDispatchRegime(plant.live_dispatch_regime_ru, lang)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <footer className="dash-panel__footer">
            <span className="dash-spatial-summary">{spatialSummaryLine}</span>
            <Link to="/map" className="dash-panel__link">
              {copy.openMap}
            </Link>
          </footer>
        </section>

        {/* Right Panel (5 cols): HydroRIVERS T1–T4 Cascade Chart + 72h Forecast Mini Strip */}
        <section className="dash-panel dash-col-5" aria-labelledby="dash-cascade-heading">
          <div className="dash-panel__head">
            <div>
              <h2 id="dash-cascade-heading">{copy.cascadePanelTitle}</h2>
              <p className="dash-panel__sub">{copy.cascadePanelSub}</p>
            </div>
            <Link to="/analytics?tab=hydro" className="dash-panel__link">
              {copy.cascadePanelLink}
            </Link>
          </div>

          <div className="dash-cascade-body">
            {hydroLoading && cascadeData.length === 0 ? (
              <div className="dash-empty-state" role="status">
                {copy.loadingData}
              </div>
            ) : cascadeData.length === 0 ? (
              <div className="dash-empty-state">{copy.unavailableData}</div>
            ) : (
              <div className="dash-chart-box">
                <ResponsiveContainer width="100%" height={206}>
                  <BarChart
                    data={cascadeData}
                    layout="vertical"
                    margin={{ top: 4, right: 56, left: 4, bottom: 4 }}
                    barCategoryGap={8}
                  >
                    <XAxis type="number" hide />
                    <YAxis
                      type="category"
                      dataKey="label"
                      width={96}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 12, fill: "var(--app-muted, #475569)" }}
                    />
                    <RechartsTooltip
                      cursor={{ fill: "rgba(148, 163, 184, 0.1)" }}
                      formatter={(val: unknown) => [
                        `${formatNumber(Number(val), lang, 2)} ${copy.unitTwh}`,
                        copy.cascadePanelLink,
                      ]}
                      contentStyle={{
                        background: "var(--app-surface, #ffffff)",
                        border: "1px solid var(--border-soft, #e2e8f0)",
                        borderRadius: 6,
                        fontSize: 12,
                      }}
                    />
                    <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={16} isAnimationActive={false}>
                      {cascadeData.map((entry) => (
                        <Cell key={entry.id} fill={entry.fill} />
                      ))}
                      <LabelList
                        dataKey="value"
                        position="right"
                        formatter={(val: unknown) => `${formatNumber(Number(val), lang, 2)} ${copy.unitTwh.split("/")[0]}`}
                        style={{
                          fontSize: 11.5,
                          fontWeight: 600,
                          fill: "var(--app-text, #0f172a)",
                          fontVariantNumeric: "tabular-nums",
                        }}
                      />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            {/* 72-hour ML generation forecast mini-bar strip */}
            <div className="dash-fc72">
              <div className="dash-fc72__head">
                <span className="dash-fc72__title">{copy.forecast72Title}</span>
                <Link to="/analytics?tab=hydro" className="dash-panel__link">
                  {copy.cmip6Link}
                </Link>
              </div>
              {forecast72Bars.length > 0 ? (
                <>
                  <div className="dash-fc72__bars">
                    {forecast72Bars.map((item) => (
                      <div
                        key={item.horizon}
                        className="dash-fc72__row"
                        title={
                          item.p10 != null && item.p90 != null
                            ? `${item.horizon}: P10 ${formatNumber(item.p10, lang, 0)} – P90 ${formatNumber(item.p90, lang, 0)} ${copy.unitMw}`
                            : undefined
                        }
                      >
                        <span className="dash-fc72__label">{item.horizon}</span>
                        <div className="dash-fc72__track">
                          <span className="dash-fc72__fill" style={{ width: `${item.pct}%` }} />
                        </div>
                        <span className="dash-fc72__val">
                          {formatNumber(Math.round(item.mw), lang)} {copy.unitMw}
                        </span>
                      </div>
                    ))}
                  </div>
                  <div className="dash-fc72__meta">
                    {liveForecast?.fleet_energy_72h_mwh != null && (
                      <span>
                        {copy.forecast72TotalLabel}:{" "}
                        <strong>
                          {formatNumber(Math.round(liveForecast.fleet_energy_72h_mwh), lang)} {copy.unitMwh}
                        </strong>
                      </span>
                    )}
                    {fleet?.avoided_co2_kt_per_year != null && (
                      <span>
                        {copy.co2AvoidedLabel}:{" "}
                        <strong>
                          {formatNumber(fleet.avoided_co2_kt_per_year, lang, 0)} {copy.unitKtYr}
                        </strong>
                      </span>
                    )}
                  </div>
                </>
              ) : (
                <div className="dash-fc72__empty">{copy.unavailableData}</div>
              )}
            </div>
          </div>
        </section>
      </div>

      {/* Row 3 (12 columns): 3 Balanced Operational Panels (4 + 4 + 4) */}
      <div className="dash-grid-12 dash-row-3">
        {/* Panel 1 (4 cols): Weather Risk Signals (ML) */}
        <section className="dash-panel dash-col-4" aria-labelledby="dash-weather-heading">
          <div className="dash-panel__head">
            <div>
              <h2 id="dash-weather-heading">{copy.weatherPanelTitle}</h2>
              {!weatherLoading && (riskBreakdownText || latestAlertDate) && (
                <p className="dash-panel__sub">
                  {riskBreakdownText}
                  {riskBreakdownText && latestAlertDate ? " · " : ""}
                  {latestAlertDate ? `${copy.weatherForecastDate} ${formatShortDate(latestAlertDate, lang)}` : ""}
                </p>
              )}
            </div>
            <Link to="/analytics?tab=weather" className="dash-panel__link">
              {copy.weatherPanelLink}
            </Link>
          </div>

          <div className="dash-panel__body">
            {weatherLoading ? (
              <div className="dash-empty-state" role="status">
                {copy.loadingData}
              </div>
            ) : topAlerts.length === 0 ? (
              <div className="dash-empty-state">{copy.weatherNoAlerts}</div>
            ) : (
              <ul className="dash-feed-list">
                {topAlerts.map((al, idx) => (
                  <li key={`${al.station_id}-${al.hazard_id}-${idx}`}>
                    <Link
                      to={`/analytics?tab=weather&station=${encodeURIComponent(String(al.station_id || ""))}`}
                      className="dash-feed-row"
                    >
                      <div className="dash-feed-row__main">
                        <span className="dash-feed-row__title">{al._display.name}</span>
                        <span className="dash-feed-row__meta">
                          {shortenHazardLabel(al.label_ru, lang)}
                          {al._display.subtitle ? ` · ${al._display.subtitle}` : ""}
                        </span>
                      </div>
                      <div className="dash-feed-row__right">
                        <span className="dash-prob-val">{formatForecastProbability(al.probability)}</span>
                        <span className="dash-feed-row__meta is-num">
                          {al.tmin_24h_c != null
                            ? `${copy.minTempShort} ${formatNumber(al.tmin_24h_c, lang, 1)} °C`
                            : al.tavg_24h_c != null
                              ? `${formatNumber(al.tavg_24h_c, lang, 1)} °C`
                              : "—"}
                        </span>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>

        {/* Panel 2 (4 cols): 8 Kazakhstan Water Basins */}
        <section className="dash-panel dash-col-4" aria-labelledby="dash-basins-heading">
          <div className="dash-panel__head">
            <div>
              <h2 id="dash-basins-heading">{copy.basinsPanelTitle}</h2>
              <p className="dash-panel__sub">{copy.basinsPanelSub}</p>
            </div>
            <Link to="/map" className="dash-panel__link">
              {copy.basinsPanelLink}
            </Link>
          </div>

          <div className="dash-panel__body">
            <ul className="dash-basin-list">
              {basinRows.map((b) => (
                <li key={b.id}>
                  <Link
                    to={`/map?basin=${encodeURIComponent(b.id)}`}
                    className="dash-basin-row"
                  >
                    <div className="dash-basin-row__top">
                      <span className="dash-basin-row__name">
                        <span className="dash-basin-dot" style={{ backgroundColor: b.color }} aria-hidden="true" />
                        {b.label}
                      </span>
                      <span className="dash-basin-row__count">
                        {b.count > 0 ? `${formatNumber(b.count, lang)} ${copy.basinsObjectsUnit}` : "—"}
                      </span>
                    </div>
                    <div className="dash-basin-bar" aria-hidden="true">
                      <span
                        className="dash-basin-bar__fill"
                        style={{ width: `${b.pct}%`, backgroundColor: b.color }}
                      />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* Panel 3 (4 cols): Recent Reports + Quick-Launch Agent Input */}
        <section className="dash-panel dash-col-4" aria-labelledby="dash-reports-heading">
          <div className="dash-panel__head">
            <h2 id="dash-reports-heading">{copy.reportsPanelTitle}</h2>
            <Link to="/reports" className="dash-panel__link">
              {copy.reportsPanelLink}
            </Link>
          </div>

          <div className="dash-panel__body dash-panel__body--grow">
            {reportsLoading ? (
              <div className="dash-empty-state" role="status">
                {copy.loadingData}
              </div>
            ) : recentReports.length === 0 ? (
              <div className="dash-empty-state">
                <span>{copy.reportsEmpty}</span>
                <Link to="/agents" className="dash-panel__link" style={{ marginLeft: 8 }}>
                  {copy.reportsAskAgent}
                </Link>
              </div>
            ) : (
              <ul className="dash-feed-list">
                {recentReports.map((report) => (
                  <li key={report.id}>
                    <Link to={`/reports?report=${report.id}`} className="dash-feed-row">
                      <div className="dash-feed-row__main">
                        <span className="dash-feed-row__title">
                          {formatReportDisplayTitle(report, copy.digestFallback)}
                        </span>
                        <span className="dash-feed-row__meta">
                          {reportTypeLabel(report)} · {formatDateTime(report.generated_at, lang)}
                        </span>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <form className="dash-quick-ask" onSubmit={handleQuickAsk}>
            <input
              type="text"
              className="dash-quick-ask__input"
              value={quickPrompt}
              onChange={(e) => setQuickPrompt(e.target.value)}
              placeholder={copy.quickAskPlaceholder}
              aria-label={copy.quickAskPlaceholder}
            />
            <button type="submit" className="dash-quick-ask__btn">
              {copy.quickAskSubmit}
            </button>
          </form>
        </section>
      </div>

      {/* Optional Slim Operational System Footer Strip (only when real data exists) */}
      {!statusLoading && (datasets != null || entities != null || weatherRunTime != null) && (
        <footer className="dash-system-strip">
          <div className="dash-system-strip__items">
            {datasets != null && (
              <span>
                {copy.footerDataLake}: <strong>{formatNumber(datasets, lang)}</strong>{" "}
                {pluralize(
                  datasets,
                  lang === "en"
                    ? ["dataset", "datasets"]
                    : lang === "kk"
                      ? ["жиынтық"]
                      : ["набор", "набора", "наборов"],
                  lang,
                )}
              </span>
            )}
            {entities != null && relations != null && (
              <span>
                {copy.footerGraphDb}: <strong>{formatNumber(entities, lang)}</strong> /{" "}
                <strong>{formatNumber(relations, lang)}</strong>
              </span>
            )}
            {weatherRunTime && (
              <span>
                {copy.footerWeatherRun}: <strong>{formatDateTime(weatherRunTime, lang)}</strong>
              </span>
            )}
          </div>
          <Link to="/automation" className="dash-panel__link">
            {copy.footerAutomationLink}
          </Link>
        </footer>
      )}
    </div>
  );
}
