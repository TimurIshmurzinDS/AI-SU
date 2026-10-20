import type { Dispatch } from "react";

import { selectedRun } from "./state";
import type { MapWorkbenchAction, MapWorkbenchState } from "./types";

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

export function ForecastControls({ state, dispatch }: {
  state: MapWorkbenchState;
  dispatch: Dispatch<MapWorkbenchAction>;
}) {
  const model = state.capabilities?.models.find((item) => item.model_id === state.forecast.selectedModelId);
  const run = selectedRun(state);
  if (!state.capabilities?.models.length) return <p className="forecast-unavailable">Прогностические модели пока недоступны.</p>;
  const maxLead = run?.lead_hours.length ? Math.max(...run.lead_hours) : 0;
  const configuredLead = model?.configured_max_lead_hours ?? 0;
  return (
    <section className="forecast-controls" aria-label="Модель прогноза">
      <div className="forecast-controls__head"><div><span>ПРОГНОЗ</span><strong>Погодные модели</strong></div><b>{run?.status ?? "—"}</b></div>
      <label>Модель<select aria-label="Модель прогноза" value={model?.model_id ?? ""} onChange={(event) => dispatch({ type: "SET_MODEL", modelId: event.target.value })}>
        {state.capabilities.models.map((item) => <option key={item.model_id} value={item.model_id}>{item.label}</option>)}
      </select></label>
      <label>Запуск<select aria-label="Запуск прогноза" value={run?.run_id ?? ""} onChange={(event) => dispatch({ type: "SET_RUN", runId: event.target.value })}>
        {!run && <option value="">Ожидается синхронизация</option>}
        {(model?.runs ?? []).map((item) => <option key={item.run_id} value={item.run_id}>{new Date(item.run_time).toLocaleString("ru-RU", { timeZone: "UTC" })} UTC</option>)}
      </select></label>
      <label>Слой<select aria-label="Слой прогноза" value={state.forecast.selectedVariableId ?? ""} onChange={(event) => dispatch({ type: "SET_VARIABLE", variableId: event.target.value })}>
        {!run && <option value="">Нет опубликованного запуска</option>}
        {(run?.variables ?? []).map((variable) => <option key={variable} value={variable}>{VARIABLE_LABELS[variable] ?? variable}</option>)}
      </select></label>
      <div className="forecast-controls__facts"><span>Горизонт <b>+{maxLead || configuredLead} ч</b></span><span>Шагов <b>{run?.valid_times.length ?? 0}</b></span></div>
      {!run && (
        <small className="forecast-sync-pending" data-testid="forecast-sync-pending">
          Модель зарегистрирована до +{configuredLead} ч. Запустите профиль live-data, чтобы загрузить фактические сроки и слои.
        </small>
      )}
      {!!run?.gaps.length && <small>Неполный запуск: отсутствуют сроки {run.gaps.map((lead) => `+${lead}`).join(", ")} ч.</small>}
    </section>
  );
}
