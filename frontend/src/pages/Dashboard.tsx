import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { agentHubApi, type AgentReport } from "../api/agentHub";
import { analyticsApi } from "../api/analytics";
import { mapApi, type HydroMapCatalog, type MapFeature } from "../api/map";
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
  unitGwh: string;
  unitMw: string;
  unitKwh: string;
  hydroPanelTitle: string;
  hydroPanelLink: string;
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
  reportsPanelTitle: string;
  reportsPanelLink: string;
  reportsEmpty: string;
  reportsAskAgent: string;
  digestFallback: string;
  typeDecision: string;
  typeDigest: string;
  typeIngestion: string;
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
    kpiSustainableTitle: "Годовой потенциал ГЭС Или-Балхаша",
    kpiSustainableSub: "Действующие ГЭС Или-Балхашского бассейна",
    kpiForecastTitle: "Прогноз выработки ГЭС бассейна (+24 ч)",
    kpiForecastSub: "Суммарная мощность ГЭС бассейна по ML-модели",
    kpiFirmTitle: "Гарантированная мощность ГЭС бассейна",
    kpiFirmSub: "Обеспечена не менее 90% дней в году (P90)",
    kpiLcoeTitle: "Себестоимость генерации ГЭС (LCOE)",
    kpiLcoeSub: "Средневзвешенная по бассейну · экосток 20%",
    unitGwh: "ГВт·ч/год",
    unitMw: "МВт",
    unitKwh: "кВт·ч",
    hydroPanelTitle: "Гидроэнергетика Или-Балхашского бассейна",
    hydroPanelLink: "Подробный расчёт",
    colPlant: "ГЭС / река",
    colInstalled: "Мощность, МВт",
    colObserved: "Факт, ГВт·ч",
    colT4: "Потенциал, ГВт·ч/год",
    colForecast24: "Прогноз +24 ч",
    colRegime: "Режим работы",
    kpiFactPrefix: "Архивный факт",
    kpiForecastDatePrefix: "ML-прогноз на",
    riverPrefix: "р.",
    openMap: "Открыть карту",
    weatherPanelTitle: "Сигналы погодных рисков (ML)",
    weatherPanelLink: "Все прогнозы",
    weatherNoAlerts: "Активных сигналов рисков с вероятностью ≥ 25% не зафиксировано.",
    weatherForecastDate: "прогноз на",
    minTempShort: "мин.",
    reportsPanelTitle: "Последние отчёты и анализы",
    reportsPanelLink: "Все отчёты",
    reportsEmpty: "Сохранённых аналитических отчётов пока нет.",
    reportsAskAgent: "Задать вопрос агенту",
    digestFallback: "Сводка состояния данных",
    typeDecision: "Решение",
    typeDigest: "Сводка данных",
    typeIngestion: "Загрузка данных",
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
    kpiSustainableTitle: "Іле-Балқаш СЭС-терінің жылдық әлеуеті",
    kpiSustainableSub: "Іле-Балқаш алабының жұмыс істеп тұрған СЭС-тері",
    kpiForecastTitle: "Алап СЭС-терінің өндіріс болжамы (+24 сағ)",
    kpiForecastSub: "ML-модель бойынша алап СЭС-терінің жиынтық қуаты",
    kpiFirmTitle: "Алап СЭС-терінің кепілдендірілген қуаты",
    kpiFirmSub: "Жылдың ≥ 90% күнінде қамтамасыз етілген (P90)",
    kpiLcoeTitle: "СЭС өндірісінің өзіндік құны (LCOE)",
    kpiLcoeSub: "Алап бойынша орташа өлшенген · эколог. ағын 20%",
    unitGwh: "ГВт·сағ/жыл",
    unitMw: "МВт",
    unitKwh: "кВт·сағ",
    hydroPanelTitle: "Іле-Балқаш алабының гидроэнергетикасы",
    hydroPanelLink: "Толық есептеу",
    colPlant: "СЭС / өзен",
    colInstalled: "Қуаты, МВт",
    colObserved: "Факт, ГВт·сағ",
    colT4: "Әлеует, ГВт·сағ/жыл",
    colForecast24: "Болжам +24 сағ",
    colRegime: "Жұмыс режимі",
    kpiFactPrefix: "Мұрағаттық факт",
    kpiForecastDatePrefix: "ML-болжам күні:",
    riverPrefix: "өз.",
    openMap: "Картаны ашу",
    weatherPanelTitle: "Ауа райы қауіп сигналдары (ML)",
    weatherPanelLink: "Барлық болжамдар",
    weatherNoAlerts: "Ықтималдығы ≥ 25% белсенді қауіп сигналдары тіркелмеген.",
    weatherForecastDate: "болжам күні:",
    minTempShort: "мин.",
    reportsPanelTitle: "Соңғы есептер мен талдаулар",
    reportsPanelLink: "Барлық есептер",
    reportsEmpty: "Әзірге сақталған аналитикалық есептер жоқ.",
    reportsAskAgent: "Агентке сұрақ қою",
    digestFallback: "Деректер күйінің қорытындысы",
    typeDecision: "Шешім",
    typeDigest: "Деректер қорытындысы",
    typeIngestion: "Деректерді жүктеу",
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
    kpiSustainableTitle: "Ili-Balkhash HPP Annual Potential",
    kpiSustainableSub: "Operational HPPs in Ili-Balkhash basin",
    kpiForecastTitle: "Basin HPP Generation Forecast (+24h)",
    kpiForecastSub: "Total basin HPP output from ML weather model",
    kpiFirmTitle: "Basin HPP Firm Capacity (P90)",
    kpiFirmSub: "Guaranteed ≥ 90% of days per year",
    kpiLcoeTitle: "Basin HPP Generation Cost (LCOE)",
    kpiLcoeSub: "Fleet-weighted cost · 20% environmental flow",
    unitGwh: "GWh/yr",
    unitMw: "MW",
    unitKwh: "kWh",
    hydroPanelTitle: "Ili-Balkhash Basin Hydropower",
    hydroPanelLink: "Detailed calculation",
    colPlant: "HPP / river",
    colInstalled: "Capacity, MW",
    colObserved: "Observed, GWh",
    colT4: "Potential, GWh/yr",
    colForecast24: "+24h forecast",
    colRegime: "Regime",
    kpiFactPrefix: "Observed mean",
    kpiForecastDatePrefix: "ML forecast for",
    riverPrefix: "r.",
    openMap: "Open map",
    weatherPanelTitle: "Weather Risk Signals (ML)",
    weatherPanelLink: "All forecasts",
    weatherNoAlerts: "No active hazard signals with probability ≥ 25%.",
    weatherForecastDate: "forecast for",
    minTempShort: "min",
    reportsPanelTitle: "Recent Reports & Analyses",
    reportsPanelLink: "All reports",
    reportsEmpty: "No saved analytical reports yet.",
    reportsAskAgent: "Ask Decision Agent",
    digestFallback: "Data status digest",
    typeDecision: "Decision",
    typeDigest: "Data digest",
    typeIngestion: "Data ingestion",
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

  const [spatialCounts, setSpatialCounts] = useState<{
    basins: number | null;
    hpps: number | null;
    gauges: number | null;
    waterObjects: number | null;
  }>({ basins: null, hpps: null, gauges: null, waterObjects: null });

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

    // 2. Basin hydropower potential & +24h ML forecast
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
      withTimeout(mapApi.weatherMlAlerts({ min_prob: 0.25, limit: 80 }), 10_000),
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

    // 5. National spatial coverage (non-blocking)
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

  // Top 5 weather risk signals: normalize names, deduplicate by station, mix hazards cleanly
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
    // Show up to 3 highest-probability frost signals + up to 2 distinct non-frost signals (or fill to 5)
    const picked = [...frost.slice(0, 3), ...nonFrost.slice(0, 2)];
    if (picked.length < 5) {
      const rest = [...frost.slice(3), ...nonFrost.slice(2)];
      picked.push(...rest.slice(0, 5 - picked.length));
    }
    return picked.slice(0, 5);
  }, [weatherAlerts, lang]);

  // Last 5 real saved reports (preferring non-error reports first)
  const recentReports = useMemo(() => {
    if (!reports.length) return [];
    const clean = reports.filter((r) => !isReportError(r));
    const list = clean.length > 0 ? clean : reports;
    return [...list]
      .sort((a, b) => new Date(b.generated_at).getTime() - new Date(a.generated_at).getTime())
      .slice(0, 5);
  }, [reports]);

  const fleet = hydroSummary?.fleet_summary_operational_kz;
  const liveForecast = hydroSummary?.live_weather_driven_forecast;
  const fleetPlantCount = useMemo(() => {
    if (typeof fleet?.plant_count === "number") return fleet.plant_count;
    const raw: any[] = Array.isArray(hydroSummary?.plants) ? hydroSummary.plants : [];
    const op = raw.filter((p) => p.status === "OPERATIONAL");
    return op.length || raw.length || null;
  }, [fleet, hydroSummary]);
  const fleetInstalledMw = useMemo(() => {
    if (typeof fleet?.total_installed_capacity_mw === "number") return Math.round(fleet.total_installed_capacity_mw);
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
  const fleetScopeTag = useMemo(() => {
    if (fleetPlantCount == null) return "";
    const hppWord = lang === "en" ? "HPPs" : lang === "kk" ? "СЭС" : "ГЭС";
    return fleetInstalledMw != null
      ? `${fleetPlantCount} ${hppWord} (∑ ${formatNumber(fleetInstalledMw, lang)} ${copy.unitMw})`
      : `${fleetPlantCount} ${hppWord}`;
  }, [fleetPlantCount, fleetInstalledMw, lang, copy.unitMw]);
  const forecastLoadPct = useMemo(() => {
    if (liveForecast?.fleet_power_24h_mw == null || !fleetInstalledMw) return null;
    return Math.round((Number(liveForecast.fleet_power_24h_mw) / fleetInstalledMw) * 100);
  }, [liveForecast, fleetInstalledMw]);
  const firmSharePct = useMemo(() => {
    if (fleet?.firm_power_p90_mw == null || !fleetInstalledMw) return null;
    return Math.round((Number(fleet.firm_power_p90_mw) / fleetInstalledMw) * 100);
  }, [fleet, fleetInstalledMw]);

  // Compact single-line status contour text with proper pluralization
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

  // National spatial coverage strip inside Left Panel footer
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
  const latestAlertDate = weatherAlerts[0]?.valid_date_24h ?? weatherSummary?.latest_run?.run_time?.slice(0, 10);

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

      {/* Row 1: 4-Column Concrete, Clickable KPI Strip */}
      <section className="dash-kpi-grid" aria-label={copy.title}>
        <Link
          to="/analytics?tab=hydro"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={lang === "en" ? "Open basin hydropower potential analysis" : "Открыть расчёт гидропотенциала Или-Балхашского бассейна"}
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
            {fleetScopeTag ? `${fleetScopeTag}` : copy.kpiSustainableSub}
            {observedFleetTotalGwh != null
              ? ` · ${copy.kpiFactPrefix} ${formatNumber(observedFleetTotalGwh, lang)}`
              : ""}
          </span>
        </Link>

        <Link
          to="/analytics?tab=hydro"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={lang === "en" ? "Open +24h HPP generation forecast" : "Открыть прогноз выработки ГЭС бассейна на +24/+48/+72 ч"}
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
              ? `${lang === "en" ? "Load" : lang === "kk" ? "Жүктеме" : "Загрузка"} ${forecastLoadPct}% ${lang === "en" ? "of" : lang === "kk" ? "/" : "от"} ${formatNumber(fleetInstalledMw, lang)} ${copy.unitMw}`
              : fleetScopeTag || copy.kpiForecastSub}
            {liveForecast?.valid_date_24h
              ? ` · ${copy.kpiForecastDatePrefix} ${formatShortDate(liveForecast.valid_date_24h, lang)}`
              : ""}
          </span>
        </Link>

        <Link
          to="/analytics?tab=hydro"
          className="dash-kpi-card dash-kpi-card--interactive"
          title={lang === "en" ? "Open P90 firm capacity breakdown by HPP" : "Открыть разбивку гарантированной мощности (P90) по каждой ГЭС"}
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
          <span className="dash-kpi-card__sub">
            {fleetScopeTag ? `${fleetScopeTag} · ` : ""}
            {firmSharePct != null
              ? `${firmSharePct}% ${lang === "en" ? "of installed · 90% days/yr" : lang === "kk" ? "орнатылғаннан · 90% күн" : "от уст. · ≥90% дней"}`
              : copy.kpiFirmSub}
          </span>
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
          <span className="dash-kpi-card__sub">
            {fleetScopeTag ? `${fleetScopeTag} · ` : ""}
            {lang === "en" ? "20% env. flow" : lang === "kk" ? "экоағын 20%" : "экосток 20%"}
          </span>
        </Link>
      </section>

      {/* Row 2: Operational 2-Column Workspace */}
      <div className="dash-main-grid">
        {/* Left White Panel: Ili-Balkhash Hydropower Table + Spatial Coverage Footer */}
        <section className="dash-panel dash-panel--hydro" aria-labelledby="dash-hydro-heading">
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
                    {topPlants.map((plant) => (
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
                          {formatNumber(plant.annual_sustainable_energy_gwh, lang, 1)}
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
                    ))}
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

        {/* Right Column: Two Clean Stacked White Panels */}
        <div className="dash-right-stack">
          {/* Top Card: ML Weather Risk Signals */}
          <section className="dash-panel" aria-labelledby="dash-weather-heading">
            <div className="dash-panel__head">
              <div>
                <h2 id="dash-weather-heading">{copy.weatherPanelTitle}</h2>
                {!weatherLoading && (stationsWithAlerts != null || latestAlertDate) && (
                  <p className="dash-panel__sub">
                    {stationsWithAlerts != null &&
                      `${formatNumber(stationsWithAlerts, lang)} ${pluralize(
                        stationsWithAlerts,
                        lang === "en"
                          ? ["station with active signals", "stations with active signals"]
                          : lang === "kk"
                            ? ["белсенді сигналы бар станция"]
                            : [
                                "станция с активными сигналами",
                                "станции с активными сигналами",
                                "станций с активными сигналами",
                              ],
                        lang,
                      )}`}
                    {stationsWithAlerts != null && latestAlertDate ? " · " : ""}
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

          {/* Bottom Card: Recent Analytical Reports */}
          <section className="dash-panel" aria-labelledby="dash-reports-heading">
            <div className="dash-panel__head">
              <h2 id="dash-reports-heading">{copy.reportsPanelTitle}</h2>
              <Link to="/reports" className="dash-panel__link">
                {copy.reportsPanelLink}
              </Link>
            </div>

            <div className="dash-panel__body">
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
          </section>
        </div>
      </div>
    </div>
  );
}
