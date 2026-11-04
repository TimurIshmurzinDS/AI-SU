import assert from "node:assert/strict";
import test from "node:test";

import { forecastLegendSpec } from "./forecastLegendConfig.ts";


test("forecast legend publishes the same fixed ranges used by map tiles", () => {
  const temperature = forecastLegendSpec("air_temperature_2m", "ru");
  const precipitation = forecastLegendSpec("precipitation_accumulation", "en");

  assert.equal(temperature.minimum, "−40");
  assert.equal(temperature.maximum, "+45");
  assert.equal(precipitation.minimum, "0.1");
  assert.equal(precipitation.maximum, "50+");
  assert.equal(precipitation.note, "Light grey: below 0.1 mm; no shading: no data");
});

test("temperature and wind expose intermediate values at their actual colour positions", () => {
  const temperature = forecastLegendSpec("air_temperature_2m", "ru");
  const wind = forecastLegendSpec("wind_10m", "en");
  assert.deepEqual(temperature.ticks.map((tick) => tick.value),
    [-40, -35, -30, -25, -20, -15, -10, -5, 0, 5, 10, 15, 20, 25, 30, 35, 40, 45]);
  assert.equal(temperature.ticks[8].position, 40 / 85 * 100);
  assert.deepEqual(wind.ticks.map((tick) => tick.value), [0, 5, 10, 15, 20, 25, 30]);
  assert.equal(wind.ticks[3].position, 50);
  assert.equal(wind.units, "m/s");
});
