import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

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

test("About is a navigable, localized, honest project page on desktop and mobile", async ({ page }) => {
  let fixtureLanguage = "en";
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const request = route.request();
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 41, email: "qa@example.test", full_name: "QA", role: "analyst", is_active: true } });
    if (path === "/api/settings") {
      if (request.method() === "PATCH") fixtureLanguage = request.postDataJSON().language;
      return route.fulfill({ json: { language: fixtureLanguage, theme: "light" } });
    }
    if (path === "/api/analytics/catalog") return route.fulfill({ json: { ok: true, data: { datasets: [], table_count: 0, view_count: 0, total_rows: 0 } } });
    if (path === "/api/analytics/graph") return route.fulfill({ json: { ok: true, data: { available: false, nodes: [], edges: [] } } });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  await page.addInitScript(() => { localStorage.setItem("i18nextLng", "en"); localStorage.setItem("language", "en"); });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));

  await page.goto("/dashboard");
  const aboutModule = page.getByRole("link", { name: /about the project/i });
  await expect(aboutModule).toBeVisible({ timeout: 10_000 });
  await aboutModule.click();
  await expect(page).toHaveURL(/\/about$/);
  await expect(page.getByRole("heading", { level: 1, name: /about|о проекте|жоба туралы/i })).toBeVisible();
  const about = page.locator(".about-page");
  await expect(about.getByText("Ишмурзин Тимур")).toBeVisible();
  await expect(about.getByText("Асель Оспан")).toBeVisible();
  await expect(about.getByText("R&D Lead")).toBeVisible();
  await expect(about.getByText("CEO", { exact: true })).toBeVisible();
  await expect(about.getByText("Research articles and materials will be added when provided.")).toBeVisible();
  await expect(about.locator('a[href^="http"]')).toHaveCount(0);

  const sectionNav = about.getByRole("navigation");
  const anchorLinks = sectionNav.locator('a[href^="#"]');
  await expect(anchorLinks).toHaveCount(5);
  const firstAnchor = anchorLinks.first();
  await firstAnchor.focus();
  await expect(firstAnchor).toBeFocused();
  const hash = await firstAnchor.getAttribute("href");
  await firstAnchor.press("Enter");
  await expect(page).toHaveURL(new RegExp(`${hash}$`));

  await page.getByRole("button", { name: "KK", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: /жоба туралы/i })).toBeVisible();
  await page.getByRole("button", { name: "RU", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: /о проекте/i })).toBeVisible();
  await page.getByRole("button", { name: "EN", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: /about/i })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(about).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.goBack();
  await expect(page).toHaveURL(/\/about$/);
  await page.goBack();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.locator(".about-page")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("About lists only internal PDFs and the specification link downloads a PDF", async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 41, email: "qa@example.test", full_name: "QA", role: "analyst", is_active: true } });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  const pdf = Buffer.from("%PDF-1.4\nfixture-only document\n%%EOF\n");
  await page.route("**/documents/**", async (route) => {
    const url = new URL(route.request().url());
    if (["/documents/ai-su-specification.pdf", "/documents/ai-su-user-guide.pdf"].includes(url.pathname)) {
      return route.fulfill({ status: 200, headers: { "content-type": "application/pdf" }, body: pdf });
    }
    return route.fulfill({ status: 404, headers: { "content-type": "text/html" }, body: "not found" });
  });
  await page.addInitScript(() => { localStorage.setItem("i18nextLng", "en"); localStorage.setItem("language", "en"); });
  await page.goto("/about");
  const specification = page.getByRole("link", { name: "Technical specification (PDF)" });
  await expect(specification).toBeVisible({ timeout: 10_000 });
  await expect(specification).toHaveAttribute("download", "");
  await expect(page.getByRole("link", { name: "User guide (PDF)" })).toBeVisible();
  await expect(page.locator('.about-page a[href^="http"]')).toHaveCount(0);
  const downloadPromise = page.waitForEvent("download");
  await specification.click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("ai-su-specification.pdf");
  const stream = await download.createReadStream();
  const chunks: Uint8Array[] = [];
  for await (const chunk of stream!) chunks.push(chunk as Uint8Array);
  expect(Buffer.concat(chunks).subarray(0, 8).toString()).toBe("%PDF-1.4");
});

test("published About project documents are real downloadable PDF files", async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 41, email: "qa@example.test", full_name: "QA", role: "analyst", is_active: true } });
    if (path === "/api/settings") return route.fulfill({ json: { language: "en", theme: "light" } });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  await page.addInitScript(() => { localStorage.setItem("i18nextLng", "en"); localStorage.setItem("language", "en"); });
  await page.goto("/about");
  const documents = page.locator(".about-document");
  await expect(documents.first()).toBeVisible({ timeout: 10_000 });
  const count = await documents.count();
  expect(count).toBeGreaterThan(0);
  for (let index = 0; index < count; index += 1) {
    const link = documents.nth(index);
    const href = await link.getAttribute("href");
    expect(href).toMatch(/^\/documents\/[\w-]+\.pdf$/);
    await expect(link).toHaveAttribute("download", "");
    const response = await page.request.get(new URL(href!, page.url()).toString());
    expect(response.status()).toBe(200);
    expect(response.headers()["content-type"]).toContain("application/pdf");
    expect((await response.body()).subarray(0, 5).toString()).toBe("%PDF-");
    const downloadPromise = page.waitForEvent("download");
    await link.click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toBe(href!.split("/").at(-1));
  }
});

test("About team, anchors, contrast and long localized labels remain usable at mobile widths", async ({ page }) => {
  let fixtureLanguage = "en";
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 41, email: "qa@example.test", full_name: "QA", role: "analyst", is_active: true } });
    if (path === "/api/settings") {
      if (request.method() === "PATCH") fixtureLanguage = request.postDataJSON().language;
      return route.fulfill({ json: { language: fixtureLanguage, theme: "light" } });
    }
    if (path === "/api/analytics/catalog") return route.fulfill({ json: { ok: true, data: { datasets: [], table_count: 0, view_count: 0, total_rows: 0 } } });
    if (path === "/api/analytics/graph") return route.fulfill({ json: { ok: true, data: { available: false, nodes: [], edges: [] } } });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  await page.addInitScript(() => {
    localStorage.setItem("i18nextLng", "en");
    localStorage.setItem("language", "en");
    localStorage.setItem("theme", "light");
  });
  const screenshotDir = resolve(process.cwd(), "../.tmp/about-redesign-qa");
  mkdirSync(screenshotDir, { recursive: true });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/about");
  const about = page.locator(".about-page");
  await expect(about.getByRole("heading", { level: 1, name: "About the project" })).toBeVisible();
  await expect(about.getByText("Ишмурзин Тимур")).toBeVisible();
  await expect(about.getByText("Асель Оспан")).toBeVisible();
  await expect(about.locator(".about-portrait span")).toHaveCount(2);
  await expect(about.locator(".about-portrait img")).toHaveCount(0);
  await page.screenshot({ path: resolve(screenshotDir, "about-desktop-light.png"), fullPage: true });

  const sectionNav = about.locator(".about-index");
  const anchors = sectionNav.locator('a[href^="#"]');
  await expect(anchors).toHaveCount(5);
  for (let index = 0; index < await anchors.count(); index += 1) {
    const href = await anchors.nth(index).getAttribute("href");
    expect(await about.locator(href!).count()).toBe(1);
  }

  await page.locator(".theme-toggle").click();
  await expect.poll(() => page.locator("html").getAttribute("data-theme")).toBe("dark");
  const darkColors = await about.evaluate((element) => {
    const pageBackground = getComputedStyle(document.documentElement).backgroundColor;
    const link = getComputedStyle(element.querySelector(".about-index a")!);
    const portrait = element.querySelector(".about-portrait")!;
    const initials = getComputedStyle(portrait.querySelector("span")!);
    const mutedRole = getComputedStyle(element.querySelector(".about-person-details p")!);
    const card = getComputedStyle(element.querySelector(".about-person")!);
    return {
      pageBackground,
      link: link.color,
      initials: initials.color,
      portraitBackground: getComputedStyle(portrait).backgroundColor,
      role: mutedRole.color,
      cardBackground: card.backgroundColor,
    };
  });
  expect(contrast(darkColors.link, darkColors.pageBackground)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(darkColors.initials, darkColors.portraitBackground)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(darkColors.role, darkColors.cardBackground)).toBeGreaterThanOrEqual(4.5);
  await anchors.first().focus();
  await page.keyboard.press("Tab");
  await expect(anchors.nth(1)).toBeFocused();
  const keyboardFocus = await anchors.nth(1).evaluate((element) => getComputedStyle(element).outlineColor);
  expect(contrast(keyboardFocus, darkColors.pageBackground)).toBeGreaterThanOrEqual(3);
  await page.screenshot({ path: resolve(screenshotDir, "about-desktop-dark.png"), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "KK", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: /жоба|Р–РѕР±Р°/i })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const teamAnchor = sectionNav.locator('a[href="#team"]');
  await teamAnchor.focus();
  await teamAnchor.press("Enter");
  await expect(page).toHaveURL(/#team$/);
  const teamPosition = await page.locator("#team-heading").evaluate((element) => element.getBoundingClientRect().top);
  const mobileNavBottom = await page.locator(".sidebar").evaluate((element) => element.getBoundingClientRect().bottom);
  expect(teamPosition).toBeGreaterThanOrEqual(mobileNavBottom - 1);
  await page.screenshot({ path: resolve(screenshotDir, "about-mobile-390-kk.png"), fullPage: true });

  await page.setViewportSize({ width: 320, height: 740 });
  await page.getByRole("button", { name: "RU", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: /о проекте|Рћ РїСЂРѕРµРєС‚Рµ/i })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.screenshot({ path: resolve(screenshotDir, "about-mobile-320-ru.png"), fullPage: true });
});
