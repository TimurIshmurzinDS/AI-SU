import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Brush, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { areaChartRows, areaMaskUrl, areaMonthCounts, areaMonthWindowLabel, areaNationalWarning, areaQualityLabel, areaRowKey, areaUnknownSupport, downloadArea, observationForMonth, observationTemporalLabel, surfaceAreaAttachments, type AreaAnalysis, type AreaObservation, type AreaSeries } from "./model";
import "./surface-area.css";

const API = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").replace(/\/+$/, "");
const COPY = {
  ru: { title: "Динамика водной поверхности", scope: "Только зона анализа — не площадь всего озера или реки",
    fullScope: "Полная запрошенная аналитическая зона; ограничения её границы показаны ниже", lower: "Нижняя граница", upper: "Верхняя граница", annual: "Годовые сводки",
    comparisonPolicy: "В сравнительную статистику входят полные календарные месяцы с достаточным валидным покрытием. Остальные оценки и их границы остаются на карте и в таблице.",
    provisionalArea: "Предварительная оценка при ограничениях", chartQualityHint: "Янтарные точки — ограниченное покрытие или неполный месяц: они не соединяются в линию изменения площади.",
    composites: "Месячные композиты", scenesLabel: "Сцен", observedLower: "Площадь открытой воды · нижняя оценка",
    estimateDifference: "Разница выбранных оценок", limitedDifference: "Сравниваются предварительные оценки с ограничениями; их разница не доказывает изменение полной площади воды.",
    gap: "Нет полного ряда за выбранный период. Пропуски не интерполируются; нужны исторические снимки.",
    unavailable: "Источник или однозначная привязка объекта недоступны.", series: "Сопоставимая серия", current: "Выбранный период", baseline: "Сравнить с периодом",
    none: "Без сравнения", months: "месяцев с данными", samples: "снимков", area: "Площадь воды", change: "Разница выбранных снимков",
    science: "Предварительный расчёт: независимая научная проверка не завершена.", quality: "Качество и источники", zone: "Зона анализа", method: "Метод",
    maskError: "Маска снимка недоступна; числовые данные сохранены.", zoneError: "Граница этой зоны недоступна; другая зона не подставлялась.",
    reference: "Контур объекта — только справочная геометрия, не историческое измерение.", coverage: "Валидное покрытие", scene: "Сцена", seasonal: "Одинаковые месяцы соседних лет",
    noSeasonal: "Нет сопоставимых месяцев соседних лет.", excluded: "Исключённые продукты", hints: "Нажмите точку графика или выберите снимок. Голубой — выбранная дата, оранжевый — дата сравнения. Нижний ползунок меняет видимый диапазон графика.",
    ready: "Месячное покрытие полное", partial: "Неполный ряд", nodata: "Нет сопоставимых измерений", processing: "Архив обрабатывается", integrity: "Публикация заблокирована: нарушена целостность файлов", progress: "Прогресс обработки", tasks: "тайлов готово", estimate: "Расчётный предел хранилища", km: "км²", snapshot: "Сохранённый результат анализа", source: "Источник" },
  kk: { title: "Су беті ауданының динамикасы", scope: "Тек талдау аймағы — бүкіл көлдің немесе өзеннің ауданы емес",
    fullScope: "Толық сұралған талдау аймағы; оның шекара шектеулері төменде көрсетілген", lower: "Төменгі шек", upper: "Жоғарғы шек", annual: "Жылдық қорытындылар",
    comparisonPolicy: "Салыстырмалы статистикаға жарамды қамтуы жеткілікті толық күнтізбелік айлар кіреді. Қалған бағалар мен олардың шектері картада және кестеде сақталады.",
    provisionalArea: "Шектеулері бар алдын ала баға", chartQualityHint: "Сары нүктелер — қамтуы шектеулі немесе толық емес айлар; олар аудан өзгерісінің сызығына қосылмайды.",
    composites: "Айлық композиттер", scenesLabel: "Көріністер", observedLower: "Ашық су ауданы · төменгі баға",
    estimateDifference: "Таңдалған бағалардың айырмасы", limitedDifference: "Шектеулері бар алдын ала бағалар салыстырылады; олардың айырмасы толық су ауданының өзгерісін дәлелдемейді.",
    gap: "Таңдалған кезеңнің толық қатары жоқ. Бос айлар толтырылмайды; тарихи суреттер қажет.",
    unavailable: "Дереккөз немесе нысанның нақты сәйкестігі қолжетімсіз.", series: "Салыстырмалы қатар", current: "Таңдалған кезең", baseline: "Кезеңмен салыстыру",
    none: "Салыстырусыз", months: "дерегі бар ай", samples: "сурет", area: "Су ауданы", change: "Таңдалған суреттер айырмасы",
    science: "Алдын ала есеп: тәуелсіз ғылыми тексеру аяқталмаған.", quality: "Сапа және дереккөздер", zone: "Талдау аймағы", method: "Әдіс",
    maskError: "Сурет маскасы қолжетімсіз; сандық деректер сақталған.", zoneError: "Бұл аймақтың шекарасы қолжетімсіз; басқа аймақ қолданылмады.",
    reference: "Нысан контуры — анықтамалық геометрия, тарихи өлшем емес.", coverage: "Жарамды қамту", scene: "Сурет", seasonal: "Көршілес жылдардың бірдей айлары",
    noSeasonal: "Көршілес жылдардың салыстырмалы айлары жоқ.", excluded: "Алып тасталған өнімдер", hints: "График нүктесін басыңыз немесе суретті таңдаңыз. Көгілдір — таңдалған күн, қызғылт сары — салыстыру күні. Төменгі жүгірткі график аралығын өзгертеді.",
    ready: "Айлық қамту толық", partial: "Толық емес қатар", nodata: "Салыстырмалы өлшемдер жоқ", processing: "Мұрағат өңделуде", integrity: "Жарияланым бұғатталды: файл тұтастығы бұзылған", progress: "Өңдеу барысы", tasks: "тайл дайын", estimate: "Сақтау орнының есептік шегі", km: "км²", snapshot: "Талдаудың сақталған нәтижесі", source: "Дереккөз" },
  en: { title: "Surface-water area dynamics", scope: "Analysis zone only — not the entire lake or river area",
    fullScope: "Full requested analytical AOI; its boundary limitations are shown below", lower: "Lower bound", upper: "Upper bound", annual: "Annual summaries",
    comparisonPolicy: "Comparative statistics use complete calendar months with sufficient valid coverage. Other estimates and their bounds remain available on the map and in the table.",
    provisionalArea: "Coverage-limited provisional estimate", chartQualityHint: "Amber points have limited coverage or an incomplete calendar window; they are not connected into an area-change trajectory.",
    composites: "Monthly composites", scenesLabel: "Scenes", observedLower: "Open-water area · lower estimate",
    estimateDifference: "Difference between selected estimates", limitedDifference: "These provisional estimates have limitations; their difference does not establish a change in the full water area.",
    gap: "The requested period is incomplete. Gaps are not interpolated; historical imagery is required.",
    unavailable: "The source or an unambiguous object identity is unavailable.", series: "Comparable series", current: "Selected period", baseline: "Compare with period",
    none: "No comparison", months: "months observed", samples: "scenes", area: "Water area", change: "Selected observation difference",
    science: "Preliminary computation: independent scientific validation is incomplete.", quality: "Quality and sources", zone: "Analysis zone", method: "Method",
    maskError: "Observation mask unavailable; numeric evidence is retained.", zoneError: "The matching AOI boundary is unavailable; no alternative AOI was substituted.",
    reference: "Object outline is reference geometry only, not a historical measurement.", coverage: "Valid coverage", scene: "Scene", seasonal: "Same months in consecutive years",
    noSeasonal: "No matched months in consecutive years.", excluded: "Excluded products", hints: "Click a chart point or select an observation. Cyan: selected date; orange: comparison date. Drag the lower handles to zoom the chart.",
    ready: "Monthly coverage complete", partial: "Incomplete series", nodata: "No comparable measurements", processing: "Archive processing in progress", integrity: "Publication blocked: file integrity failed", progress: "Processing progress", tasks: "tiles completed", estimate: "Estimated storage ceiling", km: "km²", snapshot: "Saved analysis snapshot", source: "Source" },
};
type Copy = typeof COPY.en;
const COMPLETE_MONTHS = {
  ru: "пространственно полных месяцев",
  kk: "кеңістіктік толық ай",
  en: "spatially complete months",
};
const MONTH_COUNT_COPY = {
  ru: { rows: "Месячных строк", observed: "Месяцев с оценкой", full: "Полных календарных месяцев с оценкой",
    comparable: "Допущено в сравнительную статистику", unknown: "не определено",
    caution: "Наличие строки или оценки не означает полное наблюдение водной поверхности." },
  kk: { rows: "Айлық жолдар", observed: "Бағасы бар айлар", full: "Бағасы бар толық күнтізбелік айлар",
    comparable: "Салыстырмалы статистикаға енгізілген", unknown: "анықталмаған",
    caution: "Жолдың немесе бағаның болуы су бетінің толық бақыланғанын білдірмейді." },
  en: { rows: "Monthly rows", observed: "Months with an estimate", full: "Full calendar months with an estimate",
    comparable: "Eligible for comparative statistics", unknown: "not determined",
    caution: "A row or estimate does not establish complete observation of the water surface." },
};
const TREND_COPY = {
  ru: { title: "Сезонно скорректированный тренд", slope: "Наклон", ci: "95% доверительный интервал",
    fit: "Качество модели", kendall: "Ранговая проверка", robustness: "Устойчивость",
    areaBounds: "Диапазон наклона по границам классификации",
    unavailable: "Недостаточно месяцев для статистической диагностики", observed: "наблюдается",
    required: "требуется", caution: "Пропуски не заполнены. 95% ДИ OLS не учитывает временную автокорреляцию; статистический вывод предварительный и не устанавливает причины изменения.",
    perYear: "год", increasing: "Рост устойчив к границам площади", decreasing: "Снижение устойчиво к границам площади",
    uncertain: "Направление неустойчиво к границам площади", noChange: "Статистически значимое монотонное изменение не установлено" },
  kk: { title: "Маусымдық түзетілген тренд", slope: "Көлбеу", ci: "95% сенімділік аралығы",
    fit: "Модель сапасы", kendall: "Рангтік тексеру", robustness: "Тұрақтылық",
    areaBounds: "Жіктеу шекаралары бойынша көлбеу диапазоны",
    unavailable: "Статистикалық диагностика үшін айлар жеткіліксіз", observed: "бар",
    required: "қажет", caution: "Бос айлар толтырылмайды. OLS-тің 95% сенімділік аралығы уақыттық автокорреляцияны ескермейді; статистикалық қорытынды алдын ала және өзгеріс себебін анықтамайды.",
    perYear: "жыл", increasing: "Өсу аудан шектеріне төзімді", decreasing: "Кему аудан шектеріне төзімді",
    uncertain: "Бағыт аудан шектеріне төзімсіз", noChange: "Статистикалық мәнді монотонды өзгеріс анықталмады" },
  en: { title: "Seasonally adjusted trend", slope: "Slope", ci: "95% confidence interval",
    fit: "Model fit", kendall: "Rank check", robustness: "Robustness",
    areaBounds: "Slope range from classification bounds",
    unavailable: "Too few months for statistical diagnostics", observed: "observed",
    required: "required", caution: "Gaps are not filled. The OLS 95% interval does not account for temporal autocorrelation; statistical inference is provisional and does not establish causes.",
    perYear: "year", increasing: "Increase is robust to area bounds", decreasing: "Decrease is robust to area bounds",
    uncertain: "Direction is not robust to area bounds", noChange: "No statistically significant monotonic change established" },
};

const WORKBENCH_COPY = {
  ru: {
    title: "Таблица измерений", description: "Выберите строки для отдельной выгрузки или сравнения соответствующих масок на карте.",
    period: "Период", allYears: "Все годы", observedOnly: "Только месяцы с данными", selectVisible: "Выбрать видимые",
    clear: "Очистить", compare: "Показать выбранное на карте", export: "CSV выбранных", selected: "выбрано",
    month: "Месяц", estimate: "Оценка", interval: "Границы", coverage: "Покрытие", samples: "Снимки", quality: "Статус",
    dataWindow: "Окно данных", excludedFromStats: "не включён в сравнительную статистику",
    iceLimited: "ограничено льдом", cloudLimited: "ограничено облаками", sourceFailures: "ошибки чтения источника",
    completeState: "полный", partialState: "частичный", unavailableState: "недоступно", noScenes: "нет архивных сцен за месяц", partialCatalogue: "неполный каталог",
    missing: "нет данных", row: "Выбрать строку", mapHint: "Двойной щелчок по строке показывает этот месяц на карте. При сравнении берутся самая ранняя и самая поздняя выбранные даты.",
  },
  kk: {
    title: "Өлшемдер кестесі", description: "Жеке жүктеу немесе картадағы маскаларды салыстыру үшін жолдарды таңдаңыз.",
    period: "Кезең", allYears: "Барлық жыл", observedOnly: "Тек дерегі бар айлар", selectVisible: "Көрінетінін таңдау",
    clear: "Тазалау", compare: "Таңдалғанды картада көрсету", export: "Таңдалған CSV", selected: "таңдалды",
    month: "Ай", estimate: "Бағалау", interval: "Шектер", coverage: "Қамту", samples: "Суреттер", quality: "Күй",
    dataWindow: "Деректер аралығы", excludedFromStats: "салыстырмалы статистикаға кірмейді",
    iceLimited: "мұзбен шектелген", cloudLimited: "бұлтпен шектелген", sourceFailures: "дереккөзді оқу қатесі",
    completeState: "толық", partialState: "толық емес", unavailableState: "қолжетімсіз", noScenes: "айға архивтік сурет жоқ", partialCatalogue: "каталог толық емес",
    missing: "дерек жоқ", row: "Жолды таңдау", mapHint: "Жолды екі рет басу айды картада көрсетеді. Салыстыру үшін ең ерте және ең кеш таңдалған күндер алынады.",
  },
  en: {
    title: "Measurement table", description: "Select rows for a separate export or to compare their evidence masks on the map.",
    period: "Period", allYears: "All years", observedOnly: "Months with data only", selectVisible: "Select visible",
    clear: "Clear", compare: "Show selection on map", export: "Export selected CSV", selected: "selected",
    month: "Month", estimate: "Estimate", interval: "Bounds", coverage: "Coverage", samples: "Scenes", quality: "Status",
    dataWindow: "Data window", excludedFromStats: "excluded from comparative statistics",
    iceLimited: "ice-limited", cloudLimited: "cloud-limited", sourceFailures: "source read failures",
    completeState: "complete", partialState: "partial", unavailableState: "unavailable", noScenes: "no archive scenes for month", partialCatalogue: "partial catalogue",
    missing: "no data", row: "Select row", mapHint: "Double-click a row to show that month on the map. Comparison uses the earliest and latest selected dates.",
  },
};

const STATS_COPY = {
  ru: { title: "Наблюдаемая статистика", mean: "Среднее", median: "Медиана", range: "10–90 перцентиль", variability: "Разброс",
    coverage: "Среднее / минимальное покрытие", uncertainty: "Средняя / максимальная ширина границ", seasonal: "Диапазон сезонных медиан",
    gain: "Наибольший межгодовой прирост", loss: "Наибольшее межгодовое снижение", caution: "Только наблюдаемые месяцы; пропуски не заполнены. Статистика не устанавливает причины изменений." },
  kk: { title: "Бақыланған статистика", mean: "Орташа", median: "Медиана", range: "10–90 процентиль", variability: "Шашырау",
    coverage: "Орташа / ең төмен қамту", uncertainty: "Шектердің орташа / ең үлкен ені", seasonal: "Маусымдық медианалар ауқымы",
    gain: "Ең үлкен жылдық өсім", loss: "Ең үлкен жылдық төмендеу", caution: "Тек бақыланған айлар; бос орындар толтырылмаған. Статистика өзгерістің себебін анықтамайды." },
  en: { title: "Observed statistics", mean: "Mean", median: "Median", range: "10th–90th percentile", variability: "Dispersion",
    coverage: "Mean / minimum coverage", uncertainty: "Mean / maximum bounds width", seasonal: "Seasonal-median range",
    gain: "Largest year-on-year gain", loss: "Largest year-on-year loss", caution: "Observed months only; gaps are not filled. These statistics do not establish causes." },
};

const SUPPORT_COPY = {
  ru: { title: "Наблюдаемость и точность", caution: "Валидное покрытие AOI не является точностью классификации воды.",
    unknown: "Неизвестная площадь", relative: "относительно выделенной воды", unavailable: "Оценка неизвестной площади не опубликована",
    bounds: "Границы по неизвестным пикселям не учитывают ошибки классификации или границы AOI. Независимая точность не установлена.",
    cv: "CV — временная вариация, не процент ошибки. Он включает сезонность; сглаживание не подтверждает точность." },
  kk: { title: "Бақылану және дәлдік", caution: "AOI жарамды қамтуы су жіктеуінің дәлдігі емес.",
    unknown: "Белгісіз аудан", relative: "анықталған суға қатысты", unavailable: "Белгісіз аудан бағасы жарияланбаған",
    bounds: "Белгісіз пиксель шектері жіктеу немесе AOI шекарасының қателерін қамтымайды. Тәуелсіз дәлдік анықталмаған.",
    cv: "CV — уақыттық өзгергіштік, қате пайызы емес. Ол маусымдылықты қамтиды; тегістеу дәлдікті растамайды." },
  en: { title: "Observability and accuracy", caution: "Valid AOI coverage is not water-classification accuracy.",
    unknown: "Unknown area", relative: "relative to classified water", unavailable: "Unknown-area estimate is not published",
    bounds: "Unknown-pixel bounds do not include classification or AOI-boundary errors. Independent accuracy is not established.",
    cv: "CV is temporal variability, not an error percentage. It includes seasonality; smoothing does not establish accuracy." },
};

const SCOPE_LABELS = {
  ru: { BALKHASH_LAKE: "Озеро Балхаш", ILI_KAZAKHSTAN_RIVER: "Иле в пределах Казахстана", ILI_DELTA: "Дельта Иле" },
  kk: { BALKHASH_LAKE: "Балқаш көлі", ILI_KAZAKHSTAN_RIVER: "Қазақстан аумағындағы Іле", ILI_DELTA: "Іле атырауы" },
  en: { BALKHASH_LAKE: "Lake Balkhash", ILI_KAZAKHSTAN_RIVER: "Ili within Kazakhstan", ILI_DELTA: "Ili delta" },
} as const;

async function getJson(path: string, signal: AbortSignal) {
  const response = await fetch(API + path, { credentials: "include", signal });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function AreaMap({ analysis, series, current, baseline, tx }: {
  analysis: AreaAnalysis; series?: AreaSeries; current?: AreaObservation; baseline?: AreaObservation; tx: Copy;
}) {
  const element = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<L.Map | null>(null);
  const [zoneError, setZoneError] = useState(false);
  const [maskError, setMaskError] = useState(false);
  const [referenceOnly, setReferenceOnly] = useState(false);
  useEffect(() => {
    if (!element.current) return;
    const instance = L.map(element.current, {
      scrollWheelZoom: false, zoomAnimation: false, fadeAnimation: false,
    }).setView([45.5, 75], 6);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(instance);
    setMap(instance);
    const observer = new ResizeObserver(() => instance.invalidateSize());
    observer.observe(element.current);
    return () => { observer.disconnect(); instance.remove(); };
  }, []);
  useEffect(() => {
    if (!map || !analysis.entity_id) return;
    const controller = new AbortController();
    const layers = L.featureGroup().addTo(map);
    setZoneError(false);
    setReferenceOnly(false);
    const load = async () => {
      if (series) {
        try {
          const parameters = new URLSearchParams({ entity_id: analysis.entity_id!, spatial_id: series.aoi_spatial_id, checksum: series.aoi_checksum });
          const zone = await getJson(`/api/eo/surface-area-analysis/geometry?${parameters}`, controller.signal);
          if (controller.signal.aborted) return;
          const layer = L.geoJSON(zone.geometry, { style: { color: "#7b61d1", weight: 2, fillOpacity: .03, dashArray: "5 4" } });
          layers.addLayer(layer);
          if (layers.getBounds().isValid()) map.fitBounds(layers.getBounds(), { padding: [18, 18], maxZoom: 13 });
          return;
        } catch { if (!controller.signal.aborted) setZoneError(true); }
      }
      try {
        const geometry = await getJson(`/api/eo/geometry?${new URLSearchParams({ entity_iri: analysis.entity_iri ?? `https://aiforenergy.kz/id/entity/${analysis.entity_id}` })}`, controller.signal);
        if (controller.signal.aborted) return;
        layers.addLayer(L.geoJSON(geometry.geometry, { style: { color: "#607d8b", fillOpacity: 0, weight: 2, dashArray: "4 5" } }));
        setReferenceOnly(true);
        if (layers.getBounds().isValid()) map.fitBounds(layers.getBounds(), { padding: [18, 18], maxZoom: 13 });
      } catch { if (!controller.signal.aborted) setZoneError(true); }
    };
    void load();
    return () => { controller.abort(); layers.remove(); };
  }, [map, analysis.entity_id, analysis.entity_iri, series]);
  useEffect(() => {
    if (!map) return;
    const controller = new AbortController();
    const layers = L.featureGroup().addTo(map);
    setMaskError(false);
    const selected = [{ row: baseline, color: "#ec8b23" }, { row: current, color: "#00a6ce" }];
    void (async () => {
      for (const { row, color } of selected) {
        if (!row) continue;
        if (row.mask_tiles?.length) {
          const palette = color === "#ec8b23" ? "orange" : "cyan";
          for (const tile of row.mask_tiles) {
            const url = areaMaskUrl(tile, palette);
            if (!url) { setMaskError(true); continue; }
            const layer = L.imageOverlay(`${API}${url}`,
              tile.bounds as L.LatLngBoundsExpression, { opacity: .72, interactive: false });
            layer.on("error", () => { if (!controller.signal.aborted) setMaskError(true); });
            layers.addLayer(layer);
          }
          continue;
        }
        if (!row.artifact_id) { setMaskError(true); continue; }
        try {
          const geometry = await getJson(`/api/eo/artifacts/${encodeURIComponent(row.artifact_id)}`, controller.signal);
          if (controller.signal.aborted) return;
          const layer = L.geoJSON(geometry, { style: { color, fillColor: color, weight: 2, fillOpacity: .24 } });
          layer.bindTooltip(`${observationTemporalLabel(row)}: ${row.area_km2.toLocaleString()} ${tx.km}`);
          layers.addLayer(layer);
        } catch { if (!controller.signal.aborted) setMaskError(true); }
      }
      if (!controller.signal.aborted && layers.getBounds().isValid()) {
        map.fitBounds(layers.getBounds(), { padding: [18, 18], maxZoom: 13 });
      }
    })();
    return () => { controller.abort(); layers.remove(); };
  }, [map, current, baseline, tx]);
  return <div className="sa-map-wrap"><div className="sa-map" ref={element} aria-label={tx.title} />
    {zoneError && <p role="status">{tx.zoneError}</p>}{maskError && <p role="status">{tx.maskError}</p>}
    {referenceOnly && <p>{tx.reference}</p>}
  </div>;
}

function SourceLink({ value, label }: { value: unknown; label: string }) {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return null;
    return <a href={url.href} target="_blank" rel="noopener noreferrer">{label}</a>;
  } catch { return null; }
}

function Attachment({ analysis }: { analysis: AreaAnalysis }) {
  const { i18n } = useTranslation();
  const lang = i18n.language.startsWith("kk") ? "kk" : i18n.language.startsWith("en") ? "en" : "ru";
  const tx = COPY[lang];
  const trendTx = TREND_COPY[lang];
  const tableTx = WORKBENCH_COPY[lang];
  const statsTx = STATS_COPY[lang];
  const supportTx = SUPPORT_COPY[lang];
  const nationalWarning = areaNationalWarning(analysis.warnings, lang);
  const scopeLabels = SCOPE_LABELS[lang] as Record<string, string>;
  const [seriesIndex, setSeriesIndex] = useState(0);
  const [productId, setProductId] = useState("");
  const [baselineId, setBaselineId] = useState("");
  const [tableYear, setTableYear] = useState("ALL");
  const [observedOnly, setObservedOnly] = useState(false);
  const [selectedRows, setSelectedRows] = useState<Set<string>>(() => new Set());
  const series = analysis.series[seriesIndex];
  const current = series?.observations.find((row) => row.product_id === productId) ?? series?.observations.at(-1);
  const unknownSupport = areaUnknownSupport(current);
  const counts = series ? areaMonthCounts(series) : null;
  const countTx = MONTH_COUNT_COPY[lang];
  const baseline = series?.observations.find((row) => row.product_id === baselineId);
  const number = (value: number | null | undefined) => value == null ? "—" : new Intl.NumberFormat(lang, { maximumFractionDigits: 3 }).format(value);
  const gigabytes = (value: number) => new Intl.NumberFormat(lang, { maximumFractionDigits: 2 }).format(value / 1_000_000_000);
  const years = [...new Set((series?.monthly ?? []).map((row) => row.month.slice(0, 4)))];
  const visibleRows = (series?.monthly ?? []).filter((row) =>
    (tableYear === "ALL" || row.month.startsWith(tableYear)) && (!observedOnly || row.area_km2 != null));
  const selectedInSeries = series ? [...selectedRows].filter((key) => key.startsWith(`${series.series_id}\u0000`)) : [];
  const toggleRow = (key: string) => setSelectedRows((currentRows) => {
    const next = new Set(currentRows);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });
  const showSelectedOnMap = () => {
    if (!series) return;
    const observations = selectedInSeries
      .map((key) => observationForMonth(series, key.split("\u0000")[1]))
      .filter((row): row is AreaObservation => Boolean(row))
      .sort((a, b) => a.date.localeCompare(b.date));
    if (!observations.length) return;
    setProductId(observations.at(-1)!.product_id);
    setBaselineId(observations.length > 1 ? observations[0].product_id : "");
  };
  const incomplete = analysis.state !== "COMPLETE";
  const chartDot = (color: string) => (props: unknown) => {
    const { cx, cy, value, payload } = props as {
      cx?: number; cy?: number; value?: number | null; payload?: { month: string; area_km2: number | null };
    };
    if (cx == null || cy == null || value == null || payload?.area_km2 == null || !series) return <g />;
    const select = () => {
      const row = observationForMonth(series, payload.month);
      if (row) setProductId(row.product_id);
    };
    return <circle cx={cx} cy={cy} r={5} fill={color} stroke="#fff" strokeWidth={1} role="button" tabIndex={0}
      aria-label={`${payload.month}: ${number(payload.area_km2)} ${tx.km}`}
      onClick={event => { event.stopPropagation(); select(); }}
      onKeyDown={event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); select(); } }} />;
  };
  return <section className="sa-attachment" data-testid="surface-area-attachment">
    <header><div><small>{tx.snapshot}</small><h3>{tx.title} · {analysis.label}</h3><span>{analysis.start} — {analysis.end}</span></div>
      <div className="sa-download"><button type="button" onClick={() => downloadArea(analysis, "csv")}>CSV</button><button type="button" onClick={() => downloadArea(analysis, "json")}>JSON</button></div>
    </header>
    <p className="sa-scope">{series?.scope === "FULL_REQUESTED_AOI" ? tx.fullScope : tx.scope}</p>
    <span className={`sa-state ${incomplete ? "sa-state-partial" : ""}`}>{analysis.state === "COMPLETE" ? tx.ready : analysis.state === "PARTIAL" ? tx.partial : tx.nodata}</span>
    {incomplete && <p role="status" className="sa-warning">{analysis.state === "PROCESSING" ? tx.processing : analysis.state === "INTEGRITY_FAILED" ? tx.integrity : ["UNRESOLVED", "UNAVAILABLE"].includes(analysis.state) ? tx.unavailable : tx.gap}</p>}
    {nationalWarning && <p role="status" className="sa-warning">{nationalWarning}</p>}
    {analysis.warnings?.includes("SCIENTIFIC_VALIDATION_INCOMPLETE") && <p className="sa-warning">{tx.science}</p>}
    {!!analysis.jobs?.length && <section className="sa-jobs" aria-label={tx.progress}>
      <h4>{tx.progress}</h4>
      {analysis.jobs.map((job) => {
        const total = Math.max(0, job.total_tile_tasks);
        const complete = Math.max(0, Math.min(job.completed_tile_tasks, total));
        const percent = total ? complete / total * 100 : 0;
        return <div className="sa-job" key={job.job_id}>
          <div><b>{job.component_id ?? job.object_scope ?? job.job_id}</b><span>{job.state}</span></div>
          <progress max={total || 1} value={complete} />
          <small>{complete.toLocaleString(lang)} / {total.toLocaleString(lang)} {tx.tasks} · {percent.toLocaleString(lang, { maximumFractionDigits: 1 })}% · {tx.estimate}: {gigabytes(job.estimated_output_bytes)} GB</small>
          {job.completed_months != null && job.total_months != null && <small className="sa-month-progress">
            {job.completed_months.toLocaleString(lang)} / {job.total_months.toLocaleString(lang)} {COMPLETE_MONTHS[lang]}
          </small>}
        </div>;
      })}
    </section>}
    {series && <>
      <label>{tx.series}<select value={seriesIndex} onChange={(event) => { setSeriesIndex(Number(event.target.value)); setProductId(""); setBaselineId(""); setTableYear("ALL"); setSelectedRows(new Set()); }}>
        {analysis.series.map((item, index) => <option key={item.series_id} value={index}>{scopeLabels[item.object_scope ?? ""] ?? item.object_scope ?? item.aoi_spatial_id} · {item.method_version} · {item.scope === "FULL_REQUESTED_AOI" ? `${tx.composites}: ${item.summary.observation_count}` : `${item.summary.observation_count} ${tx.samples}`}</option>)}
      </select></label>
      <div className="sa-kpis"><div><b>{series.summary.observed_months}/{series.summary.expected_months}</b><small>{tx.months}</small></div>
        <div><b>{number(current?.area_km2)} {tx.km}</b><small>{series.scope === "FULL_REQUESTED_AOI" ? tx.observedLower : tx.area} · {current ? observationTemporalLabel(current) : "—"}</small></div>
        <div><b>{current && baseline ? `${number(current.area_km2 - baseline.area_km2)} ${tx.km}` : "—"}</b><small>{series.scope === "FULL_REQUESTED_AOI" ? tx.estimateDifference : tx.change}</small></div></div>
      {counts && <p className="sa-hint" data-testid="surface-area-month-counts">
        {countTx.rows}: {counts.monthlyRows} · {countTx.observed}: {counts.observedMonths} · {countTx.full}: {counts.fullCalendarMonths ?? countTx.unknown} · {countTx.comparable}: {counts.comparableMonths ?? countTx.unknown}.
        <br />{countTx.caution}
      </p>}
      {current && baseline && (current.comparative_eligible === false || baseline.comparative_eligible === false)
        && <p className="sa-warning">{tx.limitedDifference}</p>}
      <div className="sa-chart" data-testid="surface-area-chart"><ResponsiveContainer width="100%" height={240}>
        <LineChart data={areaChartRows(series)} margin={{ top: 10, right: 15, left: 0, bottom: 4 }} onClick={(event) => {
          const label = (event as unknown as { activeLabel?: string })?.activeLabel;
          const row = label ? observationForMonth(series, String(label)) : null;
          if (row) setProductId(row.product_id);
        }}><CartesianGrid strokeDasharray="3 3" opacity={.25} /><XAxis dataKey="month" minTickGap={45} /><YAxis width={65} domain={[0, "auto"]} />
          <Tooltip formatter={(value, name) => [`${number(typeof value === "number" ? value : null)} ${tx.km}`, typeof name === "string" ? name : tx.area]} />
          <Line name={tx.lower} type="linear" dataKey="area_lower_km2" stroke="#5a8290" strokeWidth={1}
            strokeDasharray="4 4" dot={false} connectNulls={false} />
          <Line name={tx.upper} type="linear" dataKey="area_upper_km2" stroke="#5a8290" strokeWidth={1}
            strokeDasharray="4 4" dot={false} connectNulls={false} />
          <Line name={tx.area} type="linear" dataKey="comparable_area_km2" stroke="#008fb4" strokeWidth={2}
            dot={chartDot("#008fb4")} activeDot={false} connectNulls={false} />
          <Line name={tx.provisionalArea} type="linear" dataKey="provisional_area_km2" stroke="none"
            dot={chartDot("#b97813")} activeDot={false} connectNulls={false} />
          <Brush dataKey="month" height={24} stroke="#008fb4" />
        </LineChart>
      </ResponsiveContainer></div>
      <p className="sa-hint">{tx.hints}</p>
      {series.monthly.some(row => row.area_km2 != null && (row.comparative_eligible === false
        || (row.quality_state && row.quality_state !== "COMPLETE"))) && <p className="sa-hint">{tx.chartQualityHint}</p>}
      {series.scope === "FULL_REQUESTED_AOI" && <p className="sa-hint">{tx.comparisonPolicy}</p>}
      <div className="sa-selectors"><label>{tx.current}<select aria-label={tx.current} value={current?.product_id ?? ""} onChange={(event) => setProductId(event.target.value)}>
        {series.observations.map((row) => <option key={row.product_id} value={row.product_id}>{observationTemporalLabel(row)} · {number(row.area_km2)} {tx.km} · {series.scope === "FULL_REQUESTED_AOI" ? `${tx.scenesLabel}: ${series.monthly.find(month => month.product_ids?.includes(row.product_id))?.sample_count ?? 0}` : row.scene_id}</option>)}
      </select></label><label>{tx.baseline}<select aria-label={tx.baseline} value={baselineId} onChange={(event) => setBaselineId(event.target.value)}>
        <option value="">{tx.none}</option>{series.observations.map((row) => <option key={row.product_id} value={row.product_id}>{observationTemporalLabel(row)} · {number(row.area_km2)} {tx.km}</option>)}
      </select></label></div>
      {series.observations.length > 1 && <input className="sa-time" type="range" aria-label={tx.current} min={0} max={series.observations.length - 1} value={series.observations.findIndex((row) => row.product_id === current?.product_id)} onChange={(event) => setProductId(series.observations[Number(event.target.value)].product_id)} />}
      <section className="sa-workbench" data-testid="monthly-data-workbench">
        <div className="sa-workbench__heading"><div><h4>{tableTx.title}</h4><p>{tableTx.description}</p></div>
          <strong>{selectedInSeries.length} {tableTx.selected}</strong></div>
        <div className="sa-workbench__controls">
          <label>{tableTx.period}<select value={tableYear} onChange={(event) => setTableYear(event.target.value)}>
            <option value="ALL">{tableTx.allYears}</option>{years.map((year) => <option key={year} value={year}>{year}</option>)}
          </select></label>
          <label className="sa-workbench__check"><input type="checkbox" checked={observedOnly} onChange={(event) => setObservedOnly(event.target.checked)} /> {tableTx.observedOnly}</label>
          <button type="button" onClick={() => setSelectedRows((currentRows) => {
            const next = new Set(currentRows);
            visibleRows.forEach((row) => next.add(areaRowKey(series.series_id, row.month)));
            return next;
          })}>{tableTx.selectVisible}</button>
          <button type="button" onClick={() => setSelectedRows(new Set())} disabled={!selectedInSeries.length}>{tableTx.clear}</button>
          <button type="button" onClick={showSelectedOnMap} disabled={!selectedInSeries.length}>{tableTx.compare}</button>
          <button type="button" onClick={() => downloadArea(analysis, "csv", selectedRows)} disabled={!selectedRows.size}>{tableTx.export}</button>
        </div>
        <p className="sa-hint">{tableTx.mapHint}</p>
        <div className="sa-table sa-workbench__table"><table><thead><tr><th aria-label={tableTx.row}></th><th>{tableTx.month}</th><th>{tableTx.dataWindow}</th><th>{tableTx.estimate}, {tx.km}</th><th>{tableTx.interval}, {tx.km}</th><th>{tableTx.coverage}</th><th>{tableTx.samples}</th><th>{tableTx.quality}</th></tr></thead>
          <tbody>{visibleRows.map((row) => {
            const key = areaRowKey(series.series_id, row.month);
            const observation = observationForMonth(series, row.month);
            return <tr key={key} className={selectedRows.has(key) ? "is-selected" : ""} tabIndex={0}
              onDoubleClick={() => { if (observation) { setProductId(observation.product_id); setBaselineId(""); } }}
              onKeyDown={(event) => { if (event.key === "Enter" && observation) { setProductId(observation.product_id); setBaselineId(""); } }}>
              <td><input type="checkbox" aria-label={`${tableTx.row}: ${row.month}`} checked={selectedRows.has(key)} onChange={() => toggleRow(key)} /></td>
              <td>{row.month}</td><td>{areaMonthWindowLabel(row, tableTx.excludedFromStats)}</td><td>{number(row.area_km2)}</td><td>{row.area_km2 == null ? tableTx.missing : `${number(row.area_lower_km2)} — ${number(row.area_upper_km2)}`}</td>
              <td>{observation ? `${number(observation.valid_pixel_fraction * 100)}%` : "—"}</td><td>{row.sample_count}</td><td>{areaQualityLabel(row, {
                COMPLETE: tableTx.completeState, PARTIAL: tableTx.partialState, ICE_LIMITED: tableTx.iceLimited,
                UNAVAILABLE: tableTx.unavailableState, NO_DATA: tableTx.missing, PARTIAL_CATALOGUE: tableTx.partialCatalogue,
                NO_ARCHIVE_SCENES_FOR_MONTH: tableTx.noScenes, CLOUD_LIMITED: tableTx.cloudLimited,
                SOURCE_READ_FAILURES: tableTx.sourceFailures,
              }, row.area_km2 == null ? tableTx.missing : "—")}</td>
            </tr>;
          })}</tbody></table></div>
      </section>
      {series.descriptive_diagnostics?.status === "AVAILABLE" && <section className="sa-statistics" data-testid="surface-area-statistics">
        <div className="sa-statistics__heading"><h4>{statsTx.title}</h4><small>{series.descriptive_diagnostics.observed_months}/{series.descriptive_diagnostics.expected_months} {tx.months}</small></div>
        <div className="sa-statistics__grid">
          <div><small>{statsTx.mean}</small><b>{number(series.descriptive_diagnostics.mean_km2)} {tx.km}</b></div>
          <div><small>{statsTx.median}</small><b>{number(series.descriptive_diagnostics.median_km2)} {tx.km}</b></div>
          <div><small>{statsTx.range}</small><b>{number(series.descriptive_diagnostics.p10_km2)} — {number(series.descriptive_diagnostics.p90_km2)} {tx.km}</b></div>
          <div><small>{statsTx.variability}</small><b>σ {number(series.descriptive_diagnostics.standard_deviation_km2)} {tx.km} · CV {number(series.descriptive_diagnostics.coefficient_of_variation_percent)}%</b></div>
        </div>
        <div className="sa-table"><table><tbody>
          <tr><th>{statsTx.coverage}</th><td>{number(series.descriptive_diagnostics.mean_valid_pixel_fraction == null ? null : series.descriptive_diagnostics.mean_valid_pixel_fraction * 100)}% / {number(series.descriptive_diagnostics.minimum_valid_pixel_fraction == null ? null : series.descriptive_diagnostics.minimum_valid_pixel_fraction * 100)}%</td></tr>
          <tr><th>{statsTx.uncertainty}</th><td>{number(series.descriptive_diagnostics.mean_classification_band_width_km2)} / {number(series.descriptive_diagnostics.maximum_classification_band_width_km2)} {tx.km}</td></tr>
          <tr><th>{statsTx.seasonal}</th><td>{number(series.descriptive_diagnostics.seasonal_median_range_km2)} {tx.km}</td></tr>
          {series.descriptive_diagnostics.largest_yoy_gain && <tr><th>{statsTx.gain}</th><td>{series.descriptive_diagnostics.largest_yoy_gain.from} → {series.descriptive_diagnostics.largest_yoy_gain.to}: +{number(series.descriptive_diagnostics.largest_yoy_gain.change_km2)} {tx.km} ({number(series.descriptive_diagnostics.largest_yoy_gain.change_percent)}%)</td></tr>}
          {series.descriptive_diagnostics.largest_yoy_loss && <tr><th>{statsTx.loss}</th><td>{series.descriptive_diagnostics.largest_yoy_loss.from} → {series.descriptive_diagnostics.largest_yoy_loss.to}: {number(series.descriptive_diagnostics.largest_yoy_loss.change_km2)} {tx.km} ({number(series.descriptive_diagnostics.largest_yoy_loss.change_percent)}%)</td></tr>}
        </tbody></table></div><p className="sa-hint">{statsTx.caution}</p>
        <p className="sa-hint">{supportTx.cv}</p>
      </section>}
    </>}
    {series && <section className="sa-statistics" data-testid="water-observability">
      <h4>{supportTx.title}</h4><p>{supportTx.caution}</p>
      {unknownSupport ? <p>{supportTx.unknown}: <b>{number(unknownSupport.unknownKm2)} {tx.km}</b>
        {unknownSupport.relativeToKnownWaterPercent != null && <> · <b>{number(unknownSupport.relativeToKnownWaterPercent)}%</b> {supportTx.relative}</>}</p>
        : <p>{supportTx.unavailable}</p>}
      <p className="sa-hint">{supportTx.bounds}</p>
    </section>}
    {analysis.entity_id && <AreaMap analysis={analysis} series={series} current={current} baseline={baseline} tx={tx} />}
    {series && <details><summary>{tx.quality}</summary><dl><dt>{tx.zone}</dt><dd>{series.aoi_spatial_id}<br /><code>{series.aoi_checksum}</code></dd>
      <dt>{tx.method}</dt><dd>{series.method_version}<br /><code>{series.parameters_hash}</code></dd>
      <dt>{tx.coverage}</dt><dd>{number(current ? current.valid_pixel_fraction * 100 : null)}%</dd>
      <dt>{tx.scene}</dt><dd>{current?.scene_id}<br />{current?.scientific_validation}</dd></dl>
      <SourceLink value={current?.provenance.source_url} label={tx.source} />
      <h4>{tx.seasonal}</h4>{series.seasonal_comparisons.length ? <div className="sa-table"><table><thead><tr><th>{tx.seasonal}</th><th>{tx.km}</th><th>%</th></tr></thead><tbody>{series.seasonal_comparisons.map((row) => <tr key={row.to}><td>{row.from} → {row.to}</td><td>{number(row.change_km2)}</td><td>{number(row.change_percent)}</td></tr>)}</tbody></table></div> : <p>{tx.noSeasonal}</p>}
      {!!series.annual_summaries?.length && <><h4>{tx.annual}</h4><div className="sa-table"><table><thead><tr><th>{tx.annual}</th><th>{tx.months}</th><th>median, {tx.km}</th><th>min/max, {tx.km}</th></tr></thead><tbody>{series.annual_summaries.map((row) => <tr key={row.year}><td>{row.year}</td><td>{row.observed_months}/{row.expected_months}</td><td>{number(row.median_km2)}</td><td>{number(row.min_km2)} / {number(row.max_km2)}</td></tr>)}</tbody></table></div></>}
      {series.trend_diagnostics && <><h4>{trendTx.title}</h4>{series.trend_diagnostics.status === "AVAILABLE" ? <>
        <div className="sa-table"><table><tbody>
          <tr><th>{trendTx.slope}</th><td>{number(series.trend_diagnostics.slope_km2_per_year)} {tx.km}/{trendTx.perYear}</td></tr>
          <tr><th>{trendTx.ci}</th><td>{number(series.trend_diagnostics.slope_ci95_low)} … {number(series.trend_diagnostics.slope_ci95_high)} {tx.km}/{trendTx.perYear}</td></tr>
          <tr><th>{trendTx.fit}</th><td>R² {number(series.trend_diagnostics.r_squared)} · p {number(series.trend_diagnostics.p_value)}</td></tr>
          <tr><th>{trendTx.kendall}</th><td>τ {number(series.trend_diagnostics.kendall_tau)} · p {number(series.trend_diagnostics.kendall_p_value)}</td></tr>
          {Number.isFinite(series.trend_diagnostics.lower_bound_slope_km2_per_year) && Number.isFinite(series.trend_diagnostics.upper_bound_slope_km2_per_year) && series.trend_diagnostics.lower_bound_slope_km2_per_year! <= series.trend_diagnostics.upper_bound_slope_km2_per_year! && <tr><th>{trendTx.areaBounds}</th><td>{number(series.trend_diagnostics.lower_bound_slope_km2_per_year)} … {number(series.trend_diagnostics.upper_bound_slope_km2_per_year)} {tx.km}/{trendTx.perYear}</td></tr>}
          <tr><th>{trendTx.robustness}</th><td>{series.trend_diagnostics.interpretation === "INCREASING_ROBUST_TO_AREA_BOUNDS" ? trendTx.increasing : series.trend_diagnostics.interpretation === "DECREASING_ROBUST_TO_AREA_BOUNDS" ? trendTx.decreasing : series.trend_diagnostics.interpretation === "DIRECTION_UNCERTAIN_ACROSS_AREA_BOUNDS" ? trendTx.uncertain : trendTx.noChange}</td></tr>
        </tbody></table></div><p>{trendTx.caution}</p></> : <p>{trendTx.unavailable}: {series.trend_diagnostics.observed_months} {trendTx.observed}, {series.trend_diagnostics.required_observed_months ?? 24} {trendTx.required}.</p>}</>}
      {!!series.limitations?.length && <ul>{series.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>}
    </details>}
    {!!analysis.excluded?.length && <details><summary>{tx.excluded}: {analysis.excluded.length}</summary><ul>{analysis.excluded.map((row, index) => <li key={index}>{row.product_id} · {row.reason}</li>)}</ul></details>}
  </section>;
}

export function SurfaceAreaAttachments({ content }: { content: Record<string, unknown> }) {
  return <>{surfaceAreaAttachments(content).map((item, index) => <Attachment key={item.analysis_id ?? index} analysis={item} />)}</>;
}
