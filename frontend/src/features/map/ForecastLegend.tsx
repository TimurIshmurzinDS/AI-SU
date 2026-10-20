const LEGENDS: Record<string, { label: string; units: string; gradient: string }> = {
  wind_10m: { label: "Скорость ветра", units: "м/с", gradient: "linear-gradient(90deg,#dbeafe,#06b6d4,#0f172a)" },
  air_temperature_2m: { label: "Температура на 2 м", units: "°C", gradient: "linear-gradient(90deg,#2563eb,#f8fafc,#f59e0b,#b91c1c)" },
  soil_temperature: { label: "Температура почвы", units: "°C", gradient: "linear-gradient(90deg,#1e40af,#a7f3d0,#92400e)" },
  precipitation_rate: { label: "Интенсивность осадков", units: "мм/ч", gradient: "linear-gradient(90deg,#e0f2fe,#0284c7,#172554)" },
  precipitation_accumulation: { label: "Накопленные осадки", units: "мм", gradient: "linear-gradient(90deg,#ecfeff,#0891b2,#164e63)" },
  mean_sea_level_pressure: { label: "Давление", units: "гПа", gradient: "linear-gradient(90deg,#7dd3fc,#f8fafc,#f59e0b)" },
  cloud_total: { label: "Облачность", units: "%", gradient: "linear-gradient(90deg,#e2e8f0,#64748b,#172033)" },
};

export function ForecastLegend({ variableId }: { variableId: string | null }) {
  if (!variableId) return null;
  const legend = LEGENDS[variableId] ?? { label: variableId, units: "", gradient: "linear-gradient(90deg,#dbeafe,#0e7490)" };
  return <div className="forecast-legend"><div><strong>{legend.label}</strong><span>{legend.units}</span></div><i style={{ background: legend.gradient }} /><div><small>мин.</small><small>макс.</small></div></div>;
}
