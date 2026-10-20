import assert from "node:assert/strict";
import test from "node:test";
import { performance } from "node:perf_hooks";

import { buildDisplayItems, selectRenderableFeatures, shouldRenderPointSymbol } from "./renderBudget.ts";

const makeFeature = (index, category = "river_point") => ({
  id: `feature-${index}`,
  label: `Объект ${index}`,
  type: category,
  category,
  category_label: category,
  lat: 40.6 + (index % 120) * 0.125,
  lon: 46.6 + (index % 320) * 0.125,
  source: "fixture",
  source_kind: "dwh",
  dataset: "performance",
  dataset_label: "Performance fixture",
  properties: [],
});

test("bounds and a deterministic budget keep 10k reaches plus 2k points interactive", () => {
  const features = [
    ...Array.from({ length: 10_000 }, (_, index) => makeFeature(index, "river")),
    ...Array.from({ length: 2_000 }, (_, index) => makeFeature(index + 10_000, "station")),
  ];
  const categories = new Set(["river", "station"]);
  const started = performance.now();
  const first = selectRenderableFeatures(features, categories, [46.5, 40.5, 87.5, 55.8], {
    maxPoints: 2_000,
    selectedId: "feature-11999",
  });
  const duration = performance.now() - started;
  const second = selectRenderableFeatures(features, categories, [46.5, 40.5, 87.5, 55.8], {
    maxPoints: 2_000,
    selectedId: "feature-11999",
  });

  assert.ok(duration < 100, `selection took ${duration.toFixed(1)} ms`);
  assert.ok(first.length <= 2_000);
  assert.ok(first.some((feature) => feature.id === "feature-11999"));
  assert.deepEqual(first.map(({ id }) => id), second.map(({ id }) => id));
});

test("category and viewport filters are applied before the render budget", () => {
  const features = [
    makeFeature(1, "station"),
    { ...makeFeature(2, "river"), lat: 60, lon: 95 },
    makeFeature(3, "river"),
  ];
  const result = selectRenderableFeatures(features, new Set(["river"]), [46.5, 40.5, 87.5, 55.8]);
  assert.deepEqual(result.map(({ id }) => id), ["feature-3"]);
});

test("physical geometry and national river fallbacks are not duplicated as point symbols", () => {
  const physicalRiver = {
    ...makeFeature(1, "river"),
    geometry_role: "PHYSICAL_GEOMETRY",
    geometry_type: "LineString",
    geometry: { type: "LineString", coordinates: [[70, 45], [71, 46]] },
  };
  assert.equal(shouldRenderPointSymbol(physicalRiver, 10), false);
  assert.equal(shouldRenderPointSymbol(makeFeature(2, "river_point"), 5), false);
  assert.equal(shouldRenderPointSymbol(makeFeature(2, "river_point"), 9), true);
});

test("national overview is geometry-first and emits no point or cluster scatter", () => {
  const features = Array.from({ length: 100 }, (_, index) => ({
    ...makeFeature(index, index % 2 ? "station" : "hpp"),
    lat: 48 + (index % 3) * 0.01,
    lon: 68 + (index % 3) * 0.01,
  }));
  const items = buildDisplayItems(
    features,
    new Set(["station", "hpp"]),
    [46.5, 40.5, 87.5, 55.8],
    5,
  );

  assert.deepEqual(items, []);
});

test("selected asset remains an individual semantic symbol at national zoom", () => {
  const features = Array.from({ length: 30 }, (_, index) => ({
    ...makeFeature(index, "station"), lat: 50, lon: 70,
  }));
  const items = buildDisplayItems(
    features,
    new Set(["station"]),
    [46.5, 40.5, 87.5, 55.8],
    5,
    { selectedId: "feature-17" },
  );

  assert.equal(items.length, 1);
  assert.equal(items[0].kind, "feature");
  assert.equal(items[0].feature.id, "feature-17");
});

test("regional zoom reveals individual semantic assets without cluster bubbles", () => {
  const features = Array.from({ length: 30 }, (_, index) => ({
    ...makeFeature(index, index % 2 ? "station" : "hpp"), lat: 50, lon: 70,
  }));
  const items = buildDisplayItems(
    features,
    new Set(["station", "hpp"]),
    [46.5, 40.5, 87.5, 55.8],
    7,
  );

  assert.equal(items.length, 30);
  assert.ok(items.every(({ kind }) => kind === "feature"));
});
