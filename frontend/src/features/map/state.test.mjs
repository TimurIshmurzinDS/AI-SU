import assert from "node:assert/strict";
import test from "node:test";

import {
  activeRenderableLayers,
  availableValidTimes,
  createMapWorkbenchState,
  effectiveSelectionTime,
  mapWorkbenchReducer,
} from "./state.ts";


const hydro = { id: "rivers", title: "Реки", group: "water", kind: "vector", available: true };
const wind = { id: "wind", title: "Ветер", group: "forecast", kind: "vector", available: true, exclusiveGroup: "forecast" };
const rain = { id: "rain", title: "Осадки", group: "forecast", kind: "raster", available: true, exclusiveGroup: "forecast" };
const capabilities = {
  schema_version: 1,
  generated_at: "2026-10-20T00:00:00Z",
  timeline_contract: "EXACT_DISCOVERED_VALID_TIMES",
  models: [
    { model_id: "gfs", label: "GFS", provider: "NOAA", runs: [{
      run_id: "gfs-00", run_time: "2026-10-20T00:00:00Z", status: "complete",
      available_from: "2026-10-20T00:00:00Z", available_to: "2026-11-05T00:00:00Z",
      lead_hours: [0, 3, 6], valid_times: ["2026-10-20T00:00:00Z", "2026-10-20T03:00:00Z", "2026-10-20T06:00:00Z"],
      variable_valid_times: {
        wind_10m: ["2026-10-20T00:00:00Z", "2026-10-20T03:00:00Z", "2026-10-20T06:00:00Z"],
        precipitation: ["2026-10-20T03:00:00Z", "2026-10-20T06:00:00Z"],
      },
      variables: ["wind_10m", "precipitation"], gaps: [], artifact_count: 6,
      unavailable_reasons: [], freshness: { age_hours: 1, stale: false, discovered_at: "2026-10-20T01:00:00Z" },
    }] },
    { model_id: "icon", label: "ICON", provider: "DWD", runs: [{
      run_id: "icon-00", run_time: "2026-10-20T00:00:00Z", status: "partial",
      available_from: "2026-10-20T00:00:00Z", available_to: "2026-10-20T02:00:00Z",
      lead_hours: [0, 1, 2], valid_times: ["2026-10-20T00:00:00Z", "2026-10-20T01:00:00Z", "2026-10-20T02:00:00Z"],
      variables: ["wind_10m"], gaps: [3], artifact_count: 2,
      unavailable_reasons: ["RUN_PARTIAL"], freshness: { age_hours: 1, stale: false, discovered_at: "2026-10-20T01:00:00Z" },
    }] },
  ],
};


test("catalogue refresh preserves opacity and user intent while disabling unavailable layers", () => {
  let state = createMapWorkbenchState([hydro]);
  state = mapWorkbenchReducer(state, { type: "SET_OPACITY", layerId: "rivers", opacity: 0.42 });
  state = mapWorkbenchReducer(state, { type: "TOGGLE_LAYER", layerId: "rivers", enabled: true });
  state = mapWorkbenchReducer(state, { type: "CATALOGUE_REFRESH", layers: [{ ...hydro, available: false, unavailableReason: "SOURCE_OFFLINE" }] });
  assert.equal(state.layers.rivers.opacity, 0.42);
  assert.equal(state.layers.rivers.desiredEnabled, true);
  assert.equal(state.layers.rivers.enabled, false);
});


test("forecast display layers are mutually exclusive", () => {
  let state = createMapWorkbenchState([wind, rain]);
  state = mapWorkbenchReducer(state, { type: "TOGGLE_LAYER", layerId: "wind", enabled: true });
  state = mapWorkbenchReducer(state, { type: "TOGGLE_LAYER", layerId: "rain", enabled: true });
  assert.deepEqual(activeRenderableLayers(state).map((layer) => layer.id), ["rain"]);
});


test("model switch uses exact discovered times and clamps to nearest valid instant", () => {
  let state = createMapWorkbenchState([wind], capabilities);
  state = mapWorkbenchReducer(state, { type: "SET_TIME", validTime: "2026-10-20T05:10:00Z" });
  assert.equal(effectiveSelectionTime(state), "2026-10-20T06:00:00Z");
  state = mapWorkbenchReducer(state, { type: "SET_MODEL", modelId: "icon" });
  assert.equal(state.forecast.selectedRunId, "icon-00");
  assert.equal(effectiveSelectionTime(state), "2026-10-20T02:00:00Z");
  assert.equal(availableValidTimes(state).length, 3);
});


test("variable switch exposes only times backed by published artifacts", () => {
  let state = createMapWorkbenchState([wind], capabilities);
  assert.equal(effectiveSelectionTime(state), "2026-10-20T00:00:00Z");

  state = mapWorkbenchReducer(state, { type: "SET_VARIABLE", variableId: "precipitation" });

  assert.deepEqual(availableValidTimes(state), [
    "2026-10-20T03:00:00Z", "2026-10-20T06:00:00Z",
  ]);
  assert.equal(effectiveSelectionTime(state), "2026-10-20T03:00:00Z");
});

test("pending weather choice survives capability polling and activates when a run arrives", () => {
  const registered = {
    ...capabilities,
    models: [{ model_id: "gfs", label: "GFS", provider: "NOAA", runs: [] }],
  };
  let state = createMapWorkbenchState([], registered);
  state = mapWorkbenchReducer(state, { type: "SET_VARIABLE", variableId: "wind_10m" });
  state = mapWorkbenchReducer(state, { type: "CAPABILITIES_REFRESH", capabilities: registered });
  assert.equal(state.forecast.selectedVariableId, "wind_10m");
  state = mapWorkbenchReducer(state, { type: "CAPABILITIES_REFRESH", capabilities });
  assert.equal(state.forecast.selectedRunId, "gfs-00");
  assert.equal(state.forecast.selectedVariableId, "wind_10m");
});


test("capability polling preserves an analyst-selected historical run", () => {
  const historicalRun = {
    ...capabilities.models[0].runs[0],
    run_id: "gfs-20261019T18Z",
    run_time: "2026-10-19T18:00:00Z",
  };
  const withHistory = {
    ...capabilities,
    models: [{
      ...capabilities.models[0],
      runs: [capabilities.models[0].runs[0], historicalRun],
    }],
  };
  let state = createMapWorkbenchState([], withHistory);
  state = mapWorkbenchReducer(state, { type: "SET_RUN", runId: historicalRun.run_id });
  state = mapWorkbenchReducer(state, { type: "CAPABILITIES_REFRESH", capabilities: withHistory });

  assert.equal(state.forecast.selectedRunId, historicalRun.run_id);
});


test("reduced motion stops and blocks timeline animation", () => {
  let state = createMapWorkbenchState([], capabilities);
  state = mapWorkbenchReducer(state, { type: "SET_PLAYING", playing: true });
  state = mapWorkbenchReducer(state, { type: "SET_REDUCED_MOTION", reduced: true });
  assert.equal(state.timelinePlaying, false);
  state = mapWorkbenchReducer(state, { type: "SET_PLAYING", playing: true });
  assert.equal(state.timelinePlaying, false);
});
