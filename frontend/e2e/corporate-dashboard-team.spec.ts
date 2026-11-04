import { expect, test } from "@playwright/test";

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

test("dashboard reports unavailable data honestly and links to the project team on About", async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 41, email: "qa@example.test", full_name: "QA", role: "analyst", is_active: true } });
    if (path === "/api/analytics/catalog") return route.fulfill({ json: { ok: true, data: { available: false, datasets: [], table_count: 0, view_count: 0, total_rows: 0 } } });
    if (path === "/api/analytics/graph") return route.fulfill({ json: { ok: true, data: { available: false, nodes: [], edges: [], total_triples: 0 } } });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  await page.addInitScript(() => { localStorage.setItem("i18nextLng", "ru"); localStorage.setItem("language", "ru"); localStorage.setItem("theme", "light"); });
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: /обзор платформы/i })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("status")).toContainText(/нет подключения|недоступ/i);
  const primary = page.locator(".dashboard-primary-action");
  const light = await primary.evaluate((element) => {
    const button = getComputedStyle(element);
    const label = getComputedStyle(document.querySelector(".dashboard-stat-v2 span")!);
    const background = getComputedStyle(document.documentElement).backgroundColor;
    return { foreground: button.color, background: button.backgroundColor, muted: label.color, pageBackground: background };
  });
  expect(contrast(light.foreground, light.background)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(light.muted, light.pageBackground)).toBeGreaterThanOrEqual(4.5);
  await primary.hover();
  const lightHover = await primary.evaluate((element) => ({
    foreground: getComputedStyle(element).color,
    background: getComputedStyle(element).backgroundColor,
  }));
  expect(contrast(lightHover.foreground, lightHover.background)).toBeGreaterThanOrEqual(4.5);

  await page.locator(".theme-toggle").click();
  await expect.poll(() => page.locator("html").getAttribute("data-theme")).toBe("dark");
  const dark = await primary.evaluate((element) => {
    const button = getComputedStyle(element);
    const label = getComputedStyle(document.querySelector(".dashboard-stat-v2 span")!);
    const background = getComputedStyle(document.documentElement).backgroundColor;
    return { foreground: button.color, background: button.backgroundColor, muted: label.color, pageBackground: background };
  });
  expect(contrast(dark.foreground, dark.background)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(dark.muted, dark.pageBackground)).toBeGreaterThanOrEqual(4.5);
  await primary.hover();
  const darkHover = await primary.evaluate((element) => ({
    foreground: getComputedStyle(element).color,
    background: getComputedStyle(element).backgroundColor,
  }));
  expect(contrast(darkHover.foreground, darkHover.background)).toBeGreaterThanOrEqual(4.5);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const lakeNavigationLabel = page.locator('.sidebar a[href="/data-lake"] span');
  const labelWidths = await lakeNavigationLabel.evaluate((element) => ({ scroll: element.scrollWidth, client: element.clientWidth }));
  expect(labelWidths.scroll).toBeLessThanOrEqual(labelWidths.client);

  const aboutLink = page.locator('.dashboard-module-v2[href="/about"]');
  await expect(aboutLink).toBeVisible();
  await aboutLink.click();
  await expect(page).toHaveURL(/\/about$/);
  await expect(page.getByText("Ишмурзин Тимур")).toBeVisible();
  await expect(page.getByText("Сениор разработчик")).toBeVisible();
  await expect(page.getByText("Асель Оспан")).toBeVisible();
  await expect(page.getByText("CEO", { exact: true })).toBeVisible();
  await expect(page.getByText(/@/)).toHaveCount(0);
});
