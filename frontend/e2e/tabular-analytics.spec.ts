import { test, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";

// Synthetic observations exist only in this route fixture, never in production.
const columns = [
  { name: "id", kind: "numeric" }, { name: "parameter", kind: "text" },
  { name: "unit", kind: "text" }, { name: "value", kind: "numeric" },
  { name: "observed_at", kind: "datetime" },
].map(c => ({ ...c, label: c.name, type: c.kind, nullable: true }));
const rows = [{ id: 1, parameter: "area", unit: "km2", value: 0, observed_at: "2026-01-01" },
  { id: 2, parameter: "area", unit: "km2", value: 10, observed_at: "2026-01-02" },
  { id: 3, parameter: "area", unit: "km2", value: null, observed_at: "2026-01-03" },
  { id: 4, parameter: "flow", unit: "m3/s", value: 100, observed_at: "2026-01-04" }];

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("language", "en"));
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 1, role: "analyst", email: "test@example.org", is_active: true } });
    if (path.endsWith("/catalog")) return route.fulfill({ json: { ok: true, data: { datasets: [{ name: "observations", label: "Open observations", columns, kind: "table", foreign_keys: [] }] } } });
    if (path.endsWith("/dashboard")) return route.fulfill({ json: { version: 1, initialized: true, visuals: [] } });
    if (path.endsWith("/overview")) return route.fulfill({ json: { ok: true, data: {} } });
    if (path.endsWith("/explore")) {
      const spec = route.request().postDataJSON();
      const filtered = spec.filters.length ? rows.filter(r => r.value !== null && r.value >= Number(spec.filters[0].value)) : rows;
      const offset = spec.offset || 0;
      return route.fulfill({ json: { ok: true, data: {
        dataset: "observations", columns: [...new Set([...spec.fields, "parameter", "unit"])], rows: filtered.slice(offset, offset + spec.limit),
        total_rows: filtered.length, group_fields: ["parameter", "unit"], numeric_fields: spec.fields.filter((f: string) => f === "value" || f === "id"), spec,
        non_finite_cells: [], datetime_fields: ["observed_at"],
        statistics: { scope: "full_filter", status: "available", row_count: filtered.length, distribution_status: "exact", groups_truncated: false,
          groups: [{ group: { parameter: "area", unit: "km2" }, row_count: 3,
            fields: { value: { count: 2, missing: 1, non_finite: 0, min: 0, max: 10, mean: 5, median: 5, std: 5, q25: 2.5, q75: 7.5 } } }] },
        method: { version: "explore-v1", std: "population (ddof=0)", exact_distribution_limit: 20000 },
        warnings: ["SOURCE_LICENCE_NOT_VERIFIED_BY_EXPLORER"], query: { sql: "SELECT value FROM observations LIMIT :limit", parameters: { limit: spec.limit } },
        generated_at: "2026-10-21T00:00:00Z", snapshot_sha256: "fixture-only",
      } } });
    }
    return route.fulfill({ json: {} });
  });
});

test("whole-filter statistics, zero, selected subset, unit groups and exports", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto("/analytics");
  const workbench = page.getByTestId("tabular-workbench");
  await expect(workbench).toBeVisible();
  await workbench.getByRole("button", { name: "Run exploration" }).click();
  await expect(workbench.getByTestId("full-statistics")).toContainText("Full filtered population");
  await expect(workbench.getByTestId("full-statistics")).toContainText("km2");
  await expect(workbench.getByTestId("preview-table").getByRole("cell", { name: "0", exact: true })).toBeVisible();
  await workbench.getByRole("checkbox", { name: "Select row 1", exact: true }).check();
  await expect(workbench.getByTestId("selected-statistics")).toContainText("Selected preview rows: 1");
  await expect(workbench.getByTestId("selected-statistics").getByTestId("mean-value")).toHaveText("0");
  await workbench.getByRole("checkbox", { name: "Select row 4", exact: true }).check();
  await expect(workbench.getByTestId("selected-statistics")).toContainText("m3/s");
  await expect(workbench.getByTestId("selected-statistics").getByTestId("mean-value")).toHaveCount(2);
  await expect(workbench.getByTestId("preview-chart")).toHaveCount(2);
  await workbench.getByLabel("Preview chart", { exact: true }).selectOption("time");
  await expect(workbench.getByTestId("preview-chart").locator("svg").first()).toBeVisible();
  const csv = page.waitForEvent("download");
  await workbench.getByRole("button", { name: "CSV · selected preview rows" }).click();
  const csvFile = await csv;
  expect(csvFile.suggestedFilename()).toBe("observations-selected-preview.csv");
  const csvText = await readFile((await csvFile.path())!, "utf8");
  expect(csvText).toContain("1,area,km2,0,2026-01-01");
  expect(csvText).not.toContain("2026-01-02");
  const json = page.waitForEvent("download");
  await workbench.getByRole("button", { name: "JSON · evidence" }).click();
  const jsonFile = await json;
  expect(jsonFile.suggestedFilename()).toBe("observations-evidence.json");
  const evidence = JSON.parse(await readFile((await jsonFile.path())!, "utf8"));
  expect(evidence.statistics.scope).toBe("full_filter");
  expect(evidence.preview_selection.scope).toBe("selected_preview_rows");
  expect(evidence.preview_selection.indices).toEqual([0, 3]);
  expect(evidence.query.parameters.limit).toBe(50);
  expect(errors).toEqual([]);
});

test("changing a query invalidates a late response even if transport cannot abort", async ({ page }) => {
  await page.addInitScript(() => { AbortController.prototype.abort = () => {}; });
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/analytics/explore", async route => {
    await gate;
    await route.fulfill({ json: { ok: true, data: { rows: [], statistics: { groups: [] } } } });
  });
  await page.goto("/analytics");
  const workbench = page.getByTestId("tabular-workbench");
  const request = page.waitForRequest("**/api/analytics/explore");
  await workbench.getByRole("button", { name: "Run exploration" }).click();
  const pending = await request;
  await expect(workbench.getByRole("button", { name: "Loading…" })).toBeDisabled();
  await workbench.getByRole("button", { name: "Reset query" }).click();
  release();
  await (await pending.response())!.finished();
  await expect(workbench.getByTestId("full-statistics")).toHaveCount(0);
  await expect(workbench.getByRole("button", { name: "Run exploration" })).toBeEnabled();
});

for (const [language, title, run, full, valueLabel, dateLabel, areaLabel] of [
  ["ru", "Табличный анализ", "Выполнить анализ", "Вся отфильтрованная совокупность", "Значение", "Дата наблюдения", "Площадь"],
  ["kk", "Кестелік талдау", "Талдауды орындау", "Толық сүзілген жиынтық", "Мән", "Бақылау күні", "Аудан"],
]) {
  test(`workbench controls and scope are translated: ${language}`, async ({ page }) => {
    await page.addInitScript(lang => localStorage.setItem("language", lang), language!);
    await page.goto("/analytics");
    const workbench = page.getByTestId("tabular-workbench");
    await expect(workbench.getByRole("heading", { name: title! })).toBeVisible();
    await workbench.getByRole("button", { name: run! }).click();
    await expect(workbench.getByTestId("full-statistics")).toContainText(full!);
    await expect(workbench.getByTestId("preview-table").getByRole("columnheader", { name: valueLabel!, exact: true })).toBeVisible();
    await expect(workbench.getByTestId("preview-table").getByRole("columnheader", { name: dateLabel!, exact: true })).toBeVisible();
    await expect(workbench.getByTestId("full-statistics")).toContainText(areaLabel!);
    await expect(workbench.getByTestId("preview-table")).toContainText("м³/с");
    const download = page.waitForEvent("download");
    await workbench.getByRole("button", { name: /CSV/ }).click();
    const text = await readFile((await (await download).path())!, "utf8");
    expect(text).toContain("4,flow,m3/s,100,2026-01-04"); // Presentation never rewrites exported source values.
  });
}

test("filters reset selection, empty results and failures remain explicit", async ({ page }) => {
  await page.goto("/analytics");
  const workbench = page.getByTestId("tabular-workbench");
  await workbench.getByRole("button", { name: "Run exploration" }).click();
  await workbench.getByRole("checkbox", { name: "Select row 1", exact: true }).check();
  await workbench.getByRole("button", { name: "Add filter" }).click();
  await workbench.getByLabel("Filter field 1").selectOption("value");
  await workbench.getByLabel("Filter operator 1").selectOption("gte");
  await workbench.getByLabel("Filter value 1").fill("9999");
  await expect(workbench.getByTestId("selected-statistics")).toHaveCount(0);
  await workbench.getByRole("button", { name: "Run exploration" }).click();
  await expect(workbench).toContainText("No matching rows");
  await page.route("**/api/analytics/explore", route => route.fulfill({ status: 503, json: { detail: "Warehouse unavailable" } }));
  await workbench.getByRole("button", { name: "Run exploration" }).click();
  await expect(workbench.getByRole("alert")).toHaveText("Warehouse unavailable");
  await workbench.getByRole("button", { name: "Reset query" }).click();
  await expect(workbench.getByLabel("Filter value 1")).toHaveCount(0);
});
