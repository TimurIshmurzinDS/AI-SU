import assert from "node:assert/strict";
import test from "node:test";

import {
  filterRenderedRelations,
  relationArrowRotationDegrees,
  relationBearingDegrees,
  relationTouchesEntity,
} from "./mapRelations.ts";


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


test("relation direction is converted to a stable map-arrow bearing", () => {
  assert.equal(relationBearingDegrees(43, 77, 43, 78), 90);
  assert.equal(relationBearingDegrees(43, 77, 44, 77), 0);
  assert.ok(Math.abs(relationBearingDegrees(44, 78, 43, 77) - 216) < 2);
});


test("east-facing CSS arrow uses zero rotation for an eastbound relation", () => {
  assert.equal(relationArrowRotationDegrees(43, 77, 43, 78), 0);
  assert.equal(relationArrowRotationDegrees(43, 77, 44, 77), 270);
  assert.equal(relationArrowRotationDegrees(43, 78, 43, 77), 180);
});
