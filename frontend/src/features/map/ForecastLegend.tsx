import { useTranslation } from "react-i18next";

import { forecastLegendSpec, type ForecastLegendLanguage } from "./forecastLegendConfig";
import type { ForecastRasterStatus } from "./ForecastRasterLayer";

export function ForecastLegend({ variableId, modelId, status = "ready", windFieldEnabled, onWindFieldChange }: {
  variableId: string | null;
  modelId?: string | null;
  status?: ForecastRasterStatus;
  windFieldEnabled?: boolean;
  onWindFieldChange?: (enabled: boolean) => void;
}) {
  const { i18n } = useTranslation();
  if (!variableId) return null;
  const language: ForecastLegendLanguage = i18n.resolvedLanguage === "kk"
    ? "kk"
    : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const legend = forecastLegendSpec(variableId, language);
  const isMl = modelId === "ai_su_fusion_v4";
  const epistemicTag = isMl
    ? (language === "kk"
      ? "ML-болжам (AI-SU v4.0) · факт емес"
      : language === "en"
        ? "ML Forecast (AI-SU v4.0) · Not observed truth"
        : "ML-прогноз (AI-SU v4.0) · ориентир, не факт")
    : (language === "kk"
      ? "Модель болжамы · факт емес"
      : language === "en"
        ? "Model forecast · Not observed truth"
        : "Модельный прогноз · не факт наблюдений");
  const statusLabel = status === "loading"
    ? language === "kk" ? "Жүктелуде" : language === "en" ? "Loading" : "Загрузка"
    : status === "error"
      ? language === "kk" ? "Қабат қолжетімсіз" : language === "en" ? "Layer unavailable" : "Слой недоступен"
      : language === "kk" ? "Картада" : language === "en" ? "On map" : "На карте";
  return (
    <div className="forecast-legend">
      <div><strong>{legend.label}</strong><span>{legend.units}</span></div>
      <div className={`forecast-legend__epistemic ${isMl ? "is-ml" : ""}`}>{epistemicTag}</div>
      <b className={`forecast-legend__status is-${status}`}>{statusLabel}</b>
      <i style={{ background: legend.gradient }} />
      <div className="forecast-legend__ticks" aria-label={`${legend.minimum} – ${legend.maximum} ${legend.units}`}>
        {legend.ticks.map((tick) => (
          <span key={tick.value} style={{ left: `${tick.position}%` }} title={`${tick.label} ${legend.units}`}>
            {tick.label}
          </span>
        ))}
      </div>
      {legend.note && <p>{legend.note}</p>}
      {variableId === "wind_10m" && onWindFieldChange && (
        <div className="forecast-legend__modes">
          <button type="button" aria-pressed={windFieldEnabled} onClick={() => onWindFieldChange(true)}>
            {language === "kk" ? "Өріс + ағындар" : language === "en" ? "Field + flow" : "Поле + потоки"}
          </button>
          <button type="button" aria-pressed={!windFieldEnabled} onClick={() => onWindFieldChange(false)}>
            {language === "kk" ? "Тек ағындар" : language === "en" ? "Flow only" : "Только потоки"}
          </button>
        </div>
      )}
    </div>
  );
}
