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

const threads = [
  {
    id: 41,
    title: "Lake trend analysis",
    created_by_user_id: 1,
    created_at: "2026-10-30T10:00:00Z",
    updated_at: "2026-10-30T10:00:00Z",
    deleted_at: null,
    report_count: 1,
    last_report_at: "2026-10-30T10:00:00Z",
  },
];

const reports = [
  {
    id: 701,
    report_type: "decision",
    thread_id: 41,
    title: "Lake trend analysis",
    summary: "Observed change and supporting evidence.",
    content_markdown: "# Lake trend\n\nObserved change.",
    content_json: { question: "How did the lake change?" },
    generated_at: "2026-10-30T10:00:00Z",
    agent_name: "Decision Agent",
    provider: "fixture",
    model: null,
    trigger_type: "user",
    status: "completed",
    metrics_json: {},
    source_refs_json: [],
    created_by_user_id: 1,
    error: null,
    deleted_at: null,
  },
  {
    id: 702,
    report_type: "data_digest",
    thread_id: null,
    title: "Hydrology data digest for monitored stations across the Ili basin — daily observations and coverage summary",
    summary: "Coverage across current sources.",
    content_markdown: "# Hydrology digest\n\nCoverage summary.",
    content_json: {},
    generated_at: "2026-10-29T10:00:00Z",
    agent_name: "Data Digest",
    provider: "fixture",
    model: null,
    trigger_type: "scheduled",
    status: "completed",
    metrics_json: {},
    source_refs_json: [],
    created_by_user_id: 1,
    error: null,
    deleted_at: null,
  },
];

async function setupReports(page, options: { failReports?: boolean } = {}) {
  let currentReports = [...reports];
  await page.addInitScript(() => {
    localStorage.setItem("i18nextLng", "en");
    localStorage.setItem("language", "en");
  });
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") {
      return route.fulfill({ json: {
        id: 1, email: "report-test@example.org", full_name: "Report Test",
        role: "analyst", is_active: true,
      } });
    }
    if (path === "/api/agent-hub/threads" && request.method() === "GET") {
      return route.fulfill({ json: threads });
    }
    if (path === "/api/agent-hub/reports" && request.method() === "GET") {
      if (options.failReports) {
        return route.fulfill({ status: 503, json: { detail: "Report service unavailable" } });
      }
      return route.fulfill({ json: currentReports });
    }
    if (path === "/api/agent-hub/reports/701" && request.method() === "GET") {
      return route.fulfill({ json: reports[0] });
    }
    if (path === "/api/agent-hub/reports/702" && request.method() === "GET") {
      return route.fulfill({ json: reports[1] });
    }
    if (path === "/api/agent-hub/reports/999" && request.method() === "GET") {
      return route.fulfill({ status: 404, json: { detail: "Report not found" } });
    }
    if (path === "/api/agent-hub/threads/41/reports") {
      return route.fulfill({ json: [reports[0]] });
    }
    if (path === "/api/agent-hub/threads/41/messages") {
      return route.fulfill({ json: [reports[0]] });
    }
    if (path === "/api/agent-hub/status") {
      return route.fulfill({ json: {
        decision_agent: { provider: "fixture", configured: true, model: null },
        data_digest_agent: { provider: "fixture", configured: true, model: null },
        decision_models: { default: "claude", options: [] },
      } });
    }
    if (request.method() === "DELETE" && path === "/api/agent-hub/reports/701") {
      currentReports = currentReports.filter((report) => report.id !== 701);
      return route.fulfill({ json: { ok: true, report_id: 701 } });
    }
    return route.fulfill({ json: [] });
  });
}

test("reports route separates the searchable report library from the agent composer", async ({ page }) => {
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.setViewportSize({ width: 1440, height: 900 });
  await setupReports(page);
  await page.goto("/reports");

  await expect(page.locator(".reports-page")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "Reports" })).toBeVisible();
  await expect(page.locator(".aw-composer")).toHaveCount(0);
  const search = page.getByRole("searchbox", { name: "Search reports" });
  await expect(search).toBeVisible();
  await expect(page.locator(".reports-item")).toHaveCount(2);

  const decisionFilter = page.getByRole("button", { name: "Decisions" });
  await decisionFilter.click();
  await expect(decisionFilter).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".reports-item")).toHaveCount(1);
  const reportRow = page.locator(".reports-item");
  await reportRow.focus();
  await reportRow.click();
  const dialog = page.getByRole("dialog", { name: "Lake trend analysis" });
  await expect(dialog).toBeVisible();
  const desktopBox = await dialog.boundingBox();
  expect(desktopBox).not.toBeNull();
  expect(desktopBox!.width).toBeGreaterThanOrEqual(1100);
  expect(Math.abs(desktopBox!.x + desktopBox!.width / 2 - 720)).toBeLessThanOrEqual(2);
  await expect(dialog).toContainText("Observed change.");
  await page.keyboard.press("Tab");
  expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(reportRow).toBeFocused();
  await reportRow.click();
  await page.setViewportSize({ width: 390, height: 844 });
  const mobileBox = await page.getByRole("dialog", { name: "Lake trend analysis" }).boundingBox();
  expect(mobileBox).not.toBeNull();
  expect(mobileBox!.x).toBeGreaterThanOrEqual(0);
  expect(mobileBox!.x + mobileBox!.width).toBeLessThanOrEqual(390);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 900 });

  await page.locator(".aw-drawer-actions .aw-button").first().click();
  await expect.poll(() => page.evaluate(async () => (await navigator.clipboard.readText()).replace(/\r\n/g, "\n")))
    .toBe("# Lake trend\n\nObserved change.");
  await page.locator(".aw-drawer-actions .aw-button").nth(1).click();
  await expect(page).toHaveURL(/\/agents\?thread=41/);
  await expect(page.locator(".aw-composer textarea")).toBeVisible();
});

test("reports search and filters remain usable on mobile and expose an empty result", async ({ page }) => {
  await setupReports(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/reports");

  const search = page.getByRole("searchbox", { name: "Search reports" });
  await search.fill("digest");
  await expect(page.locator(".reports-item")).toHaveCount(1);
  await expect(page.locator(".reports-item")).toContainText("Hydrology data digest");
  const decisionFilter = page.getByRole("button", { name: "Decisions" });
  await decisionFilter.click();
  await expect(decisionFilter).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".reports-empty")).toBeVisible();
});

test("report deep links open a listed report and explain an unknown report id", async ({ page }) => {
  await setupReports(page);
  await page.goto("/reports?report=701");
  await expect(page.getByRole("dialog")).toContainText("Lake trend analysis");

  await page.goto("/reports?report=999");
  await expect(page.getByRole("alert")).toBeVisible();
});

test("reports route gives a visible error state when report loading fails", async ({ page }) => {
  await setupReports(page, { failReports: true });
  await page.goto("/reports");

  await expect(page.getByRole("alert")).toContainText("Report service unavailable");
  await expect(page.locator(".aw-composer")).toHaveCount(0);
});

test("reports detail can be deleted from the library", async ({ page }) => {
  await setupReports(page);
  await page.goto("/reports");
  await page.locator(".reports-item").first().click();
  page.on("dialog", (dialog) => dialog.accept());
  await page.locator(".aw-drawer-actions .aw-button-danger").click();
  await expect(page.locator(".reports-item")).toHaveCount(1);
});

test("Reports controls keep token contrast and long titles fit on a dark mobile viewport", async ({ page }) => {
  await page.addInitScript(() => { localStorage.setItem("theme", "light"); });
  await setupReports(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/reports");

  const search = page.getByRole("searchbox", { name: "Search reports" });
  await search.fill("digest");
  const title = page.locator(".reports-item h2");
  await expect(title).toBeVisible();
  const lightLayout = await page.evaluate(() => {
    const titleElement = document.querySelector(".reports-item h2")!;
    const navLabel = document.querySelector('.sidebar a[href="/data-lake"] span')!;
    return {
      documentWidth: document.documentElement.scrollWidth,
      titleScroll: titleElement.scrollWidth,
      titleClient: titleElement.clientWidth,
      navScroll: navLabel.scrollWidth,
      navClient: navLabel.clientWidth,
    };
  });
  expect(lightLayout.documentWidth).toBeLessThanOrEqual(390);
  expect(lightLayout.titleScroll).toBeLessThanOrEqual(lightLayout.titleClient);
  expect(lightLayout.navScroll).toBeLessThanOrEqual(lightLayout.navClient);

  const lightColors = await search.evaluate((element) => {
    const input = getComputedStyle(element);
    const placeholder = getComputedStyle(element, "::placeholder");
    const pageBackground = getComputedStyle(document.documentElement).backgroundColor;
    return {
      background: input.backgroundColor,
      foreground: input.color,
      placeholder: placeholder.color,
      pageBackground,
      muted: getComputedStyle(document.querySelector(".reports-count")!).color,
    };
  });
  expect(lightColors.background).toBe("rgb(255, 255, 255)");
  expect(contrast(lightColors.foreground, lightColors.background)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(lightColors.placeholder, lightColors.background)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(lightColors.muted, lightColors.pageBackground)).toBeGreaterThanOrEqual(4.5);

  await page.locator(".theme-toggle").click();
  await expect.poll(() => page.locator("html").getAttribute("data-theme")).toBe("dark");
  const darkColors = await search.evaluate((element) => {
    const input = getComputedStyle(element);
    const placeholder = getComputedStyle(element, "::placeholder");
    const pageBackground = getComputedStyle(document.documentElement).backgroundColor;
    return {
      background: input.backgroundColor,
      foreground: input.color,
      placeholder: placeholder.color,
      pageBackground,
      muted: getComputedStyle(document.querySelector(".reports-count")!).color,
    };
  });
  expect(darkColors.background).toBe("rgb(27, 34, 48)");
  expect(contrast(darkColors.foreground, darkColors.background)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(darkColors.placeholder, darkColors.background)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(darkColors.muted, darkColors.pageBackground)).toBeGreaterThanOrEqual(4.5);

  await search.focus();
  await page.keyboard.press("Tab");
  const focusedFilter = page.locator(".reports-filters button").first();
  await expect(focusedFilter).toBeFocused();
  const focus = await focusedFilter.evaluate((element) => ({
    style: getComputedStyle(element).outlineStyle,
    color: getComputedStyle(element).outlineColor,
    background: getComputedStyle(document.documentElement).backgroundColor,
  }));
  expect(focus.style).not.toBe("none");
  expect(contrast(focus.color, focus.background)).toBeGreaterThanOrEqual(3);
});
