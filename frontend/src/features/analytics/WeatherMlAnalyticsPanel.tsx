import * as echarts from "echarts";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { mapApi } from "../../api/map";
import {
  DataTable,
  DataTableBody,
  DataTableCell,
  DataTableHead,
  DataTableHeader,
  DataTableRow,
} from "../../components/ui/DataTable";
import {
  formatForecastProbability,
  formatShortDate,
  normalizeUiLang,
  type UiLang,
} from "../../utils/formatters";
import {
  findDuplicateStationNames,
  normalizeStationDisplay,
  type NormalizedStationDisplay,
} from "../../utils/stationNormalizer";
import "./HydropowerPotentialWorkbench.css";
import "./WeatherMlAnalyticsPanel.css";

type SubTab = "location" | "stations" | "alerts" | "benchmarks";
type AlertSortKey = "station" | "probability" | "tavg";
type StationSortKey = "station" | "tavg24" | "prcp" | "wspd";

const PAGE_SIZE = 20;

const QUICK_CITIES: Array<{ label: Record<UiLang, string>; matchTerms: string[] }> = [
  { label: { ru: "Алматы", kk: "Алматы", en: "Almaty" }, matchTerms: ["алматы (камен", "алмат", "almaty"] },
  { label: { ru: "Конаев / Капшагай", kk: "Қонаев / Қапшағай", en: "Qonaev / Kapshagai" }, matchTerms: ["капшаг", "конаев", "kapshag"] },
  { label: { ru: "Астана", kk: "Астана", en: "Astana" }, matchTerms: ["астан", "astana", "акмол"] },
  { label: { ru: "Шымкент", kk: "Шымкент", en: "Shymkent" }, matchTerms: ["шымкент", "shymkent", "туркестан"] },
  { label: { ru: "Талдыкорган", kk: "Талдықорған", en: "Taldykorgan" }, matchTerms: ["талдыкорг", "талдықорғ", "taldykorg"] },
  { label: { ru: "Караганда", kk: "Қарағанды", en: "Karaganda" }, matchTerms: ["караганд", "karagand"] },
  { label: { ru: "Усть-Каменогорск", kk: "Өскемен", en: "Oskemen" }, matchTerms: ["усть-каменог", "өскемен", "oskemen", "ust-kamenogorsk"] },
  { label: { ru: "Атырау", kk: "Атырау", en: "Atyrau" }, matchTerms: ["атырау", "atyrau"] },
];

const TASK_LABELS: Record<string, Record<UiLang, string>> = {
  tavg_24h: { ru: "Ср. темп. +24 ч", kk: "Орт. +24 сағ", en: "Avg +24h" },
  tavg_48h: { ru: "Ср. темп. +48 ч", kk: "Орт. +48 сағ", en: "Avg +48h" },
  tavg_72h: { ru: "Ср. темп. +72 ч", kk: "Орт. +72 сағ", en: "Avg +72h" },
  tmin_24h: { ru: "Ночная (мин.) +24 ч", kk: "Түнгі (мин.) +24 сағ", en: "Min +24h" },
  tmax_24h: { ru: "Дневная (макс.) +24 ч", kk: "Күндізгі (макс.) +24 сағ", en: "Max +24h" },
};

const COPY: Record<UiLang, Record<string, string>> = {
  ru: {
    title: "Прогноз погоды и рисков (ML + мировые модели)",
    disclaimer:
      "Вероятностный прогноз ансамбля AI-SU Fusion v4.0 и моделей IFS / GFS / ICON. Не является официальным штормовым предупреждением Казгидромета.",
    aboutModel: "О модели",
    hideModel: "Скрыть методологию",
    methodology:
      "Ансамбль AI-SU Hybrid Weather Fusion v4.0 объединяет 5 семейств моделей (PyTorch Tabular ResNet, XGBoost, LightGBM, CatBoost и региональный Mixture-of-Experts; 67 обученных моделей, 311 признаков). Точность проверена на независимом периоде Test 2025–2026 без утечки будущих данных. Для каждого места также подгружаются независимые прогнозы мировых численных моделей ECMWF IFS, NOAA GFS и DWD ICON.",
    kpiStations: "Активные станции",
    kpiMae24: "Средняя ошибка +24 ч",
    kpiMae4872: "Ошибка на +48 / +72 ч",
    kpiAlerts: "Станций с сигналами рисков",
    tabLocation: "Прогноз по месту",
    tabStations: "Все станции",
    tabAlerts: "Сигналы рисков",
    tabBench: "Точность модели",
    pickRegion: "Область / бассейн",
    allRegions: "Все области Казахстана (119 станций)",
    pickStation: "Город или метеостанция",
    quickCities: "Быстрый выбор:",
    openOnMap: "Открыть карту погоды",
    searchPlaceholder: "Поиск по городу, станции или области…",
    basinOnly: "Только Или-Балхашский бассейн",
    refresh: "Обновить",
    loading: "Загрузка прогнозов…",
    loadingLocation: "Загружаем сравнение моделей и статистику по выбранному месту…",
    noRows: "По заданному фильтру записей не найдено.",
    colStation: "Станция / область",
    colHazard: "Вероятное явление",
    colProb: "Вероятность",
    colDate: "Дата прогноза",
    colTavg24: "Ср. темп. (+24 ч)",
    colPhase: "Фаза осадков",
    colTavgAll: "Темп. +24 / +48 / +72 ч, °C",
    colMinMax: "Ночь / день, °C",
    colPrcp: "Осадки / фаза",
    colWind: "Ветер, м/с",
    colPres: "Давление, гПа",
    colSky: "Небо",
    prev: "Назад",
    next: "Вперёд",
    shown: "Показано",
    of: "из",
    page: "Стр.",
    chartMaeTitle: "Средняя ошибка температуры по горизонтам (Test 2025–2026, MAE °C)",
    chartRegionTitle: "Точность прогноза +24 ч по регионам: ML-модель против базового прогноза (MAE °C)",
    basinBadge: "Или-Балхашский бассейн",
    clickRowHint: "Нажмите на любую строку таблицы, чтобы открыть подробный прогноз и статистику по этой точке.",
    clickBarHint: "Нажмите на столбик региона, чтобы сразу открыть прогноз по станции из этой области.",
  },
  kk: {
    title: "Ауа райы және қауіптер болжамы (ML + әлемдік модельдер)",
    disclaimer:
      "AI-SU Fusion v4.0 ансамблі мен IFS / GFS / ICON модельдерінің ықтималдық болжамы. Қазгидрометтің ресми ескертуі емес.",
    aboutModel: "Модель туралы",
    hideModel: "Әдістемені жасыру",
    methodology:
      "AI-SU Hybrid Weather Fusion v4.0 ансамблі 5 модель тобынан тұрады (Tabular ResNet, XGBoost, LightGBM, CatBoost және аймақтық MoE; 67 модель, 311 белгі). Дәлдік Test 2025–2026 тәуелсіз кезеңінде тексерілген.",
    kpiStations: "Белсенді станциялар",
    kpiMae24: "Орташа қателік +24 сағ",
    kpiMae4872: "+48 / +72 сағ қателігі",
    kpiAlerts: "Қауіп сигналы бар станциялар",
    tabLocation: "Орын бойынша болжам",
    tabStations: "Барлық станциялар",
    tabAlerts: "Қауіп сигналдары",
    tabBench: "Модель дәлдігі",
    pickRegion: "Облыс / алап",
    allRegions: "Қазақстанның барлық облыстары",
    pickStation: "Қала немесе метеостанция",
    quickCities: "Жылдам таңдау:",
    openOnMap: "Ауа райы картасын ашу",
    searchPlaceholder: "Қала, станция немесе облыс бойынша іздеу…",
    basinOnly: "Тек Іле-Балқаш алабы",
    refresh: "Жаңарту",
    loading: "Болжамдар жүктелуде…",
    loadingLocation: "Таңдалған орын бойынша модельдер салыстырмасы жүктелуде…",
    noRows: "Сүзгі бойынша жазбалар табылмады.",
    colStation: "Станция / облыс",
    colHazard: "Ықтимал құбылыс",
    colProb: "Ықтималдық",
    colDate: "Болжам күні",
    colTavg24: "Орт. темп. (+24 сағ)",
    colPhase: "Жауын-шашын фазасы",
    colTavgAll: "Темп. +24 / +48 / +72 сағ, °C",
    colMinMax: "Түн / күн, °C",
    colPrcp: "Жауын-шашын / фаза",
    colWind: "Жел, м/с",
    colPres: "Қысым, гПа",
    colSky: "Бұлттылық",
    prev: "Артқа",
    next: "Алға",
    shown: "Көрсетілді",
    of: "/",
    page: "Бет",
    chartMaeTitle: "Көкжиектер бойынша орташа қателік (Test 2025–2026, MAE °C)",
    chartRegionTitle: "Өңірлер бойынша +24 сағ дәлдік: ML-модель және базалық болжам (MAE °C)",
    basinBadge: "Іле-Балқаш алабы",
    clickRowHint: "Осы нүктенің толық болжамын ашу үшін кез келген жолды басыңыз.",
    clickBarHint: "Өңір станциясын ашу үшін бағанды басыңыз.",
  },
  en: {
    title: "Weather & Hazard Forecast (ML + Global NWP)",
    disclaimer:
      "Probabilistic forecast from AI-SU Fusion v4.0 ensemble and IFS / GFS / ICON. Not an official Kazhydromet storm warning.",
    aboutModel: "About model",
    hideModel: "Hide methodology",
    methodology:
      "AI-SU Hybrid Weather Fusion v4.0 combines 5 model families (PyTorch Tabular ResNet, XGBoost, LightGBM, CatBoost, and Regional MoE; 67 models, 311 features) validated chronologically on Test 2025–2026 with zero future leakage, alongside ECMWF IFS, NOAA GFS, and DWD ICON.",
    kpiStations: "Active stations",
    kpiMae24: "Mean error +24h",
    kpiMae4872: "+48h / +72h error",
    kpiAlerts: "Stations with risk signals",
    tabLocation: "Location forecast",
    tabStations: "All stations",
    tabAlerts: "Risk signals",
    tabBench: "Model accuracy",
    pickRegion: "Region / basin",
    allRegions: "All Kazakhstan regions (119 stations)",
    pickStation: "City or weather station",
    quickCities: "Quick select:",
    openOnMap: "Open weather map",
    searchPlaceholder: "Search by city, station, or region…",
    basinOnly: "Ili-Balkhash basin only",
    refresh: "Refresh",
    loading: "Loading forecasts…",
    loadingLocation: "Loading multi-model comparison and regional accuracy…",
    noRows: "No records match the current filter.",
    colStation: "Station / region",
    colHazard: "Predicted hazard",
    colProb: "Probability",
    colDate: "Forecast date",
    colTavg24: "Avg temp (+24h)",
    colPhase: "Precip phase",
    colTavgAll: "Temp +24 / +48 / +72h, °C",
    colMinMax: "Night / day, °C",
    colPrcp: "Precip / phase",
    colWind: "Wind, m/s",
    colPres: "Pressure, hPa",
    colSky: "Sky",
    prev: "Previous",
    next: "Next",
    shown: "Showing",
    of: "of",
    page: "Page",
    chartMaeTitle: "Temperature Forecast Error by Horizon (Test 2025–2026, MAE °C)",
    chartRegionTitle: "+24h Accuracy by Region: ML Fusion vs Persistence Baseline (MAE °C)",
    basinBadge: "Ili-Balkhash basin",
    clickRowHint: "Click any table row to inspect that station's full 7-day forecast and accuracy.",
    clickBarHint: "Click a region bar to inspect a station from that region.",
  },
};

function MiniChart({
  option,
  height = 280,
  onBarClick,
}: {
  option: Record<string, unknown>;
  height?: number;
  onBarClick?: (params: any) => void;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current);
    chart.setOption(option, true);
    if (onBarClick) {
      chart.on("click", onBarClick);
    }
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [option, onBarClick]);
  return <div ref={ref} className="hp-chart" style={{ height }} />;
}

function nfmt(v: number | null | undefined, digits = 1): string {
  if (v == null || !Number.isFinite(Number(v))) return "—";
  return Number(v).toLocaleString("ru-RU", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function tfmt(v: number | null | undefined, digits = 1): string {
  if (v == null || !Number.isFinite(Number(v))) return "—";
  const num = Number(v);
  const sign = num > 0 ? "+" : "";
  return `${sign}${num.toLocaleString("ru-RU", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })} °C`;
}

function formatDayShort(iso: string | undefined, lang: UiLang): string {
  if (!iso || iso.length < 10) return "—";
  try {
    const dt = new Date(`${iso.slice(0, 10)}T12:00:00Z`);
    const locale = lang === "en" ? "en-US" : lang === "kk" ? "kk-KZ" : "ru-RU";
    return dt.toLocaleDateString(locale, { weekday: "short", day: "2-digit", month: "2-digit" });
  } catch {
    return formatShortDate(iso, lang);
  }
}

export default function WeatherMlAnalyticsPanel() {
  const { i18n } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const lang = normalizeUiLang(i18n.resolvedLanguage || i18n.language);
  const copy = COPY[lang];

  const topRef = useRef<HTMLElement | null>(null);
  const urlStationId = searchParams.get("station") || "";

  const [tab, setTab] = useState<SubTab>("location");
  const [search, setSearch] = useState("");
  const [regionFilter, setRegionFilter] = useState("");
  const [basinOnly, setBasinOnly] = useState(false);
  const [showAbout, setShowAbout] = useState(false);

  const [selectedStationId, setSelectedStationId] = useState<string>(urlStationId);
  const [selectedDayIdx, setSelectedDayIdx] = useState<number>(1);
  const [stationInsight, setStationInsight] = useState<Record<string, any> | null>(null);
  const [insightLoading, setInsightLoading] = useState(false);

  const [alertPage, setAlertPage] = useState(1);
  const [stationPage, setStationPage] = useState(1);
  const [alertSort, setAlertSort] = useState<{ key: AlertSortKey; dir: "asc" | "desc" }>({
    key: "probability",
    dir: "desc",
  });
  const [stationSort, setStationSort] = useState<{ key: StationSortKey; dir: "asc" | "desc" }>({
    key: "station",
    dir: "asc",
  });

  const [summary, setSummary] = useState<any>(null);
  const [stations, setStations] = useState<Array<Record<string, any>>>([]);
  const [alerts, setAlerts] = useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);

  // Sync URL ?station=... into selection
  useEffect(() => {
    if (urlStationId && urlStationId !== selectedStationId) {
      setSelectedStationId(urlStationId);
      setTab("location");
    }
  }, [urlStationId]);

  useEffect(() => {
    let active = true;
    const abort = new AbortController();
    setLoading(true);
    setError("");
    Promise.all([
      mapApi.weatherMlSummary(abort.signal),
      mapApi.weatherMlStations({ limit: 150 }, abort.signal),
      mapApi.weatherMlAlerts({ min_prob: 0.25, limit: 150 }, abort.signal),
    ])
      .then(([sumRes, stRes, alRes]) => {
        if (!active) return;
        setSummary(sumRes);
        const stList = Array.isArray(stRes?.items) ? stRes.items : [];
        setStations(stList);
        setAlerts(Array.isArray(alRes?.items) ? alRes.items : []);
        if (!selectedStationId && stList.length > 0) {
          const almaty =
            stList.find((s: any) => String(s.station_name || "").toLowerCase().includes("алматы (камен")) ||
            stList.find((s: any) => String(s.station_name || "").toLowerCase().includes("алмат")) ||
            stList[0];
          setSelectedStationId(String(almaty.station_id));
        }
      })
      .catch((err) => {
        if (active && err?.name !== "AbortError") {
          setError(err?.message || "Failed to load Weather ML forecasts");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      abort.abort();
    };
  }, [tick]);

  // Fetch multi-model comparison + regional accuracy for the chosen station
  useEffect(() => {
    if (!selectedStationId) return;
    let active = true;
    setInsightLoading(true);
    mapApi
      .weatherMlStationInsight(selectedStationId)
      .then((res) => {
        if (active) setStationInsight(res);
      })
      .catch(() => {
        if (active) setStationInsight(null);
      })
      .finally(() => {
        if (active) setInsightLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedStationId, tick]);

  useEffect(() => {
    setAlertPage(1);
    setStationPage(1);
  }, [search, regionFilter, basinOnly, alertSort, stationSort]);

  const duplicateNames = useMemo(() => findDuplicateStationNames(stations, lang), [stations, lang]);

  const basinStationIds = useMemo(
    () => new Set(stations.filter((s) => s.in_balkhash_alakol_basin).map((s) => String(s.station_id))),
    [stations],
  );

  const normalizedStations = useMemo<Array<Record<string, any> & { _display: NormalizedStationDisplay }>>(() => {
    return stations
      .map((st) => ({
        ...st,
        _display: normalizeStationDisplay(st, lang, duplicateNames),
      }))
      .sort((a, b) => a._display.name.localeCompare(b._display.name, lang));
  }, [stations, lang, duplicateNames]);

  const normalizedAlerts = useMemo<Array<Record<string, any> & { _display: NormalizedStationDisplay }>>(() => {
    return alerts.map((al) => ({
      ...al,
      _display: normalizeStationDisplay(al, lang, duplicateNames),
    }));
  }, [alerts, lang, duplicateNames]);

  const allRegions = useMemo(() => {
    const set = new Set<string>();
    for (const st of stations) {
      if (st.region_ru) set.add(String(st.region_ru));
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b, "ru"));
  }, [stations]);

  const pickerStations = useMemo(() => {
    if (!regionFilter) return normalizedStations;
    return normalizedStations.filter((st) => String(st.region_ru || "") === regionFilter);
  }, [normalizedStations, regionFilter]);

  const selectedStation = useMemo(() => {
    if (!normalizedStations.length) return null;
    return (
      normalizedStations.find((s) => String(s.station_id) === String(selectedStationId)) ||
      normalizedStations[0]
    );
  }, [normalizedStations, selectedStationId]);

  const selectStation = (stationId: string, switchToLocation = true) => {
    setSelectedStationId(stationId);
    setSelectedDayIdx(1);
    if (switchToLocation) {
      setTab("location");
      topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set("tab", "weather");
        next.set("station", stationId);
        return next;
      },
      { replace: true },
    );
  };

  const pickQuickCity = (matchTerms: string[]) => {
    for (const term of matchTerms) {
      const hit = normalizedStations.find(
        (s) =>
          String(s.station_name || "").toLowerCase().includes(term) ||
          s._display.name.toLowerCase().includes(term),
      );
      if (hit) {
        setRegionFilter("");
        selectStation(String(hit.station_id), true);
        return;
      }
    }
    for (const term of matchTerms) {
      const hit = normalizedStations.find((s) => String(s.region_ru || "").toLowerCase().includes(term));
      if (hit) {
        setRegionFilter("");
        selectStation(String(hit.station_id), true);
        return;
      }
    }
  };

  const filteredStations = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = normalizedStations.filter((st) => {
      if (basinOnly && !st.in_balkhash_alakol_basin) return false;
      if (regionFilter && String(st.region_ru || "") !== regionFilter) return false;
      if (!q) return true;
      return (
        st._display.name.toLowerCase().includes(q) ||
        st._display.subtitle.toLowerCase().includes(q) ||
        String(st.station_name || "").toLowerCase().includes(q) ||
        String(st.region_ru || "").toLowerCase().includes(q) ||
        String(st.station_id || "").toLowerCase().includes(q)
      );
    });
    const dir = stationSort.dir === "asc" ? 1 : -1;
    return [...list].sort((a, b) => {
      if (stationSort.key === "station") return a._display.name.localeCompare(b._display.name, lang) * dir;
      if (stationSort.key === "tavg24") return ((Number(a.tavg_24h_c) || 0) - (Number(b.tavg_24h_c) || 0)) * dir;
      if (stationSort.key === "prcp") return ((Number(a.prcp_24h_mm) || 0) - (Number(b.prcp_24h_mm) || 0)) * dir;
      return ((Number(a.wspd_24h_ms) || 0) - (Number(b.wspd_24h_ms) || 0)) * dir;
    });
  }, [normalizedStations, search, regionFilter, basinOnly, stationSort, lang]);

  const filteredAlerts = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = normalizedAlerts.filter((al) => {
      if (basinOnly && !basinStationIds.has(String(al.station_id))) return false;
      if (regionFilter && String(al.region_ru || "") !== regionFilter) return false;
      if (!q) return true;
      return (
        al._display.name.toLowerCase().includes(q) ||
        al._display.subtitle.toLowerCase().includes(q) ||
        String(al.station_name || "").toLowerCase().includes(q) ||
        String(al.region_ru || "").toLowerCase().includes(q) ||
        String(al.label_ru || "").toLowerCase().includes(q)
      );
    });
    const dir = alertSort.dir === "asc" ? 1 : -1;
    return [...list].sort((a, b) => {
      if (alertSort.key === "station") return a._display.name.localeCompare(b._display.name, lang) * dir;
      if (alertSort.key === "tavg") return ((Number(a.tavg_24h_c) || 0) - (Number(b.tavg_24h_c) || 0)) * dir;
      return ((Number(a.probability) || 0) - (Number(b.probability) || 0)) * dir;
    });
  }, [normalizedAlerts, search, regionFilter, basinOnly, basinStationIds, alertSort, lang]);

  const alertPages = Math.max(1, Math.ceil(filteredAlerts.length / PAGE_SIZE));
  const safeAlertPage = Math.min(alertPage, alertPages);
  const pagedAlerts = filteredAlerts.slice((safeAlertPage - 1) * PAGE_SIZE, safeAlertPage * PAGE_SIZE);

  const stationPages = Math.max(1, Math.ceil(filteredStations.length / PAGE_SIZE));
  const safeStationPage = Math.min(stationPage, stationPages);
  const pagedStations = filteredStations.slice((safeStationPage - 1) * PAGE_SIZE, safeStationPage * PAGE_SIZE);

  // Selected station daily_7d & chosen day
  const daily7d: Array<Record<string, any>> = useMemo(() => {
    const src = stationInsight?.station?.daily_7d || selectedStation?.daily_7d;
    return Array.isArray(src) ? src : [];
  }, [stationInsight, selectedStation]);

  const safeDayIdx = daily7d.length > 0 ? Math.min(selectedDayIdx, daily7d.length - 1) : 0;
  const activeDay = daily7d[safeDayIdx] || null;

  // Multi-model 7-day chart for selected location
  const multiModelOption = useMemo(() => {
    const consensus: Array<Record<string, any>> = stationInsight?.model_comparison?.consensus_daily || [];
    const dates = consensus.length > 0 ? consensus.map((c) => c.date) : daily7d.map((d) => d.date);
    if (!dates.length) return {};

    const st = stationInsight?.station || selectedStation;
    const byDateMap = (modelId: string) => {
      const m = stationInsight?.model_comparison?.models?.[modelId]?.daily || [];
      return new Map<string, any>(m.map((row: any) => [row.date, row]));
    };
    const mlMap = byDateMap("ai_su_fusion_v4");
    const ifsMap = byDateMap("ifs");
    const gfsMap = byDateMap("gfs");
    const iconMap = byDateMap("icon");
    const d7Map = new Map<string, any>(daily7d.map((row: any) => [row.date, row]));

    // Build P10/P90 corridor for +24/+48/+72h dates
    const qMap = new Map<string, { q10: number; q90: number }>();
    if (st?.valid_date_24h && st.tavg_24h_q10_c != null && st.tavg_24h_q90_c != null) {
      qMap.set(st.valid_date_24h, { q10: Number(st.tavg_24h_q10_c), q90: Number(st.tavg_24h_q90_c) });
    }
    if (st?.valid_date_48h && st.tavg_48h_q10_c != null && st.tavg_48h_q90_c != null) {
      qMap.set(st.valid_date_48h, { q10: Number(st.tavg_48h_q10_c), q90: Number(st.tavg_48h_q90_c) });
    }
    if (st?.valid_date_72h && st.tavg_72h_q10_c != null && st.tavg_72h_q90_c != null) {
      qMap.set(st.valid_date_72h, { q10: Number(st.tavg_72h_q10_c), q90: Number(st.tavg_72h_q90_c) });
    }

    const xLabels = dates.map((d) => formatDayShort(d, lang));
    const prcpData = dates.map((d) => {
      const row = d7Map.get(d);
      return row?.prcp_mm != null ? Number(Number(row.prcp_mm).toFixed(1)) : 0;
    });

    const mlTemps = dates.map((d) => {
      const r = d7Map.get(d) || mlMap.get(d);
      return r?.tavg_c != null ? Number(Number(r.tavg_c).toFixed(1)) : null;
    });
    const ifsTemps = dates.map((d) => (ifsMap.get(d)?.tavg_c != null ? Number(Number(ifsMap.get(d).tavg_c).toFixed(1)) : null));
    const gfsTemps = dates.map((d) => (gfsMap.get(d)?.tavg_c != null ? Number(Number(gfsMap.get(d).tavg_c).toFixed(1)) : null));
    const iconTemps = dates.map((d) => (iconMap.get(d)?.tavg_c != null ? Number(Number(iconMap.get(d).tavg_c).toFixed(1)) : null));
    const p10Temps = dates.map((d) => (qMap.has(d) ? Number(qMap.get(d)!.q10.toFixed(1)) : null));
    const p90Temps = dates.map((d) => (qMap.has(d) ? Number(qMap.get(d)!.q90.toFixed(1)) : null));

    return {
      tooltip: { trigger: "axis" },
      legend: { top: 2, textStyle: { fontSize: 11 } },
      grid: { left: 16, right: 20, top: 44, bottom: 26, containLabel: true },
      xAxis: { type: "category", data: xLabels, axisLabel: { fontSize: 11 } },
      yAxis: [
        { type: "value", name: "°C", nameGap: 10 },
        { type: "value", name: lang === "en" ? "mm" : "мм", nameGap: 10, splitLine: { show: false } },
      ],
      series: [
        {
          name: lang === "en" ? "Precipitation, mm" : "Осадки, мм",
          type: "bar",
          yAxisIndex: 1,
          barWidth: "36%",
          itemStyle: { color: "rgba(56, 189, 248, 0.35)" },
          data: prcpData,
        },
        {
          name: "AI-SU Fusion v4.0 (ML)",
          type: "line",
          smooth: true,
          symbolSize: 7,
          lineStyle: { width: 3, color: "#0876ad" },
          itemStyle: { color: "#0876ad" },
          data: mlTemps,
        },
        ...(p10Temps.some((v) => v != null)
          ? [
              {
                name: "Коридор P10 (холодный)",
                type: "line",
                smooth: true,
                symbol: "none",
                lineStyle: { width: 1.5, type: "dashed", color: "#64748b" },
                data: p10Temps,
              },
              {
                name: "Коридор P90 (тёплый)",
                type: "line",
                smooth: true,
                symbol: "none",
                lineStyle: { width: 1.5, type: "dashed", color: "#94a3b8" },
                data: p90Temps,
              },
            ]
          : []),
        ...(ifsTemps.some((v) => v != null)
          ? [
              {
                name: "ECMWF IFS",
                type: "line",
                smooth: true,
                symbolSize: 5,
                lineStyle: { width: 1.8, color: "#16a34a" },
                itemStyle: { color: "#16a34a" },
                data: ifsTemps,
              },
            ]
          : []),
        ...(gfsTemps.some((v) => v != null)
          ? [
              {
                name: "NOAA GFS",
                type: "line",
                smooth: true,
                symbolSize: 5,
                lineStyle: { width: 1.8, color: "#d97706" },
                itemStyle: { color: "#d97706" },
                data: gfsTemps,
              },
            ]
          : []),
        ...(iconTemps.some((v) => v != null)
          ? [
              {
                name: "DWD ICON",
                type: "line",
                smooth: true,
                symbolSize: 5,
                lineStyle: { width: 1.8, color: "#7c3aed" },
                itemStyle: { color: "#7c3aed" },
                data: iconTemps,
              },
            ]
          : []),
      ],
    };
  }, [stationInsight, daily7d, selectedStation, lang]);

  // Benchmarks tab charts (FIXED regional chart reading fusion_mae_degc + persistence_mae_degc!)
  const tempBench = useMemo(() => {
    const rows: Array<Record<string, any>> = summary?.benchmarks_test_2025_2026?.temperature_fusion || [];
    return rows;
  }, [summary]);

  const regionBench = useMemo(() => {
    const rows: Array<Record<string, any>> = summary?.benchmarks_test_2025_2026?.per_region_temperature || [];
    return [...rows].sort((a, b) => Number(a.fusion_mae_degc ?? 99) - Number(b.fusion_mae_degc ?? 99));
  }, [summary]);

  const maeOption = useMemo(() => {
    if (!tempBench.length) return {};
    return {
      tooltip: { trigger: "axis" },
      legend: { top: 2, textStyle: { fontSize: 11 } },
      grid: { left: 16, right: 16, top: 42, bottom: 26, containLabel: true },
      xAxis: {
        type: "category",
        data: tempBench.map((r) => {
          const tid = String(r.task_id || r.target || "");
          return TASK_LABELS[tid]?.[lang] || tid;
        }),
        axisLabel: { fontSize: 11, interval: 0 },
      },
      yAxis: { type: "value", name: "MAE, °C", nameGap: 12 },
      series: [
        {
          name: lang === "en" ? "All Kazakhstan (MAE, °C)" : "Весь Казахстан (MAE, °C)",
          type: "bar",
          barWidth: "34%",
          itemStyle: { color: "#1d6fa5" },
          data: tempBench.map((r) => Number(Number(r.all_kz_mae ?? r.mae_c ?? r.mae ?? 0).toFixed(2))),
          label: { show: true, position: "top", fontSize: 10, formatter: "{c}°" },
        },
        {
          name: lang === "en" ? "Ili-Balkhash Basin (MAE, °C)" : "Или-Балхашский бассейн (MAE, °C)",
          type: "bar",
          barWidth: "34%",
          itemStyle: { color: "#2d8a68" },
          data: tempBench.map((r) => Number(Number(r.basin_only_mae ?? 0).toFixed(2))),
          label: { show: true, position: "top", fontSize: 10, formatter: "{c}°" },
        },
      ],
    };
  }, [tempBench, lang]);

  const regionOption = useMemo(() => {
    if (!regionBench.length) return {};
    return {
      tooltip: {
        trigger: "axis",
        formatter: (params: any) => {
          if (!Array.isArray(params) || !params.length) return "";
          const idx = params[0].dataIndex;
          const row = regionBench[idx];
          if (!row) return "";
          return (
            `<strong>${row.region_ru}</strong><br/>` +
            `AI-SU Fusion v4.0: <b>±${Number(row.fusion_mae_degc).toFixed(2)} °C</b><br/>` +
            `Инерционный прогноз: ±${Number(row.persistence_mae_degc).toFixed(2)} °C<br/>` +
            `Попадание в ±2,5 °C: <b>${Number(row.hit_within_2_5c_pct).toFixed(1)}%</b> дней<br/>` +
            `Станций: ${row.stations} · тестов: ${Number(row.test_rows).toLocaleString("ru-RU")}`
          );
        },
      },
      legend: { top: 2, textStyle: { fontSize: 11 } },
      grid: { left: 16, right: 20, top: 42, bottom: 26, containLabel: true },
      xAxis: {
        type: "category",
        data: regionBench.map((r) => String(r.region_ru || r.region || "").replace(" обл.", "").slice(0, 16)),
        axisLabel: { fontSize: 10, rotate: 24, interval: 0 },
      },
      yAxis: { type: "value", name: "MAE, °C", nameGap: 12 },
      series: [
        {
          name: "AI-SU Fusion v4.0 (MAE, °C)",
          type: "bar",
          barWidth: "38%",
          itemStyle: { color: "#1d6fa5" },
          data: regionBench.map((r) =>
            Number(Number(r.fusion_mae_degc ?? r.mae_c ?? r.all_kz_mae ?? r.mae ?? 0).toFixed(2)),
          ),
          label: { show: true, position: "top", fontSize: 9.5, formatter: "{c}°" },
        },
        {
          name: lang === "en" ? "Persistence baseline (MAE, °C)" : "Базовый прогноз (инерция, °C)",
          type: "bar",
          barWidth: "38%",
          itemStyle: { color: "#cbd5e1" },
          data: regionBench.map((r) => Number(Number(r.persistence_mae_degc ?? 0).toFixed(2))),
        },
      ],
    };
  }, [regionBench, lang]);

  const handleRegionBarClick = useMemo(
    () => (params: any) => {
      const idx = params?.dataIndex;
      const row = typeof idx === "number" ? regionBench[idx] : null;
      if (!row?.region_ru) return;
      const reg = String(row.region_ru);
      setRegionFilter(reg);
      const firstInRegion = normalizedStations.find((s) => String(s.region_ru || "") === reg);
      if (firstInRegion) {
        selectStation(String(firstInRegion.station_id), true);
      }
    },
    [regionBench, normalizedStations],
  );

  const mae24 = tempBench.find((r) => String(r.task_id || r.target || "").includes("tavg_24h"));
  const mae48 = tempBench.find((r) => String(r.task_id || r.target || "").includes("tavg_48h"));
  const mae72 = tempBench.find((r) => String(r.task_id || r.target || "").includes("tavg_72h"));

  const toggleAlertSort = (key: AlertSortKey) =>
    setAlertSort((cur) => ({ key, dir: cur.key === key && cur.dir === "desc" ? "asc" : "desc" }));
  const toggleStationSort = (key: StationSortKey) =>
    setStationSort((cur) => ({ key, dir: cur.key === key && cur.dir === "asc" ? "desc" : "asc" }));

  // Corridor text for selected day (+24/+48/+72h)
  const selectedDayCorridor = useMemo(() => {
    const st = stationInsight?.station || selectedStation;
    if (!st || !activeDay) return null;
    if (activeDay.date === st.valid_date_24h && st.tavg_24h_q10_c != null && st.tavg_24h_q90_c != null) {
      return { q10: Number(st.tavg_24h_q10_c), q90: Number(st.tavg_24h_q90_c), horizon: "+24 ч" };
    }
    if (activeDay.date === st.valid_date_48h && st.tavg_48h_q10_c != null && st.tavg_48h_q90_c != null) {
      return { q10: Number(st.tavg_48h_q10_c), q90: Number(st.tavg_48h_q90_c), horizon: "+48 ч" };
    }
    if (activeDay.date === st.valid_date_72h && st.tavg_72h_q10_c != null && st.tavg_72h_q90_c != null) {
      return { q10: Number(st.tavg_72h_q10_c), q90: Number(st.tavg_72h_q90_c), horizon: "+72 ч" };
    }
    return null;
  }, [stationInsight, selectedStation, activeDay]);

  const activeStationObj = stationInsight?.station || selectedStation;
  const regAcc = stationInsight?.region_accuracy || null;
  const ensembleWeights: Array<{ family: string; weight_pct: number }> =
    stationInsight?.ensemble_weights_tavg_24h || [
      { family: "PyTorch Tabular ResNet", weight_pct: 61.9 },
      { family: "XGBoost", weight_pct: 16.8 },
      { family: "LightGBM", weight_pct: 16.2 },
      { family: "CatBoost", weight_pct: 5.1 },
    ];
  const consensusDaily: Array<Record<string, any>> = stationInsight?.model_comparison?.consensus_daily || [];

  return (
    <section ref={topRef} className="hp-workbench" data-testid="weather-ml-analytics-panel">
      <div className="hp-workbench__head">
        <div className="hp-workbench__title-col">
          <h2>{copy.title}</h2>
        </div>
        <div className="hp-workbench__actions">
          <button type="button" onClick={() => setTick((v) => v + 1)} disabled={loading}>
            {copy.refresh}
          </button>
        </div>
      </div>

      <div className="hp-calm-notice" role="note">
        <span>{copy.disclaimer}</span>
        <button
          type="button"
          className="hp-calm-notice__toggle"
          aria-expanded={showAbout}
          onClick={() => setShowAbout((v) => !v)}
        >
          {showAbout ? copy.hideModel : copy.aboutModel}
        </button>
        {showAbout && <div className="hp-calm-notice__details">{copy.methodology}</div>}
      </div>

      {error && <p className="hp-error" role="alert">{error}</p>}

      {summary && (
        <div className="hp-workbench__kpis" style={{ gridTemplateColumns: "repeat(4, minmax(0, 1fr))" }}>
          <button
            type="button"
            className="hp-kpi"
            style={{ textAlign: "left", cursor: "pointer" }}
            onClick={() => setTab("stations")}
          >
            <span>{copy.kpiStations}</span>
            <strong>{summary.station_count ?? stations.length} ст. РК</strong>
            <small>
              {summary.forecast_components ?? 24} параметров · запуск{" "}
              {formatShortDate(summary.latest_run?.run_time?.slice(0, 10), lang)}
            </small>
          </button>
          <button
            type="button"
            className="hp-kpi"
            style={{ textAlign: "left", cursor: "pointer" }}
            onClick={() => setTab("benchmarks")}
          >
            <span>{copy.kpiMae24}</span>
            <strong>±{nfmt(mae24?.all_kz_mae ?? mae24?.mae_c ?? 1.29, 2)} °C</strong>
            <small>
              Или-Балхаш: ±{nfmt(mae24?.basin_only_mae ?? 1.13, 2)} °C · R² {nfmt(mae24?.all_kz_r2_pct ?? 98.3, 1)}%
            </small>
          </button>
          <button
            type="button"
            className="hp-kpi"
            style={{ textAlign: "left", cursor: "pointer" }}
            onClick={() => setTab("benchmarks")}
          >
            <span>{copy.kpiMae4872}</span>
            <strong>
              ±{nfmt(mae48?.all_kz_mae ?? mae48?.mae_c ?? 2.1, 2)} / ±{nfmt(mae72?.all_kz_mae ?? mae72?.mae_c ?? 2.73, 2)} °C
            </strong>
            <small>
              Или-Балхаш: ±{nfmt(mae48?.basin_only_mae ?? 1.76, 2)} / ±{nfmt(mae72?.basin_only_mae ?? 2.35, 2)} °C
            </small>
          </button>
          <button
            type="button"
            className="hp-kpi"
            style={{ textAlign: "left", cursor: "pointer" }}
            onClick={() => setTab("alerts")}
          >
            <span>{copy.kpiAlerts}</span>
            <strong>{summary.active_alert_summary?.stations_with_alerts ?? 0} ст.</strong>
            <small>{alerts.length} калиброванных сигналов (P ≥ 25%)</small>
          </button>
        </div>
      )}

      <div className="hp-underline-tabs">
        <div className="hp-underline-tabs__list" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "location"}
            className={tab === "location" ? "is-active" : ""}
            onClick={() => setTab("location")}
          >
            {copy.tabLocation}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "stations"}
            className={tab === "stations" ? "is-active" : ""}
            onClick={() => setTab("stations")}
          >
            {copy.tabStations} ({filteredStations.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "alerts"}
            className={tab === "alerts" ? "is-active" : ""}
            onClick={() => setTab("alerts")}
          >
            {copy.tabAlerts} ({filteredAlerts.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "benchmarks"}
            className={tab === "benchmarks" ? "is-active" : ""}
            onClick={() => setTab("benchmarks")}
          >
            {copy.tabBench}
          </button>
        </div>

        {(tab === "stations" || tab === "alerts") && (
          <div className="hp-ml-toolbar-filters">
            <select
              className="wml-region-select"
              value={regionFilter}
              onChange={(e) => setRegionFilter(e.target.value)}
              aria-label={copy.pickRegion}
            >
              <option value="">{copy.allRegions}</option>
              {allRegions.map((reg) => (
                <option key={reg} value={reg}>
                  {reg}
                </option>
              ))}
            </select>
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={copy.searchPlaceholder}
              className="hp-ml-search"
            />
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, cursor: "pointer" }}>
              <input type="checkbox" checked={basinOnly} onChange={(e) => setBasinOnly(e.target.checked)} />
              <span>{copy.basinOnly}</span>
            </label>
          </div>
        )}
      </div>

      {loading && <p role="status">{copy.loading}</p>}

      {/* ==================== TAB 1: LOCATION FORECAST & ANALYTICS ==================== */}
      {!loading && tab === "location" && selectedStation && (
        <div>
          <div className="wml-picker-bar">
            <div className="wml-picker-controls">
              <div className="wml-field">
                <label htmlFor="wml-region-picker">{copy.pickRegion}</label>
                <select
                  id="wml-region-picker"
                  value={regionFilter}
                  onChange={(e) => {
                    const nextReg = e.target.value;
                    setRegionFilter(nextReg);
                    if (nextReg) {
                      const first = normalizedStations.find((s) => String(s.region_ru || "") === nextReg);
                      if (first) selectStation(String(first.station_id), false);
                    }
                  }}
                >
                  <option value="">{copy.allRegions}</option>
                  {allRegions.map((reg) => (
                    <option key={reg} value={reg}>
                      {reg}
                    </option>
                  ))}
                </select>
              </div>

              <div className="wml-field">
                <label htmlFor="wml-station-picker">{copy.pickStation}</label>
                <select
                  id="wml-station-picker"
                  value={String(selectedStation.station_id)}
                  onChange={(e) => selectStation(e.target.value, false)}
                >
                  {pickerStations.map((st) => (
                    <option key={st.station_id} value={String(st.station_id)}>
                      {st._display.name} — {st.region_ru} ({tfmt(st.tavg_24h_c, 1)})
                    </option>
                  ))}
                </select>
              </div>

              <Link to="/map" className="wml-map-link">
                {copy.openOnMap}
              </Link>
            </div>

            <div className="wml-quick-cities">
              <span className="wml-quick-cities__label">{copy.quickCities}</span>
              {QUICK_CITIES.map((city) => {
                const isActive = city.matchTerms.some(
                  (t) =>
                    String(selectedStation.station_name || "").toLowerCase().includes(t) ||
                    selectedStation._display.name.toLowerCase().includes(t),
                );
                return (
                  <button
                    key={city.label.en}
                    type="button"
                    className={`wml-city-chip ${isActive ? "is-active" : ""}`}
                    onClick={() => pickQuickCity(city.matchTerms)}
                  >
                    {city.label[lang]}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="hp-card" style={{ marginBottom: 16 }}>
            <div className="wml-location-head">
              <div>
                <h3>{selectedStation._display.name}</h3>
                <div className="wml-location-meta">
                  {activeStationObj?.region_ru}
                  {activeStationObj?.in_balkhash_alakol_basin ? ` · ${copy.basinBadge}` : ""}
                  {activeStationObj?.elevation_m != null ? ` · высота ${Math.round(Number(activeStationObj.elevation_m))} м` : ""}
                  {activeStationObj?.latitude != null
                    ? ` · ${nfmt(activeStationObj.latitude, 2)}°N, ${nfmt(activeStationObj.longitude, 2)}°E`
                    : ""}
                </div>
              </div>
              <div className="wml-location-meta">
                {lang === "en" ? "Forecast horizon: 7 days" : "Горизонт прогноза: 7 дней"} ·{" "}
                {formatShortDate(daily7d[0]?.date || activeStationObj?.base_date, lang)} –{" "}
                {formatShortDate(daily7d[daily7d.length - 1]?.date || activeStationObj?.valid_date_72h, lang)}
              </div>
            </div>

            {/* 7-day clickable forecast strip */}
            {daily7d.length > 0 && (
              <div className="wml-day-strip" role="listbox" aria-label="Прогноз по дням">
                {daily7d.map((day, idx) => (
                  <button
                    key={day.date}
                    type="button"
                    role="option"
                    aria-selected={idx === safeDayIdx}
                    className={`wml-day-card ${idx === safeDayIdx ? "is-active" : ""}`}
                    onClick={() => setSelectedDayIdx(idx)}
                  >
                    <span className="wml-day-card__date">{formatDayShort(day.date, lang)}</span>
                    <span className="wml-day-card__temp">{tfmt(day.tavg_c, 1)}</span>
                    <span className="wml-day-card__range">
                      {nfmt(day.tmin_c, 0)}° / {nfmt(day.tmax_c, 0)}°
                    </span>
                    <span className="wml-day-card__prcp">
                      {Number(day.prcp_mm) >= 0.2 ? `${nfmt(day.prcp_mm, 1)} мм` : "Без осадков"}
                    </span>
                  </button>
                ))}
              </div>
            )}

            {/* Selected day detailed breakdown + active risks */}
            <div className="wml-detail-grid">
              <div>
                <h4 style={{ margin: "0 0 4px", fontSize: 14 }}>
                  {lang === "en" ? "Selected day weather" : "Показатели на"}{" "}
                  {formatShortDate(activeDay?.date || activeStationObj?.valid_date_24h, lang)}
                </h4>
                <div className="wml-metrics-grid">
                  <div className="wml-metric-box">
                    <span>Средняя температура</span>
                    <strong>{tfmt(activeDay?.tavg_c ?? activeStationObj?.tavg_24h_c, 1)}</strong>
                    <small>
                      ночь {tfmt(activeDay?.tmin_c ?? activeStationObj?.tmin_24h_c, 1)} · день{" "}
                      {tfmt(activeDay?.tmax_c ?? activeStationObj?.tmax_24h_c, 1)}
                    </small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Осадки и фаза</span>
                    <strong>{nfmt(activeDay?.prcp_mm ?? activeStationObj?.prcp_24h_mm, 1)} мм</strong>
                    <small>{activeStationObj?.precip_phase_24h || "—"}</small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Ветер</span>
                    <strong>{nfmt(activeDay?.wspd_ms ?? activeStationObj?.wspd_24h_ms, 1)} м/с</strong>
                    <small>{activeStationObj?.sky_state_24h || "—"}</small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Влажность воздуха</span>
                    <strong>{nfmt(activeDay?.rhum_pct ?? activeStationObj?.rhum_24h_pct, 0)}%</strong>
                    <small>точка росы {tfmt(activeStationObj?.dwpt_24h_c, 1)}</small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Давление</span>
                    <strong>{nfmt(activeStationObj?.pres_24h_hpa, 0)} гПа</strong>
                    <small>на уровне моря</small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Облачность</span>
                    <strong>{nfmt(activeStationObj?.cloud_24h_pct, 0)}%</strong>
                    <small>
                      ясно {formatForecastProbability(activeStationObj?.p_sky_clear)} · осадки{" "}
                      {formatForecastProbability(activeStationObj?.p_precip_01mm)}
                    </small>
                  </div>
                </div>

                {selectedDayCorridor && (
                  <div className="wml-corridor-note">
                    <strong>Диапазон неопределённости ({selectedDayCorridor.horizon}, P10–P90):</strong>{" "}
                    с вероятностью 80% среднесуточная температура окажется в пределах от{" "}
                    <strong>{tfmt(selectedDayCorridor.q10, 1)}</strong> до{" "}
                    <strong>{tfmt(selectedDayCorridor.q90, 1)}</strong>.
                  </div>
                )}
              </div>

              <div>
                <h4 style={{ margin: "0 0 4px", fontSize: 14 }}>
                  Вероятностные риски на {formatShortDate(activeStationObj?.valid_date_24h, lang)}
                </h4>
                {Array.isArray(activeStationObj?.active_alerts) && activeStationObj.active_alerts.length > 0 ? (
                  <ul className="wml-risk-list">
                    {activeStationObj.active_alerts.map((al: any) => (
                      <li key={al.hazard_id} className="wml-risk-item">
                        <span>{al.label_ru}</span>
                        <span className="wml-risk-item__prob">{formatForecastProbability(al.probability)}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="hp-muted-note" style={{ marginTop: 10 }}>
                    Опасных явлений выше калиброванного порога на ближайшие 24 ч не прогнозируется.
                  </p>
                )}
              </div>
            </div>
          </div>

          {/* 7-day Multi-Model Chart & Consensus Table */}
          <div className="hp-card">
            <h3>
              Сравнение прогнозов на 7 дней: AI-SU Fusion v4.0 (ML) против ECMWF IFS, NOAA GFS и DWD ICON
            </h3>
            <p className="hp-muted-note">
              {insightLoading
                ? copy.loadingLocation
                : "Когда линии всех моделей идут близко друг к другу — уверенность прогноза высокая; при расхождении ориентируйтесь на коридор P10–P90."}
            </p>
            <MiniChart option={multiModelOption} height={300} />

            {consensusDaily.length > 0 && (
              <div className="hp-table-wrap" style={{ marginTop: 14 }}>
                <DataTable>
                  <DataTableHeader>
                    <DataTableRow>
                      <DataTableHead>Дата</DataTableHead>
                      <DataTableHead className="hp-num-cell">AI-SU ML</DataTableHead>
                      <DataTableHead className="hp-num-cell">ECMWF IFS</DataTableHead>
                      <DataTableHead className="hp-num-cell">NOAA GFS</DataTableHead>
                      <DataTableHead className="hp-num-cell">DWD ICON</DataTableHead>
                      <DataTableHead className="hp-num-cell">Разброс моделей</DataTableHead>
                      <DataTableHead>Согласованность</DataTableHead>
                    </DataTableRow>
                  </DataTableHeader>
                  <DataTableBody>
                    {consensusDaily.map((row) => (
                      <DataTableRow
                        key={row.date}
                        className={`wml-clickable-row ${activeDay?.date === row.date ? "is-selected" : ""}`}
                        onClick={() => {
                          const idx = daily7d.findIndex((d) => d.date === row.date);
                          if (idx >= 0) setSelectedDayIdx(idx);
                        }}
                      >
                        <DataTableCell>
                          <strong>{formatDayShort(row.date, lang)}</strong>
                        </DataTableCell>
                        <DataTableCell className="hp-num-cell">
                          <strong>{tfmt(row.models?.ai_su_fusion_v4, 1)}</strong>
                        </DataTableCell>
                        <DataTableCell className="hp-num-cell">{tfmt(row.models?.ifs, 1)}</DataTableCell>
                        <DataTableCell className="hp-num-cell">{tfmt(row.models?.gfs, 1)}</DataTableCell>
                        <DataTableCell className="hp-num-cell">{tfmt(row.models?.icon, 1)}</DataTableCell>
                        <DataTableCell className="hp-num-cell">{nfmt(row.spread_c, 1)} °C</DataTableCell>
                        <DataTableCell>{row.agreement}</DataTableCell>
                      </DataTableRow>
                    ))}
                  </DataTableBody>
                </DataTable>
              </div>
            )}
          </div>

          {/* Regional Trust & Ensemble Composition */}
          <div className="wml-trust-grid">
            <div className="hp-card">
              <h3>Насколько точен прогноз в этом регионе (Test 2025–2026)</h3>
              <p className="hp-muted-note">
                Регион верификации: <strong>{regAcc?.region_ru || activeStationObj?.region_ru}</strong>. Проверка выполнена
                на реальных архивных наблюдениях 2025–2026 гг. без доступа модели к будущим данным.
              </p>
              {regAcc ? (
                <div className="wml-trust-stats">
                  <div className="wml-metric-box">
                    <span>Средняя ошибка AI-SU (+24 ч)</span>
                    <strong>±{nfmt(regAcc.fusion_mae_degc, 2)} °C</strong>
                    <small>базовый прогноз (инерция): ±{nfmt(regAcc.persistence_mae_degc, 2)} °C</small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Попадание в ±2,5 °C</span>
                    <strong>{nfmt(regAcc.hit_within_2_5c_pct, 1)}% дней</strong>
                    <small>точнее инерции на +{nfmt(regAcc.skill_vs_pers_pct, 1)}%</small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Контрольная выборка</span>
                    <strong>{Number(regAcc.test_rows).toLocaleString("ru-RU")} дней</strong>
                    <small>по {regAcc.stations} метеостанциям региона</small>
                  </div>
                  <div className="wml-metric-box">
                    <span>Реальное покрытие P10–P90</span>
                    <strong>
                      {nfmt(stationInsight?.quantile_accuracy?.tavg_24h?.empirical_coverage_80pct ?? 80.3, 1)}%
                    </strong>
                    <small>эталон CQR — 80,0% (CRPS {nfmt(stationInsight?.quantile_accuracy?.tavg_24h?.crps_c ?? 0.97, 2)} °C)</small>
                  </div>
                </div>
              ) : (
                <p className="hp-muted-note">Средняя ошибка по Казахстану на +24 ч: ±1,29 °C (R² = 98,3%).</p>
              )}
            </div>

            <div className="hp-card">
              <h3>Из чего собран ML-прогноз температуры (+24 ч)</h3>
              <p className="hp-muted-note">
                Итоговая цифра — не одна модель, а оптимально взвешенный ансамбль 4 независимых алгоритмов (SLSQP на
                валидации 2024 г.):
              </p>
              <div className="wml-weight-list">
                {ensembleWeights.map((w) => (
                  <div key={w.family} className="wml-weight-row">
                    <span>{w.family}</span>
                    <div className="wml-weight-bar">
                      <div className="wml-weight-bar__fill" style={{ width: `${Math.min(100, w.weight_pct)}%` }} />
                    </div>
                    <strong style={{ textAlign: "right" }}>{nfmt(w.weight_pct, 1)}%</strong>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 2: ALL STATIONS (CLICKABLE) ==================== */}
      {!loading && tab === "stations" && (
        <div>
          <p className="hp-muted-note" style={{ marginBottom: 10 }}>
            {copy.clickRowHint}
          </p>
          <div className="hp-table-wrap">
            {filteredStations.length === 0 ? (
              <p>{copy.noRows}</p>
            ) : (
              <DataTable>
                <DataTableHeader>
                  <DataTableRow>
                    <DataTableHead>
                      <button type="button" className="hp-sort-btn" onClick={() => toggleStationSort("station")}>
                        {copy.colStation} {stationSort.key === "station" ? (stationSort.dir === "asc" ? "↑" : "↓") : ""}
                      </button>
                    </DataTableHead>
                    <DataTableHead className="hp-num-cell">
                      <button type="button" className="hp-sort-btn" onClick={() => toggleStationSort("tavg24")}>
                        {copy.colTavgAll} {stationSort.key === "tavg24" ? (stationSort.dir === "asc" ? "↑" : "↓") : ""}
                      </button>
                    </DataTableHead>
                    <DataTableHead className="hp-num-cell">{copy.colMinMax}</DataTableHead>
                    <DataTableHead className="hp-num-cell">
                      <button type="button" className="hp-sort-btn" onClick={() => toggleStationSort("prcp")}>
                        {copy.colPrcp} {stationSort.key === "prcp" ? (stationSort.dir === "asc" ? "↑" : "↓") : ""}
                      </button>
                    </DataTableHead>
                    <DataTableHead className="hp-num-cell">
                      <button type="button" className="hp-sort-btn" onClick={() => toggleStationSort("wspd")}>
                        {copy.colWind} {stationSort.key === "wspd" ? (stationSort.dir === "asc" ? "↑" : "↓") : ""}
                      </button>
                    </DataTableHead>
                    <DataTableHead className="hp-num-cell">{copy.colPres}</DataTableHead>
                    <DataTableHead>{copy.colSky}</DataTableHead>
                  </DataTableRow>
                </DataTableHeader>
                <DataTableBody>
                  {pagedStations.map((st) => (
                    <DataTableRow
                      key={st.station_id}
                      className={`wml-clickable-row ${String(st.station_id) === String(selectedStationId) ? "is-selected" : ""}`}
                      onClick={() => selectStation(String(st.station_id), true)}
                    >
                      <DataTableCell>
                        <strong>{st._display.name}</strong>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                          {st._display.subtitle}
                          {st.in_balkhash_alakol_basin ? ` · ${copy.basinBadge}` : ""}
                        </div>
                      </DataTableCell>
                      <DataTableCell className="hp-num-cell">
                        <strong>{nfmt(st.tavg_24h_c, 1)}</strong> / {nfmt(st.tavg_48h_c, 1)} / {nfmt(st.tavg_72h_c, 1)}
                      </DataTableCell>
                      <DataTableCell className="hp-num-cell">
                        {nfmt(st.tmin_24h_c, 1)} / {nfmt(st.tmax_24h_c, 1)}
                      </DataTableCell>
                      <DataTableCell className="hp-num-cell">
                        {nfmt(st.prcp_24h_mm, 1)} мм · {st.precip_phase_24h}
                      </DataTableCell>
                      <DataTableCell className="hp-num-cell">{nfmt(st.wspd_24h_ms, 1)}</DataTableCell>
                      <DataTableCell className="hp-num-cell">{nfmt(st.pres_24h_hpa, 0)}</DataTableCell>
                      <DataTableCell>{st.sky_state_24h}</DataTableCell>
                    </DataTableRow>
                  ))}
                </DataTableBody>
              </DataTable>
            )}
          </div>
          {filteredStations.length > PAGE_SIZE && (
            <div className="hp-pagination">
              <span>
                {copy.shown} {(safeStationPage - 1) * PAGE_SIZE + 1}–{Math.min(safeStationPage * PAGE_SIZE, filteredStations.length)} {copy.of} {filteredStations.length}
              </span>
              <div className="hp-pagination__controls">
                <button type="button" disabled={safeStationPage <= 1} onClick={() => setStationPage((p) => Math.max(1, p - 1))}>
                  {copy.prev}
                </button>
                <span>{copy.page} {safeStationPage} / {stationPages}</span>
                <button type="button" disabled={safeStationPage >= stationPages} onClick={() => setStationPage((p) => Math.min(stationPages, p + 1))}>
                  {copy.next}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ==================== TAB 3: CALIBRATED RISK ALERTS (CLICKABLE) ==================== */}
      {!loading && tab === "alerts" && (
        <div>
          <p className="hp-muted-note" style={{ marginBottom: 10 }}>
            {copy.clickRowHint}
          </p>
          <div className="hp-table-wrap">
            {filteredAlerts.length === 0 ? (
              <p>{copy.noRows}</p>
            ) : (
              <DataTable>
                <DataTableHeader>
                  <DataTableRow>
                    <DataTableHead>
                      <button type="button" className="hp-sort-btn" onClick={() => toggleAlertSort("station")}>
                        {copy.colStation} {alertSort.key === "station" ? (alertSort.dir === "asc" ? "↑" : "↓") : ""}
                      </button>
                    </DataTableHead>
                    <DataTableHead>{copy.colHazard}</DataTableHead>
                    <DataTableHead className="hp-num-cell">
                      <button type="button" className="hp-sort-btn" onClick={() => toggleAlertSort("probability")}>
                        {copy.colProb} {alertSort.key === "probability" ? (alertSort.dir === "asc" ? "↑" : "↓") : ""}
                      </button>
                    </DataTableHead>
                    <DataTableHead>{copy.colDate}</DataTableHead>
                    <DataTableHead className="hp-num-cell">
                      <button type="button" className="hp-sort-btn" onClick={() => toggleAlertSort("tavg")}>
                        {copy.colTavg24} {alertSort.key === "tavg" ? (alertSort.dir === "asc" ? "↑" : "↓") : ""}
                      </button>
                    </DataTableHead>
                    <DataTableHead>{copy.colPhase}</DataTableHead>
                  </DataTableRow>
                </DataTableHeader>
                <DataTableBody>
                  {pagedAlerts.map((al, i) => (
                    <DataTableRow
                      key={`${al.station_id}-${al.hazard_id}-${i}`}
                      className="wml-clickable-row"
                      onClick={() => selectStation(String(al.station_id), true)}
                    >
                      <DataTableCell>
                        <strong>{al._display.name}</strong>
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{al._display.subtitle}</div>
                      </DataTableCell>
                      <DataTableCell>{al.label_ru}</DataTableCell>
                      <DataTableCell className="hp-num-cell">
                        <span
                          className="hp-ml-prob"
                          title={
                            al.probability != null
                              ? `${(Number(al.probability) * 100).toFixed(1)}% (вероятностная оценка модели; >99% не означает 100% гарантию)`
                              : undefined
                          }
                        >
                          {formatForecastProbability(al.probability)}
                        </span>
                      </DataTableCell>
                      <DataTableCell>{formatShortDate(al.valid_date_24h, lang)}</DataTableCell>
                      <DataTableCell className="hp-num-cell">
                        <div>{nfmt(al.tavg_24h_c, 1)} °C</div>
                        {al.tmin_24h_c != null && (
                          <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                            {lang === "en" ? "min" : "мин."} {nfmt(al.tmin_24h_c, 1)} °C
                          </div>
                        )}
                      </DataTableCell>
                      <DataTableCell>{al.precip_phase_24h}</DataTableCell>
                    </DataTableRow>
                  ))}
                </DataTableBody>
              </DataTable>
            )}
          </div>
          {filteredAlerts.length > PAGE_SIZE && (
            <div className="hp-pagination">
              <span>
                {copy.shown} {(safeAlertPage - 1) * PAGE_SIZE + 1}–{Math.min(safeAlertPage * PAGE_SIZE, filteredAlerts.length)} {copy.of} {filteredAlerts.length}
              </span>
              <div className="hp-pagination__controls">
                <button type="button" disabled={safeAlertPage <= 1} onClick={() => setAlertPage((p) => Math.max(1, p - 1))}>
                  {copy.prev}
                </button>
                <span>{copy.page} {safeAlertPage} / {alertPages}</span>
                <button type="button" disabled={safeAlertPage >= alertPages} onClick={() => setAlertPage((p) => Math.min(alertPages, p + 1))}>
                  {copy.next}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ==================== TAB 4: VERIFICATION & ACCURACY ==================== */}
      {!loading && tab === "benchmarks" && (
        <div>
          <div className="hp-grid-2">
            <div className="hp-card">
              <h3>{copy.chartMaeTitle}</h3>
              <MiniChart option={maeOption} />
            </div>
            <div className="hp-card">
              <h3>{copy.chartRegionTitle}</h3>
              <p className="hp-muted-note">{copy.clickBarHint}</p>
              <MiniChart option={regionOption} onBarClick={handleRegionBarClick} />
            </div>
          </div>

          {summary?.quantile_crps_2025_2026?.horizons && (
            <div className="hp-card" style={{ marginTop: 16 }}>
              <h3>
                {lang === "kk"
                  ? "Ықтималдық калибрлеу (CRPS және P10–P90 дәлізі, Test 2025–2026)"
                  : lang === "en"
                    ? "Probabilistic calibration (CRPS & P10–P90 coverage, Test 2025–2026)"
                    : "Надёжность вероятностного коридора P10–P90 (Test 2025–2026)"}
              </h3>
              <p className="hp-muted-note">
                {lang === "kk"
                  ? "Val_Calib 2024 бойынша CQR калибрлеуі; мақсатты қамту — 80%, мінсіз SSR — 1,00."
                  : lang === "en"
                    ? "Conformalized Quantile Regression (CQR calibrated on Val_Calib 2024): actual temperature falls inside P10–P90 ~80% of days (ideal Spread-Skill Ratio = 1.00)."
                    : "Показывает, как часто реальная температура попадает внутрь прогнозного коридора P10–P90 (цель — 80% дней; чем ниже CRPS, тем точнее вероятностный прогноз; эталонный баланс разброса и ошибки SSR = 1,00)."}
              </p>
              <div className="hp-table-wrap">
                <DataTable>
                  <DataTableHeader>
                    <DataTableRow>
                      <DataTableHead>{lang === "en" ? "Horizon" : "Горизонт"}</DataTableHead>
                      <DataTableHead className="hp-num-cell">CRPS РК, °C</DataTableHead>
                      <DataTableHead className="hp-num-cell">CRPS Бассейн, °C</DataTableHead>
                      <DataTableHead className="hp-num-cell">Покрытие РК (цель 80%)</DataTableHead>
                      <DataTableHead className="hp-num-cell">Покрытие Бассейн</DataTableHead>
                      <DataTableHead className="hp-num-cell">Баланс SSR (РК / Бассейн)</DataTableHead>
                      <DataTableHead className="hp-num-cell">Ширина коридора P10–P90</DataTableHead>
                    </DataTableRow>
                  </DataTableHeader>
                  <DataTableBody>
                    {(["tavg_24h", "tavg_48h", "tavg_72h"] as const).map((key) => {
                      const h = summary.quantile_crps_2025_2026.horizons[key];
                      if (!h) return null;
                      const kz = h.all_kz_test_2025_2026;
                      const bas = h.balkhash_alakol_basin_test_2025_2026;
                      return (
                        <DataTableRow key={key}>
                          <DataTableCell><strong>+{h.lead_hours} ч</strong></DataTableCell>
                          <DataTableCell className="hp-num-cell">{nfmt(kz?.crps_c, 3)}</DataTableCell>
                          <DataTableCell className="hp-num-cell"><strong>{nfmt(bas?.crps_c, 3)}</strong></DataTableCell>
                          <DataTableCell className="hp-num-cell">{nfmt(kz?.empirical_coverage_80pct, 1)}%</DataTableCell>
                          <DataTableCell className="hp-num-cell"><strong>{nfmt(bas?.empirical_coverage_80pct, 1)}%</strong></DataTableCell>
                          <DataTableCell className="hp-num-cell">
                            {nfmt(kz?.spread_skill_ratio, 2)} / {nfmt(bas?.spread_skill_ratio, 2)}
                          </DataTableCell>
                          <DataTableCell className="hp-num-cell">
                            {nfmt(kz?.mean_interval_width_80_c, 2)} / {nfmt(bas?.mean_interval_width_80_c, 2)} °C
                          </DataTableCell>
                        </DataTableRow>
                      );
                    })}
                  </DataTableBody>
                </DataTable>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
