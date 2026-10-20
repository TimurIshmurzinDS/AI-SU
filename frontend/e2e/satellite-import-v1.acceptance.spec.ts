import { expect, test, type Page } from "@playwright/test";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";


const backend = process.env.SATELLITE_E2E_BACKEND_URL || "http://127.0.0.1:8001";
const output = process.env.SATELLITE_E2E_OUTPUT || "../.test-tmp/satellite-browser-acceptance/manual";
const email = process.env.SATELLITE_E2E_EMAIL || "satellite-e2e-admin@example.com";
const password = process.env.SATELLITE_E2E_PASSWORD || "";
const fixture = process.env.SATELLITE_E2E_FIXTURE || "";
const runId = "eo-run-85792864b2ee848a1933123d";
const jobId = "70f5a8c4-be32-4dde-8e47-c9a411831f95";
const sceneId = "S2B_MSIL2A_20250516T053639_N0511_R005_T44TLN_20250516T074822";
const entity = "https://aiforenergy.kz/id/entity/ent_915c347133995d788ac227c7036d722d";
const aoi = "geom-3a981b89914b9a34de86";
const artifact = "eo-b8ef89d79ea6372780858c2e";


function parseCsv(text: string): Array<Record<string, string>> {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (char === '"') {
      if (quoted && text[index + 1] === '"') {
        cell += '"';
        index += 1;
      } else {
        quoted = !quoted;
      }
    } else if (char === "," && !quoted) {
      row.push(cell);
      cell = "";
    } else if ((char === "\n" || char === "\r") && !quoted) {
      if (char === "\r" && text[index + 1] === "\n") index += 1;
      row.push(cell);
      if (row.some(Boolean)) rows.push(row);
      row = [];
      cell = "";
    } else {
      cell += char;
    }
  }
  if (cell || row.length) {
    row.push(cell);
    rows.push(row);
  }
  const [rawHeader, ...body] = rows;
  const header = rawHeader.map((name) => name.replace(/^\uFEFF/, ""));
  return body.map((values) => Object.fromEntries(header.map((name, index) => [name, values[index] ?? ""])));
}


async function openSatellite(page: Page) {
  await page.goto("/data-lake");
  await page.getByRole("button", { name: "Спутниковые данные", exact: true }).click();
  await expect(page.locator(".eo-import h2")).toHaveText("Спутниковые данные");
}


async function assertRequiredControlsInsideViewport(page: Page) {
  const result = await page.locator(".eo-results-head").evaluate((header) => {
    const viewport = document.documentElement.clientWidth;
    return Array.from(header.querySelectorAll("button, a, label")).map((element) => {
      const box = element.getBoundingClientRect();
      return { text: element.textContent?.trim(), left: box.left, right: box.right, viewport };
    });
  });
  expect(result.every((item) => item.left >= 0 && item.right <= item.viewport + 1)).toBeTruthy();
}


test("Satellite Import V1 real saved-result browser acceptance", async ({ page, request }) => {
  test.skip(!password || !fixture, "Acceptance launcher must provide isolated credentials and fixture.");
  await mkdir(output, { recursive: true });

  const registration = await request.post(`${backend}/api/auth/register`, {
    data: { email, password, full_name: "Satellite E2E Admin" },
  });
  const registrationBody = await registration.json();
  expect(registration.status(), JSON.stringify(registrationBody)).toBe(201);
  expect(registrationBody.id).toBe(1);

  const pageErrors: string[] = [];
  const forbiddenProviderRequests: string[] = [];
  const browserRequestUrls: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  page.on("request", (browserRequest) => {
    const url = browserRequest.url();
    browserRequestUrls.push(url);
    if (/stac\.dataspace\.copernicus|eodata\.dataspace\.copernicus/i.test(url)) {
      forbiddenProviderRequests.push(url);
    }
  });
  await page.addInitScript(() => localStorage.setItem("language", "ru"));

  await page.goto("/login");
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.locator('form button[type="submit"]').click();
  await expect(page).toHaveURL(/\/dashboard$/);
  const token = await page.evaluate(() => localStorage.getItem("access_token"));
  expect(token).toBeTruthy();

  await openSatellite(page);
  await page.getByRole("button", { name: "Copernicus", exact: true }).click();
  await page.getByLabel("Поиск сцены").fill(sceneId);
  const sceneBrowser = page.getByTestId("eo-scene-browser");
  await expect(sceneBrowser.getByRole("button")).toHaveCount(1);
  await sceneBrowser.getByRole("button").click();
  const sceneDetails = page.getByTestId("eo-scene-details");
  await expect(sceneDetails).toContainText(sceneId);
  await expect(sceneDetails).toContainText("2025-05-16T05:36:39.024Z");
  await page.getByLabel("Канонический объект").fill(entity);
  await page.getByRole("button", { name: "Проверить план", exact: true }).click();
  await expect(page.locator(".eo-plan")).toContainText("READY");
  await expect(page.locator(".eo-plan")).toContainText(aoi);
  await expect(page.locator(".eo-plan")).toContainText("ndwi-b03-b08-v3");

  const currentRows = page.locator(".eo-results tbody tr");
  await expect(currentRows).toHaveCount(5);
  await expect(page.locator(".eo-results")).toContainText(sceneId);
  await expect(page.locator(".eo-results")).toContainText("USABLE");
  await expect(page.locator(".eo-results")).toContainText("COMPUTED_UNVALIDATED");
  await expect(page.locator(".eo-results")).not.toContainText("INVALIDATED_PROCESSING_PROFILE");

  await page.setViewportSize({ width: 1366, height: 900 });
  await assertRequiredControlsInsideViewport(page);
  const tableScroll = await page.locator(".eo-table-wrap").evaluate((element) => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth,
    overflowX: getComputedStyle(element).overflowX,
  }));
  expect(["auto", "scroll"]).toContain(tableScroll.overflowX);
  expect(tableScroll.scrollWidth).toBeGreaterThanOrEqual(tableScroll.clientWidth);
  await page.screenshot({ path: path.join(output, "01-satellite-1366.png"), fullPage: true });
  await page.setViewportSize({ width: 1920, height: 1080 });
  await assertRequiredControlsInsideViewport(page);
  await page.screenshot({ path: path.join(output, "02-satellite-1920.png"), fullPage: true });

  const historyToggle = page.getByLabel("Показать историю и аудит");
  await historyToggle.check();
  await expect(currentRows).toHaveCount(10);
  await expect(page.locator(".eo-results")).toContainText("INVALIDATED_PROCESSING_PROFILE");
  await historyToggle.uncheck();
  await expect(currentRows).toHaveCount(5);

  await page.goto("/automation");
  const jobRow = page.locator(".automation-runs-v2 tbody tr").filter({ hasText: jobId });
  await expect(jobRow).toHaveCount(1);
  await expect(jobRow).toContainText(sceneId);
  await jobRow.getByRole("button", { name: "Повторить публикацию" }).click();
  await expect(jobRow).toContainText("ready", { timeout: 60_000 });
  await expect(jobRow).toContainText("cache HIT", { timeout: 60_000 });
  await expect(jobRow).toContainText("graph PUBLISHED", { timeout: 60_000 });
  await expect(jobRow).toContainText(runId);
  await page.screenshot({ path: path.join(output, "03-automation-retry.png"), fullPage: true });

  const [currentPayload, auditPayload] = await page.evaluate(async ({ backendUrl, accessToken }) => {
    const get = async (query: string) => {
      const response = await fetch(`${backendUrl}/api/eo/observations${query}`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    };
    return Promise.all([get(""), get("?include_history=true")]);
  }, { backendUrl: backend, accessToken: token! });
  expect(currentPayload.total).toBe(5);
  expect(auditPayload.total).toBe(10);

  await page.getByRole("button", { name: "EN", exact: true }).click();
  await expect(jobRow.getByRole("button", { name: "Retry publication" })).toBeVisible();
  await page.getByRole("button", { name: "KK", exact: true }).click();
  await expect(jobRow.getByRole("button", { name: "Жариялауды қайталау" })).toBeVisible();
  await page.getByRole("button", { name: "RU", exact: true }).click();
  await expect(jobRow.getByRole("button", { name: "Повторить публикацию" })).toBeVisible();

  await openSatellite(page);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Скачать CSV", exact: true }).click();
  const download = await downloadPromise;
  const downloadPath = await download.path();
  expect(downloadPath).toBeTruthy();
  const csvText = await readFile(downloadPath!, "utf8");
  const csvRows = parseCsv(csvText);
  expect(csvRows).toHaveLength(5);
  expect(new Set(csvRows.map((row) => row.processing_run_id))).toEqual(new Set([runId]));
  expect(new Set(csvRows.map((row) => row.method_version))).toEqual(new Set(["ndwi-b03-b08-v3"]));
  expect(csvRows.every((row) => row.quality_status === "USABLE")).toBeTruthy();
  expect(csvRows.every((row) => row.scientific_validation_status === "COMPUTED_UNVALIDATED")).toBeTruthy();
  expect(csvText).not.toMatch(/INVALIDATED_PROCESSING_PROFILE|X-Amz-|Signature=|token=/i);
  expect(new Set(csvRows.map((row) => row.observation_id))).toEqual(
    new Set(currentPayload.items.map((row: { observation_id: string }) => row.observation_id)),
  );

  const edaResponsePromise = page.waitForResponse((response) =>
    response.url().includes("/api/analytics/query") && response.request().method() === "POST",
  );
  await page.getByRole("link", { name: "Открыть в EDA", exact: true }).click();
  await expect(page).toHaveURL(/dataset=vw_eo_water_observations&metric=water_area_valid_aoi_km2/);
  const edaResponse = await edaResponsePromise;
  const edaRequest = edaResponse.request().postDataJSON();
  expect(edaRequest.filters).toEqual([{ field: "metric", operator: "eq", value: "water_area_valid_aoi_km2" }]);
  const edaPayload = await edaResponse.json();
  expect(edaPayload.data.rows).toHaveLength(1);
  expect(edaPayload.data.rows[0].acquisition_datetime).toContain("2025-05-16");
  expect(Number(edaPayload.data.rows[0].value)).toBeCloseTo(6.364805406734674, 10);
  await expect(page.getByRole("status")).toContainText("COMPUTED_UNVALIDATED");
  await expect(page.locator(".eda-visual-card canvas").first()).toBeVisible();
  await page.screenshot({ path: path.join(output, "04-eda-rendered.png"), fullPage: true });

  await page.goBack();
  await openSatellite(page);
  const mapLink = page.locator(`a[href="/map?eo_artifact=${artifact}"]`).first();
  await expect(mapLink).toBeVisible();
  await mapLink.click();
  await expect(page).toHaveURL(new RegExp(`eo_artifact=${artifact}`));
  const artifactCheckbox = page.locator(`label:has-text("${artifact}") input[type="checkbox"]`);
  await expect(artifactCheckbox).toBeChecked();
  await expect(page.locator(".energy-map-eo-science").first()).toContainText(entity);
  await expect(page.locator(".energy-map-eo-science").first()).toContainText("ndwi-b03-b08-v3");
  await expect(page.locator(".energy-map-eo-science").first()).toContainText("COMPUTED_UNVALIDATED");
  await expect(page.getByTestId("eo-layer-state")).toContainText("RENDERED · 1 feature");
  await expect(page.locator(".leaflet-pane canvas").last()).toBeVisible();
  await page.screenshot({ path: path.join(output, "05-map-artifact.png"), fullPage: true });

  await page.route("**/api/eo/observations", async (route) => {
    await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "E2E_INITIAL_REQUEST_FAILURE" }) });
  });
  await openSatellite(page);
  await expect(page.getByRole("alert")).toContainText("E2E_INITIAL_REQUEST_FAILURE");
  await page.unroute("**/api/eo/observations");

  await page.goto("/automation");
  const faultJobRow = page.locator(".automation-runs-v2 tbody tr").filter({ hasText: jobId });
  await page.route(`**/api/eo/imports/jobs/${jobId}/retry`, async (route) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
      id: jobId, source_type: "satellite", source_id: sceneId, status: "pending", metadata: { stage: "publishing", progress_percent: 90 },
    }) });
  });
  await page.route(`**/api/ingestion/jobs/${jobId}`, async (route) => {
    await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "E2E_POLL_FAILURE" }) });
  });
  await faultJobRow.getByRole("button", { name: "Повторить публикацию" }).click();
  await expect(page.getByText("E2E_POLL_FAILURE", { exact: false })).toBeVisible();
  await page.unroute(`**/api/eo/imports/jobs/${jobId}/retry`);
  await page.unroute(`**/api/ingestion/jobs/${jobId}`);

  await page.reload();
  const retryFailureRow = page.locator(".automation-runs-v2 tbody tr").filter({ hasText: jobId });
  await page.route(`**/api/eo/imports/jobs/${jobId}/retry`, async (route) => {
    await route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ detail: "E2E_RETRY_FAILURE" }) });
  });
  await retryFailureRow.getByRole("button", { name: "Повторить публикацию" }).click();
  await expect(page.getByText("E2E_RETRY_FAILURE", { exact: false })).toBeVisible();
  await page.unroute(`**/api/eo/imports/jobs/${jobId}/retry`);

  await openSatellite(page);
  await page.getByRole("button", { name: "Локальные файлы", exact: true }).click();
  await page.locator('input[type="file"]').setInputFiles(fixture);
  await page.getByRole("button", { name: "Проверить файлы", exact: true }).click();
  await expect(page.locator(".eo-preview")).toContainText("satellite-e2e.tif");
  const localPreviewId = await page.locator(".eo-preview code").textContent();
  expect(localPreviewId).toMatch(/^eo-preview-/);
  await page.getByLabel("Канонический объект").fill(entity);
  await page.getByRole("button", { name: "Проверить план", exact: true }).click();
  await expect(page.locator(".eo-plan")).toContainText("BLOCKED");
  await expect(page.locator(".eo-plan")).toContainText("ACQUISITION_DATETIME_REQUIRED");
  await expect(page.locator(".eo-plan")).toContainText("RADIOMETRY_SCALE_OFFSET_CONFIRMATION_REQUIRED");
  await expect(page.getByRole("button", { name: "Запустить обработку", exact: true })).toBeDisabled();
  await page.screenshot({ path: path.join(output, "06-local-upload-blocked.png"), fullPage: true });

  await page.getByRole("button", { name: "EN", exact: true }).click();
  await expect(page.locator(".eo-import h2")).toHaveText("Satellite data");
  await expect(page.getByText("Show history and audit", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "KK", exact: true }).click();
  await expect(page.locator(".eo-import h2")).toHaveText("Спутниктік деректер");
  await expect(page.getByText("Тарих пен аудитті көрсету", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "RU", exact: true }).click();
  await expect(page.locator(".eo-import h2")).toHaveText("Спутниковые данные");

  expect(forbiddenProviderRequests).toEqual([]);
  expect(browserRequestUrls.some((url) => url.includes("/api/eo/imports/discover"))).toBeFalsy();
  expect(pageErrors).toEqual([]);

  await writeFile(path.join(output, "acceptance-summary.json"), JSON.stringify({
    automated_browser_acceptance: "PASS",
    scene_id: sceneId,
    processing_run_id: runId,
    job_id: jobId,
    artifact_id: artifact,
    current_observations: 5,
    audit_observations: 10,
    csv_rows: csvRows.length,
    eda_rows: edaPayload.data.rows.length,
    map_artifact_rendered: true,
    languages: ["ru", "kk", "en"],
    viewport_widths: [1366, 1920],
    new_copernicus_calls_observed_by_browser: 0,
    local_preview_id: localPreviewId,
  }, null, 2) + "\n", "utf8");
});
