import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

const profile = {
  id: 41,
  email: "qa@example.test",
  full_name: "QA Analyst",
  organization: "Water Lab",
  position: "Analyst",
  phone: "+7 700 000 00 00",
  role: "analyst",
  is_active: true,
};

function isBlue(color: string): boolean {
  const hex = color.trim().match(/^#([\da-f]{3}|[\da-f]{6})$/i)?.[1];
  const expanded = hex?.length === 3 ? [...hex].map((digit) => `${digit}${digit}`).join("") : hex;
  const channels = expanded
    ? expanded.match(/[\da-f]{2}/gi)?.map((channel) => parseInt(channel, 16))
    : color.match(/[\d.]+/g)?.slice(0, 3).map(Number);
  return !!channels && channels.length === 3 && channels[2] > channels[0] && channels[2] >= channels[1];
}

function luminance(color: string): number {
  const channels = color.match(/[\d.]+/g)?.slice(0, 3).map(Number);
  if (!channels || channels.length !== 3) throw new Error(`Unexpected computed color: ${color}`);
  const linear = channels.map((channel) => {
    const value = channel / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
}

function contrast(foreground: string, background: string): number {
  const values = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (values[0] + 0.05) / (values[1] + 0.05);
}

test("water-themed pages retain blue colors and fit mobile, tablet, and desktop widths", async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { ...profile, created_at: "2026-01-01T00:00:00Z" } });
    if (path === "/api/profile") return route.fulfill({ json: profile });
    if (path === "/api/credentials") return route.fulfill({ json: [] });
    if (path === "/api/settings") return route.fulfill({ json: { language: "en", theme: "light", critical_alerts: true, ai_agent_events: true } });
    if (path === "/api/llm/preference") return route.fulfill({ json: null });
    if (path === "/api/llm/health") return route.fulfill({ json: { configured: false, available: false } });
    if (path === "/api/llm/catalog") return route.fulfill({ json: { provider: "anthropic", credential_id: null, models: [], error: null } });
    if (path === "/api/eo/status") return route.fulfill({ json: { configured: false, enabled: false, state: "DISABLED" } });
    if (path === "/api/analytics/catalog") return route.fulfill({ json: { ok: true, data: { available: false, datasets: [], table_count: 0, view_count: 0, total_rows: 0 } } });
    if (path === "/api/analytics/graph") return route.fulfill({ json: { ok: true, data: { available: false, nodes: [], edges: [], total_triples: 0 } } });
    if (path === "/api/analytics/overview") return route.fulfill({ json: { ok: true, data: {} } });
    if (path === "/api/analytics/dashboard") return route.fulfill({ json: { version: 1, initialized: true, visuals: [] } });
    if (path === "/api/analytics/relationships") return route.fulfill({ json: { ok: true, data: [] } });
    if (path === "/api/analytics/graph/explorer") return route.fulfill({ json: { ok: true, data: { nodes: [], edges: [] } } });
    if (path === "/api/data/sources") return route.fulfill({ json: { sources: [] } });
    if (path === "/api/agent-hub/reports") return route.fulfill({ json: [] });
    if (path === "/api/agent-hub/threads" && request.method() === "POST") return route.fulfill({ json: {
      id: 1, title: "New chat", created_by_user_id: 41, created_at: "2026-11-02T00:00:00Z",
      updated_at: "2026-11-02T00:00:00Z", deleted_at: null, report_count: 0, last_report_at: null,
    } });
    if (path.startsWith("/api/agent-hub/threads/") && path.endsWith("/reports")) return route.fulfill({ json: [] });
    if (path === "/api/agent-hub/threads") return route.fulfill({ json: [] });
    if (path === "/api/agent-hub/status") return route.fulfill({ json: {
      decision_agent: { provider: "anthropic", configured: false, model: null },
      data_digest_agent: { provider: "anthropic", configured: false, model: null },
      decision_models: { default: "claude", options: [{ id: "claude", label: "Claude", configured: false, available: false, model: null }] },
    } });
    if (path === "/api/agent-hub/runs") return route.fulfill({ json: [] });
    if (path === "/api/agent-hub/ingestion-status") return route.fulfill({ json: { status: "idle", run_id: null } });
    if (path === "/api/agent-hub/schedule") return route.fulfill({ json: { id: 1, enabled: false, frequency: "weekly", interval_value: 7, weekday: 1, run_time: "09:00", timezone: "Asia/Almaty", parser_mode: "changed_only", last_started_at: null, last_success_at: null, last_failed_at: null, next_run_at: null, updated_at: "2026-01-01T00:00:00Z" } });
    if (path === "/api/ingestion/jobs") return route.fulfill({ json: [] });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  await page.addInitScript(() => {
    localStorage.setItem("i18nextLng", "en");
    localStorage.setItem("language", "en");
    localStorage.setItem("theme", "light");
  });

  const runtimeErrors: string[] = [];
  page.on("pageerror", (error) => runtimeErrors.push(error.message));
  const artifacts = resolve(process.cwd(), "../.tmp/sky-theme-qa");
  mkdirSync(artifacts, { recursive: true });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/dashboard");
  const dashboard = page.locator(".dashboard-page-v2");
  await expect(dashboard).toBeVisible({ timeout: 10_000 });
  await expect(dashboard.locator("h1")).toHaveCount(1);
  await expect(page.locator(".topbar h1")).toHaveCount(0);
  await expect(page.getByRole("status")).toContainText(/offline|unavailable/i);
  const accent = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim());
  expect(isBlue(accent), `Expected blue accent token, got ${accent}`).toBe(true);
  const primaryAction = page.locator(".dashboard-primary-action");
  const lightAction = await primaryAction.evaluate((element) => {
    const style = getComputedStyle(element);
    return { color: style.color, background: style.backgroundColor, page: getComputedStyle(document.documentElement).backgroundColor };
  });
  expect(contrast(lightAction.color, lightAction.background === "rgba(0, 0, 0, 0)" ? lightAction.page : lightAction.background)).toBeGreaterThanOrEqual(4.5);
  await primaryAction.focus();
  const lightFocus = await primaryAction.evaluate((element) => getComputedStyle(element).outlineColor);
  expect(contrast(lightFocus, lightAction.page)).toBeGreaterThanOrEqual(3);
  await page.screenshot({ path: resolve(artifacts, "dashboard-1440-light.png"), fullPage: true });

  await page.locator(".theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect.poll(() => page.locator(".sidebar").evaluate((element) => getComputedStyle(element).backgroundColor)).toBe("rgb(19, 42, 59)");
  const darkTokens = await page.evaluate(() => {
    const style = getComputedStyle(document.documentElement);
    return ["--bg", "--surface", "--text", "--accent", "--text-muted"].map((name) => style.getPropertyValue(name).trim());
  });
  for (const token of darkTokens) expect(isBlue(token), `Expected blue dark token, got ${token}`).toBe(true);
  const darkAction = await primaryAction.evaluate((element) => {
    const style = getComputedStyle(element);
    return { color: style.color, background: style.backgroundColor, page: getComputedStyle(document.documentElement).backgroundColor };
  });
  expect(contrast(darkAction.color, darkAction.background === "rgba(0, 0, 0, 0)" ? darkAction.page : darkAction.background)).toBeGreaterThanOrEqual(4.5);
  await primaryAction.focus();
  const darkFocus = await primaryAction.evaluate((element) => getComputedStyle(element).outlineColor);
  expect(contrast(darkFocus, darkAction.page)).toBeGreaterThanOrEqual(3);
  await page.screenshot({ path: resolve(artifacts, "dashboard-1440-dark.png"), fullPage: true });

  const pageCases = [
    { path: "/about", selector: ".about-page", screenshot: "about-mobile-390.png" },
    { path: "/profile", selector: ".hydro-profile-page", screenshot: "profile-mobile-390.png" },
    { path: "/settings", selector: ".settings-page-v14", screenshot: "settings-mobile-390.png" },
    { path: "/reports", selector: ".reports-page", screenshot: "reports-mobile-390.png" },
    { path: "/data-lake", selector: ".lake-page", screenshot: "data-lake-mobile-390.png" },
    { path: "/analytics", selector: ".eda-dashboard-page", screenshot: "analytics-mobile-390.png" },
    { path: "/agents", selector: ".aw-page", screenshot: "agents-mobile-390.png" },
    { path: "/automation", selector: ".automation-page-v2", screenshot: "automation-mobile-390.png" },
  ];
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/dashboard");
  const dashboardNavigation = page.locator(".sidebar");
  await expect(dashboardNavigation).toBeVisible();
  const navigationWidth = await dashboardNavigation.evaluate((element) => ({ client: element.clientWidth, scroll: element.scrollWidth }));
  if (navigationWidth.scroll > navigationWidth.client) {
    await expect(dashboardNavigation).toHaveClass(/has-overflow-right/);
    const lastNavigationLink = page.locator('.sidebar a[href="/analytics"]');
    await lastNavigationLink.scrollIntoViewIfNeeded();
    const navBounds = await dashboardNavigation.evaluate((element) => element.getBoundingClientRect().toJSON());
    const linkBounds = await lastNavigationLink.evaluate((element) => element.getBoundingClientRect().toJSON());
    expect(linkBounds.left).toBeGreaterThanOrEqual(navBounds.left - 1);
    expect(linkBounds.right).toBeLessThanOrEqual(navBounds.right + 1);
    await dashboardNavigation.evaluate((element) => { element.scrollLeft = 0; });
  }
  for (const item of pageCases) {
    for (const width of [320, 390, 768, 1440]) {
      await page.setViewportSize({ width, height: width <= 390 ? 844 : 900 });
      await page.goto(item.path);
      const root = page.locator(item.selector);
      await expect(root).toBeVisible({ timeout: 10_000 });
      await expect(root.locator("h1")).toHaveCount(1);
      await expect(page.locator(".topbar h1")).toHaveCount(0);
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if (width === 390) await page.screenshot({ path: resolve(artifacts, item.screenshot), fullPage: true });
    }
  }
  expect(runtimeErrors).toEqual([]);
});
