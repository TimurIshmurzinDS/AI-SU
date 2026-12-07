import assert from "node:assert/strict";
import test from "node:test";

import {
  formatDateTime,
  formatForecastProbability,
  formatMonthsCount,
  formatReportsCount,
  formatShortDate,
  formatVisualsCount,
  pluralize,
} from "./formatters.ts";

test("pluralize handles Russian reports, months, and visualizations accurately", () => {
  assert.equal(formatReportsCount(1, "ru"), "1 отчёт");
  assert.equal(formatReportsCount(2, "ru"), "2 отчёта");
  assert.equal(formatReportsCount(4, "ru"), "4 отчёта");
  assert.equal(formatReportsCount(5, "ru"), "5 отчётов");
  assert.equal(formatReportsCount(11, "ru"), "11 отчётов");
  assert.equal(formatReportsCount(14, "ru"), "14 отчётов");
  assert.equal(formatReportsCount(21, "ru"), "21 отчёт");
  assert.equal(formatReportsCount(22, "ru"), "22 отчёта");

  assert.equal(formatMonthsCount(1, "ru"), "1 месяц");
  assert.equal(formatMonthsCount(372, "ru"), "372 месяца");
  assert.equal(formatMonthsCount(12, "ru"), "12 месяцев");

  assert.equal(formatVisualsCount(0, "ru"), "0 визуализаций");
  assert.equal(formatVisualsCount(1, "ru"), "1 визуализация");
  assert.equal(formatVisualsCount(2, "ru"), "2 визуализации");
  assert.equal(formatVisualsCount(5, "ru"), "5 визуализаций");
});

test("pluralize handles Kazakh and English forms cleanly", () => {
  assert.equal(pluralize(14, ["есеп"], "kk"), "есеп");
  assert.equal(formatReportsCount(1, "en"), "1 report");
  assert.equal(formatReportsCount(14, "en"), "14 reports");
  assert.equal(formatMonthsCount(372, "en"), "372 months");
  assert.equal(formatVisualsCount(0, "en"), "0 visualizations");
});

test("date formatters produce consistent non-ISO local display formats", () => {
  assert.equal(formatShortDate("2026-03-08", "ru"), "08.03.2026");
  assert.equal(formatShortDate("2026-03-08", "kk"), "08.03.2026");
  assert.equal(formatShortDate("2026-03-08", "en"), "08 Mar 2026");
  assert.match(formatDateTime("2026-11-18T18:19:00", "ru"), /^18\.11\.2026, \d{2}:\d{2}$/);
});

test("formatForecastProbability never displays deterministic 100% or 0%", () => {
  assert.equal(formatForecastProbability(1.0), ">99%");
  assert.equal(formatForecastProbability(0.9998), ">99%");
  assert.equal(formatForecastProbability(0.995), ">99%");
  assert.equal(formatForecastProbability(0.984), "98%");
  assert.equal(formatForecastProbability(0.7596), "76%");
  assert.equal(formatForecastProbability(0.004), "<1%");
  assert.equal(formatForecastProbability(0.0), "<1%");
  assert.equal(formatForecastProbability(null), "—");
});
