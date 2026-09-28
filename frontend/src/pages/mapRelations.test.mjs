import assert from "node:assert/strict";
import test from "node:test";

import { filterRenderedRelations, relationTouchesEntity } from "./mapRelations.ts";


const link = {
  id: "relation-1",
  source_iri: "urn:hpp",
  target_iri: "urn:station",
  relation_type: "HPP_STATION",
  geometry: { type: "LineString", coordinates: [[77, 43], [78, 44]] },
  map_status: "RENDERED",
};


test("relation filtering reconciles enabled types with rendered count", () => {
  assert.equal(filterRenderedRelations([link], true, new Set(["HPP_STATION"])).length, 1);
  assert.equal(filterRenderedRelations([link], true, new Set(["HPP_RIVER"])).length, 0);
  assert.equal(filterRenderedRelations([link], false, new Set(["HPP_STATION"])).length, 0);
  assert.equal(filterRenderedRelations([{ ...link, geometry: undefined }], true,
    new Set(["HPP_STATION"])).length, 0);
});


test("entity selection recognizes both evidence relation endpoints", () => {
  assert.equal(relationTouchesEntity(link, "urn:hpp"), true);
  assert.equal(relationTouchesEntity(link, "urn:station"), true);
  assert.equal(relationTouchesEntity(link, "urn:river"), false);
  assert.equal(relationTouchesEntity(link, null), false);
});
