import assert from "node:assert/strict";
import test from "node:test";

import { stationPresentation } from "./stationPresentation.ts";


test("station presentation derives a transparent threshold margin", () => {
  const result = stationPresentation([
    { key: "water_level_cm", label: "level", value: 207 },
    { key: "dangerous_level_cm", label: "danger", value: 400 },
    { key: "adverse_level_cm", label: "adverse", value: 300 },
    { key: "discharge_m3_s", label: "flow", value: 3.77 },
    { key: "water_temperature_c", label: "temperature", value: 0 },
    { key: "has_current_measurement", label: "current", value: true },
    { key: "observation_date", label: "date", value: "2026-10-20" },
    { key: "source_name", label: "source", value: "Казгидромет" },
    { key: "source_url", label: "source url", value: "https://ecodata.kz/" },
  ]);

  assert.deepEqual(result, {
    hasMeasurement: true,
    levelCm: 207,
    dischargeM3s: 3.77,
    temperatureC: 0,
    dangerousLevelCm: 400,
    adverseLevelCm: 300,
    dangerUtilizationPercent: 51.8,
    marginToDangerCm: 193,
    status: "normal",
    observationDate: "2026-10-20",
    sourceName: "Казгидромет",
    sourceUrl: "https://ecodata.kz/",
  });
});


test("station presentation distinguishes adverse and dangerous levels", () => {
  const adverse = stationPresentation([
    { key: "water_level_cm", label: "level", value: 325 },
    { key: "dangerous_level_cm", label: "danger", value: 400 },
    { key: "adverse_level_cm", label: "adverse", value: 300 },
  ]);
  const dangerous = stationPresentation([
    { key: "water_level_cm", label: "level", value: 405 },
    { key: "dangerous_level_cm", label: "danger", value: 400 },
  ]);

  assert.equal(adverse.status, "adverse");
  assert.equal(dangerous.status, "dangerous");
  assert.equal(dangerous.marginToDangerCm, -5);
});
