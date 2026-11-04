import assert from "node:assert/strict";
import test from "node:test";

import { findSatelliteEntities, satelliteEntityKind } from "./satelliteEntityPicker.ts";

const feature = (overrides = {}) => ({
  id: "reservoir-1",
  iri: "https://aiforenergy.kz/id/entity/reservoir-1",
  label: "Капшагайское водохранилище",
  aliases: ["Капчагай"],
  category: "reservoir",
  category_label: "Водохранилище",
  type: "Reservoir",
  lat: 43.8,
  lon: 77.1,
  source: "DWH",
  source_kind: "dwh",
  dataset: "objects",
  dataset_label: "Водные объекты",
  properties: [],
  ...overrides,
});

test("satellite object search accepts ordinary names and aliases, not canonical URLs", () => {
  const result = findSatelliteEntities([
    feature(),
    feature({ id: "river-1", label: "Или", aliases: ["Ile"], category: "river" }),
  ], "капчагай");

  assert.deepEqual(result.map((item) => item.id), ["reservoir-1"]);
});

test("satellite object search excludes non-water objects and entries without a usable identity", () => {
  const result = findSatelliteEntities([
    feature(),
    feature({ id: "hpp-1", label: "Шульбинская ГЭС", category: "hpp" }),
    feature({ id: "lake-no-iri", label: "Озеро", category: "lake", iri: undefined }),
  ], "");

  assert.deepEqual(result.map((item) => item.id), ["reservoir-1"]);
  assert.equal(satelliteEntityKind(result[0], "ru"), "Водохранилище");
  assert.equal(satelliteEntityKind(result[0], "kk"), "Су қоймасы");
  assert.equal(satelliteEntityKind(result[0], "en"), "Reservoir");
});
