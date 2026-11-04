import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";

const output = "../.tmp/hydrology-ui-owned-final";
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ channel: "chrome", headless: true });

const columns = [
  { name: "station", label: "Hydropost", kind: "text", type: "text", nullable: false },
  { name: "basin", label: "Basin", kind: "text", type: "text", nullable: false },
  { name: "level_m", label: "Water level (m)", kind: "numeric", type: "numeric", nullable: false },
  { name: "observed_at", label: "Observed", kind: "datetime", type: "datetime", nullable: false },
];
const rows = [
  { station: "Ili at Kapshagay", basin: "Balkhash–Alakol", level_m: 2.41, observed_at: "2026-10-29" },
  { station: "Irtysh at Semey", basin: "Irtysh", level_m: 3.18, observed_at: "2026-10-29" },
  { station: "Syr Darya at Kyzylorda", basin: "Syr Darya", level_m: 1.77, observed_at: "2026-10-28" },
];
const dataset = { name: "fact_water_levels", label: "Water level observations", kind: "table", row_count: 3, columns, foreign_keys: [] };

async function capture(routeName, width, height) {
  const context = await browser.newContext({ viewport: { width, height }, locale: "en-US" });
  await context.addInitScript(() => { localStorage.setItem("language", "en"); localStorage.setItem("i18nextLng", "en"); });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("requestfailed", request => errors.push(`failed ${request.url()}: ${request.failure()?.errorText}`));
  page.on("console", message => { if (message.type() === "error") errors.push(`console ${message.text()}`); });
  await page.route("**/api/**", async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 1, role: "analyst", email: "review@example.org", full_name: "Review Analyst", is_active: true } });
    if (path === "/api/analytics/catalog") return route.fulfill({ json: { ok: true, data: { table_count: 1, view_count: 0, total_rows: 3, datasets: [dataset] } } });
    if (path === "/api/analytics/overview") return route.fulfill({ json: { ok: true, data: { dwh: { tables: 1, views: 0, total_rows: 3 }, graph: { status: "UNAVAILABLE" } } } });
    if (path === "/api/analytics/dashboard") return route.fulfill({ json: { version: 1, initialized: true, visuals: [] } });
    if (path === "/api/analytics/relationships") return route.fulfill({ json: { ok: true, data: { nodes: [], edges: [] } } });
    if (path === "/api/analytics/graph") return route.fulfill({ json: { ok: true, data: { available: false } } });
    if (path === "/api/analytics/sources") return route.fulfill({ json: { sources: [] } });
    if (path.includes("/api/analytics/datasets/") && path.endsWith("/rows")) return route.fulfill({ json: { ok: true, data: { total: 3, rows } } });
    if (path.startsWith("/api/analytics/datasets/") && path.endsWith("/profile")) return route.fulfill({ json: { ok: true, data: {} } });
    if (path === "/api/analytics/explore") return route.fulfill({ json: { ok: true, data: { dataset: dataset.name, columns: columns.map(c => c.name), rows, total_rows: 3, group_fields: ["basin"], numeric_fields: ["level_m"], non_finite_cells: [], datetime_fields: ["observed_at"], statistics: { scope: "full_filter", status: "available", row_count: 3, distribution_status: "exact", groups_truncated: false, groups: [] }, method: { version: "explore-v1", std: "population (ddof=0)", exact_distribution_limit: 20000 }, warnings: [], query: { sql: "fixture", parameters: {} }, generated_at: "2026-11-02T00:00:00Z", snapshot_sha256: "fixture-only" } } });
    if (path === "/api/agent-hub/status") return route.fulfill({ json: { decision_agent: { configured: true }, data_digest_agent: { configured: true }, decision_models: { default: "ai_su_local", options: [{ id: "ai_su_local", configured: true, available: true, label: "AI-SU Local" }] } } });
    if (path === "/api/agent-hub/threads") return route.fulfill({ json: [] });
    if (path === "/api/agent-hub/reports") return route.fulfill({ json: routeName === "reports" ? [
      { id: 1, report_type: "decision", thread_id: null, title: "Ili basin water-level assessment", summary: "Recent gauge readings and their observed range for the Ili basin.", content_markdown: "# Ili basin water-level assessment\n\nObserved gauge readings are listed with their source dates.", content_json: {}, generated_at: "2026-10-30T12:00:00Z", agent_name: "Decision Agent", provider: "local", model: "ai_su_local", trigger_type: "manual", status: "completed", metrics_json: {}, source_refs_json: [], created_by_user_id: 1, error: null, deleted_at: null },
      { id: 2, report_type: "data_digest", thread_id: null, title: "Daily hydrology digest", summary: "Station observations across the monitored basins.", content_markdown: "# Daily hydrology digest", content_json: {}, generated_at: "2026-10-29T09:00:00Z", agent_name: "Data Digest", provider: "local", model: null, trigger_type: "manual", status: "completed", metrics_json: {}, source_refs_json: [], created_by_user_id: 1, error: null, deleted_at: null }
    ] : [] });
    if (path === "/api/agent-hub/runs") return route.fulfill({ json: [] });
    if (path === "/api/agent-hub/ingestion-status") return route.fulfill({ json: { status: "idle", run_id: null } });
    if (path === "/api/data/snapshot") return route.fulfill({ json: { snapshot_id: null, created_at: null, stores: {} } });
    return route.fulfill({ json: path.startsWith("/api/agent-hub/") ? [] : {} });
  });
  await page.goto(`http://127.0.0.1:5175/${routeName}`, { waitUntil: "domcontentloaded" });
  process.stdout.write(`loaded ${routeName} ${width}: ${JSON.stringify({ url: page.url(), text: (await page.locator("body").innerText()).slice(0, 220) })}\n`);
  await page.waitForTimeout(2000);
  process.stdout.write(`settled ${routeName} ${width}: ${JSON.stringify({ text: (await page.locator("body").innerText()).slice(0, 300), errors })}\n`);
  if (routeName === "analytics") {
    await page.locator(".eda-dashboard-page h1").waitFor({ state: "visible" });
    await page.getByTestId("tabular-workbench").waitFor({ state: "visible" });
  } else if (routeName === "data-lake") {
    await page.locator(".dataset-titlebar h2").waitFor({ state: "visible" });
    await page.locator(".dataset-table-wrap tbody tr").first().waitFor({ state: "visible" });
  } else if (routeName === "dashboard") {
    await page.locator(".dashboard-page-v2 h1").waitFor({ state: "visible" });
  } else if (routeName === "reports") {
    await page.locator(".reports-page h1").waitFor({ state: "visible" });
    await page.locator(".reports-item").first().waitFor({ state: "visible" });
  } else {
    await page.locator(".aw-shell").waitFor({ state: "visible" });
    await page.locator(".aw-composer textarea").waitFor({ state: "visible" });
  }
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${output}/${routeName}-${width}.png`, fullPage: true });
  if (routeName === "reports") {
    await page.locator(".reports-item").first().click();
    await page.locator(".aw-drawer").waitFor({ state: "visible" });
    await page.screenshot({ path: `${output}/reports-detail-${width}.png`, fullPage: true });
  }
  const result = await page.evaluate(() => ({ width: document.documentElement.scrollWidth, viewport: document.documentElement.clientWidth, text: document.body.innerText.slice(0, 170) }));
  process.stdout.write(`${routeName} ${width}: ${JSON.stringify({ ...result, errors })}\n`);
  await context.close();
}

for (const routeName of ["dashboard"]) {
  for (const [width, height] of [[1440, 900], [390, 844]]) await capture(routeName, width, height);
}
await browser.close();
