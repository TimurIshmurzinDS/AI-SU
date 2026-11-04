import assert from "node:assert/strict";
import test from "node:test";

import { forecastAvailability } from "./forecastPresentation.ts";

test("registered model without a published run is explained as missing data, not a usable forecast", () => {
  assert.deepEqual(forecastAvailability(null, 360), {
    badge: "Нет данных",
    horizon: "До +360 ч после загрузки",
    detail: "Прогноз ещё не загружен. Сервис обновления погоды должен быть включён на сервере.",
  });
});

test("published run reports its real horizon and step count", () => {
  assert.deepEqual(forecastAvailability({ status: "complete", lead_hours: [0, 3, 6], valid_times: ["a", "b", "c"] }, 384), {
    badge: "Готов",
    horizon: "+6 ч",
    detail: "Доступно 3 срока прогноза.",
  });
});

test("availability summary follows the interface language", () => {
  assert.equal(forecastAvailability(null, 360, "kk").badge, "Дерек жоқ");
  assert.equal(
    forecastAvailability({ status: "complete", lead_hours: [0, 6], valid_times: ["a", "b"] }, 360, "en").badge,
    "Ready",
  );
});
