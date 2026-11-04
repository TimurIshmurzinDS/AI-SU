import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

const dataset = {
  name: "fact_gauge_observations",
  label: "Gauge observations",
  kind: "table",
  row_count: 2,
  foreign_keys: [],
  columns: [
    { name: "observed_at", label: "Observation date", type: "timestamp", kind: "datetime", nullable: false },
    { name: "station_name", label: "Observation station", type: "text", kind: "text", nullable: false },
    { name: "value", label: "Measured water level", type: "double precision", kind: "numeric", nullable: true },
    { name: "source_name", label: "Source service", type: "text", kind: "text", nullable: false },
    { name: "quality_status", label: "Quality status", type: "text", kind: "text", nullable: false },
    { name: "basin_label", label: "Hydrological basin", type: "text", kind: "text", nullable: false },
    { name: "sample_version", label: "Processing version", type: "text", kind: "text", nullable: false },
    { name: "licensing_reference", label: "Source and licensing reference", type: "text", kind: "text", nullable: true },
  ],
};
const secondDataset = {
  ...dataset,
  name: "dim_gauge_stations",
  label: "Gauge stations",
  kind: "view" as const,
  columns: [{ name: "station_name", label: "Station", type: "text", kind: "text" as const, nullable: false }],
};

async function installAnalyticsFixtures(page: import("@playwright/test").Page) {
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 41, email: "qa@example.test", full_name: "QA", role: "analyst", is_active: true } });
    if (path === "/api/analytics/catalog") return route.fulfill({ json: { ok: true, data: { datasets: [dataset, secondDataset], table_count: 1, view_count: 1, total_rows: 2 } } });
    if (path === "/api/analytics/relationships") return route.fulfill({ json: { ok: true, data: [] } });
    if (path.startsWith("/api/analytics/datasets/") && path.endsWith("/rows")) return route.fulfill({ json: { ok: true, data: { rows: [{ observed_at: "2026-01-01", station_name: "Fixture gauge", value: 17.4 }], total: 1 } } });
    if (path === "/api/analytics/overview") return route.fulfill({ json: { ok: true, data: {} } });
    if (path === "/api/analytics/dashboard") return route.fulfill({ json: { initialized: true, visuals: [] } });
    if (path === "/api/data/sources") return route.fulfill({ json: { sources: [] } });
    if (path === "/api/analytics/explore") return route.fulfill({ json: { ok: true, data: {} } });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  await page.addInitScript(() => { localStorage.setItem("i18nextLng", "en"); localStorage.setItem("language", "en"); });
}

test("selected Data Lake dataset keeps a readable wide table and opens the same Analytics dataset", async ({ page }) => {
  await installAnalyticsFixtures(page);
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/data-lake");
  await expect(page.getByRole("heading", { name: /data catalog/i })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("heading", { name: "Gauge observations" })).toBeVisible();
  const table = page.locator(".dataset-table-wrap");
  await expect(table).toBeVisible();
  await expect(table.locator("tbody tr")).toHaveCount(1);
  const desktopGeometry = await page.evaluate(() => {
    const sidebar = document.querySelector<HTMLElement>(".catalog-sidebar")!;
    const workspace = document.querySelector<HTMLElement>(".dataset-workspace")!;
    const table = document.querySelector<HTMLElement>(".dataset-table-wrap")!;
    return { sidebar: sidebar.getBoundingClientRect().width, workspace: workspace.getBoundingClientRect().width, table: table.getBoundingClientRect().width };
  });
  console.log(`DATA_LAKE_DESKTOP_GEOMETRY=${JSON.stringify(desktopGeometry)}`);
  expect(desktopGeometry.workspace).toBeGreaterThan(desktopGeometry.sidebar);
  expect(desktopGeometry.table / desktopGeometry.workspace).toBeGreaterThan(0.75);
  const visualAuditDir = resolve(process.cwd(), "../.tmp/monochrome-layout-qa");
  mkdirSync(visualAuditDir, { recursive: true });
  await page.screenshot({ path: resolve(visualAuditDir, "data-lake-1440-table.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const scrollRegion = table.locator(".hydro-table-scroll");
  await expect.poll(() => scrollRegion.evaluate((element) => getComputedStyle(element).overflowX)).toMatch(/auto|scroll/);
  const tableMetrics = await scrollRegion.evaluate((element) => ({
    scrollWidth: element.scrollWidth,
    clientWidth: element.clientWidth,
  }));
  expect(await table.locator("th").count()).toBe(8);
  expect(tableMetrics.scrollWidth).toBeGreaterThan(tableMetrics.clientWidth);
  await scrollRegion.evaluate((element) => { element.scrollLeft = element.scrollWidth; });
  const lastHeaderRect = await table.locator("th:last-child").evaluate((element) => element.getBoundingClientRect().toJSON());
  const tableRect = await scrollRegion.evaluate((element) => element.getBoundingClientRect().toJSON());
  const mobileScroll = await scrollRegion.evaluate((element) => ({ scrollLeft: element.scrollLeft, scrollWidth: element.scrollWidth, clientWidth: element.clientWidth, table: element.querySelector("table")?.getBoundingClientRect().toJSON() }));
  console.log(`DATA_LAKE_MOBILE_SCROLL=${JSON.stringify({ ...mobileScroll, lastHeader: lastHeaderRect, viewport: tableRect })}`);
  expect(mobileScroll.scrollLeft + mobileScroll.clientWidth).toBeGreaterThanOrEqual(mobileScroll.scrollWidth - 1);
  expect(lastHeaderRect.right).toBeLessThanOrEqual(tableRect.right + 2);
  await page.setViewportSize({ width: 1440, height: 960 });
  const openAnalytics = page.getByRole("link", { name: /explore in analytics/i });
  await expect(openAnalytics).toBeVisible();
  await openAnalytics.click();
  await expect(page).toHaveURL(/\/analytics\?workbenchDataset=fact_gauge_observations/);
  const workbench = page.getByTestId("tabular-workbench");
  await expect(workbench).toBeVisible();
  await expect(workbench.getByRole("combobox", { name: "Dataset" })).toHaveValue("fact_gauge_observations");
  await page.goBack();
  await expect(page).toHaveURL(/\/data-lake/);
  await page.goForward();
  await expect(page).toHaveURL(/workbenchDataset=fact_gauge_observations/);
  await expect(workbench.getByRole("combobox", { name: "Dataset" })).toHaveValue("fact_gauge_observations");
  await page.evaluate(() => {
    window.history.pushState({}, "", "/analytics?workbenchDataset=dim_gauge_stations");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await expect(workbench.getByRole("combobox", { name: "Dataset" })).toHaveValue("dim_gauge_stations");
});

test("unknown Analytics workbench dataset falls back to a valid catalog choice", async ({ page }) => {
  await installAnalyticsFixtures(page);
  await page.goto("/analytics?workbenchDataset=missing_fixture_dataset");
  const workbench = page.getByTestId("tabular-workbench");
  await expect(workbench).toBeVisible({ timeout: 10_000 });
  await expect(workbench.getByRole("combobox", { name: "Dataset" })).toHaveValue("fact_gauge_observations");
  await expect(page.getByRole("alert")).toHaveCount(0);
});
