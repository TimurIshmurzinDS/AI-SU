export interface WeatherStyle {
  color: string;
  opacity: number;
  label: string;
  value: number | null;
  units: string;
}

export interface WeatherFrame {
  variable_id: string;
  value: number | null;
  explicit_lightning?: boolean;
  derived?: boolean;
}

export interface WeatherSymbol {
  kind: "cloud" | "rain" | "lightning" | "convective-potential" | "cyclone-candidate";
  label: string;
}

function numeric(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function celsius(value: number, units: string) {
  return units === "K" ? value - 273.15 : value;
}

export function styleWeatherValue(
  variable: string,
  rawValue: number | null | undefined,
  metadata: { units?: string } = {},
): WeatherStyle {
  const value = numeric(rawValue);
  const units = metadata.units ?? "";
  if (value === null) return { color: "#000000", opacity: 0, label: "Нет данных", value: null, units };

  if (variable.startsWith("cloud_")) {
    const percent = units === "1" ? value * 100 : value;
    if (percent >= 80) return { color: "#172033", opacity: .84, label: "Плотная облачность", value: percent, units: "%" };
    if (percent >= 45) return { color: "#64748b", opacity: .64, label: "Значительная облачность", value: percent, units: "%" };
    return { color: "#cbd5e1", opacity: .4, label: "Небольшая облачность", value: percent, units: "%" };
  }

  if (variable === "precipitation_rate") {
    const rate = units === "kg m-2 s-1" ? value * 3600 : value;
    if (rate >= 7.5) return { color: "#172554", opacity: .9, label: "Сильные осадки", value: rate, units: "мм/ч" };
    if (rate >= 2.5) return { color: "#0369a1", opacity: .75, label: "Умеренные осадки", value: rate, units: "мм/ч" };
    return { color: "#7dd3fc", opacity: .58, label: "Слабые осадки", value: rate, units: "мм/ч" };
  }

  if (variable === "air_temperature_2m") {
    const temperature = celsius(value, units);
    if (temperature >= 35) return { color: "#991b1b", opacity: .82, label: "Очень жарко", value: temperature, units: "°C" };
    if (temperature >= 20) return { color: "#f59e0b", opacity: .72, label: "Тепло", value: temperature, units: "°C" };
    if (temperature <= 0) return { color: "#1d4ed8", opacity: .75, label: "Мороз", value: temperature, units: "°C" };
    return { color: "#67e8f9", opacity: .62, label: "Прохладно", value: temperature, units: "°C" };
  }

  if (variable === "soil_temperature") {
    const temperature = celsius(value, units);
    if (temperature <= 0) return { color: "#1e40af", opacity: .78, label: "Мёрзлая почва", value: temperature, units: "°C" };
    if (temperature >= 30) return { color: "#92400e", opacity: .76, label: "Сильно прогретая почва", value: temperature, units: "°C" };
    return { color: "#65a30d", opacity: .62, label: "Температура почвы", value: temperature, units: "°C" };
  }

  return { color: "#0891b2", opacity: .68, label: variable.replaceAll("_", " "), value, units };
}

export function weatherSymbols(frame: WeatherFrame): WeatherSymbol[] {
  const value = numeric(frame.value);
  if (value === null || value <= 0) return [];
  if (frame.variable_id === "lightning" && frame.explicit_lightning) {
    return [{ kind: "lightning", label: "Модельный слой молний/грозы" }];
  }
  if (frame.variable_id === "cape") {
    return [{ kind: "convective-potential", label: "Высокий конвективный потенциал — не подтверждение молний" }];
  }
  if (frame.variable_id === "cyclone_candidates" && frame.derived) {
    return [{ kind: "cyclone-candidate", label: "Расчётная зона возможного циклона — не наблюдаемый и не официально названный циклон" }];
  }
  if (frame.variable_id.startsWith("cloud_") && value >= 80) {
    return [{ kind: "cloud", label: "Плотная облачность" }];
  }
  if (frame.variable_id === "precipitation_rate") {
    return [{ kind: "rain", label: "Модельные осадки" }];
  }
  return [];
}
