import type { Group, Row } from "./statistics";

export type Filter = { field: string; operator: string; value: string | number | boolean };
export type ExploreSpec = { dataset: string; fields: string[]; filters: Filter[];
  order_by: { field: string; direction: "asc" | "desc" }[]; limit: number; offset: number; selected_indices?: number[] };
export type ExploreResult = {
  dataset: string; columns: string[]; rows: Row[]; total_rows: number; group_fields: string[]; numeric_fields: string[];
  non_finite_cells: { index: number; fields: string[] }[]; datetime_fields: string[];
  spec: ExploreSpec; statistics: { scope: "full_filter"; status: string; row_count: number; groups: Group[];
    distribution_status: string; group_count: number; groups_truncated: boolean };
  method: Record<string, unknown>; warnings: string[]; query: { sql: string; parameters: Row };
  generated_at: string; snapshot_sha256: string;
};
