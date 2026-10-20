import assert from "node:assert/strict";
import test from "node:test";

import { buildWaterAgentContext } from "./agentContext.ts";

const forecast = {
  modelId: "gfs", runId: "gfs-20261020T00Z",
  variableId: "precipitation_rate", validTime: "2026-10-21T00:00:00Z",
};

test("canonical river carries explicit basin, model, time, layer and satellite IDs", () => {
  const result = buildWaterAgentContext({
    selection: { kind: "river", id: "river-ili", canonicalEntityId: "river-ili", label: "Или" },
    basinId: "BALKHASH_ALAKOL", forecast, satelliteProductId: `sat_${"1".repeat(24)}`,
    activeLayerIds: ["river_reaches", "forecast_precipitation"],
  });
  assert.equal(result?.selection.canonical_entity_id, "river-ili");
  assert.equal(result?.forecast?.run_id, "gfs-20261020T00Z");
  assert.equal(result?.forecast?.valid_time, "2026-10-21T00:00:00Z");
  assert.equal(result?.satellite_product_id, `sat_${"1".repeat(24)}`);
});

test("unresolved reach stays reference-only and HPP/reservoir paths remain typed", () => {
  const reach = buildWaterAgentContext({
    selection: { kind: "river", id: "reach-42", referenceFeatureId: "reach-42", label: "Участок" },
    activeLayerIds: [],
  });
  assert.equal(reach?.selection.reference_feature_id, "reach-42");
  assert.equal(reach?.selection.canonical_entity_id, undefined);

  for (const kind of ["hpp", "reservoir"]) {
    const context = buildWaterAgentContext({
      selection: { kind, id: `${kind}-1`, canonicalEntityId: `${kind}-1`, label: kind },
      activeLayerIds: [],
    });
    assert.equal(context?.selection.kind, kind);
  }
});

test("cleared selection returns null and debug or credential fields cannot leak", () => {
  assert.equal(buildWaterAgentContext({ selection: null, activeLayerIds: [] }), null);
  const result = buildWaterAgentContext({
    selection: { kind: "river", id: "river-ili", canonicalEntityId: "river-ili", label: "Или",
      token: "secret", debug: { sql: "select *" } },
    activeLayerIds: ["rivers", "../../secret", "rivers"],
    apiKey: "secret",
  });
  const serialized = JSON.stringify(result);
  assert.equal(serialized.includes("secret"), false);
  assert.deepEqual(result?.active_layer_ids, ["rivers"]);
});
