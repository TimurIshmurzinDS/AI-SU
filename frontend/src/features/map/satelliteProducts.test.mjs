import assert from "node:assert/strict";
import test from "node:test";

import {
  activatableSatelliteLayers,
  buildSatelliteLayers,
  layerAvailability,
  rankSatelliteProducts,
  selectSatelliteProductForTime,
} from "./satelliteProducts.ts";


function product(overrides = {}) {
  return {
    product_id: "sat_alpha",
    product_type: "SATELLITE_WATER_MASK",
    display_name: "Satellite water extent",
    acquisition_datetime: "2026-05-12T06:00:00Z",
    enabled_by_default: true,
    blockers: [],
    warnings: [],
    entity: { entity_id: "river-1", canonical_name: "Ili", status: "ACTIVE" },
    quality: {
      processing: "USABLE",
      scientific_validation: "VALIDATED_REFERENCE",
      scene_cloud_percent: 8,
      scene_coverage_fraction: 0.96,
      valid_pixel_fraction: 0.91,
    },
    processing: { method: "NDWI", method_version: "2" },
    roles: {
      analysis_zone: {
        role: "BOUNDED_RIVER_ANALYSIS_CORRIDOR",
        wording: "Bounded river analysis corridor — not the full river area",
      },
      water_mask: { role: "DERIVED_WATER_MASK", href: "/api/eo/artifacts/a" },
      surface_area_observation: {
        role: "SATELLITE_OBSERVATION", quantity: "SURFACE_AREA_NOT_VOLUME",
        metric: "surface_area", value: 12.4, unit: "km2",
      },
    },
    artifact: { artifact_id: "a", checksum_sha256: "abc" },
    provenance: { provider: "Copernicus", collection: "sentinel-2-l2a" },
    ...overrides,
  };
}


test("ranks trusted high-coverage products before blocked or cloudy products", () => {
  const blocked = product({ product_id: "sat_blocked", blockers: ["SCIENTIFIC_VALIDATION_INCOMPLETE"] });
  const cloudy = product({
    product_id: "sat_cloudy",
    quality: { ...product().quality, scene_cloud_percent: 80, valid_pixel_fraction: 0.7 },
  });
  const ranked = rankSatelliteProducts([blocked, cloudy, product()]);
  assert.deepEqual(ranked.map((item) => item.product_id), ["sat_alpha", "sat_cloudy", "sat_blocked"]);
});


test("builds a disabled analyst layer for products with blockers", () => {
  const layers = buildSatelliteLayers({
    schema_version: 1, title: "Satellite products", total: 1, read_only: true,
    items: [product({ blockers: ["PRODUCT_UNUSABLE"] })],
  });
  assert.equal(layers[0].group, "satellite");
  assert.equal(layers[0].enabled, false);
  assert.equal(layers[0].dataUrl, "/api/eo/artifacts/a");
  assert.match(layers[0].scopeNote, /not the full river area/i);
});


test("preset availability excludes blocked and non-renderable satellite products", () => {
  const catalogue = {
    schema_version: 1, title: "Satellite products", total: 3, read_only: true,
    items: [
      product({ product_id: "blocked", blockers: ["PRODUCT_UNUSABLE"] }),
      product({ product_id: "missing-artifact", roles: {} }),
      product({ product_id: "ready" }),
    ],
  };
  assert.deepEqual(
    activatableSatelliteLayers(catalogue).map((layer) => layer.product.product_id),
    ["ready"],
  );
});


test("usable computed products can be previewed without pretending they are validated", () => {
  const preliminary = product({
    product_id: "computed-preview",
    enabled_by_default: false,
    blockers: ["SCIENTIFIC_VALIDATION_INCOMPLETE"],
    quality: {
      ...product().quality,
      scientific_validation: "COMPUTED_UNVALIDATED",
    },
  });
  const layer = buildSatelliteLayers({
    schema_version: 1, title: "Satellite products", total: 1, read_only: true,
    items: [preliminary],
  })[0];

  assert.equal(layer.enabled, false);
  assert.deepEqual(activatableSatelliteLayers({
    schema_version: 1, title: "Satellite products", total: 1, read_only: true,
    items: [preliminary],
  }).map((item) => item.product.product_id), ["computed-preview"]);
  assert.equal(
    selectSatelliteProductForTime([preliminary], "2026-05-12T12:00:00Z")?.product_id,
    "computed-preview",
  );
});


test("selects the closest acquisition deterministically for the shared timeline", () => {
  const earlier = product({ product_id: "sat_earlier", acquisition_datetime: "2026-05-10T06:00:00Z" });
  const later = product({ product_id: "sat_later", acquisition_datetime: "2026-05-14T06:00:00Z" });
  assert.equal(
    selectSatelliteProductForTime([later, earlier], "2026-05-11T06:00:00Z")?.product_id,
    "sat_earlier",
  );
});


test("reads explicit layer availability and keeps the backend blocker", () => {
  const catalogue = {
    schema_version: 2, title: "Satellite products", total: 0, read_only: true, items: [],
    layer_availability: [{
      layer_id: "active_fire_observations", state: "BLOCKED", product_count: 0,
      latest_acquisition_datetime: null, blockers: ["ACTIVE_FIRE_ARTIFACT_NOT_PUBLISHED"],
      quality: null, provenance: [],
    }],
  };
  assert.deepEqual(layerAvailability(catalogue, "active_fire_observations"), catalogue.layer_availability[0]);
});


test("builds an activatable observed fire layer from a real published artifact", () => {
  const fire = product({
    product_id: "sat_fire",
    product_type: "SATELLITE_ACTIVE_FIRE",
    display_name: "Active fire observations",
    roles: { active_fire_observations: { role: "OBSERVED_ACTIVE_FIRE", href: "/api/eo/observations/active-fires" } },
  });
  const layer = buildSatelliteLayers({
    schema_version: 2, title: "Satellite products", total: 1, read_only: true, items: [fire],
    layer_availability: [],
  })[0];
  assert.equal(layer.dataUrl, "/api/eo/observations/active-fires");
  assert.equal(layer.enabled, true);
});
