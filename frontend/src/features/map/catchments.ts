export interface CatchmentProperties {
  reference_feature_id: string;
  source_feature_id?: string;
  source_name?: string;
  source_sha256?: string;
  boundary_sha256?: string;
  membership_method?: string;
  source_properties?: Record<string, unknown>;
  geoai_context?: unknown;
  geoai_context_projection?: { visible_total_count:number;returned_count:number;omitted_count:number;truncated:boolean;status?:string };
}
export type CatchmentFeature = GeoJSON.Feature<GeoJSON.Geometry, CatchmentProperties>;
export interface CatchmentPage {
  status: string;
  count: number | null;
  has_more: boolean;
  features: CatchmentFeature[];
  storage?: string;
  provenance?: unknown;
}
export async function loadCatchments(fetchPage: (offset: number) => Promise<CatchmentPage>) {
  const features: CatchmentFeature[] = [];
  const ids = new Set<string>();
  let first: CatchmentPage | undefined;
  for (let offset = 0; offset < 10_000;) {
    const page = await fetchPage(offset);
    if (!Array.isArray(page.features) || page.status === "unavailable") throw new Error("Catchment layer unavailable");
    first ??= page;
    if (page.count !== first.count || page.status !== first.status) throw new Error("Catchment publication changed during paging");
    for (const feature of page.features) {
      const id = feature.properties.reference_feature_id;
      if (!id || ids.has(id)) throw new Error("Duplicate or missing catchment reference ID");
      ids.add(id); features.push(feature);
    }
    if (!page.has_more) {
      if (page.count !== features.length) throw new Error("Incomplete catchment publication");
      return { ...first, type: "FeatureCollection" as const, features };
    }
    if (!page.features.length) throw new Error("Empty catchment page with continuation");
    offset += page.features.length;
  }
  throw new Error("Catchment pagination limit exceeded");
}
