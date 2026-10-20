import assert from "node:assert/strict";
import test from "node:test";

import { KAZAKHSTAN_BOUNDS, WORLD_MAP_BOUNDS, clampPointToKazakhstan, pointInKazakhstanBounds } from "./mapBounds.ts";
import { featureSymbol } from "./markers.ts";


test("Kazakhstan bounds reject outside-country interaction and clamp the view", () => {
  assert.deepEqual(KAZAKHSTAN_BOUNDS, [[40, 46], [56, 88]]);
  assert.deepEqual(WORLD_MAP_BOUNDS, [[-85, -180], [85, 180]]);
  assert.equal(pointInKazakhstanBounds(51.1, 71.4), true);
  assert.equal(pointInKazakhstanBounds(55.75, 37.61), false);
  assert.deepEqual(clampPointToKazakhstan(60, 100), [56, 88]);
});


test("symbols distinguish operational categories and selected river geometry", () => {
  const hpp = featureSymbol({ category: "hpp", geometry_type: "Point" }, false);
  const station = featureSymbol({ category: "station", geometry_type: "Point" }, false);
  const river = featureSymbol({ category: "river", geometry_type: "LineString" }, true);
  const representative = featureSymbol({ category: "river_point", geometry_type: "Point" }, false);
  assert.notEqual(hpp.shape, station.shape);
  assert.equal(river.weight, 6);
  assert.equal(representative.label, "Репрезентативная точка");
});
