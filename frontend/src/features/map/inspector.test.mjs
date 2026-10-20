import assert from "node:assert/strict";
import test from "node:test";

import { buildInspectorSections } from "./inspector.ts";


test("inspector selects latest measurements and preserves station scope and sample metadata", () => {
  const sections = buildInspectorSections({
    profile: { entity_id: "ili", profile: { canonical_name: "Или", entity_type: "river" }, blockers: [] },
    observations: { entity_id: "ili", blockers: [], observations: [
      { observation_date: "2026-10-18", parameter: "water_level", value: 315, unit: "cm", station_name: "Капшагай" },
      { observation_date: "2026-10-20", parameter: "water_level", value: 321, unit: "cm", station_name: "Капшагай" },
      { observation_date: "2026-10-19", parameter: "dissolved_oxygen", value: 8.1, unit: "mg/L", station_name: "Баканас", sample_id: "sample-7", method: "ISO" },
    ] },
    network: { entity_id: "ili", blockers: [], relations: [] },
    now: "2026-10-20T12:00:00Z",
  });
  const measurements = sections.find((section) => section.id === "measurements");
  assert.equal(measurements.items[0].value, 321);
  assert.match(measurements.items[0].label, /Капшагай/);
  assert.equal(measurements.items[0].freshness_days, 0);
  assert.equal(measurements.items[1].sample_id, "sample-7");
});


test("inspector orders topology and publishes explicit missing-data blockers", () => {
  const sections = buildInspectorSections({
    profile: { entity_id: "river", profile: { canonical_name: "River" }, blockers: ["PROFILE_PARTIAL"] },
    observations: { entity_id: "river", observations: [], blockers: ["NO_OBSERVATIONS"] },
    network: { entity_id: "river", blockers: [], relations: [
      { relation_type: "DOWNSTREAM", target_name: "Lake" },
      { relation_type: "UPSTREAM", source_name: "Tributary" },
    ] },
    now: "2026-10-20T00:00:00Z",
  });
  const topology = sections.find((section) => section.id === "topology");
  assert.deepEqual(topology.items.map((item) => item.direction), ["UPSTREAM", "DOWNSTREAM"]);
  assert.deepEqual(sections.find((section) => section.id === "measurements").blockers, ["NO_OBSERVATIONS"]);
});
