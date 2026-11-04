export type Row = Record<string, unknown>;
export type Stats = { count: number; missing: number; non_finite: number; min: number | null; max: number | null;
  mean: number | null; median: number | null; std: number | null; q25: number | null; q75: number | null };
export type Group = { group: Row; row_count: number; fields: Record<string, Stats> };

export function analyticalRows(rows: Row[], cells: { index: number; fields: string[] }[]): Row[] {
  const result = rows.map(row => ({ ...row }));
  for (const cell of cells) for (const field of cell.fields) if (result[cell.index]) result[cell.index]![field] = Number.NaN;
  return result;
}

export function temporalSeries(rows: Row[], measure: string, date: string): { x: string; value: number | null }[] {
  return rows.filter(r => r[date] != null).map(r => ({ x: String(r[date]),
    value: typeof r[measure] === "number" && Number.isFinite(r[measure]) ? r[measure] as number : null,
  })).sort((a, b) => a.x.localeCompare(b.x));
}

export function profileSelection(rows: Row[], numeric: string[], groupFields: string[]): Group[] {
  const buckets = new Map<string, Row[]>();
  for (const row of rows) {
    const key = JSON.stringify(groupFields.map(f => row[f]));
    buckets.set(key, [...(buckets.get(key) ?? []), row]);
  }
  return [...buckets.values()].map(members => ({
    group: Object.fromEntries(groupFields.map(f => [f, members[0]![f]])), row_count: members.length,
    fields: Object.fromEntries(numeric.map(field => {
      const values = members.map(r => r[field]).filter((v): v is number => typeof v === "number" && Number.isFinite(v)).sort((a, b) => a - b);
      const n = values.length;
      const quantile = (p: number) => {
        const i = (n - 1) * p, lo = Math.floor(i), t = i - lo;
        return n ? values[lo]! * (1 - t) + values[Math.ceil(i)]! * t : null;
      };
      const mean = n ? values.reduce((sum, v) => sum + v / n, 0) : null;
      const scale = n ? Math.max(Math.abs(values[0]!), Math.abs(values[n - 1]!)) || 1 : 1;
      return [field, { count: n, missing: members.filter(r => r[field] === null || r[field] === undefined).length,
        non_finite: members.filter(r => r[field] != null && (typeof r[field] !== "number" || !Number.isFinite(r[field]))).length,
        min: values[0] ?? null, max: values[n - 1] ?? null, mean, median: quantile(.5),
        std: n ? Math.sqrt(values.reduce((sum, v) => sum + ((v / scale - mean! / scale) ** 2) / n, 0)) * scale : null,
        q25: quantile(.25), q75: quantile(.75) }];
    })),
  }));
}

export function csvExport(columns: string[], rows: Row[]): string {
  const cell = (value: unknown) => {
    let str = value == null ? "" : typeof value === "object" ? JSON.stringify(value) : String(value);
    if (typeof value === "string" && /^[\s]*[=+\-@]/.test(str)) str = "'" + str;
    return /[",\r\n]/.test(str) ? `"${str.replaceAll('"', '""')}"` : str;
  };
  return [columns.map(cell).join(","), ...rows.map(row => columns.map(c => cell(row[c])).join(","))].join("\r\n");
}
