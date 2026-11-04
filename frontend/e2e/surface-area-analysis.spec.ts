import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

// Synthetic evidence is confined to this browser test, never the runtime catalogue.
const zone = { type: "Polygon", coordinates: [[[75, 45], [75.2, 45], [75.2, 45.2], [75, 45.2], [75, 45]]] };
const observations = [
  { product_id: "sat_a", date: "2024-01-12", area_km2: 10, artifact_id: "eo-" + "a".repeat(24), scene_id: "scene-a", valid_pixel_fraction: 1, scene_coverage_fraction: 1, scientific_validation: "COMPUTED_UNVALIDATED", provenance: { source_url: "https://example.org/scene-a" } },
  { product_id: "sat_b", date: "2025-01-15", area_km2: 12, artifact_id: "eo-" + "b".repeat(24), scene_id: "scene-b", valid_pixel_fraction: 1, scene_coverage_fraction: 1, scientific_validation: "COMPUTED_UNVALIDATED", provenance: { source_url: "https://example.org/scene-b" } },
];
const attachment = {
  kind: "surface_area_analysis", analysis_id: "browser-test-only", label: "Балхаш", entity_id: "ent_balkhash",
  entity_iri: "https://aiforenergy.kz/id/entity/ent_balkhash", start: "2024-01-01", end: "2026-12-31", state: "PARTIAL",
  warnings: ["SCIENTIFIC_VALIDATION_INCOMPLETE", "TEMPORAL_COVERAGE_INCOMPLETE"],
  jobs: [{ job_id: "open-s2-test", state: "PAUSED_BUDGET", component_id: "balkhash-search-envelope-5km-v1",
    completed_tile_tasks: 11, total_tile_tasks: 4662, estimated_output_bytes: 13_596_464_000,
    completed_months: 1, total_months: 37,
    scientific_validation: "COMPUTED_UNVALIDATED", publication_state: "PARTIAL_MONTHS_VERIFIED" }],
  series: [{ series_id: "series-a", aoi_spatial_id: "zone-a", aoi_checksum: "checksum-a", method_version: "ndwi-v3", parameters_hash: "params-a", metric: "surface_water_area", scope: "BOUNDED_ANALYSIS_ZONE", object_scope: "BALKHASH_LAKE",
    monthly: Array.from({ length: 36 }, (_, index) => ({ month: `${2024 + Math.floor(index / 12)}-${String(index % 12 + 1).padStart(2, "0")}`, area_km2: index === 0 ? 10 : index === 12 ? 12 : null, sample_count: index === 0 || index === 12 ? 1 : 0, product_ids: index === 0 ? ["sat_a"] : index === 12 ? ["sat_b"] : [] })),
    observations, summary: { observation_count: 2, observed_months: 2, expected_months: 36, min_km2: 10, max_km2: 12, change_km2: 2, change_percent: 20, first_observed_date: "2024-01-12", last_observed_date: "2025-01-15", missing_months: ["2024-02"] },
    seasonal_comparisons: [{ from: "2024-01", to: "2025-01", change_km2: 2, change_percent: 20 }],
    descriptive_diagnostics: { status: "AVAILABLE", method: "OBSERVED_MONTHLY_DESCRIPTIVE_V1",
      observed_months: 2, expected_months: 36, missing_months: 34, interpolated_months: 0,
      mean_km2: 11, median_km2: 11, standard_deviation_km2: 1, coefficient_of_variation_percent: 9.091,
      p10_km2: 10.2, p90_km2: 11.8, mean_valid_pixel_fraction: 1, minimum_valid_pixel_fraction: 1,
      mean_classification_band_width_km2: 2, maximum_classification_band_width_km2: 3,
      seasonal_median_range_km2: null,
      largest_yoy_gain: { from: "2024-01", to: "2025-01", change_km2: 2, change_percent: 20 },
      largest_yoy_loss: null, causal_attribution: false },
    trend_diagnostics: { status: "AVAILABLE", method: "CALENDAR_MONTH_FIXED_EFFECT_OLS_V1",
      observed_months: 30, expected_months: 36, interpolated_months: 0,
      slope_km2_per_year: 12, slope_ci95_low: 5, slope_ci95_high: 19,
      r_squared: .72, p_value: .004, kendall_tau: .44, kendall_p_value: .01,
      lower_bound_slope_km2_per_year: 8, upper_bound_slope_km2_per_year: 16,
      interpretation: "INCREASING_ROBUST_TO_AREA_BOUNDS", causal_attribution: false },
  }], excluded: [],
};
const report = { id: 1, thread_id: 1, report_type: "decision", title: "Площадь Балхаша", summary: "Проверочный отчёт", content_markdown: "# Анализ\n\nТестовый ряд с пропусками.", content_json: { question: "Площадь Балхаша за три года", attachments: [attachment] }, generated_at: "2026-10-21T00:00:00Z", provider: "dwh", model: null, status: "completed", source_refs_json: [], metrics_json: {} };

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (error) => console.error("Browser error:", error.message));
  await page.addInitScript(() => localStorage.setItem("i18nextLng", "ru"));
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 1, role: "analyst", email: "test@example.org", full_name: "Test", is_active: true } });
    if (path === "/api/agent-hub/status") return route.fulfill({ json: { decision_agent: { configured: true }, data_digest_agent: { configured: true }, decision_models: { default: "claude", options: [{ id: "claude", configured: true, available: true, label: "Claude" }] } } });
    if (path === "/api/agent-hub/threads") return route.fulfill({ json: [{ id: 1, title: "Балхаш", report_count: 1 }] });
    if (path.includes("/reports")) return route.fulfill({ json: [report] });
    if (path === "/api/eo/surface-area-analysis/geometry") return route.fulfill({ json: { geometry: zone } });
    if (path.startsWith("/api/eo/artifacts/")) return route.fulfill({ json: { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: zone }] } });
    return route.fulfill({ json: {} });
  });
});

test.afterEach(async ({ page }, info) => {
  if (info.status !== info.expectedStatus) console.log("Debug body:", page.url(), (await page.locator("body").innerText()).slice(0, 2000));
});

test("saved report exposes monthly chart, comparable map dates and real exports", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/agents");
  const card = page.getByTestId("surface-area-attachment");
  await expect(card).toBeVisible();
  await expect(card).toContainText("2/36");
  await expect(card).toContainText("11 / 4 662 тайлов готово");
  await expect(card).toContainText("1 / 37 пространственно полных месяцев");
  await expect(card).toContainText("balkhash-search-envelope-5km-v1");
  await expect(card).toContainText("Только зона анализа");
  await expect(card.getByRole("combobox").first()).toContainText("Озеро Балхаш");
  await expect(card.getByTestId("surface-area-chart").locator("svg").first()).toBeVisible();
  await expect(card.locator('.leaflet-overlay-pane path[stroke="#00a6ce"]')).toBeVisible();
  await card.locator(".recharts-line-dots circle").first().click();
  await expect(card.getByRole("combobox", { name: "Выбранный период" })).toHaveValue("sat_a");
  await card.getByRole("combobox", { name: "Выбранный период" }).selectOption("sat_b");
  await card.getByRole("combobox", { name: "Сравнить с периодом" }).selectOption("sat_a");
  await expect(card.locator('.leaflet-overlay-pane path[stroke="#ec8b23"]')).toBeVisible();
  await expect(card.locator(".sa-kpis")).toContainText("2 км²");
  await card.getByRole("combobox", { name: "Выбранный период" }).selectOption("sat_a");
  await expect(card.locator(".sa-kpis")).toContainText("0 км²");
  await card.getByText("Качество и источники", { exact: true }).click();
  await expect(card).toContainText("2024-01 → 2025-01");
  await expect(card).toContainText("Сезонно скорректированный тренд");
  await expect(card).toContainText("12 км²/год");
  await expect(card).toContainText("Диапазон наклона по границам классификации");
  await expect(card).toContainText("8 … 16 км²/год");
  await expect(card).toContainText("Рост устойчив к границам площади");
  await expect(card).toContainText("95% ДИ OLS не учитывает временную автокорреляцию");
  const workbench = card.getByTestId("monthly-data-workbench");
  await expect(workbench).toContainText("Таблица измерений");
  await expect(card).toContainText("Наблюдаемая статистика");
  await expect(card).toContainText("10,2 — 11,8 км²");
  await workbench.getByRole("checkbox", { name: "Выбрать строку: 2024-01" }).check();
  await workbench.getByRole("checkbox", { name: "Выбрать строку: 2025-01" }).check();
  await expect(workbench).toContainText("2 выбрано");
  await workbench.getByRole("button", { name: "Показать выбранное на карте" }).click();
  await expect(card.getByRole("combobox", { name: "Выбранный период" })).toHaveValue("sat_b");
  await expect(card.getByRole("combobox", { name: "Сравнить с периодом" })).toHaveValue("sat_a");
  const selectedDownload = page.waitForEvent("download");
  await workbench.getByRole("button", { name: "CSV выбранных" }).click();
  expect((await selectedDownload).suggestedFilename()).toBe("surface-area-selected-browser-test-only.csv");
  const download = page.waitForEvent("download");
  await card.getByRole("button", { name: "CSV", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("surface-area-browser-test-only.csv");
  expect(errors).toEqual([]);
});

test("arbitrary registered river keeps AOI, date selection, selected CSV and saved-report reopen", async ({ page }) => {
  const rasterRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/eo/full-extent/jobs/")) rasterRequests.push(request.url());
  });
  const nationalReport = structuredClone(report);
  const national = nationalReport.content_json.attachments[0];
  nationalReport.title = "Сырдарья — проверка нового объекта";
  nationalReport.content_json.question = "Анализ площади Сырдарьи в Казахстане";
  national.entity_id = "ent_syr_darya_kz_pilot";
  national.entity_iri = "https://aiforenergy.kz/id/entity/ent_syr_darya_kz_pilot";
  national.label = "Сырдарья в Казахстане";
  national.series[0].object_scope = "SYR_DARYA_KAZAKHSTAN_RIVER";
  national.series[0].aoi_spatial_id = "syr-darya-kz-search-envelope-v1";
  national.series[0].aoi_checksum = "syr-darya-geometry-sha256";
  const pinnedSha = "c".repeat(64);
  national.series[0].observations[1].mask_tiles = [{
    tile_id: "syr-darya-tile-2025-01", bounds: [[45, 75], [45.2, 75.2]], display_crs: "EPSG:3857",
    url: `/api/eo/full-extent/jobs/open-s2-syr-darya/months/2025-01/tiles/syr-darya-tile-2025-01.png?sha256=${pinnedSha}`,
    sha256: pinnedSha,
  }];
  await page.route("**/api/**", async (route) => {
    if (new URL(route.request().url()).pathname.includes("/reports")) {
      return route.fulfill({ json: [nationalReport] });
    }
    return route.fallback();
  });
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScL0kgAAAABJRU5ErkJggg==", "base64");
  await page.route("**/api/eo/full-extent/jobs/**", (route) => route.fulfill({
    status: 200, contentType: "image/png", body: png,
  }));

  await page.goto("/agents");
  const saved = page.locator(".aw-report-list-title").filter({ hasText: nationalReport.title });
  await expect(saved).toBeVisible();
  await saved.click();
  const drawer = page.locator(".aw-drawer");
  const card = drawer.getByTestId("surface-area-attachment");
  await expect(card).toContainText("Сырдарья в Казахстане");
  await card.getByText("Качество и источники", { exact: true }).click();
  await expect(card).toContainText("syr-darya-kz-search-envelope-v1");
  const datePicker = card.getByRole("combobox", { name: "Выбранный период" });
  await datePicker.selectOption("sat_a");
  await expect(datePicker).toHaveValue("sat_a");
  await datePicker.selectOption("sat_b");
  await expect(datePicker).toHaveValue("sat_b");
  await expect.poll(() => rasterRequests.length).toBe(1);
  expect(new URL(rasterRequests[0]).searchParams.get("sha256")).toBe(pinnedSha);
  await expect(card.locator(".leaflet-image-layer")).toBeVisible();
  const workbench = card.getByTestId("monthly-data-workbench");
  await workbench.getByRole("checkbox", { name: "Выбрать строку: 2024-01" }).check();
  const selectedDownload = page.waitForEvent("download");
  await workbench.getByRole("button", { name: "CSV выбранных" }).click();
  const selectedCsv = await selectedDownload;
  expect(selectedCsv.suggestedFilename()).toBe("surface-area-selected-browser-test-only.csv");
  const selectedCsvPath = await selectedCsv.path();
  const selectedCsvText = await readFile(selectedCsvPath!, "utf8");
  expect(selectedCsvText).toContain("2024-01");
  expect(selectedCsvText).not.toContain("2025-01");
  await drawer.getByTitle("Закрыть", { exact: true }).click();
  await expect(drawer).toHaveCount(0);
  await saved.click();
  await expect(drawer.getByTestId("surface-area-attachment")).toContainText("Сырдарья в Казахстане");
});

test("saved report closes and reopens with ordinary pointer clicks above the application header", async ({ page }, info) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/agents");
  const saved = page.locator(".aw-report-list-title").filter({ hasText: report.title });
  await saved.click();
  const drawer = page.locator(".aw-drawer");
  await expect(drawer).toBeVisible();
  const close = drawer.getByTitle("Закрыть", { exact: true });
  // Real hit testing, no force click, keyboard substitution or handler dispatch.
  await expect.poll(() => close.evaluate(button => {
    const rect = button.getBoundingClientRect();
    const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
    return hit === button || button.contains(hit);
  }), { timeout: 3000 }).toBe(true);
  await page.screenshot({ path: info.outputPath("report-close-visible.png") });
  await close.click({ timeout: 3000 });
  await expect(drawer).toHaveCount(0);
  await saved.click();
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("surface-area-attachment")).toBeVisible();
  await drawer.getByTitle("Закрыть", { exact: true }).click({ timeout: 3000 });
  await expect(drawer).toHaveCount(0);
});

test("closing a saved report during a Leaflet zoom transition leaves no browser error", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/agents");
  await page.locator(".aw-report-list-title").filter({ hasText: report.title }).click();
  await expect(page.locator(".aw-drawer")).toBeVisible();
  const card = page.getByTestId("surface-area-attachment");
  const map = card.locator(".leaflet-container").first();
  await expect(map).toBeVisible();
  await expect(map).not.toHaveClass(/leaflet-fade-anim/);
  const box = await map.boundingBox();
  expect(box).not.toBeNull();
  await page.mouse.move(box!.x + box!.width / 2, box!.y + box!.height / 2);
  await page.mouse.wheel(0, -320);
  await page.locator(".aw-drawer").getByTitle("Закрыть", { exact: true }).click();
  await expect(page.locator(".aw-drawer")).toHaveCount(0);
  await page.waitForTimeout(450);
  expect(errors).toEqual([]);
});

test("coverage-limited estimates remain clickable without drawing a false area-change line", async ({ page }) => {
  const partialReport = structuredClone(report);
  partialReport.content_json.attachments[0].series[0].scope = "FULL_REQUESTED_AOI";
  partialReport.content_json.attachments[0].series[0].observations = partialReport.content_json.attachments[0].series[0].observations.map(row => ({
    ...row, comparative_eligible: false,
  }));
  partialReport.content_json.attachments[0].series[0].monthly = partialReport.content_json.attachments[0].series[0].monthly.map(row => ({
    ...row, quality_state: "PARTIAL", comparative_eligible: false,
  }));
  await page.route("**/api/**", route => new URL(route.request().url()).pathname.includes("/reports")
    ? route.fulfill({ json: [partialReport] }) : route.fallback());
  await page.goto("/agents");
  const card = page.getByTestId("surface-area-attachment");
  await expect(card).toContainText("не соединяются в линию");
  await expect(card.getByRole("combobox").first()).toContainText("Месячные композиты");
  const areaPaths = await card.locator('.recharts-line-curve[stroke="#008fb4"]').evaluateAll(
    nodes => nodes.map(node => node.getAttribute("d")).filter(Boolean),
  );
  expect(areaPaths).toEqual([]);
  const points = card.locator('circle[role="button"][fill="#b97813"]');
  await expect(points).toHaveCount(2);
  await points.first().click();
  await expect(card.getByRole("combobox", { name: "Выбранный период" })).toHaveValue("sat_a");
  await card.getByRole("combobox", { name: "Сравнить с периодом" }).selectOption("sat_b");
  await expect(card).toContainText("не доказывает изменение полной площади");
});

test("missing artifact is reported without replacing it with reference geometry", async ({ page }) => {
  await page.route("**/api/eo/artifacts/**", (route) => route.fulfill({ status: 404, json: { detail: "Artifact not found" } }));
  await page.goto("/agents");
  const card = page.getByTestId("surface-area-attachment");
  await expect(card).toContainText("Маска снимка недоступна");
  await expect(card.locator('.leaflet-overlay-pane path[stroke="#00a6ce"]')).toHaveCount(0);
  await expect(card).toContainText("2/36");
});

test("failed full-extent raster tiles produce a visible mask warning", async ({ page }) => {
  const fullReport = structuredClone(report);
  const series = fullReport.content_json.attachments[0].series[0];
  Object.assign(series.observations[1], { mask_tiles: [{
    tile_id: "tile-test", bounds: [[45, 75], [45.2, 75.2]],
    url: "/api/eo/full-extent/jobs/open-s2-test/months/2025-01/tiles/tile-test.png",
    sha256: "a".repeat(64),
  }] });
  await page.route("**/api/agent-hub/**", route =>
    new URL(route.request().url()).pathname.includes("/reports")
      ? route.fulfill({ json: [fullReport] }) : route.fallback());
  const maskRequest = page.waitForRequest(request => request.url().includes("/api/eo/full-extent/jobs/"));
  await page.route("**/api/eo/full-extent/jobs/**", route => route.fulfill({ status: 404 }));
  await page.goto("/agents");
  const card = page.getByTestId("surface-area-attachment");
  expect(new URL((await maskRequest).url()).searchParams.get("sha256")).toBe("a".repeat(64));
  await expect(card.locator(".leaflet-image-layer")).toHaveCount(1);
  await expect(card).toContainText("Маска снимка недоступна");
  await expect(card).toContainText("2/36");
});

test("a missing AOI shows an explicitly labelled reference outline", async ({ page }) => {
  await page.route("**/api/eo/surface-area-analysis/geometry?*", (route) => route.fulfill({ status: 404, json: {} }));
  await page.route("**/api/eo/geometry?*", (route) => route.fulfill({ json: { geometry: zone } }));
  await page.goto("/agents");
  const card = page.getByTestId("surface-area-attachment");
  await expect(card).toContainText("Контур объекта — только справочная геометрия");
  await expect(card).toContainText("Граница этой зоны недоступна");
});

test('observability warning does not label 96 percent AOI coverage as water accuracy', async ({ page }, info) => {
  const supportReport = structuredClone(report);
  Object.assign(supportReport.content_json.attachments[0].series[0].observations[1], {
    area_km2: 2, unknown_area_km2: 4, valid_pixel_fraction: .96,
  });
  await page.route('**/api/agent-hub/**', route => new URL(route.request().url()).pathname.includes('/reports')
    ? route.fulfill({ json: [supportReport] }) : route.fallback());
  await page.goto('/agents');
  const card = page.getByTestId('surface-area-attachment');
  const support = card.getByTestId('water-observability');
  await expect(support).toContainText('не является точностью');
  await expect(support).toContainText('4 км²');
  await expect(support).toContainText('200%');
  await expect(card).toContainText('CV — временная вариация');
  await support.screenshot({ path: info.outputPath('observability-warning-synthetic.png') });
});

test('unregistered national river has no measured area and any outline is labelled reference-only', async ({ page }) => {
  const unavailableReport = structuredClone(report);
  const nationalAttachment = unavailableReport.content_json.attachments[0];
  Object.assign(nationalAttachment, {
    label: 'Есентай', entity_id: 'ent_esentai_candidate', state: 'NO_DATA',
    warnings: ['NATIONAL_ENTITY_NOT_REGISTERED'], jobs: [], series: [],
  });
  unavailableReport.title = 'Площадь Есентай';
  unavailableReport.content_json.question = 'Площадь Есентай';
  await page.route('**/api/agent-hub/**', route => new URL(route.request().url()).pathname.includes('/reports')
    ? route.fulfill({ json: [unavailableReport] }) : route.fallback());
  let analysisGeometryRequested = false;
  let referenceGeometryRequested = false;
  await page.route('**/api/eo/surface-area-analysis/geometry?*', route => {
    analysisGeometryRequested = true;
    return route.fulfill({ json: { geometry: zone } });
  });
  await page.route('**/api/eo/geometry?*', route => {
    referenceGeometryRequested = true;
    return route.fulfill({ json: { geometry: zone } });
  });
  await page.goto('/agents');
  await page.locator('.aw-report-list-title').filter({ hasText: 'Площадь Есентай' }).click();
  const cards = page.getByTestId('surface-area-attachment');
  await expect(cards).toHaveCount(2);
  await expect(cards.first()).toContainText('не зарегистрирован в национальном каталоге анализа');
  await expect(cards.first()).not.toContainText('км²');
  await expect(cards.first()).toContainText('только справочная геометрия');
  expect(analysisGeometryRequested).toBe(false);
  expect(referenceGeometryRequested).toBe(true);
});
