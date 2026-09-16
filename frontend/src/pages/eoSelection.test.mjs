import assert from "node:assert/strict";
import test from "node:test";

import { blockerCode, canonicalEntityId, executionState, isReservoirSelection, selectionState } from "./eoSelection.ts";

const reservoir = {
  id: "kg:reservoir", iri: "https://aiforenergy.kz/id/entity/ent_reservoir",
  type: "Reservoir", category: "reservoir", source_kind: "graphdb",
};
const hpp = { ...reservoir, id: "kg:hpp", type: "HydropowerPlant", category: "hpp" };
const lake = { ...reservoir, id: "kg:lake", type: "Lake", category: "lake" };
const river = { ...reservoir, id: "kg:river", type: "River", category: "river" };

test("selection states distinguish missing selection, unsupported type, and canonical ID", () => {
  assert.equal(selectionState(null, null, null), "NO_ENTITY_SELECTED");
  assert.equal(selectionState(hpp, null, null), "UNSUPPORTED_ENTITY_TYPE");
  assert.equal(selectionState({ ...reservoir, iri: undefined }, null, null), "CANONICAL_RESERVOIR_REQUIRED");
  assert.equal(canonicalEntityId(reservoir.iri), "ent_reservoir");
});

test("Reservoir remains plannable without a polygon and surfaces backend reason", () => {
  assert.equal(selectionState(reservoir, null, null), "AOI_NOT_CHECKED");
  assert.equal(selectionState(reservoir, null, { state: "BLOCKED", reason: "MISSING_GEOMETRY" }), "MISSING_GEOMETRY");
  assert.equal(selectionState(reservoir, null, { state: "BLOCKED", reason: "CANONICAL_RESERVOIR_REQUIRED" }), "CANONICAL_RESERVOIR_REQUIRED");
});

test("Lake is a supported water body but a station is not", () => {
  assert.equal(selectionState(lake, null, null), "AOI_NOT_CHECKED");
  assert.equal(selectionState(hpp, null, null), "UNSUPPORTED_ENTITY_TYPE");
  assert.equal(selectionState(lake, null, { state: "BLOCKED", reason: "MISSING_GEOMETRY" }), "MISSING_GEOMETRY");
});

test("River is plannable through an explicit analysis zone", () => {
  assert.equal(selectionState(river, null, null), "AOI_NOT_CHECKED");
  assert.equal(selectionState(river, null, { state: "BLOCKED", reason: "MISSING_ANALYSIS_ZONE" }), "MISSING_ANALYSIS_ZONE");
  assert.equal(selectionState(river, null, {
    state: "READY", aoi: { geometry_id: "zone-river", aoi_role: "EO_ANALYSIS_ZONE" },
  }), "AOI_READY");
});

test("all asserted rdf types, not arbitrary display type, determine Reservoir support", () => {
  const detail = { iri: reservoir.iri, type: "HydropowerPlant", properties: [
    { predicate: "rdf#type", value: "https://aiforenergy.kz/ontology/Reservoir" },
    { predicate: "rdf#type", value: "https://aiforenergy.kz/ontology/HydropowerPlant" },
  ] };
  assert.equal(isReservoirSelection(hpp, detail), true);
});

test("execution requires validated AOI and confirmed raster access", () => {
  const readyPlan = { state: "READY", aoi: { geometry_id: "geom-test" } };
  assert.equal(selectionState(reservoir, null, readyPlan), "AOI_READY");
  assert.equal(executionState("AOI_READY", readyPlan, { asset_access_ready: false }), "RASTER_ACCESS_NOT_READY");
  assert.equal(executionState("AOI_READY", readyPlan, { asset_access_ready: true }), "EXECUTABLE");
  assert.equal(executionState("MISSING_GEOMETRY", readyPlan, { asset_access_ready: true }), null);
  assert.equal(blockerCode("AOI_READY", "EXECUTABLE", readyPlan), null);
  assert.equal(blockerCode("AOI_READY", "RASTER_ACCESS_NOT_READY", readyPlan), "RASTER_ACCESS_NOT_READY");
  assert.equal(blockerCode("MISSING_GEOMETRY", null, { state: "BLOCKED", reason: "MISSING_GEOMETRY" }), "MISSING_GEOMETRY");
});
