import type { Dispatch } from "react";
import { useTranslation } from "react-i18next";

import { availableValidTimes, selectedRun } from "./state";
import type { MapWorkbenchAction, MapWorkbenchState } from "./types";
import { forecastAvailability } from "./forecastPresentation";

const VARIABLE_LABELS: Record<string, string> = {
  wind_10m: "Ветер на 10 м",
  air_temperature_2m: "Температура на 2 м",
  soil_temperature: "Температура почвы",
  precipitation_rate: "Интенсивность осадков",
  precipitation_accumulation: "Накопленные осадки",
  mean_sea_level_pressure: "Давление и циклоны",
  lightning: "Молнии",
  cape: "Конвективный потенциал (CAPE)",
  cloud_total: "Общая облачность",
  cloud_low: "Низкая облачность",
  cloud_mid: "Средняя облачность",
  cloud_high: "Высокая облачность",
  cyclone_candidates: "Расчётные зоны циклонов",
};

const LOCALIZED_VARIABLE_LABELS: Record<"kk" | "en", Record<string, string>> = {
  en: {
    wind_10m: "Wind at 10 m", air_temperature_2m: "Air temperature at 2 m",
    soil_temperature: "Soil temperature", precipitation_rate: "Precipitation intensity",
    precipitation_accumulation: "Accumulated precipitation", mean_sea_level_pressure: "Pressure and cyclones",
    lightning: "Lightning", cape: "Convective potential (CAPE)", cloud_total: "Total cloud cover",
    cloud_low: "Low cloud cover", cloud_mid: "Mid-level cloud cover", cloud_high: "High cloud cover",
    cyclone_candidates: "Modelled cyclone zones",
  },
  kk: {
    wind_10m: "10 м биіктіктегі жел", air_temperature_2m: "2 м биіктіктегі ауа температурасы",
    soil_temperature: "Топырақ температурасы", precipitation_rate: "Жауын-шашын қарқындылығы",
    precipitation_accumulation: "Жиналған жауын-шашын", mean_sea_level_pressure: "Қысым және циклондар",
    lightning: "Найзағай", cape: "Конвективтік әлеует (CAPE)", cloud_total: "Жалпы бұлттылық",
    cloud_low: "Төмен бұлттылық", cloud_mid: "Орта бұлттылық", cloud_high: "Жоғары бұлттылық",
    cyclone_candidates: "Циклондардың есептік аймақтары",
  },
};

export function ForecastControls({ state, dispatch }: {
  state: MapWorkbenchState;
  dispatch: Dispatch<MapWorkbenchAction>;
}) {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const locale = language === "kk" ? "kk-KZ" : language === "en" ? "en-GB" : "ru-RU";
  const copy = {
    ru: {
      unavailable: "Прогностические модели пока недоступны.",
      aria: "Модель прогноза",
      eyebrow: "ПРОГНОЗ",
      title: "Погодные модели",
      model: "Модель",
      run: "Запуск",
      runAria: "Запуск прогноза",
      sync: "Ожидается синхронизация",
      layer: "Слой",
      layerAria: "Слой прогноза",
      noRun: "Нет опубликованного запуска",
      horizon: "Горизонт",
      steps: "Сроков слоя",
      partial: "Неполный запуск: отсутствуют сроки",
      hour: "ч.",
      mlBadge: "Прогноз ML",
      mlNote: "Вероятностный прогноз модели AI-SU v4.0 (MAE ±1,13 °C в бассейне). Не является официальными наблюдениями Казгидромета.",
      nwpBadge: "Численный прогноз",
      nwpNote: "Расчёт глобальной модели погоды — не фактические наблюдения.",
    },
    kk: {
      unavailable: "Болжам модельдері әзірше қолжетімсіз.",
      aria: "Болжам моделі",
      eyebrow: "БОЛЖАМ",
      title: "Ауа райы модельдері",
      model: "Модель",
      run: "Іске қосылым",
      runAria: "Болжам іске қосылымы",
      sync: "Синхрондау күтілуде",
      layer: "Қабат",
      layerAria: "Болжам қабаты",
      noRun: "Жарияланған іске қосылым жоқ",
      horizon: "Көкжиек",
      steps: "Қабат мерзімдері",
      partial: "Толық емес іске қосылым: мерзімдер жоқ",
      hour: "сағ.",
      mlBadge: "ML-болжам",
      mlNote: "AI-SU v4.0 моделінің ықтималдық болжамы (бассейнде MAE ±1,13 °C). Қазгидрометтің ресми өлшеулері емес.",
      nwpBadge: "Сандық болжам",
      nwpNote: "Ауа райы моделінің есебі — нақты бақылау емес.",
    },
    en: {
      unavailable: "Forecast models are not available yet.",
      aria: "Forecast model",
      eyebrow: "FORECAST",
      title: "Weather models",
      model: "Model",
      run: "Run",
      runAria: "Forecast run",
      sync: "Waiting for synchronization",
      layer: "Layer",
      layerAria: "Forecast layer",
      noRun: "No published run",
      horizon: "Horizon",
      steps: "Layer steps",
      partial: "Partial run: missing lead times",
      hour: "h",
      mlBadge: "ML forecast",
      mlNote: "Probabilistic forecast by AI-SU v4.0 (basin MAE ±1.13 °C). Not official Kazhydromet observations.",
      nwpBadge: "NWP forecast",
      nwpNote: "Numerical weather model output — not observed ground truth.",
    },
  }[language];
  const model = state.capabilities?.models.find((item) => item.model_id === state.forecast.selectedModelId);
  const run = selectedRun(state);
  const validTimes = availableValidTimes(state);
  if (!state.capabilities?.models.length) return <p className="forecast-unavailable">{copy.unavailable}</p>;
  const configuredLead = model?.configured_max_lead_hours ?? 0;
  const availability = forecastAvailability(run, configuredLead, language);
  const variableLabels = language === "ru" ? VARIABLE_LABELS : LOCALIZED_VARIABLE_LABELS[language];
  const isMlModel = model?.model_id === "ai_su_fusion_v4";
  return (
    <section className="forecast-controls" aria-label={copy.aria}>
      <div className="forecast-controls__head"><div><span>{copy.eyebrow}</span><strong>{copy.title}</strong></div><b>{availability.badge}</b></div>
      <label>{copy.model}<select aria-label={copy.aria} value={model?.model_id ?? ""} onChange={(event) => dispatch({ type: "SET_MODEL", modelId: event.target.value })}>
        {state.capabilities.models.map((item) => (
          <option key={item.model_id} value={item.model_id}>
            {item.model_id === "ai_su_fusion_v4" ? `[ML] ${item.label}` : item.label}
          </option>
        ))}
      </select></label>
      <div className={`forecast-epistemic-banner ${isMlModel ? "is-ml" : "is-nwp"}`} role="note">
        <span className="forecast-epistemic-badge">{isMlModel ? copy.mlBadge : copy.nwpBadge}</span>
        <p>{isMlModel ? copy.mlNote : copy.nwpNote}</p>
      </div>
      <label>{copy.run}<select aria-label={copy.runAria} value={run?.run_id ?? ""} disabled={!model?.runs.length} onChange={(event) => dispatch({ type: "SET_RUN", runId: event.target.value })}>
        {!run && <option value="">{copy.sync}</option>}
        {(model?.runs ?? []).map((item) => <option key={item.run_id} value={item.run_id}>{new Date(item.run_time).toLocaleString(locale, { timeZone: "UTC" })} UTC</option>)}
      </select></label>
      <label>{copy.layer}<select aria-label={copy.layerAria} value={state.forecast.selectedVariableId ?? ""} disabled={!run} onChange={(event) => dispatch({ type: "SET_VARIABLE", variableId: event.target.value })}>
        {!run && <option value="">{copy.noRun}</option>}
        {(run?.variables ?? []).map((variable) => <option key={variable} value={variable}>{variableLabels[variable] ?? variable}</option>)}
      </select></label>
      <div className="forecast-controls__facts"><span>{copy.horizon} <b>{availability.horizon}</b></span><span>{copy.steps} <b>{validTimes.length}</b></span></div>
      {!run && (
        <small className="forecast-sync-pending" data-testid="forecast-sync-pending">
          {availability.detail}
        </small>
      )}
      {!!run?.gaps.length && <small>{copy.partial} {run.gaps.map((lead) => `+${lead}`).join(", ")} {copy.hour}</small>}
    </section>
  );
}
