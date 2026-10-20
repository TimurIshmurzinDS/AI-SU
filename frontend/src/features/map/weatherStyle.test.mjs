import assert from "node:assert/strict";
import test from "node:test";

import { styleWeatherValue, weatherSymbols } from "./weatherStyle.ts";


test("uses unit-aware cloud, precipitation, air and soil temperature semantics", () => {
  assert.equal(styleWeatherValue("cloud_total", 85, { units: "%" }).label, "Плотная облачность");
  assert.equal(styleWeatherValue("precipitation_rate", 12 / 3600, { units: "kg m-2 s-1" }).label, "Сильные осадки");
  assert.match(styleWeatherValue("air_temperature_2m", 303.15, { units: "K" }).color, /^#/);
  assert.equal(styleWeatherValue("soil_temperature", 268.15, { units: "K" }).label, "Мёрзлая почва");
});


test("keeps nodata transparent and only shows lightning from explicit evidence", () => {
  assert.equal(styleWeatherValue("cloud_total", null, { units: "%" }).opacity, 0);
  assert.deepEqual(weatherSymbols({ variable_id: "cape", value: 2400, explicit_lightning: false }), [{
    kind: "convective-potential", label: "Высокий конвективный потенциал — не подтверждение молний",
  }]);
  assert.deepEqual(weatherSymbols({ variable_id: "lightning", value: 1, explicit_lightning: true }), [{
    kind: "lightning", label: "Модельный слой молний/грозы",
  }]);
});


test("labels cyclone candidates as derived diagnostics, not observed storms", () => {
  assert.deepEqual(weatherSymbols({ variable_id: "cyclone_candidates", value: 1, derived: true }), [{
    kind: "cyclone-candidate", label: "Расчётная зона возможного циклона — не наблюдаемый и не официально названный циклон",
  }]);
});
