export interface InspectorEndpoint {
  entity_id: string;
  status?: string;
  blockers?: string[];
  profile?: Record<string, unknown> | null;
  observations?: Record<string, unknown>[];
  relations?: Record<string, unknown>[];
}

export interface InspectorBundle {
  profile: InspectorEndpoint;
  observations: InspectorEndpoint;
  network: InspectorEndpoint;
  now?: string;
}

export interface InspectorSection {
  id: "overview" | "measurements" | "topology" | "provenance";
  title: string;
  items: Record<string, unknown>[];
  blockers: string[];
}

function timestamp(row: Record<string, unknown>) {
  return String(row.observed_at ?? row.observation_date ?? row.datetime ?? "");
}

function latestMeasurements(rows: Record<string, unknown>[], now: string) {
  const sorted = [...rows].sort((left, right) => Date.parse(timestamp(right)) - Date.parse(timestamp(left)));
  const seen = new Set<string>();
  const result: Record<string, unknown>[] = [];
  for (const row of sorted) {
    const key = `${row.parameter ?? "unknown"}|${row.station_entity_id ?? row.station_name ?? "entity"}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const observed = Date.parse(timestamp(row));
    const reference = Date.parse(now);
    const freshness = Number.isFinite(observed) && Number.isFinite(reference)
      ? Math.max(0, Math.floor((reference - observed) / 86_400_000)) : null;
    result.push({
      ...row,
      label: `${row.parameter ?? "Показатель"} · ${row.station_name ?? "объект"}`,
      observed_at: timestamp(row),
      freshness_days: freshness,
    });
  }
  return result;
}

function topologyRelations(rows: Record<string, unknown>[]) {
  const priority = { UPSTREAM: 0, DOWNSTREAM: 1 } as Record<string, number>;
  return rows.map((row) => {
    const relation = String(row.direction ?? row.relation_type ?? "RELATED").toUpperCase();
    const direction = relation.includes("UPSTREAM") || relation.includes("TRIBUTARY")
      ? "UPSTREAM" : relation.includes("DOWNSTREAM") || relation.includes("FLOWS_INTO")
        ? "DOWNSTREAM" : "RELATED";
    return { ...row, direction };
  }).sort((left, right) => (priority[String(left.direction)] ?? 2) - (priority[String(right.direction)] ?? 2));
}

export function buildInspectorSections(bundle: InspectorBundle): InspectorSection[] {
  const now = bundle.now ?? new Date().toISOString();
  const profile = bundle.profile.profile ?? {};
  return [
    {
      id: "overview",
      title: "Обзор",
      items: [{ entity_id: bundle.profile.entity_id, ...profile }],
      blockers: [...(bundle.profile.blockers ?? [])],
    },
    {
      id: "measurements",
      title: "Измерения",
      items: latestMeasurements(bundle.observations.observations ?? [], now),
      blockers: [...(bundle.observations.blockers ?? [])],
    },
    {
      id: "topology",
      title: "Связи и течение",
      items: topologyRelations(bundle.network.relations ?? []),
      blockers: [...(bundle.network.blockers ?? [])],
    },
    {
      id: "provenance",
      title: "Источники",
      items: [{
        profile_status: bundle.profile.status ?? "UNKNOWN",
        observation_status: bundle.observations.status ?? "UNKNOWN",
        network_status: bundle.network.status ?? "UNKNOWN",
      }],
      blockers: [],
    },
  ];
}
