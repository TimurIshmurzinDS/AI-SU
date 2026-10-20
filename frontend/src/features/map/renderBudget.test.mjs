import assert from "node:assert/strict";
import test from "node:test";
import { performance } from "node:perf_hooks";

import { selectRenderableFeatures } from "./renderBudget.ts";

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
