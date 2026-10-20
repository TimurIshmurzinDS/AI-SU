import { useEffect } from "react";
import type { Dispatch } from "react";

import { availableValidTimes, effectiveSelectionTime } from "./state";
import type { MapWorkbenchAction, MapWorkbenchState } from "./types";

export function ForecastTimeline({ state, dispatch }: { state: MapWorkbenchState; dispatch: Dispatch<MapWorkbenchAction> }) {
  const times = availableValidTimes(state);
  const selected = effectiveSelectionTime(state);
  const index = Math.max(0, times.indexOf(selected ?? ""));
  useEffect(() => {
    if (!state.timelinePlaying || times.length < 2) return;
    const timer = window.setInterval(() => {
      const current = times.indexOf(effectiveSelectionTime(state) ?? "");
      dispatch({ type: "SET_TIME", validTime: times[(current + 1) % times.length] });
    }, 850);
    return () => window.clearInterval(timer);
  }, [dispatch, state, state.timelinePlaying, times]);
  if (!times.length) return null;
  return (
    <div className="forecast-timeline" aria-label="Временная шкала прогноза">
      <button type="button" onClick={() => dispatch({ type: "SET_PLAYING", playing: !state.timelinePlaying })} aria-label={state.timelinePlaying ? "Остановить прогноз" : "Запустить прогноз"}>{state.timelinePlaying ? "Пауза" : "Воспроизвести"}</button>
      <input aria-label="Срок прогноза" type="range" min="0" max={times.length - 1} value={index} onChange={(event) => dispatch({ type: "SET_TIME", validTime: times[Number(event.target.value)] })} />
      <time dateTime={selected ?? undefined}>{selected ? new Date(selected).toLocaleString("ru-RU", { timeZone: "UTC" }) : "—"} UTC</time>
    </div>
  );
}
