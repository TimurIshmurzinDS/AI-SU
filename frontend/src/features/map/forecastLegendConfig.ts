export type ForecastLegendLanguage = "ru" | "kk" | "en";

export interface ForecastLegendSpec {
  label: string;
  units: string;
  minimum: string;
  maximum: string;
  note?: string;
  gradient: string;
  ticks: { value: number; position: number; label: string }[];
}

const LABELS: Record<string, Record<ForecastLegendLanguage, string>> = {
  wind_10m: { ru: "Скорость ветра", kk: "Жел жылдамдығы", en: "Wind speed" },
  air_temperature_2m: { ru: "Температура на 2 м", kk: "2 м биіктіктегі температура", en: "2 m temperature" },
  soil_temperature: { ru: "Температура почвы", kk: "Топырақ температурасы", en: "Soil temperature" },
  precipitation_rate: { ru: "Интенсивность осадков", kk: "Жауын-шашын қарқындылығы", en: "Precipitation rate" },
  precipitation_accumulation: { ru: "Накопленные осадки", kk: "Жиналған жауын-шашын", en: "Accumulated precipitation" },
  mean_sea_level_pressure: { ru: "Давление", kk: "Қысым", en: "Pressure" },
  cloud_total: { ru: "Облачность", kk: "Бұлттылық", en: "Cloud cover" },
  relative_humidity: { ru: "Относительная влажность", kk: "Салыстырмалы ылғалдылық", en: "Relative humidity" },
  cape: { ru: "Конвективная энергия", kk: "Конвективтік энергия", en: "Convective energy" },
  snow_depth: { ru: "Высота снега", kk: "Қар қалыңдығы", en: "Snow depth" },
};

const CONFIG: Record<string, Omit<ForecastLegendSpec, "label" | "ticks">> = {
  wind_10m: { units: "м/с", minimum: "0", maximum: "30+", note: "Цвет поля — скорость, линии — направление ветра", gradient: "linear-gradient(90deg,#dbeafe,#06b6d4,#0f172a)" },
  air_temperature_2m: { units: "°C", minimum: "−40", maximum: "+45", gradient: "linear-gradient(90deg,#2563eb,#e0f2fe,#fef3c7,#f59e0b,#b91c1c)" },
  soil_temperature: { units: "°C", minimum: "−20", maximum: "+40", gradient: "linear-gradient(90deg,#1e40af,#a7f3d0,#65a30d,#92400e)" },
  precipitation_rate: { units: "мм/ч", minimum: "0.05", maximum: "20+", gradient: "linear-gradient(90deg,#e0f2fe,#38bdf8,#0284c7,#1e40af,#172554)" },
  precipitation_accumulation: { units: "мм", minimum: "0.1", maximum: "50+", note: "Светло-серый фон — менее 0,1 мм; без заливки — нет данных", gradient: "linear-gradient(90deg,#ecfeff,#67e8f9,#0891b2,#0369a1,#164e63)" },
  mean_sea_level_pressure: { units: "гПа", minimum: "960", maximum: "1040", gradient: "linear-gradient(90deg,#0e7490,#7dd3fc,#f8fafc,#fbbf24,#b45309)" },
  cloud_total: { units: "%", minimum: "0", maximum: "100", gradient: "linear-gradient(90deg,#f1f5f9,#cbd5e1,#64748b,#1e293b)" },
  relative_humidity: { units: "%", minimum: "0", maximum: "100", gradient: "linear-gradient(90deg,#fef9c3,#86efac,#0d9488,#134e4a)" },
  cape: { units: "Дж/кг", minimum: "0", maximum: "4000+", gradient: "linear-gradient(90deg,#fef08a,#fb923c,#dc2626,#581c87)" },
  snow_depth: { units: "м", minimum: "0", maximum: "1+", gradient: "linear-gradient(90deg,#eff6ff,#93c5fd,#3b82f6,#1e3a8a)" },
};

const SCALES: Record<string, { low: number; high: number; values: number[] }> = {
  wind_10m: { low: 0, high: 30, values: [0, 5, 10, 15, 20, 25, 30] },
  air_temperature_2m: { low: -40, high: 45, values: Array.from({ length: 18 }, (_, index) => -40 + index * 5) },
  soil_temperature: { low: -20, high: 40, values: Array.from({ length: 13 }, (_, index) => -20 + index * 5) },
  precipitation_rate: { low: 0, high: 20, values: [0, 1, 5, 10, 15, 20] },
  precipitation_accumulation: { low: 0, high: 50, values: [0, 5, 10, 20, 30, 40, 50] },
  mean_sea_level_pressure: { low: 960, high: 1040, values: [960, 970, 980, 990, 1000, 1010, 1020, 1030, 1040] },
  cloud_total: { low: 0, high: 100, values: [0, 20, 40, 60, 80, 100] },
  relative_humidity: { low: 0, high: 100, values: [0, 20, 40, 60, 80, 100] },
  cape: { low: 0, high: 4000, values: [0, 500, 1000, 2000, 3000, 4000] },
  snow_depth: { low: 0, high: 1, values: [0, .2, .4, .6, .8, 1] },
};

export function forecastLegendSpec(
  variableId: string,
  language: ForecastLegendLanguage = "ru",
): ForecastLegendSpec {
  const config = CONFIG[variableId] ?? {
    units: "",
    minimum: "0",
    maximum: "100",
    gradient: "linear-gradient(90deg,#dbeafe,#0e7490)",
  };
  const note = variableId === "wind_10m"
    ? language === "kk" ? "Өріс түсі — жылдамдық, сызықтар — жел бағыты"
      : language === "en" ? "Field colour shows speed; lines show wind direction"
        : config.note
    : config.note
    ? language === "kk" ? "Ашық сұр түс — 0,1 мм-ден аз; бояусыз — дерек жоқ"
      : language === "en" ? "Light grey: below 0.1 mm; no shading: no data"
        : config.note
    : undefined;
  const scale = SCALES[variableId] ?? { low: 0, high: 100, values: [0, 20, 40, 60, 80, 100] };
  const units = language === "en"
    ? ({ "м/с": "m/s", "мм/ч": "mm/h", "мм": "mm", "гПа": "hPa", "Дж/кг": "J/kg", "м": "m" }[config.units] ?? config.units)
    : config.units;
  return {
    ...config,
    units,
    note,
    ticks: scale.values.map((value) => ({
      value,
      position: (value - scale.low) / (scale.high - scale.low) * 100,
      label: new Intl.NumberFormat(language === "kk" ? "kk-KZ" : language === "en" ? "en-GB" : "ru-RU", { maximumFractionDigits: 1 }).format(value),
    })),
    label: LABELS[variableId]?.[language] ?? variableId.replaceAll("_", " "),
  };
}
