import assert from "node:assert/strict";
import test from "node:test";
import { graphCounter } from "./dataLakeCounters.ts";

test("GraphDB counters display zero and distinguish unavailable from loading", () => {
  assert.equal(graphCounter(0, "ready"), "0");
  assert.equal(graphCounter(11700, "ready"), "11 700");
  assert.equal(graphCounter(undefined, "loading"), "Загрузка…");
  assert.equal(graphCounter(0, "error"), "Недоступно");
});
