import assert from "node:assert/strict";
import test from "node:test";
import * as areaModel from "./model.ts";
import { surfaceAreaAttachments, observationForMonth, areaCsv, areaRowKey, areaMonthWindowLabel, areaQualityLabel, observationTemporalLabel, areaChartRows, areaMonthCounts } from "./model.ts";

test('unknown area is shown relative to water, never converted to an accuracy score', () => {
  assert.equal(typeof areaModel.areaUnknownSupport, 'function');
  const result = areaModel.areaUnknownSupport({ area_km2: 2, unknown_area_km2: 4 });
  assert.deepEqual(result, { unknownKm2: 4, relativeToKnownWaterPercent: 200 });
  assert.equal(areaModel.areaUnknownSupport({ area_km2: 0, unknown_area_km2: 4 }).relativeToKnownWaterPercent, null);
  assert.equal(areaModel.areaUnknownSupport({ area_km2: 2 }), null);
  assert.equal(areaModel.areaUnknownSupport({ area_km2: 2, unknown_area_km2: -1 }), null);
  assert.equal(areaModel.areaUnknownSupport({ area_km2: 2, unknown_area_km2: Infinity }), null);
});

test("national EO blockers explain why the requested river has no published area", () => {
  assert.equal(areaModel.areaNationalWarning(["INSUFFICIENT_SPATIAL_RESOLUTION"], "ru"),
    "Русло уже разрешения спутникового снимка; площадь для него не рассчитывается.");
  assert.equal(areaModel.areaNationalWarning(["RESOLUTION_SUITABILITY_UNASSESSED"], "kk"),
    "Су нысанының геометриясы мен спутниктік ажыратымдылығы әлі тексерілмеген.");
  assert.equal(areaModel.areaNationalWarning(["NATIONAL_ENTITY_NOT_REGISTERED"], "en"),
    "This water object is not registered in the national analysis catalogue.");
  assert.equal(areaModel.areaNationalWarning(["SCIENTIFIC_VALIDATION_INCOMPLETE"], "ru"), null);
});

test("ambiguous national names explain that the user must choose an exact object", () => {
  assert.equal(areaModel.areaNationalWarning(["NATIONAL_ENTITY_AMBIGUOUS"], "ru"),
    "Название неоднозначно: выберите водный объект из списка кандидатов.");
  assert.equal(areaModel.areaNationalWarning(["NATIONAL_ENTITY_AMBIGUOUS"], "kk"),
    "Атау бірмәнді емес: кандидаттар тізімінен су нысанын таңдаңыз.");
  assert.equal(areaModel.areaNationalWarning(["NATIONAL_ENTITY_AMBIGUOUS"], "en"),
    "This name is ambiguous; choose the intended water object from the candidates.");
});

test("stored legacy mask URLs are pinned to their saved TIFF evidence, not the current archive", () => {
  assert.equal(typeof areaModel.areaMaskUrl, "function");
  const tile = { url: "/api/eo/full-extent/jobs/job/months/2024-05/tiles/tile.png", sha256: "a".repeat(64) };
  assert.equal(areaModel.areaMaskUrl(tile, "cyan"),
    `/api/eo/full-extent/jobs/job/months/2024-05/tiles/tile.png?sha256=${"a".repeat(64)}&palette=cyan`);
  const pinned = { ...tile, url: tile.url + `?sha256=${tile.sha256}` };
  assert.equal(areaModel.areaMaskUrl(pinned, "orange"), pinned.url + "&palette=orange");
  assert.equal(areaModel.areaMaskUrl({ ...tile, sha256: "invalid" }, "cyan"), null);
  assert.equal(areaModel.areaMaskUrl({ ...tile, url: tile.url + `?sha256=${"b".repeat(64)}` }, "cyan"), null);
  assert.equal(areaModel.areaMaskUrl({ ...tile, url: "https://other.invalid/mask.png" }, "cyan"), null);
});

test("month counts distinguish rows, estimates, full windows and comparison eligibility", () => {
  const counts = areaMonthCounts({ monthly: [
    { month: "2023-10", area_km2: 10, full_calendar_month: false, calendar_eligible: false, comparative_eligible: false, quality_state: "COMPLETE" },
    { month: "2023-11", area_km2: 11, full_calendar_month: true, calendar_eligible: true, comparative_eligible: true, quality_state: "COMPLETE" },
    { month: "2023-12", area_km2: 2, full_calendar_month: true, calendar_eligible: true, comparative_eligible: false, quality_state: "PARTIAL" },
    { month: "2024-01", area_km2: 0, full_calendar_month: true, calendar_eligible: true, comparative_eligible: true, quality_state: "COMPLETE" },
    { month: "2024-02", area_km2: null, full_calendar_month: true, calendar_eligible: true, comparative_eligible: true, quality_state: "COMPLETE" },
  ] });
  assert.deepEqual(counts, { monthlyRows: 5, observedMonths: 4, fullCalendarMonths: 3, comparableMonths: 2 });
});

test("old reports without calendar and eligibility evidence do not imply full months", () => {
  assert.deepEqual(areaMonthCounts({ monthly: [{ month: "2024-01", area_km2: 5 }] }),
    { monthlyRows: 1, observedMonths: 1, fullCalendarMonths: null, comparableMonths: null });
});

test("contradictory eligibility never promotes partial coverage, partial windows or invalid areas", () => {
  const monthly = [
    { month: "2024-01", area_km2: 1, full_calendar_month: true, calendar_eligible: false, comparative_eligible: true, quality_state: "COMPLETE" },
    { month: "2024-02", area_km2: 1, full_calendar_month: true, calendar_eligible: true, comparative_eligible: true, quality_state: "PARTIAL" },
    ...[NaN, Infinity, -1].map((value, index) => ({ month: `2024-0${index + 3}`, area_km2: value,
      full_calendar_month: true, calendar_eligible: true, comparative_eligible: true, quality_state: "COMPLETE" })),
  ];
  assert.deepEqual(areaMonthCounts({ monthly }),
    { monthlyRows: 5, observedMonths: 2, fullCalendarMonths: 1, comparableMonths: 0 });
});

test("partial coverage and calendar windows remain selectable points but do not form an apparent area trend", () => {
  const rows = areaChartRows({ monthly: [
    { month: "2024-01", area_km2: 15, quality_state: "COMPLETE", comparative_eligible: true },
    { month: "2024-02", area_km2: 4, quality_state: "PARTIAL", comparative_eligible: false },
    { month: "2024-03", area_km2: 9, quality_state: "COMPLETE", comparative_eligible: false },
    { month: "2024-04", area_km2: null },
    { month: "2024-05", area_km2: 16 },
  ] });
  assert.deepEqual(rows.map(row => row.comparable_area_km2), [15, null, null, null, 16]);
  assert.deepEqual(rows.map(row => row.provisional_area_km2), [null, 4, 9, null, null]);
  assert.equal(rows[1].area_km2, 4);
});

test("attachments ignore unrelated and malformed stored content", () => {
  assert.deepEqual(surfaceAreaAttachments({ attachments: [{ kind: "other" }, { kind: "surface_area_analysis", series: "bad" }] }), []);
  const attachment = { kind: "surface_area_analysis", state: "PROCESSING", label: "Балхаш", series: [], jobs: [
    { job_id: "open-s2-a", state: "PAUSED_BUDGET", completed_tile_tasks: 11, total_tile_tasks: 4662,
      completed_months: 1, total_months: 37, estimated_output_bytes: 13_596_464_000 },
  ] };
  assert.deepEqual(surfaceAreaAttachments({ attachments: [attachment] }), [attachment]);
  assert.equal(surfaceAreaAttachments({ attachments: [attachment] })[0].jobs[0].completed_tile_tasks, 11);
  assert.equal(surfaceAreaAttachments({ attachments: [attachment] })[0].jobs[0].completed_months, 1);
});

test("monthly click selects an observed mask nearest the monthly median, not a fabricated date", () => {
  const series = { monthly: [{ month: "2025-05", area_km2: 12 }], observations: [
    { product_id: "a", date: "2025-05-02", area_km2: 10 },
    { product_id: "b", date: "2025-05-12", area_km2: 12 },
  ] };
  assert.equal(observationForMonth(series, "2025-05")?.product_id, "b");
  assert.equal(observationForMonth(series, "2025-06"), null);
});

test("CSV preserves empty months separately from zero and escapes spreadsheet formulas", () => {
  const csv = areaCsv({ label: "=DANGEROUS", entity_id: "ent_a", start: "2024-01-01", end: "2024-03-31", series: [
    { series_id: "s", aoi_spatial_id: "zone-1", aoi_checksum: "abc", method_version: "ndwi-v3", parameters_hash: "p",
      monthly: [{ month: "2024-01", area_km2: 0, area_lower_km2: 0, area_upper_km2: 2, quality_state: "PARTIAL", quality_flags: ["ICE_LIMITED"], sample_count: 1, product_ids: ["a"],
                  window_start: "2024-01-15", window_end: "2024-01-31", full_calendar_month: false, comparative_eligible: false },
                { month: "2024-02", area_km2: null, sample_count: 0, product_ids: [] }] },
  ] });
  assert.match(csv, /'=DANGEROUS/);
  assert.match(csv, /"2024-01","0","0","2","PARTIAL","1"/);
  assert.match(csv, /"2024-02","","","","","0"/);
  assert.match(csv, /aoi_checksum/);
  assert.match(csv, /area_lower_km2,area_upper_km2/);
  assert.match(csv, /window_start,window_end,full_calendar_month,comparative_eligible/);
  assert.match(csv, /"2024-01-15","2024-01-31","false","false"/);
  assert.match(csv, /quality_flags/);
  assert.match(csv, /unavailable_reason/);
  assert.match(csv, /"ICE_LIMITED"/);
});

test("CSV can export only explicitly selected analytical table rows", () => {
  const analysis = { label: "Balkhash", entity_id: "ent_balkhash", start: "2024-01-01", end: "2024-03-31", series: [
    { series_id: "lake", aoi_spatial_id: "zone-1", aoi_checksum: "abc", method_version: "ndwi-v3", parameters_hash: "p",
      monthly: [
        { month: "2024-01", area_km2: 10, sample_count: 1, product_ids: ["a"] },
        { month: "2024-02", area_km2: 11, sample_count: 1, product_ids: ["b"] },
      ] },
    { series_id: "delta", aoi_spatial_id: "zone-2", aoi_checksum: "def", method_version: "ndwi-v3", parameters_hash: "q",
      monthly: [{ month: "2024-01", area_km2: 2, sample_count: 1, product_ids: ["c"] }] },
  ] };

  const csv = areaCsv(analysis, new Set([areaRowKey("lake", "2024-02")]));
  assert.doesNotMatch(csv, /"2024-01"/);
  assert.match(csv, /"lake".*"2024-02","11"/);
  assert.doesNotMatch(csv, /"delta"/);
});

test("partial calendar windows are labelled as excluded from comparative statistics", () => {
  assert.equal(areaMonthWindowLabel({ window_start: "2024-01-15", window_end: "2024-01-31", comparative_eligible: false }, "excluded"),
    "2024-01-15 — 2024-01-31 · excluded");
  assert.equal(areaMonthWindowLabel({ window_start: "2024-02-01", window_end: "2024-02-29", comparative_eligible: true }, "excluded"),
    "2024-02-01 — 2024-02-29");
  assert.equal(areaMonthWindowLabel({}, "excluded"), "—");
});

test("quality labels expose ice and cloud limitations without replacing the state", () => {
  const labels = { PARTIAL: "partial", UNAVAILABLE: "unavailable", NO_ARCHIVE_SCENES_FOR_MONTH: "no scenes",
    ICE_LIMITED: "ice", CLOUD_LIMITED: "cloud", SOURCE_READ_FAILURES: "source errors" };
  assert.equal(areaQualityLabel({ quality_state: "PARTIAL", quality_flags: ["ICE_LIMITED", "CLOUD_LIMITED"] }, labels),
    "partial · ice · cloud");
  assert.equal(areaQualityLabel({ quality_state: "UNAVAILABLE", unavailable_reason: "NO_ARCHIVE_SCENES_FOR_MONTH" }, labels),
    "unavailable · no scenes");
  assert.equal(areaQualityLabel({}, labels, "missing"), "missing");
});

test("monthly composites display their real time window instead of one acquisition date", () => {
  assert.equal(observationTemporalLabel({ date: "2024-01-04", window_start: "2024-01-01", window_end: "2024-01-31" }),
    "2024-01-01 — 2024-01-31");
  assert.equal(observationTemporalLabel({ date: "2024-01-04" }), "2024-01-04");
});
