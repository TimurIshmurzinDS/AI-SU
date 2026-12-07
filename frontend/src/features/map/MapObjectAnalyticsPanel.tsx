import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { analyticsApi } from "../../api/analytics";
import { mapApi, type MapFeature } from "../../api/map";
import {
  formatForecastProbability,
  formatShortDate,
  normalizeUiLang,
  type UiLang,
} from "../../utils/formatters";
import { normalizeStationDisplay } from "../../utils/stationNormalizer";
import "./MapObjectAnalyticsPanel.css";

interface Props {
  feature: MapFeature;
}

const KNOWN_PLANTS: Array<{ slug: string; lat: number; lon: number; stems: string[] }> = [
  { slug: "kapshagai", lat: 43.9222, lon: 77.0978, stems: ["капшаг", "қапшағ", "kapshag", "конаев"] },
  { slug: "moinak", lat: 43.1022, lon: 78.7801, stems: ["мойнак", "moynak", "moinak"] },
  { slug: "almaty_cascade", lat: 43.135, lon: 76.942, stems: ["алматинский каскад", "алэс", "большая алматинка", "гэс-1", "гэс-2 алмат"] },
  { slug: "korinskaya", lat: 44.855, lon: 78.725, stems: ["коринск", "korinsk"] },
  { slug: "karatal_cascade", lat: 45.01, lon: 78.38, stems: ["каратал", "karatal", "qaratal"] },
  { slug: "lepsy2", lat: 45.55, lon: 80.62, stems: ["лепс", "lepsy"] },
  { slug: "upper_baskan1", lat: 45.45, lon: 80.15, stems: ["баскан-1", "верхне-басканская гэс-1", "baskan 1"] },
  { slug: "upper_baskan23", lat: 45.42, lon: 80.18, stems: ["баскан-2", "баскан-3", "baskanpower"] },
  { slug: "aksu_hpp", lat: 45.38, lon: 79.48, stems: ["аксуйск", "аксу гэс"] },
  { slug: "kerbulak", lat: 44.18, lon: 76.95, stems: ["кербулак", "kerbulak"] },
];

function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const r = 6371;
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos((lat1 * Math.PI) / 180) *
      Math.cos((lat2 * Math.PI) / 180) *
      Math.sin(dLon / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(Math.min(1, a)));
}

function matchCatalogPlantSlug(feature: MapFeature): string | null {
  const label = `${feature.label || ""} ${(feature.aliases || []).join(" ")}`.toLowerCase();
  for (const item of KNOWN_PLANTS) {
    if (item.stems.some((s) => label.includes(s))) return item.slug;
  }
  if (Number.isFinite(feature.lat) && Number.isFinite(feature.lon)) {
    let bestSlug: string | null = null;
    let bestDist = 8.0; // within 8 km exact match
    for (const item of KNOWN_PLANTS) {
      const d = haversineKm(feature.lat, feature.lon, item.lat, item.lon);
      if (d < bestDist) {
        bestDist = d;
        bestSlug = item.slug;
      }
    }
    return bestSlug;
  }
  return null;
}

function extractInstalledCapacityMw(feature: MapFeature): number | null {
  for (const prop of feature.properties || []) {
    const k = String(prop.key || "").toLowerCase();
    const l = String(prop.label || "").toLowerCase();
    if (k.includes("capacity") || k.includes("power_mw") || l.includes("мощн")) {
      const raw = String(prop.value ?? "").replace(",", ".").replace(/[^\d.-]/g, "");
      const num = Number(raw);
      if (Number.isFinite(num) && num > 0) return num;
    }
  }
  return null;
}

function fmt(v: number | null | undefined, lang: UiLang, digits = 1): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return v.toLocaleString(lang === "en" ? "en-US" : "ru-RU", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function MapObjectAnalyticsPanel({ feature }: Props) {
  const { i18n } = useTranslation();
  const lang = normalizeUiLang(i18n.resolvedLanguage || i18n.language);

  const isHpp = feature.category === "hpp" || feature.type === "hydropower_plant";
  const matchedSlug = useMemo(() => (isHpp ? matchCatalogPlantSlug(feature) : null), [feature, isHpp]);
  const fallbackCapacityMw = useMemo(() => (isHpp ? extractInstalledCapacityMw(feature) : null), [feature, isHpp]);

  const [weatherPoint, setWeatherPoint] = useState<any>(null);
  const [weatherLoading, setWeatherLoading] = useState(false);

  const [plantDetail, setPlantDetail] = useState<any>(null);
  const [plantLoading, setPlantLoading] = useState(false);

  useEffect(() => {
    if (!Number.isFinite(feature.lat) || !Number.isFinite(feature.lon)) return;
    let active = true;
    const ctrl = new AbortController();
    setWeatherLoading(true);
    setWeatherPoint(null);
    mapApi
      .weatherMlPointForecast(feature.lat, feature.lon, ctrl.signal)
      .then((res) => {
        if (active) setWeatherPoint(res);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setWeatherLoading(false);
      });
    return () => {
      active = false;
      ctrl.abort();
    };
  }, [feature.lat, feature.lon]);

  useEffect(() => {
    if (!matchedSlug) {
      setPlantDetail(null);
      setPlantLoading(false);
      return;
    }
    let active = true;
    const ctrl = new AbortController();
    setPlantLoading(true);
    setPlantDetail(null);
    analyticsApi
      .hydropowerPotentialPlant(matchedSlug, { include_live_weather: true }, ctrl.signal)
      .then((res) => {
        if (active) setPlantDetail(res?.data ?? res);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setPlantLoading(false);
      });
    return () => {
      active = false;
      ctrl.abort();
    };
  }, [matchedSlug]);

  const fc = weatherPoint?.forecast;
  const nearestDisplay = useMemo(
    () => (fc ? normalizeStationDisplay(fc, lang) : null),
    [fc, lang],
  );
  const distKm = weatherPoint?.nearest_station_distance_km;

  // Express engineering estimate for national registry HPPs outside the 10-plant detailed digital twin
  const expressHpp = useMemo(() => {
    if (!isHpp || matchedSlug || !fallbackCapacityMw) return null;
    const cf = fallbackCapacityMw >= 20 ? 0.44 : 0.41;
    const annualGwh = (fallbackCapacityMw * 8760 * cf) / 1000;
    const firmP90Mw = fallbackCapacityMw * 0.27;
    const lcoe = fallbackCapacityMw >= 20 ? 0.052 : fallbackCapacityMw >= 5 ? 0.058 : 0.064;
    const co2Kt = annualGwh * 0.65;
    return { annualGwh, firmP90Mw, lcoe, co2Kt, cfPct: Math.round(cf * 100) };
  }, [isHpp, matchedSlug, fallbackCapacityMw]);

  const t4 = plantDetail?.tier4_ecological_sustainable_potential;
  const t3 = plantDetail?.tier3_economic_potential;
  const obsVal = t4?.historical_validation?.observed_mean_annual_gwh;
  const horizons: any[] = plantDetail?.live_weather_forecast?.horizons || [];
  const daily7d: any[] = Array.isArray(fc?.daily_7d) ? fc.daily_7d : [];
  const alerts: any[] = Array.isArray(fc?.active_alerts) ? fc.active_alerts : [];

  return (
    <div className="map-obj-analytics" data-testid="map-object-analytics">
      {/* 1. Hydropower Potential & Generation Forecast (for HPP features) */}
      {isHpp && (plantLoading || plantDetail || expressHpp) && (
        <section className="map-obj-analytics__section">
          <div className="map-obj-analytics__head">
            <h3>
              {lang === "kk"
                ? "Гидроэнергетикалық есеп және болжам"
                : lang === "en"
                  ? "Hydropower Assessment & Forecast"
                  : "Гидроэнергетический расчёт и прогноз"}
            </h3>
            <Link
              to={matchedSlug ? `/analytics?tab=hydro&plant=${encodeURIComponent(matchedSlug)}` : "/analytics?tab=hydro"}
              className="map-obj-analytics__link"
            >
              {lang === "kk" ? "Толық есеп" : lang === "en" ? "Full model" : "Полный расчёт"}
            </Link>
          </div>

          {plantLoading && <p className="map-obj-analytics__muted">Расчёт 4-уровневого потенциала…</p>}

          {plantDetail && t4 && t3 && (
            <>
              <div className="map-obj-analytics__kpis">
                <div>
                  <span>{lang === "en" ? "Potential T4" : "Потенциал Т4"}</span>
                  <strong>{fmt(t4.annual_sustainable_energy_gwh, lang, 1)} ГВт·ч</strong>
                </div>
                <div>
                  <span>{lang === "en" ? "Observed avg" : "Факт (ср. DWH)"}</span>
                  <strong>{obsVal != null ? `${fmt(obsVal, lang, 0)} ГВт·ч` : "—"}</strong>
                </div>
                <div>
                  <span>{lang === "en" ? "Firm P90" : "Мощность P90"}</span>
                  <strong>{fmt(t4.firm_power_p90_mw, lang, 1)} МВт</strong>
                </div>
                <div>
                  <span>LCOE</span>
                  <strong>${fmt(t3.lcoe_usd_kwh, lang, 4)}</strong>
                </div>
              </div>

              {horizons.length > 0 && (
                <div className="map-obj-analytics__table-wrap">
                  <div className="map-obj-analytics__subhead">
                    <span>
                      {lang === "en"
                        ? "Generation forecast P50 [P10–P90]"
                        : "Прогноз генерации P50 [P10–P90]"}
                    </span>
                    <span className="map-obj-analytics__note-tag">ML</span>
                  </div>
                  <table className="map-obj-analytics__table">
                    <thead>
                      <tr>
                        <th>{lang === "en" ? "Lead" : "Срок"}</th>
                        <th className="is-num">{lang === "en" ? "Power, MW" : "Мощность, МВт"}</th>
                        <th className="is-num">{lang === "en" ? "Inflow" : "Приток"}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {horizons.map((h: any) => (
                        <tr key={h.lead_hours}>
                          <td>+{h.lead_hours} ч</td>
                          <td className="is-num">
                            <strong>{fmt(h.power_p50_mw ?? h.forecast_power_mw, lang, 1)}</strong>{" "}
                            <small>
                              [{fmt(h.power_p10_mw ?? h.power_ci_low_mw, lang, 1)}–
                              {fmt(h.power_p90_mw ?? h.power_ci_high_mw, lang, 1)}]
                            </small>
                          </td>
                          <td className="is-num">{fmt(h.forecast_inflow_m3_s, lang, 1)} м³/с</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="map-obj-analytics__footnote">
                {lang === "en"
                  ? "Model estimate (CQR P10–P90 + snowmelt physics); not live SCADA telemetry."
                  : "Модельная оценка (CQR P10–P90 + физика стока); не телеметрия SCADA."}
              </p>
            </>
          )}

          {expressHpp && (
            <>
              <div className="map-obj-analytics__kpis">
                <div>
                  <span>{lang === "en" ? "Est. T4 (CF " + expressHpp.cfPct + "%)" : `Оценка Т4 (КИУМ ${expressHpp.cfPct}%)`}</span>
                  <strong>{fmt(expressHpp.annualGwh, lang, 1)} ГВт·ч/г</strong>
                </div>
                <div>
                  <span>{lang === "en" ? "Est. P90" : "Ориентир P90"}</span>
                  <strong>{fmt(expressHpp.firmP90Mw, lang, 2)} МВт</strong>
                </div>
                <div>
                  <span>{lang === "en" ? "Indicative LCOE" : "Ориентир LCOE"}</span>
                  <strong>${fmt(expressHpp.lcoe, lang, 3)}</strong>
                </div>
                <div>
                  <span>{lang === "en" ? "Avoided CO₂" : "Эффект CO₂"}</span>
                  <strong>−{fmt(expressHpp.co2Kt, lang, 1)} тыс. т</strong>
                </div>
              </div>
              <p className="map-obj-analytics__footnote">
                {lang === "en"
                  ? "Parametric estimate from registered capacity; full hydraulic head-loss & climate modeling available in Analytics."
                  : "Экспресс-оценка по паспортной мощности; точный 4-уровневый расчёт с напором и климатом — в разделе «Аналитика»."}
              </p>
            </>
          )}
        </section>
      )}

      {/* 2. Live Point Weather Forecast & 7-Day Outlook (for EVERY map object) */}
      <section className="map-obj-analytics__section">
        <div className="map-obj-analytics__head">
          <h3>
            {lang === "kk"
              ? "Нүктедегі ауа райы болжамы (7 күн)"
              : lang === "en"
                ? "Point Weather Forecast (7 days)"
                : "Прогноз погоды в точке (7 дней)"}
          </h3>
          <Link to="/analytics?tab=weather" className="map-obj-analytics__link">
            {lang === "kk" ? "Барлық болжам" : lang === "en" ? "All forecasts" : "Все прогнозы"}
          </Link>
        </div>

        {weatherLoading && (
          <p className="map-obj-analytics__muted">
            {lang === "en" ? "Loading weather forecast…" : "Загрузка прогноза погоды…"}
          </p>
        )}

        {!weatherLoading && fc && (
          <>
            <p className="map-obj-analytics__station-line">
              {nearestDisplay?.name || fc.station_name}
              {distKm != null ? ` · ${fmt(distKm, lang, 1)} км` : ""}
              {fc.valid_date_24h ? ` · ${formatShortDate(fc.valid_date_24h, lang)}` : ""}
            </p>

            <div className="map-obj-analytics__kpis">
              <div>
                <span>{lang === "en" ? "Temp +24h (min/max)" : "Темп. +24 ч (мин/макс)"}</span>
                <strong>
                  {fmt(fc.tavg_24h_c, lang, 1)} °C{" "}
                  <small>
                    ({fmt(fc.tmin_24h_c, lang, 0)}/{fmt(fc.tmax_24h_c, lang, 0)})
                  </small>
                </strong>
              </div>
              <div>
                <span>{lang === "en" ? "Precip / phase" : "Осадки / фаза"}</span>
                <strong>
                  {fmt(fc.prcp_24h_mm, lang, 1)} мм · {fc.precip_phase_24h || "—"}
                </strong>
              </div>
              <div>
                <span>{lang === "en" ? "Wind / RH" : "Ветер / влажн."}</span>
                <strong>
                  {fmt(fc.wspd_24h_ms, lang, 1)} м/с · {fmt(fc.rhum_24h_pct, lang, 0)}%
                </strong>
              </div>
              <div>
                <span>{lang === "en" ? "Pressure" : "Давление"}</span>
                <strong>{fmt(fc.pres_24h_hpa, lang, 0)} гПа</strong>
              </div>
            </div>

            {alerts.length > 0 && (
              <div className="map-obj-analytics__alerts">
                {alerts.slice(0, 3).map((al: any, i: number) => (
                  <div key={`${al.hazard_id}-${i}`} className="map-obj-analytics__alert-row">
                    <span>{al.label_ru}</span>
                    <strong>{formatForecastProbability(al.probability)}</strong>
                  </div>
                ))}
              </div>
            )}

            {daily7d.length > 0 && (
              <div className="map-obj-analytics__table-wrap">
                <table className="map-obj-analytics__table">
                  <thead>
                    <tr>
                      <th>{lang === "en" ? "Date" : "Дата"}</th>
                      <th className="is-num">{lang === "en" ? "Min / Max" : "Мин / Макс"}</th>
                      <th className="is-num">{lang === "en" ? "Precip" : "Осадки"}</th>
                      <th className="is-num">{lang === "en" ? "Wind" : "Ветер"}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {daily7d.slice(0, 7).map((d: any) => (
                      <tr key={d.date}>
                        <td>{formatShortDate(d.date, lang)}</td>
                        <td className="is-num">
                          {fmt(d.tmin_c, lang, 0)} / {fmt(d.tmax_c, lang, 0)} °C
                        </td>
                        <td className="is-num">{fmt(d.prcp_mm, lang, 1)} мм</td>
                        <td className="is-num">{fmt(d.wspd_ms, lang, 1)} м/с</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
