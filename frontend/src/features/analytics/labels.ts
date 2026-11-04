type Language = "ru" | "kk" | "en";
type Labels = Record<string, readonly [string, string, string]>;
const index = { ru: 0, kk: 1, en: 2 } as const;
const fields: Labels = {
  id: ["ID", "ID", "ID"],
  post_code: ["Код гидропоста", "Гидробекет коды", "Station code"],
  station_name: ["Гидропост", "Гидробекет", "Station"],
  water_object_name: ["Водный объект", "Су нысаны", "Water object"],
  basin: ["Бассейн", "Алап", "Basin"], basin_code: ["Код бассейна", "Алап коды", "Basin code"],
  parameter: ["Параметр", "Параметр", "Parameter"], parameter_name: ["Параметр", "Параметр", "Parameter"],
  parameter_code: ["Код параметра", "Параметр коды", "Parameter code"],
  observation_date: ["Дата наблюдения", "Бақылау күні", "Observation date"],
  observed_at: ["Дата наблюдения", "Бақылау күні", "Observation date"],
  value: ["Значение", "Мән", "Value"], value_numeric: ["Значение", "Мән", "Value"],
  value_text: ["Текстовое значение", "Мәтіндік мән", "Text value"],
  unit: ["Единица измерения", "Өлшем бірлігі", "Unit"],
  latitude: ["Широта", "Ендік", "Latitude"], longitude: ["Долгота", "Бойлық", "Longitude"],
  domain: ["Область данных", "Деректер саласы", "Domain"],
  canonical_metadata: ["Метаданные", "Метадеректер", "Metadata"],
  entity_id: ["ID объекта", "Нысан ID", "Entity ID"],
  source_name: ["Источник", "Дереккөз", "Source"],
};
const datasets: Labels = {
  observations: ["Наблюдения", "Бақылаулар", "Observations"],
  fact_observation: ["Наблюдения", "Бақылаулар", "Observations"],
  vw_hydropost_observations: ["Наблюдения гидропостов", "Гидробекет бақылаулары", "Hydropost observations"],
  vw_eo_water_observations: ["Спутниковые наблюдения воды", "Судың спутниктік бақылаулары", "Satellite water observations"],
  vw_eo_water_observations_audit: ["Спутниковые наблюдения: аудит", "Спутниктік бақылаулар аудиті", "Satellite observation audit"],
};
const parameters: Labels = {
  area: ["Площадь", "Аудан", "Area"], flow: ["Расход воды", "Су шығыны", "Flow"],
  discharge: ["Расход воды", "Су шығыны", "Discharge"],
  water_level: ["Уровень воды", "Су деңгейі", "Water level"],
  water_temperature: ["Температура воды", "Су температурасы", "Water temperature"],
};
const units: Labels = {
  "m3/s": ["м³/с", "м³/с", "m3/s"], km2: ["км²", "км²", "km2"],
  m2: ["м²", "м²", "m2"], cm: ["см", "см", "cm"], m: ["м", "м", "m"],
};
export function fieldLabel(name: string, language: Language, fallback = name): string {
  return fields[name]?.[index[language]] ?? fallback;
}
export function datasetLabel(name: string, language: Language, fallback = name): string {
  return datasets[name]?.[index[language]] ?? fallback;
}
export function displayValue(field: string, value: unknown, language: Language): unknown {
  if (typeof value !== "string") return value;
  const labels = field === "unit" ? units : ["parameter", "parameter_name", "parameter_code"].includes(field) ? parameters : undefined;
  return labels?.[value]?.[index[language]] ?? value;
}
