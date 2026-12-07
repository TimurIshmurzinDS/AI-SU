import assert from "node:assert/strict";
import test from "node:test";
import { loadCatchments } from "./catchments.ts";

test("catchments consume all pages and preserve source IDs without canonical invention", async () => {
  const offsets = [];
  const result = await loadCatchments(async offset => {
    offsets.push(offset);
    return { status: "ok", count: 193, has_more: offset === 0,
      features: Array.from({ length: offset === 0 ? 100 : 93 }, (_, i) => ({ type: "Feature", id: `HydroBASINS:${offset+i}`, properties: { reference_feature_id: `HydroBASINS:${offset+i}` } })) };
  });
  assert.deepEqual(offsets, [0, 100]);
  assert.equal(result.features.length, 193);
  assert.equal(result.features[192].id, "HydroBASINS:192");
  assert.equal(result.features[0].properties.canonical_entity_id, undefined);
});
test("unavailable or repeated/incomplete pages cannot masquerade as full coverage", async () => {
  await assert.rejects(loadCatchments(async () => ({ status: "unavailable", features: [] })));
  await assert.rejects(loadCatchments(async () => ({ status: "ok", count: 193, has_more: true, features: [] })));
  await assert.rejects(loadCatchments(async () => ({ status: "ok", count: 193, has_more: false, features: [] })));
});
