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

export function weatherThemesForRun(
  run: ForecastRunCapability | null,
  options: ThemeOptions = {},
): WeatherTheme[] {
  const variables = new Set(run?.variables ?? []);
  return THEME_SEEDS.map((theme) => ({
    ...theme,
    layers: theme.layers.map((layer) => {
      const available = Boolean(
        run && (layer.id === "active_fire_observations"
          ? options.activeFireObservations
          : layer.variableId && variables.has(layer.variableId)),
      );
      let blocker: string | undefined;
      if (!run) blocker = "Нет доступного запуска прогностической модели";
      else if (layer.id === "active_fire_observations" && !available) {
        blocker = options.activeFireBlocker
          ? `Источник наблюдений недоступен (${options.activeFireBlocker})`
          : "Нет опубликованного спутникового продукта активных пожаров";
      } else if (!available) {
        blocker = "Поле отсутствует в выбранном запуске модели";
      }
      return { ...layer, available, blocker };
    }),
  }));
}
