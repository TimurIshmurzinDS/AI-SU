export type MonthRow = { month_label: string; average_value: number | null; minimum_value: number | null;
  maximum_value: number | null; valid_days: number; expected_days: number; conflicting_days: number;
  period_start: string | null; period_end: string | null };
export type RiverSeries = { key: string; station_id: string; station_name: string; parameter: string; unit: string; rows: MonthRow[] };
export const displayRiverUnit = (unit: string): string => ({ 'm3/s': 'м³/с', 'm³/s': 'м³/с', cm: 'см', m: 'м' } as Record<string, string>)[unit] ?? unit;
const object = (x: unknown): Record<string, unknown> => x && typeof x === 'object' ? x as Record<string, unknown> : {};
const finite = (x: unknown): number | null => {
  const value = typeof x === 'string' && /^[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(x) ? Number(x) : x;
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
};
export function riverSeries(content: unknown): RiverSeries[] {
  const root = object(content), evidence = object(root.evidence);
  if (object(root.demand).intent !== 'RIVER_WATER_STATISTICS' || !object(evidence.river).entity_id) return [];
  const stations = new Map((Array.isArray(evidence.stations) ? evidence.stations : []).map(object)
    .map(s => [String(s.station_entity_id), String(s.station_name || s.station_entity_id)]));
  const groups = new Map<string, RiverSeries>();
  for (const raw of Array.isArray(evidence.monthly_statistics) ? evidence.monthly_statistics : []) {
    const r = object(raw), id = String(r.entity_id), parameter = String(r.parameter_name), unit = String(r.unit || '');
    if (!stations.has(id) || !['discharge', 'water_level'].includes(parameter)) continue;
    const year = finite(r.year), month = finite(r.month);
    if (!year || !month || !Number.isInteger(year) || !Number.isInteger(month) || year < 1800 || year > 2200 || month < 1 || month > 12) return [];
    const key = JSON.stringify([id, parameter, unit]);
    if (!groups.has(key)) groups.set(key, { key, station_id: id, station_name: stations.get(id)!, parameter, unit, rows: [] });
    const group = groups.get(key)!, label = `${year}-${String(month).padStart(2, '0')}`;
    if (group.rows.some(x => x.month_label === label)) return [];
    const valid = finite(r.valid_days) ?? 0;
    group.rows.push({ month_label: label, average_value: valid > 0 ? finite(r.average_value) : null,
      minimum_value: valid > 0 ? finite(r.minimum_value) : null, maximum_value: valid > 0 ? finite(r.maximum_value) : null,
      valid_days: valid, expected_days: new Date(Date.UTC(year, month, 0)).getUTCDate(), conflicting_days: finite(r.conflicting_days) ?? 0,
      period_start: typeof r.period_start === 'string' ? r.period_start : null, period_end: typeof r.period_end === 'string' ? r.period_end : null });
  }
  for (const group of groups.values()) {
    group.rows.sort((a,b) => a.month_label.localeCompare(b.month_label));
    const byMonth = new Map(group.rows.map(r => [r.month_label, r]));
    const start = new Date(group.rows[0].month_label + '-01T00:00:00Z'), end = group.rows.at(-1)!.month_label;
    const rows: MonthRow[] = [];
    while (start.toISOString().slice(0,7) <= end) {
      const label = start.toISOString().slice(0,7);
      rows.push(byMonth.get(label) ?? { month_label: label, average_value: null, minimum_value: null, maximum_value: null,
        valid_days: 0, expected_days: new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth()+1, 0)).getUTCDate(), conflicting_days: 0, period_start: null, period_end: null });
      start.setUTCMonth(start.getUTCMonth()+1);
    }
    group.rows = rows;
  }
  return [...groups.values()];
}
