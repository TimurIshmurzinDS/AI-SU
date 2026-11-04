export interface SatelliteProduct {
  product_id: string;
  product_type: "SATELLITE_WATER_MASK" | string;
  display_name: string;
  acquisition_datetime: string;
  enabled_by_default: boolean;
  blockers: string[];
  warnings: string[];
  entity: { entity_id: string | null; canonical_name: string | null; status: string };
  quality: {
    processing: string;
    scientific_validation: string;
    scene_cloud_percent: number | null;
    scene_coverage_fraction: number | null;
    valid_pixel_fraction: number | null;
  };
  processing: { method: string; method_version?: string | null; parameters_hash?: string | null };
  roles: {
    analysis_zone?: { role: string; wording?: string };
    water_mask?: { role: string; href?: string };
    active_fire_observations?: { role: string; href?: string; feature_count?: number };
    surface_area_observation?: {
      role: string;
      quantity: string;
      metric?: string | null;
      value?: number | null;
      unit?: string | null;
    };
  };
  artifact: { artifact_id: string; checksum_sha256?: string | null };
  provenance: { provider?: string | null; collection?: string | null; source_url?: string | null };
}

export interface SatelliteLayerAvailability {
  layer_id: "satellite_water_extent" | "active_fire_observations" | string;
  state: "AVAILABLE" | "PRELIMINARY" | "BLOCKED";
  product_count: number;
  latest_acquisition_datetime: string | null;
  blockers: string[];
  quality: SatelliteProduct["quality"] | null;
  provenance: Array<{ provider: string | null; collection: string | null }>;
}

export interface SatelliteProductCatalog {
  schema_version: number;
  title: "Satellite products" | string;
  items: SatelliteProduct[];
  total: number;
  read_only: boolean;
  layer_availability?: SatelliteLayerAvailability[];
}

export interface SatelliteLayerDefinition {
  id: string;
  group: "satellite";
  title: string;
  enabled: boolean;
  date: string;
  dataUrl: string | null;
  scopeNote: string;
  blockers: string[];
  warnings: string[];
  validPixelFraction: number | null;
  cloudPercent: number | null;
  product: SatelliteProduct;
}

function trusted(product: SatelliteProduct) {
  return product.blockers.length === 0
    && product.quality.processing === "USABLE"
    && product.quality.scientific_validation.startsWith("VALIDATED");
}

function previewable(product: SatelliteProduct) {
  const hardBlockers = product.blockers.filter(
    (blocker) => blocker !== "SCIENTIFIC_VALIDATION_INCOMPLETE",
  );
  return hardBlockers.length === 0 && product.quality.processing === "USABLE";
}

function finiteOr(value: number | null | undefined, fallback: number) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

export function rankSatelliteProducts(products: SatelliteProduct[]) {
  return [...products].sort((left, right) => {
    const trust = Number(trusted(right)) - Number(trusted(left));
    if (trust) return trust;
    const valid = finiteOr(right.quality.valid_pixel_fraction, -1)
      - finiteOr(left.quality.valid_pixel_fraction, -1);
    if (valid) return valid;
    const cloud = finiteOr(left.quality.scene_cloud_percent, 101)
      - finiteOr(right.quality.scene_cloud_percent, 101);
    if (cloud) return cloud;
    const acquired = Date.parse(right.acquisition_datetime) - Date.parse(left.acquisition_datetime);
    if (acquired) return acquired;
    return left.product_id.localeCompare(right.product_id);
  });
}

export function buildSatelliteLayers(catalogue: SatelliteProductCatalog): SatelliteLayerDefinition[] {
  return rankSatelliteProducts(catalogue.items).map((product) => ({
    id: `satellite:${product.product_id}`,
    group: "satellite",
    title: `${product.display_name} · ${product.entity.canonical_name ?? "unlinked object"}`,
    enabled: trusted(product) && product.enabled_by_default && product.warnings.length === 0,
    date: product.acquisition_datetime,
    dataUrl: product.roles.water_mask?.href ?? product.roles.active_fire_observations?.href ?? null,
    scopeNote: product.roles.analysis_zone?.wording ?? "Validated observation extent",
    blockers: product.blockers,
    warnings: product.warnings,
    validPixelFraction: product.quality.valid_pixel_fraction,
    cloudPercent: product.quality.scene_cloud_percent,
    product,
  }));
}

export function isSatelliteLayerActivatable(layer: SatelliteLayerDefinition) {
  return previewable(layer.product) && Boolean(layer.dataUrl);
}

export function activatableSatelliteLayers(catalogue: SatelliteProductCatalog) {
  return buildSatelliteLayers(catalogue).filter(isSatelliteLayerActivatable);
}

export function layerAvailability(
  catalogue: SatelliteProductCatalog | null,
  layerId: string,
): SatelliteLayerAvailability | null {
  return catalogue?.layer_availability?.find((item) => item.layer_id === layerId) ?? null;
}

export function selectSatelliteProductForTime(
  products: SatelliteProduct[],
  timelineInstant: string,
) {
  const target = Date.parse(timelineInstant);
  if (!Number.isFinite(target)) return null;
  return rankSatelliteProducts(products)
    .filter(previewable)
    .map((product) => ({ product, distance: Math.abs(Date.parse(product.acquisition_datetime) - target) }))
    .filter((candidate) => Number.isFinite(candidate.distance))
    .sort((left, right) => left.distance - right.distance
      || left.product.product_id.localeCompare(right.product.product_id))[0]?.product ?? null;
}
