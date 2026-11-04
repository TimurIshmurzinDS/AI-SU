import { useEffect } from "react";
import type { Dispatch } from "react";
import { useTranslation } from "react-i18next";

import { availableValidTimes, effectiveSelectionTime } from "./state";
import type { MapWorkbenchAction, MapWorkbenchState } from "./types";

export function ForecastTimeline({ state, dispatch }: { state: MapWorkbenchState; dispatch: Dispatch<MapWorkbenchAction> }) {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const locale = language === "kk" ? "kk-KZ" : language === "en" ? "en-GB" : "ru-RU";
  const copy = {
    ru: { timeline: "Временная шкала прогноза", stop: "Остановить прогноз", start: "Запустить прогноз", pause: "Пауза", play: "Воспроизвести", lead: "Срок прогноза" },
    kk: { timeline: "Болжам уақыт шкаласы", stop: "Болжамды тоқтату", start: "Болжамды іске қосу", pause: "Кідіріс", play: "Ойнату", lead: "Болжам мерзімі" },
    en: { timeline: "Forecast timeline", stop: "Stop forecast animation", start: "Play forecast animation", pause: "Pause", play: "Play", lead: "Forecast lead time" },
  }[language];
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
    <div className="forecast-timeline" aria-label={copy.timeline}>
      <button type="button" onClick={() => dispatch({ type: "SET_PLAYING", playing: !state.timelinePlaying })} aria-label={state.timelinePlaying ? copy.stop : copy.start}>{state.timelinePlaying ? copy.pause : copy.play}</button>
      <input aria-label={copy.lead} type="range" min="0" max={times.length - 1} value={index} onChange={(event) => dispatch({ type: "SET_TIME", validTime: times[Number(event.target.value)] })} />
      <time dateTime={selected ?? undefined}>{selected ? new Date(selected).toLocaleString(locale, { timeZone: "UTC" }) : "—"} UTC</time>
    </div>
  );
}
