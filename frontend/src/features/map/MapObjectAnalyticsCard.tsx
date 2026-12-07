import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { analyticsApi } from "../../api/analytics";
import { mapApi, type MapFeature } from "../../api/map";
import {
  formatForecastProbability,
  formatShortDate,
  type UiLang,
} from "../../utils/formatters";
import { normalizeStationDisplay } from "../../utils/stationNormalizer";
import "./MapObjectAnalyticsCard.css";

interface Props {
  feature: MapFeature;
  language: UiLang;
}

const KNOWN_PLANTS: Array<{
  slug: string;
  entityId: string;
  lat: number;
  lon: number;
  tokens: string[];
}> = [
  { slug: "kapshagai", entityId: "ent_5aeca723ccda530c987931dc336464fd", lat: 43.9222, lon: 77.0978, tokens: ["капшагай", "қапшағай", "kapshag", "qapshag"] },
  { slug: "moinak", entityId: "ent_7c4a2757383a577a86a6c6ec538a3570", lat: 43.1022, lon: 78.7801, tokens: ["мойнак", "moynak", "moinak"] },
  { slug: "almaty_cascade", entityId: "ent_607fffaa175b87a1859441bb3c581589", lat: 43.135, lon: 76.942, tokens: ["алматинский каскад", "алэс", "большая алматинка"] },
  { slug: "korinskaya", entityId: "ent_306704d951645b8a8f38e608c181c1d3", lat: 44.825, lon: 78.831, tokens: ["коринск", "korinsk"] },
  { slug: "karatal_cascade", entityId: "ent_karatal_cascade", lat: 44.91, lon: 78.42, tokens: ["каратальск", "каратал", "karatal"] },
  { slug: "lepsy2", entityId: "ent_lepsy2", lat: 45.48, lon: 80.22, tokens: ["лепсы-2", "лепсы 2", "lepsy"] },
  { slug: "upper_baskan1", entityId: "ent_upper_baskan1", lat: 45.32, lon: 80.15, tokens: ["верхне-баскан", "басканская гэс-1", "баскан-1"] },
  { slug: "upper_baskan23", entityId: "ent_upper_baskan23", lat: 45.36, lon: 80.18, tokens: ["баскан-2", "baskanpower"] },
  { slug: "aksu_hpp", entityId: "ent_aksu_hpp", lat: 45.28, lon: 79.45, tokens: ["аксу гэс", "aksu hpp"] },
  { slug: "kerbulak", entityId: "ent_kerbulak", lat: 44.08, lon: 76.95, tokens: ["кербулак", "kerbulak"] },
];

function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const r = 6371;
  const p1 = (lat1 * Math.PI) / 180;
  const p2 = (lat2 * Math.PI) / 180;
  const dp = ((lat2 - lat1) * Math.PI) / 180;
  const dl = ((lon2 - lon1) * Math.PI) / 180;
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(Math.min(1, a)));
}

function matchDetailedPlantSlug(feature: MapFeature): string | null {
  if (feature.category !== "hpp" && !String(feature.type || "").toLowerCase().includes("hydropower")) {
    return null;
  }
  const cid = String(feature.canonical_entity_id || feature.id || "");
  const label = [feature.label, ...(feature.aliases || [])].join(" ").toLowerCase();
  for (const p of KNOWN_PLANTS) {
    if (cid && cid === p.entityId) return p.slug;
    if (p.tokens.some((tok) => label.includes(tok))) return p.slug;
  }
  if (Number.isFinite(feature.lat) && Number.isFinite(feature.lon)) {
    let bestSlug: string | null = null;
    let bestKm = 12;
    for (const p of KNOWN_PLANTS) {
      const d = haversineKm(feature.lat, feature.lon, p.lat, p.lon);
      if (d < bestKm) {
        bestKm = d;
        bestSlug = p.slug;
      }
    }
    if (bestSlug) return bestSlug;
  }
  return null;
}

function extractInstalledCapacityMw(feature: MapFeature): number | null {
  for (const prop of feature.properties || []) {
    const k = String(prop.key || "").toLowerCase();
    const l = String(prop.label || "").toLowerCase();
    if (k.includes("capacity") || k.includes("power_mw") || l.includes("мощност")) {
      const num = Number(String(prop.value ?? "").replace(",", ".").replace(/[^\d.-]/g, ""));
      if (Number.isFinite(num) && num > 0) return num;
    }
  }
  return null;
}

function fmtNum(val: number | null | undefined, lang: UiLang, digits = 1): string {
  if (val == null || !Number.isFinite(val)) return "—";
  return val.toLocaleString(lang === "en" ? "en-US" : "ru-RU", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function MapObjectAnalyticsCard({ feature, language }: Props) {
  const isHpp = feature.category === "hpp" || String(feature.type || "").toLowerCase().includes("hydropower");
  const matchedSlug = useMemo(() => matchDetailedPlantSlug(feature), [feature]);
  const passportCapacityMw = useMemo(() => extractInstalledCapacityMw(feature), [feature]);

  const [weatherPoint, setWeatherPoint] = useState<any>(null);
  const [weatherLoading, setWeatherLoading] = useState(false);

  const [plantDetail, setPlantDetail] = useState<any>(null);
  const [plantLoading, setPlantLoading] = useState(false);

  useEffect(() => {
    if (!Number.isFinite(feature.lat) || !Number.isFinite(feature.lon)) {
      setWeatherPoint(null);
      return;
    }
    let active = true;
    const ctrl = new AbortController();
    setWeatherLoading(true);
    mapApi
      .weatherMlPointForecast(feature.lat, feature.lon, ctrl.signal)
      .then((res) => {
        if (active) setWeatherPoint(res);
      })
      .catch(() => {
        if (active) setWeatherPoint(null);
      })
      .finally(() => {
        if (active) setWeatherLoading(false);
      });
    return () => {
      active = false;
      ctrl.abort();
    };
  }, [feature.id, feature.lat, feature.lon]);

  useEffect(() => {
    if (!matchedSlug) {
      setPlantDetail(null);
      setPlantLoading(false);
      return;
    }
    let active = true;
    const ctrl = new AbortController();
    setPlantLoading(true);
    analyticsApi
      .hydropowerPotentialPlant(matchedSlug, { include_live_weather: true }, ctrl.signal)
      .then((res) => {
        if (active) setPlantDetail(res?.data ?? null);
      })
      .catch(() => {
        if (active) setPlantDetail(null);
      })
      .finally(() => {
        if (active) setPlantLoading(false);
      });
    return () => {
      active = false;
      ctrl.abort();
    };
  }, [matchedSlug]);

  const fc = weatherPoint?.forecast;
  const distKm = weatherPoint?.nearest_station_distance_km;
  const stationDisplay = fc ? normalizeStationDisplay(fc, language) : null;
  const activeAlerts: any[] = Array.isArray(fc?.active_alerts) ? fc.active_alerts.slice(0, 3) : [];
  const daily7d: any[] = Array.isArray(fc?.daily_7d) ? fc.daily_7d.slice(0, 7) : [];

  const t1 = plantDetail?.tier1_theoretical_potential;
  const t3 = plantDetail?.tier3_economic_potential;
  const t4 = plantDetail?.tier4_ecological_sustainable_potential;
  const lwHorizons: any[] = plantDetail?.live_weather_forecast?.horizons ?? [];
  const obsGwh = t4?.historical_validation?.observed_mean_annual_gwh;
  const obsErr = t4?.historical_validation?.relative_error_pct;

  // Indicative calculation for national registry HPPs without full hydraulic passport
  const indicativeHpp = useMemo(() => {
    if (!isHpp || matchedSlug || !passportCapacityMw) return null;
    const cfLow = 0.36;
    const cfHigh = 0.48;
    const gwhLow = (passportCapacityMw * 8760 * cfLow) / 1000;
    const gwhHigh = (passportCapacityMw * 8760 * cfHigh) / 1000;
    const p90Est = passportCapacityMw * 0.28;
    const co2Kt = (((gwhLow + gwhHigh) / 2) * 1000 * 0.65) / 1000;
    return { gwhLow, gwhHigh, p90Est, co2Kt };
  }, [isHpp, matchedSlug, passportCapacityMw]);

  return (
    <div className="map-obj-analytics" data-testid="map-object-analytics">
      {/* 1. Hydropower Potential & Operational Generation Forecast (for HPPs) */}
      {isHpp && (
        <section className="map-obj-card">
          <div className="map-obj-card__head">
            <div>
              <span className="map-obj-card__title">
                {language === "en"
                  ? "Hydropower analytics & forecast"
                  : language === "kk"
                    ? "Гидроэнергетикалық есеп және болжам"
                    : "Гидроэнергетический расчёт и прогноз"}
              </span>
              <span className="map-obj-card__sub">
                {matchedSlug
                  ? (language === "en" ? "4-tier physical model + CQR forecast" : "4-уровневая физическая модель + CQR")
                  : (language === "en" ? "Indicative estimate from registry capacity" : "Индикативная оценка по паспортной мощности")}
              </span>
            </div>
            <Link
              to={matchedSlug ? `/analytics?tab=hydro&plant=${encodeURIComponent(matchedSlug)}` : "/analytics?tab=hydro"}
              className="map-obj-card__link"
            >
              {language === "en" ? "Open analytics" : language === "kk" ? "Аналитика" : "В аналитику"}
            </Link>
          </div>

          {plantLoading && (
            <p className="map-obj-card__note" role="status">
              {language === "en" ? "Calculating hydropower model…" : "Выполняется расчёт модели ГЭС…"}
            </p>
          )}

          {!plantLoading && plantDetail && t4 && t3 && (
            <>
              <div className="map-obj-metrics">
                <div>
                  <span>{language === "en" ? "Potential T4" : "Потенциал Т4"}</span>
                  <strong>{fmtNum(t4.annual_sustainable_energy_gwh, language, 1)} ГВт·ч</strong>
                </div>
                <div>
                  <span>{language === "en" ? "Observed avg" : "Факт (ср.)"}</span>
                  <strong>
                    {obsGwh != null
                      ? `${fmtNum(obsGwh, language, 0)} ГВт·ч`
                      : `${fmtNum(t1?.annual_gross_energy_gwh, language, 0)} (Т1)`}
                  </strong>
                  {obsErr != null && (
                    <small>{obsErr >= 0 ? `+${fmtNum(obsErr, language, 1)}%` : `${fmtNum(obsErr, language, 1)}%`}</small>
                  )}
                </div>
                <div>
                  <span>{language === "en" ? "Firm P90" : "Мощность P90"}</span>
                  <strong>{fmtNum(t4.firm_power_p90_mw, language, 1)} МВт</strong>
                </div>
                <div>
                  <span>LCOE</span>
                  <strong>${fmtNum(t3.lcoe_usd_kwh, language, 4)}/кВт·ч</strong>
                </div>
              </div>

              {lwHorizons.length > 0 && (
                <div className="map-obj-subtable">
                  <div className="map-obj-subtable__label">
                    {language === "en"
                      ? "Generation forecast P50 [P10–P90] (ML, not SCADA)"
                      : "Прогноз генерации P50 [P10–P90] (прогноз ML, не SCADA)"}
                  </div>
                  <div className="map-obj-horizon-grid">
                    {lwHorizons.map((h) => (
                      <div key={h.lead_hours} className="map-obj-horizon-cell">
                        <span>+{h.lead_hours} ч</span>
                        <strong>{fmtNum(h.power_p50_mw ?? h.forecast_power_mw, language, 1)} МВт</strong>
                        <small>
                          {fmtNum(h.power_p10_mw ?? h.power_ci_low_mw, language, 0)}–
                          {fmtNum(h.power_p90_mw ?? h.power_ci_high_mw, language, 0)}
                        </small>
                      </div>
                    ))}
                  </div>
                  {lwHorizons[0]?.dispatch_regime_ru && (
                    <p className="map-obj-card__note">
                      {language === "en" ? "Regime: " : "Режим: "}
                      {lwHorizons[0].dispatch_regime_ru}
                    </p>
                  )}
                </div>
              )}
            </>
          )}

          {!plantLoading && !plantDetail && indicativeHpp && (
            <>
              <div className="map-obj-metrics">
                <div>
                  <span>{language === "en" ? "Installed" : "Руст (паспорт)"}</span>
                  <strong>{fmtNum(passportCapacityMw, language, 2)} МВт</strong>
                </div>
                <div>
                  <span>{language === "en" ? "Est. output (T4)" : "Оценка выработки"}</span>
                  <strong>
                    {fmtNum(indicativeHpp.gwhLow, language, 1)}–{fmtNum(indicativeHpp.gwhHigh, language, 1)} ГВт·ч
                  </strong>
                </div>
                <div>
                  <span>{language === "en" ? "Est. P90" : "Оценка P90"}</span>
                  <strong>~{fmtNum(indicativeHpp.p90Est, language, 2)} МВт</strong>
                </div>
                <div>
                  <span>{language === "en" ? "CO₂ offset" : "Снижение CO₂"}</span>
                  <strong>~{fmtNum(indicativeHpp.co2Kt, language, 1)} тыс. т</strong>
                </div>
              </div>
              <p className="map-obj-card__note">
                {language === "en"
                  ? "Indicative small-HPP range (CF 36–48%, LCOE $0.055–0.078/kWh). Use Analytics custom calculator for exact head & discharge."
                  : "Индикативный расчёт для МГЭС РК (КИУМ 36–48%, LCOE $0,055–0,078/кВт·ч). Для точного расчёта с напором и расходом откройте калькулятор в Аналитике."}
              </p>
            </>
          )}
        </section>
      )}

      {/* 2. Local Weather Forecast & Risks at Object Coordinates (ALL objects) */}
      <section className="map-obj-card">
        <div className="map-obj-card__head">
          <div>
            <span className="map-obj-card__title">
              {language === "en"
                ? "Local weather forecast (ML/NWP)"
                : language === "kk"
                  ? "Нысан нүктесіндегі ауа райы болжамы"
                  : "Прогноз погоды в точке объекта"}
            </span>
            {stationDisplay && (
              <span className="map-obj-card__sub">
                {stationDisplay.name}
                {distKm != null ? ` · ${fmtNum(distKm, language, 1)} км` : ""}
                {fc?.valid_date_24h ? ` · ${formatShortDate(fc.valid_date_24h, language)}` : ""}
              </span>
            )}
          </div>
          <Link to="/analytics?tab=weather" className="map-obj-card__link">
            {language === "en" ? "All forecasts" : language === "kk" ? "Болжамдар" : "Все прогнозы"}
          </Link>
        </div>

        {weatherLoading && !fc && (
          <p className="map-obj-card__note" role="status">
            {language === "en" ? "Loading local forecast…" : "Загрузка прогноза в точке…"}
          </p>
        )}

        {fc && (
          <>
            <div className="map-obj-horizon-grid">
              <div className="map-obj-horizon-cell">
                <span>+24 ч</span>
                <strong>{fmtNum(fc.tavg_24h_c, language, 1)} °C</strong>
                <small>
                  {fc.tmin_24h_c != null ? `мин. ${fmtNum(fc.tmin_24h_c, language, 1)} °C` : "—"}
                </small>
              </div>
              <div className="map-obj-horizon-cell">
                <span>+48 ч</span>
                <strong>{fmtNum(fc.tavg_48h_c, language, 1)} °C</strong>
                <small>
                  {fc.tavg_48h_q10_c != null
                    ? `${fmtNum(fc.tavg_48h_q10_c, language, 0)}…${fmtNum(fc.tavg_48h_q90_c, language, 0)}°`
                    : "P50"}
                </small>
              </div>
              <div className="map-obj-horizon-cell">
                <span>+72 ч</span>
                <strong>{fmtNum(fc.tavg_72h_c, language, 1)} °C</strong>
                <small>
                  {fc.tavg_72h_q10_c != null
                    ? `${fmtNum(fc.tavg_72h_q10_c, language, 0)}…${fmtNum(fc.tavg_72h_q90_c, language, 0)}°`
                    : "P50"}
                </small>
              </div>
            </div>

            <div className="map-obj-metrics map-obj-metrics--compact">
              <div>
                <span>{language === "en" ? "Precip / phase" : "Осадки / фаза"}</span>
                <strong>
                  {fmtNum(fc.prcp_24h_mm, language, 1)} мм · {fc.precip_phase_24h || "—"}
                </strong>
              </div>
              <div>
                <span>{language === "en" ? "Wind / RH" : "Ветер / влажн."}</span>
                <strong>
                  {fmtNum(fc.wspd_24h_ms, language, 1)} м/с · {fmtNum(fc.rhum_24h_pct, language, 0)}%
                </strong>
              </div>
            </div>

            {activeAlerts.length > 0 && (
              <ul className="map-obj-alerts">
                {activeAlerts.map((al, i) => (
                  <li key={`${al.hazard_id}-${i}`}>
                    <span>{al.label_ru}</span>
                    <strong>{formatForecastProbability(al.probability)}</strong>
                  </li>
                ))}
              </ul>
            )}

            {daily7d.length > 0 && (
              <details className="map-obj-7d">
                <summary>
                  {language === "en" ? "7-day forecast" : language === "kk" ? "7 күндік болжам" : "Прогноз на 7 дней"}
                </summary>
                <div className="map-obj-7d__list">
                  {daily7d.map((d) => (
                    <div key={d.date} className="map-obj-7d__row">
                      <span>{formatShortDate(d.date, language).slice(0, 5)}</span>
                      <strong>{fmtNum(d.tavg_c, language, 1)} °C</strong>
                      <small>
                        {fmtNum(d.tmin_c, language, 0)}…{fmtNum(d.tmax_c, language, 0)}°
                      </small>
                      <small>{fmtNum(d.prcp_mm, language, 1)} мм</small>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </>
        )}
      </section>
    </div>
  );
}
