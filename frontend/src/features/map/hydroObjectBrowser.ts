export interface HydroObjectBrowserMetricInput {
  mapCount: number;
  scopeCount: number;
  searchTotal: number;
  rowCount: number;
}

export function hydroObjectBrowserMetrics(input: HydroObjectBrowserMetricInput) {
  return {
    visibleOnMap: Math.max(0, input.mapCount),
    catalogueTotal: Math.max(input.searchTotal, input.scopeCount, input.mapCount),
    listedRows: Math.max(0, input.rowCount),
  };
}
