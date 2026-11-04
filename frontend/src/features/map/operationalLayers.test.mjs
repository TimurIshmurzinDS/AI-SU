import assert from "node:assert/strict";
import test from "node:test";

import { buildOperationalLayerGroups } from "./operationalLayers.ts";

const base = {
  counts: { hpp: 12, station: 31, reservoir: 8, lake: 14, other: 4, river: 220, river_point: 500 },
  enabled: new Set(["basins", "basin_labels", "reference_rivers", "reference_waterbodies", "hpp", "gauges"]),
  available: {
    basins: true,
    basin_labels: true,
    regions: true,
    reference_rivers: true,
    reference_waterbodies: true,
    satellite_products: false,
    relations: true,
  },
  blockers: { satellite_products: "Нет спутниковых продуктов для выбранной даты" },
  referenceHydroCounts: { river_reach: 62_331, lake_polygon: 12_381, reservoir_polygon: 9 },
  relationCount: 19,
  satelliteCount: 0,
};

test("operational catalogue is grouped by analyst task instead of provider", () => {
  const groups = buildOperationalLayerGroups(base);

  assert.deepEqual(groups.map(({ id }) => id), [
    "water", "boundaries", "observations", "satellite", "relations",
  ]);
  assert.ok(groups.flatMap(({ layers }) => layers).some(({ id }) => id === "reference_rivers"));
  assert.ok(groups.flatMap(({ layers }) => layers).some(({ id }) => id === "reference_waterbodies"));
  assert.ok(groups.flatMap(({ layers }) => layers).some(({ id }) => id === "basins"));
  assert.ok(groups.flatMap(({ layers }) => layers).some(({ id }) => id === "basin_labels"));
  assert.ok(groups.flatMap(({ layers }) => layers).some(({ id }) => id === "regions"));
  assert.ok(groups.every(({ title }) => !/QGIS|EO|STAC/i.test(title)));
});

test("layer counts and unavailable blockers are explicit", () => {
  const layers = buildOperationalLayerGroups(base).flatMap(({ layers }) => layers);

  assert.equal(layers.find(({ id }) => id === "hpp").count, 12);
  assert.equal(layers.find(({ id }) => id === "gauges").count, 31);
  assert.equal(layers.find(({ id }) => id === "reference_rivers").count, 62_331);
  assert.equal(layers.find(({ id }) => id === "reference_waterbodies").count, 12_390);
  const satellite = layers.find(({ id }) => id === "satellite_products");
  assert.equal(satellite.available, false);
  assert.match(satellite.blocker, /Нет спутниковых/);
});

test("national hydro layers never reuse the legacy canonical object counts", () => {
  const { referenceHydroCounts: _missingNationalCounts, ...withoutNationalHydro } = base;
  const layers = buildOperationalLayerGroups(withoutNationalHydro)
    .flatMap(({ layers: groupLayers }) => groupLayers);

  assert.equal(layers.find(({ id }) => id === "reference_rivers").count, 0);
  assert.equal(layers.find(({ id }) => id === "reference_waterbodies").count, 0);
});

test("availability disables a desired layer without erasing user intent", () => {
  const groups = buildOperationalLayerGroups({
    ...base,
    enabled: new Set([...base.enabled, "satellite_products"]),
  });
  const satellite = groups.flatMap(({ layers }) => layers)
    .find(({ id }) => id === "satellite_products");

  assert.equal(satellite.enabled, false);
  assert.equal(satellite.desiredEnabled, true);
});

test("an empty data layer is unavailable instead of looking like a working toggle", () => {
  const layers = buildOperationalLayerGroups({
    ...base,
    counts: { ...base.counts, other: 0 },
    enabled: new Set([...base.enabled, "other_structures"]),
  }).flatMap(({ layers: groupLayers }) => groupLayers);

  const structures = layers.find(({ id }) => id === "other_structures");
  assert.equal(structures.count, 0);
  assert.equal(structures.available, false);
  assert.equal(structures.enabled, false);
  assert.equal(structures.desiredEnabled, true);
});

test("operational layer catalogue can be rendered in Kazakh and English", () => {
  const kazakh = buildOperationalLayerGroups(base, "kk");
  assert.equal(kazakh.find(({ id }) => id === "water").title, "Су ресурстары");
  assert.equal(
    kazakh.flatMap(({ layers }) => layers).find(({ id }) => id === "reference_rivers").title,
    "Өзендер мен су ағындары",
  );

  const english = buildOperationalLayerGroups(base, "en");
  assert.equal(english.find(({ id }) => id === "boundaries").title, "Boundaries");
  assert.equal(
    english.flatMap(({ layers }) => layers).find(({ id }) => id === "gauges").title,
    "Hydrological gauges",
  );
});

