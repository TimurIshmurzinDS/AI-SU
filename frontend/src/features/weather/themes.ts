import type { ForecastRunCapability } from "../map/types";

export type WeatherThemeId = "weather" | "soil" | "fire" | "snow_ice" | "hydrometeorology";
export type WeatherLayerKind = "forecast" | "derived" | "observation";

export interface WeatherLayer {
  id: string;
  title: string;
  description: string;
  variableId: string | null;
  kind: WeatherLayerKind;
  color: string;
  available: boolean;
  blocker?: string;
}

export interface WeatherTheme {
  id: WeatherThemeId;
  title: string;
  description: string;
  color: string;
  layers: WeatherLayer[];
}

interface ThemeOptions {
  activeFireObservations?: boolean;
  activeFireBlocker?: string;
}

export type WeatherLanguage = "ru" | "kk" | "en";

function observationBlockerMessage(code?: string, language: WeatherLanguage = "ru") {
  if (language === "en") {
    if (code === "ACTIVE_FIRE_ARTIFACT_PROVENANCE_INVALID") return "The observation file did not pass source verification";
    if (code === "ACTIVE_FIRE_ARTIFACT_OUTSIDE_KAZAKHSTAN") return "The published file contains no observations inside Kazakhstan";
    return "Satellite active-fire observations have not been published yet";
  }
  if (language === "kk") {
    if (code === "ACTIVE_FIRE_ARTIFACT_PROVENANCE_INVALID") return "Бақылау файлы дереккөз тексеруінен өтпеді";
    if (code === "ACTIVE_FIRE_ARTIFACT_OUTSIDE_KAZAKHSTAN") return "Жарияланған файлда Қазақстан аумағындағы бақылаулар жоқ";
    return "Белсенді өрт ошақтарының спутниктік бақылаулары әлі жарияланбаған";
  }
  if (code === "ACTIVE_FIRE_ARTIFACT_PROVENANCE_INVALID") {
    return "Файл наблюдений не прошёл проверку источника";
  }
  if (code === "ACTIVE_FIRE_ARTIFACT_OUTSIDE_KAZAKHSTAN") {
    return "В опубликованном файле нет наблюдений на территории Казахстана";
  }
  return "Спутниковые наблюдения активных пожаров пока не опубликованы";
}

type LayerSeed = Omit<WeatherLayer, "available" | "blocker">;

const THEME_SEEDS: Array<Omit<WeatherTheme, "layers"> & { layers: LayerSeed[] }> = [
  {
    id: "weather",
    title: "Погода",
    description: "Атмосфера и опасные явления",
    color: "#2563eb",
    layers: [
      { id: "wind_10m", title: "Ветер на 10 м", description: "Скорость, направление и потоковые частицы", variableId: "wind_10m", kind: "forecast", color: "#22d3ee" },
      { id: "precipitation_rate", title: "Интенсивность осадков", description: "Расчётная интенсивность осадков", variableId: "precipitation_rate", kind: "forecast", color: "#0284c7" },
      { id: "precipitation_accumulation", title: "Накопленные осадки", description: "Сумма осадков от начала запуска", variableId: "precipitation_accumulation", kind: "forecast", color: "#0369a1" },
      { id: "air_temperature_2m", title: "Температура на 2 м", description: "Температура воздуха у поверхности", variableId: "air_temperature_2m", kind: "forecast", color: "#ea580c" },
      { id: "relative_humidity", title: "Относительная влажность", description: "Влажность на доступном уровне", variableId: "relative_humidity", kind: "forecast", color: "#0891b2" },
      { id: "cloud_total", title: "Облачность", description: "Общая доля облачного покрова", variableId: "cloud_total", kind: "forecast", color: "#64748b" },
      { id: "mean_sea_level_pressure", title: "Давление и циклоны", description: "Давление на уровне моря", variableId: "mean_sea_level_pressure", kind: "forecast", color: "#7c3aed" },
      { id: "cape", title: "Конвективный потенциал", description: "CAPE — риск конвекции, не факт грозы", variableId: "cape", kind: "forecast", color: "#d97706" },
      { id: "lightning", title: "Гром и молнии", description: "Только при явном поле молний модели", variableId: "lightning", kind: "forecast", color: "#eab308" },
    ],
  },
  {
    id: "soil",
    title: "Почва",
    description: "Тепловое состояние поверхности",
    color: "#92400e",
    layers: [
      { id: "soil_temperature", title: "Температура почвы", description: "Доступные горизонты почвенной модели", variableId: "soil_temperature", kind: "forecast", color: "#a16207" },
    ],
  },
  {
    id: "fire",
    title: "Пожары",
    description: "Прогнозный риск и наблюдения раздельно",
    color: "#dc2626",
    layers: [
      { id: "fire_weather_danger", title: "Пожароопасность", description: "Производный индекс пожарной погоды", variableId: "fire_weather_danger", kind: "derived", color: "#ef4444" },
      { id: "active_fire_observations", title: "Активные очаги", description: "Спутниковые наблюдения, не прогноз", variableId: null, kind: "observation", color: "#f97316" },
    ],
  },
  {
    id: "snow_ice",
    title: "Снег и лёд",
    description: "Снежный запас и накопление",
    color: "#0ea5e9",
    layers: [
      { id: "snow_depth", title: "Глубина снега", description: "Высота снежного покрова", variableId: "snow_depth", kind: "forecast", color: "#7dd3fc" },
      { id: "snow_accumulation", title: "Накопление снега", description: "Масса нового снега", variableId: "snow_accumulation", kind: "forecast", color: "#38bdf8" },
    ],
  },
  {
    id: "hydrometeorology",
    title: "Гидрометеорология",
    description: "Поля для водного баланса и паводкового анализа",
    color: "#0f766e",
    layers: [
      { id: "hydro_precipitation", title: "Осадки для водосбора", description: "Накопление осадков по модели", variableId: "precipitation_accumulation", kind: "forecast", color: "#0891b2" },
      { id: "hydro_snow", title: "Снежный запас", description: "Состояние снежного покрова", variableId: "snow_depth", kind: "forecast", color: "#38bdf8" },
      { id: "hydro_soil", title: "Температура почвы", description: "Контекст промерзания и инфильтрации", variableId: "soil_temperature", kind: "forecast", color: "#a16207" },
    ],
  },
];

type LocalizedText = { title: string; description: string };
type WeatherTranslation = {
  themes: Partial<Record<WeatherThemeId, LocalizedText>>;
  layers: Record<string, LocalizedText>;
  noRun: string;
  unavailable: string;
};

const WEATHER_TRANSLATIONS: Record<"kk" | "en", WeatherTranslation> = {
  en: {
    themes: {
      weather: { title: "Weather", description: "Atmosphere and hazardous conditions" },
      soil: { title: "Soil", description: "Surface thermal conditions" },
      fire: { title: "Fires", description: "Forecast risk and observations are shown separately" },
      snow_ice: { title: "Snow and ice", description: "Snow storage and accumulation" },
      hydrometeorology: { title: "Hydrometeorology", description: "Fields for water-balance and flood analysis" },
    },
    layers: {
      wind_10m: { title: "Wind at 10 m", description: "Speed, direction and flow particles" },
      precipitation_rate: { title: "Precipitation intensity", description: "Modelled precipitation intensity" },
      precipitation_accumulation: { title: "Accumulated precipitation", description: "Precipitation total since model initialization" },
      air_temperature_2m: { title: "Air temperature at 2 m", description: "Near-surface air temperature" },
      relative_humidity: { title: "Relative humidity", description: "Humidity at the available level" },
      cloud_total: { title: "Cloud cover", description: "Total cloud fraction" },
      mean_sea_level_pressure: { title: "Pressure and cyclones", description: "Mean sea-level pressure" },
      cape: { title: "Convective potential", description: "CAPE indicates convection risk, not a confirmed storm" },
      lightning: { title: "Thunder and lightning", description: "Available only when the model publishes a lightning field" },
      soil_temperature: { title: "Soil temperature", description: "Available soil-model levels" },
      fire_weather_danger: { title: "Fire-weather danger", description: "Derived fire-weather index" },
      active_fire_observations: { title: "Active fires", description: "Satellite observations, not a forecast" },
      snow_depth: { title: "Snow depth", description: "Snow-cover height" },
      snow_accumulation: { title: "Snow accumulation", description: "New-snow mass" },
      hydro_precipitation: { title: "Catchment precipitation", description: "Model precipitation accumulation" },
      hydro_snow: { title: "Snow storage", description: "Snow-cover state" },
      hydro_soil: { title: "Soil temperature", description: "Freeze and infiltration context" },
    },
    noRun: "No forecast model run is available",
    unavailable: "This field is not published in the selected model run",
  },
  kk: {
    themes: {
      weather: { title: "Ауа райы", description: "Атмосфера және қауіпті құбылыстар" },
      soil: { title: "Топырақ", description: "Жер бетінің жылулық күйі" },
      fire: { title: "Өрттер", description: "Болжамдық қауіп пен бақылаулар бөлек көрсетіледі" },
      snow_ice: { title: "Қар мен мұз", description: "Қар қоры және жиналуы" },
      hydrometeorology: { title: "Гидрометеорология", description: "Су балансы мен тасқын талдауына арналған өрістер" },
    },
    layers: {
      wind_10m: { title: "10 м биіктіктегі жел", description: "Жылдамдық, бағыт және ағын бөлшектері" },
      precipitation_rate: { title: "Жауын-шашын қарқындылығы", description: "Есептік жауын-шашын қарқындылығы" },
      precipitation_accumulation: { title: "Жиналған жауын-шашын", description: "Модель іске қосылғаннан бергі жауын-шашын жиыны" },
      air_temperature_2m: { title: "2 м биіктіктегі ауа температурасы", description: "Жер бетіне жақын ауа температурасы" },
      relative_humidity: { title: "Салыстырмалы ылғалдылық", description: "Қолжетімді деңгейдегі ылғалдылық" },
      cloud_total: { title: "Бұлттылық", description: "Жалпы бұлт жамылғысы" },
      mean_sea_level_pressure: { title: "Қысым және циклондар", description: "Теңіз деңгейіндегі қысым" },
      cape: { title: "Конвективтік әлеует", description: "CAPE конвекция қаупін көрсетеді, найзағай фактісі емес" },
      lightning: { title: "Күн күркіреуі және найзағай", description: "Модель найзағай өрісін жариялағанда ғана қолжетімді" },
      soil_temperature: { title: "Топырақ температурасы", description: "Топырақ моделінің қолжетімді қабаттары" },
      fire_weather_danger: { title: "Өрт қаупі", description: "Өрт ауа райының туынды индексі" },
      active_fire_observations: { title: "Белсенді өрт ошақтары", description: "Спутниктік бақылаулар, болжам емес" },
      snow_depth: { title: "Қар қалыңдығы", description: "Қар жамылғысының биіктігі" },
      snow_accumulation: { title: "Қардың жиналуы", description: "Жаңа қар массасы" },
      hydro_precipitation: { title: "Су жинау алабына жауын-шашын", description: "Модель бойынша жауын-шашынның жиналуы" },
      hydro_snow: { title: "Қар қоры", description: "Қар жамылғысының күйі" },
      hydro_soil: { title: "Топырақ температурасы", description: "Қату және сіңу контексті" },
    },
    noRun: "Болжам моделінің қолжетімді іске қосылымы жоқ",
    unavailable: "Бұл өріс таңдалған модель іске қосылымында жарияланбаған",
  },
};

export function weatherThemesForRun(
  run: ForecastRunCapability | null,
  options: ThemeOptions = {},
  language: WeatherLanguage = "ru",
): WeatherTheme[] {
  const variables = new Set(run?.variables ?? []);
  const translation = language === "ru" ? null : WEATHER_TRANSLATIONS[language];
  return THEME_SEEDS.map((theme) => ({
    ...theme,
    ...(translation?.themes[theme.id] ?? {}),
    layers: theme.layers.map((layer) => {
      const observation = layer.kind === "observation";
      const available = observation
        ? Boolean(options.activeFireObservations)
        : Boolean(run && layer.variableId && variables.has(layer.variableId));
      let blocker: string | undefined;
      if (observation && !available) {
        blocker = observationBlockerMessage(options.activeFireBlocker, language);
      } else if (!run) {
        blocker = translation?.noRun ?? "Нет доступного запуска прогностической модели";
      } else if (!available) {
        blocker = translation?.unavailable ?? "Поле отсутствует в выбранном запуске модели";
      }
      return { ...layer, ...(translation?.layers[layer.id] ?? {}), available, blocker };
    }),
  }));
}
