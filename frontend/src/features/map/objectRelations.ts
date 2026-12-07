export interface ObjectRelationsResponse {
  status?: string;
  relations?: Record<string, unknown>[];
  spatial_neighbors?: Record<string, unknown>[];
  spatial_query?: {radius_m?: number; limit?: number; truncated?: boolean};
  blockers?: string[];
}

const relationLabels: Record<string, string> = {
  LOCATED_ON_RIVER: 'Расположен на реке — документальная связь',
  USES_WATER_FROM: 'Использует воду водоёма — документальная связь',
  USES_RESERVOIR: 'Использует водохранилище — документальная связь',
  WITHIN_RIVER_PROTECTION_ZONE: 'В водоохранной зоне — документальная связь',
  SHARED_SOURCE_BACKED_CANONICAL_RIVER: 'Гидропост на общей реке — не подтверждение притока к ГЭС',
};
function named(value: unknown): string {
  const text = typeof value === 'string' ? value.trim() : '';
  return /название.*не установлено|без названия|unnamed|^Приток выше|^Следующий участок|^national:|^ent_|^\d+$/i.test(text) ? '' : text;
}
export function sourceUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  try { const url = new URL(value); return ['https:', 'http:'].includes(url.protocol) ? url.href : null; }
  catch { return null; }
}
export function objectRelationQuery(identity: string): {entity_id?: string; reference_feature_id?: string} {
  return /^national:(hydrorivers|hydrolakes):/.test(identity) || identity.startsWith('OSM:')
    ? {reference_feature_id: identity} : {entity_id: identity};
}
export function presentObjectRelations(data: ObjectRelationsResponse) {
  const relations = (data.relations ?? []).flatMap(row => {
    const label = relationLabels[String(row.relation_type)];
    const target = named(row.target_label);
    const provenance = row.provenance as Record<string, unknown> | undefined;
    const url = sourceUrl(provenance?.source_url);
    const chain = Array.isArray(provenance?.evidence_chain) ? provenance.evidence_chain : [];
    const localSources = chain.flatMap((item:Record<string,unknown>) => {
      if (sourceUrl(item.source_url) || !item.source_name || !item.canonical_relation_id || !item.source_locator) return [];
      const documents = (Array.isArray(item.source_documents) ? item.source_documents : []).filter(
        (doc:Record<string,unknown>) => typeof doc.sha256 === 'string' && /^[a-f0-9]{64}$/i.test(doc.sha256));
      return [{name:String(item.source_name),relationId:String(item.canonical_relation_id),locator:JSON.stringify(item.source_locator),documents}];
    });
    const sourceUrls = [...new Set([url, ...chain.map(item => sourceUrl((item as Record<string, unknown>).source_url))].filter((item):item is string=>!!item))];
    if (!label || !target || (!sourceUrls.length && !(row.relation_type === 'SHARED_SOURCE_BACKED_CANONICAL_RIVER' && localSources.length === 2))) return [];
    return [{id:String(row.id), label, source:named(row.source_label), target, via:named(row.via_label), sourceUrl:url, sourceUrls,localSources}];
  });
  const neighbors = (data.spatial_neighbors ?? []).flatMap(row => {
    const label = named(row.label);
    const distance = row.distance_m;
    if (!label || typeof distance !== 'number' || !Number.isFinite(distance) || distance < 0) return [];
    if (!['SPATIAL_INTERSECTION','SPATIAL_NEARBY'].includes(String(row.relation_type))) return [];
    return [{id:String(row.id), label, sourceUrl:sourceUrl(row.source_url),
      distance: row.relation_type === 'SPATIAL_INTERSECTION' ? 'Пересечение геометрий'
        : distance >= 1000 ? `${(distance / 1000).toFixed(2)} км` : `${Math.round(distance)} м`}];
  });
  return {relations, neighbors};
}
