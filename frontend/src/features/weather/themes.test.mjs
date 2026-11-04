import assert from "node:assert/strict";
import test from "node:test";

import { weatherThemesForRun } from "./themes.ts";

const run = {
  run_id: "gfs-20261020T00Z",
  run_time: "2026-10-20T00:00:00Z",
  status: "complete",
  available_from: "2026-10-20T00:00:00Z",
  available_to: "2026-11-05T00:00:00Z",
  lead_hours: [0, 384],
  valid_times: ["2026-10-20T00:00:00Z", "2026-11-05T00:00:00Z"],
  variables: [
    "wind_10m", "precipitation_rate", "precipitation_accumulation",
    "air_temperature_2m", "soil_temperature", "cloud_total",
    "mean_sea_level_pressure", "relative_humidity", "snow_depth", "cape",
  ],
  gaps: [],
  artifact_count: 20,
  unavailable_reasons: [],
  freshness: { age_hours: 1, stale: false, discovered_at: "2026-10-20T01:00:00Z" },
};

test("catalogue is grouped into professional analyst themes", () => {
  const themes = weatherThemesForRun(run);
  assert.deepEqual(themes.map((theme) => theme.id), [
    "weather", "soil", "fire", "snow_ice", "hydrometeorology",
  ]);
  assert.equal(themes.find((theme) => theme.id === "weather").layers.some((layer) => layer.variableId === "wind_10m"), true);
  assert.equal(themes.find((theme) => theme.id === "soil").layers.some((layer) => layer.variableId === "soil_temperature"), true);
});

test("availability is derived from the exact selected run", () => {
  const themes = weatherThemesForRun(run);
  const weather = themes.find((theme) => theme.id === "weather");
  const lightning = weather.layers.find((layer) => layer.id === "lightning");
  assert.equal(lightning.available, false);
  assert.match(lightning.blocker, /выбранном запуске/i);

  const soil = themes.find((theme) => theme.id === "soil");
  assert.equal(soil.layers.find((layer) => layer.id === "soil_temperature").available, true);
});

test("forecast fire danger and observed fires are not conflated", () => {
  const unavailable = weatherThemesForRun(run);
  const fire = unavailable.find((theme) => theme.id === "fire");
  assert.equal(fire.layers.find((layer) => layer.id === "fire_weather_danger").available, false);
  assert.equal(fire.layers.find((layer) => layer.id === "active_fire_observations").kind, "observation");
  assert.equal(fire.layers.find((layer) => layer.id === "active_fire_observations").available, false);

  const observed = weatherThemesForRun(run, { activeFireObservations: true });
  assert.equal(observed.find((theme) => theme.id === "fire").layers.find((layer) => layer.id === "active_fire_observations").available, true);

  const blocked = weatherThemesForRun(run, {
    activeFireObservations: false,
    activeFireBlocker: "ACTIVE_FIRE_ARTIFACT_PROVENANCE_INVALID",
  });
  assert.match(
    blocked.find((theme) => theme.id === "fire").layers.find((layer) => layer.id === "active_fire_observations").blocker,
    /источник/i,
  );
});

test("missing run blocks forecast fields but not an independently published observation", () => {
  const themes = weatherThemesForRun(null);
  const forecast = themes.flatMap((theme) => theme.layers).filter((layer) => layer.kind !== "observation");
  assert.equal(forecast.every((layer) => !layer.available && layer.blocker), true);

  const observed = weatherThemesForRun(null, { activeFireObservations: true });
  assert.equal(
    observed.find((theme) => theme.id === "fire").layers
      .find((layer) => layer.id === "active_fire_observations").available,
    true,
  );
});

test("weather catalogue follows the active interface language", () => {
  const english = weatherThemesForRun(run, {}, "en");
  assert.equal(english.find((theme) => theme.id === "weather").title, "Weather");
  assert.equal(
    english.find((theme) => theme.id === "weather").layers
      .find((layer) => layer.id === "air_temperature_2m").title,
    "Air temperature at 2 m",
  );

  const kazakh = weatherThemesForRun(null, {}, "kk");
  assert.equal(kazakh.find((theme) => theme.id === "weather").title, "Ауа райы");
  assert.match(
    kazakh.find((theme) => theme.id === "weather").layers[0].blocker,
    /болжам моделінің қолжетімді іске қосылымы жоқ/i,
  );
});
