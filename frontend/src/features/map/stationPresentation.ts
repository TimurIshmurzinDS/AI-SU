interface StationProperty {
  key: string;
  value: unknown;
}

export interface StationPresentation {
  hasMeasurement: boolean;
  levelCm: number | null;
  dischargeM3s: number | null;
  temperatureC: number | null;
  dangerousLevelCm: number | null;
  adverseLevelCm: number | null;
  dangerUtilizationPercent: number | null;
  marginToDangerCm: number | null;
  status: "normal" | "adverse" | "dangerous" | "unknown";
  observationDate: string | null;
  sourceName: string | null;
  sourceUrl: string | null;
}

function finite(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function text(value: unknown): string | null {
  const normalized = String(value ?? "").trim();
  return normalized || null;
}

export function stationPresentation(properties: StationProperty[]): StationPresentation {
  const values = new Map(properties.map((property) => [property.key, property.value]));
  const levelCm = finite(values.get("water_level_cm"));
  const dischargeM3s = finite(values.get("discharge_m3_s"));
  const temperatureC = finite(values.get("water_temperature_c"));
  const dangerousLevelCm = finite(values.get("dangerous_level_cm"));
  const adverseLevelCm = finite(values.get("adverse_level_cm"));
  const marginToDangerCm = levelCm !== null && dangerousLevelCm !== null
    ? Math.round((dangerousLevelCm - levelCm) * 10) / 10
    : null;
  const dangerUtilizationPercent = levelCm !== null
    && dangerousLevelCm !== null
    && dangerousLevelCm > 0
    ? Math.round(levelCm / dangerousLevelCm * 1000) / 10
    : null;
  const status = levelCm === null
    ? "unknown"
    : dangerousLevelCm !== null && levelCm >= dangerousLevelCm
      ? "dangerous"
      : adverseLevelCm !== null && levelCm >= adverseLevelCm
        ? "adverse"
        : "normal";

  return {
    hasMeasurement: values.get("has_current_measurement") === true || levelCm !== null,
    levelCm,
    dischargeM3s,
    temperatureC,
    dangerousLevelCm,
    adverseLevelCm,
    dangerUtilizationPercent,
    marginToDangerCm,
    status,
    observationDate: text(values.get("observation_date")),
    sourceName: text(values.get("source_name")),
    sourceUrl: text(values.get("source_url")),
  };
}
