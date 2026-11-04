import { test } from "node:test";
import assert from "node:assert/strict";
import { profileSelection, csvExport, analyticalRows, temporalSeries } from "./statistics.ts";

test("selected snapshot keeps zero, missing, non-finite and units distinct", () => {
  const groups = profileSelection([
    { value: 0, unit: "km2" }, { value: 10, unit: "km2" }, { value: null, unit: "km2" },
    { value: Infinity, unit: "km2" }, { value: 100, unit: "m2" },
  ], ["value"], ["unit"]);
  assert.equal(groups.length, 2);
  assert.deepEqual(groups[0].fields.value, {
    count: 2, missing: 1, non_finite: 1, min: 0, max: 10, mean: 5, median: 5, std: 5, q25: 2.5, q75: 7.5,
  });
  assert.equal(groups[1].fields.value.mean, 100);
});

test("all-missing selection reports no measurements and empty selection no groups", () => {
  assert.equal(profileSelection([{ value: null }], ["value"], [])[0].fields.value.mean, null);
  assert.deepEqual(profileSelection([], ["value"], []), []);
});

test("CSV quotes delimiters, preserves zero and neutralises spreadsheet formulas", () => {
  assert.equal(csvExport(["value", "station"], [{ value: 0, station: '=HYPERLINK("x")' }, { value: null, station: "a,b" }]),
    'value,station\r\n0,"\'=HYPERLINK(""x"")"\r\n,"a,b"');
});

test("JSON non-finite annotations preserve invalid-versus-missing selection counts", () => {
  const rows = [{ value: null }, { value: null }, { value: 0 }];
  const restored = analyticalRows(rows, [{ index: 0, fields: ["value"] }]);
  assert.equal(profileSelection(restored, ["value"], [])[0].fields.value.non_finite, 1);
  assert.equal(profileSelection(restored, ["value"], [])[0].fields.value.missing, 1);
  assert.equal(rows[0].value, null);
});

test("time chart retains explicit missing measurements as gaps and preserves zero", () => {
  assert.deepEqual(temporalSeries([{ date: "2026-01-03", value: 10 }, { date: "2026-01-01", value: 0 },
    { date: "2026-01-02", value: null }, { date: null, value: 99 }], "value", "date"),
  [{ x: "2026-01-01", value: 0 }, { x: "2026-01-02", value: null }, { x: "2026-01-03", value: 10 }]);
});

test("finite extreme values retain finite population deviation", () => {
  const stats = profileSelection([{ value: -1e308 }, { value: 1e308 }], ["value"], [])[0].fields.value;
  assert.equal(stats.mean, 0);
  assert.equal(stats.std, 1e308);
});
