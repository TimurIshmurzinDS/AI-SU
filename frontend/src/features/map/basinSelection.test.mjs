import assert from "node:assert/strict";
import test from "node:test";

import { basinFilterQuery, toggleBasin } from "./basinSelection.ts";

const all = ["ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM"];

test("basins support independent multi-selection", () => {
  let selected = new Set(all);
  selected = toggleBasin(selected, "IRTYSH");
  selected = toggleBasin(selected, "ISHIM");

  assert.deepEqual([...selected].sort(), ["ARAL_SYRDARYA", "BALKHASH_ALAKOL"]);
  assert.equal(basinFilterQuery(selected, all), "ARAL_SYRDARYA,BALKHASH_ALAKOL");
});

test("all selected basins omit the backend filter and an empty selection hides the dataset", () => {
  assert.equal(basinFilterQuery(new Set(all), all), undefined);
  assert.equal(basinFilterQuery(new Set(), all), null);
});
