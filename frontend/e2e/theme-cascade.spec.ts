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

test("shared theme tokens reach shell, profile controls and settings in light and dark", async ({ page }) => {
  let loginMode = false;
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") {
      if (loginMode) return route.fulfill({ status: 401, json: { detail: "Unauthorized" } });
      return route.fulfill({ json: { ...profile, created_at: "2026-01-01T00:00:00Z" } });
    }
    if (path === "/api/profile") return route.fulfill({ json: profile });
    if (path === "/api/credentials") return route.fulfill({ json: [] });
    if (path === "/api/settings") return route.fulfill({ json: { language: "en", theme: "light", critical_alerts: true, ai_agent_events: true } });
    if (path === "/api/llm/preference") return route.fulfill({ json: null });
    if (path === "/api/llm/health") return route.fulfill({ json: { configured: false, available: false } });
    if (path === "/api/llm/catalog") return route.fulfill({ json: { provider: "anthropic", credential_id: null, models: [], error: null } });
    if (path === "/api/eo/status") return route.fulfill({ json: { configured: false, enabled: false, state: "DISABLED" } });
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => {
    localStorage.setItem("i18nextLng", "en");
    localStorage.setItem("language", "en");
    if (!localStorage.getItem("theme")) localStorage.setItem("theme", "light");
  });

  const artifactDir = resolve(process.cwd(), "../.tmp/theme-cascade-qa");
  mkdirSync(artifactDir, { recursive: true });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: /profile/i })).toBeVisible({ timeout: 10_000 });

  await page.getByRole("button", { name: /edit profile/i }).click();
  const profileColors = () => page.evaluate(() => {
    const styles = getComputedStyle(document.documentElement);
    const resolve = (value: string) => {
      const probe = document.createElement("span");
      probe.style.color = value;
      document.body.append(probe);
      const computed = getComputedStyle(probe).color;
      probe.remove();
      return computed;
    };
    const sidebar = getComputedStyle(document.querySelector(".sidebar")!);
    const topbar = getComputedStyle(document.querySelector(".topbar")!);
    const input = getComputedStyle(document.querySelector(".hydro-profile-page .login-input")!);
    const inputText = getComputedStyle(document.querySelector(".hydro-profile-page .login-input input")!);
    const primary = getComputedStyle(document.querySelector(".hydro-profile-page .profile-edit-form .primary-button")!);
    const secondary = getComputedStyle(document.querySelector(".hydro-profile-page .profile-edit-form .secondary-button")!);
    return {
      theme: document.documentElement.getAttribute("data-theme"),
      page: resolve(styles.getPropertyValue("--bg").trim()),
      pageAlias: resolve(styles.getPropertyValue("--app-page-bg").trim()),
      surface: resolve(styles.getPropertyValue("--surface").trim()),
      surfaceAlias: resolve(styles.getPropertyValue("--app-surface").trim()),
      inputToken: resolve(styles.getPropertyValue("--app-input").trim()),
      text: resolve(styles.getPropertyValue("--text").trim()),
      textAlias: resolve(styles.getPropertyValue("--app-text").trim()),
      sidebar: sidebar.backgroundColor,
      topbar: topbar.backgroundColor,
      inputBackground: input.backgroundColor,
      inputColor: inputText.color,
      primaryColor: primary.color,
      primaryBackground: primary.backgroundColor,
      primaryFontSize: parseFloat(primary.fontSize),
      primaryFontFamily: primary.fontFamily,
      secondaryFontSize: parseFloat(secondary.fontSize),
      secondaryFontFamily: secondary.fontFamily,
    };
  });

  const assertTheme = async (expected: { page: string; surface: string }) => {
    await expect.poll(() => page.locator(".sidebar").evaluate((element) => getComputedStyle(element).backgroundColor)).toBe(expected.surface);
    await expect.poll(() => page.locator(".topbar").evaluate((element) => getComputedStyle(element).backgroundColor)).toBe(expected.surface);
    const colors = await profileColors();
    expect(colors.page).toBe(expected.page);
    expect(colors.pageAlias).toBe(expected.page);
    expect(colors.surface).toBe(expected.surface);
    expect(colors.surfaceAlias).toBe(expected.surface);
    expect(colors.inputToken).toBe(expected.surface);
    expect(colors.textAlias).toBe(colors.text);
    expect(colors.sidebar).toBe(expected.surface);
    expect(colors.topbar).toBe(expected.surface);
    expect(colors.inputBackground).toBe(expected.surface);
    expect.soft(colors.inputColor, "Input text should remain aligned with the shared text token").toBe(colors.text);
    expect(contrast(colors.primaryColor, colors.primaryBackground), JSON.stringify(colors)).toBeGreaterThanOrEqual(4.5);
    expect(colors.primaryFontSize).toBeGreaterThanOrEqual(13);
    expect(colors.secondaryFontSize).toBeGreaterThanOrEqual(13);
    expect(colors.primaryFontFamily).toContain("Helvetica Neue");
    expect(colors.secondaryFontFamily).toContain("Helvetica Neue");
    const primary = page.locator(".hydro-profile-page .profile-edit-form .primary-button");
    await primary.hover();
    const hoverColors = await primary.evaluate((element) => ({ color: getComputedStyle(element).color, background: getComputedStyle(element).backgroundColor }));
    expect(contrast(hoverColors.color, hoverColors.background)).toBeGreaterThanOrEqual(4.5);
    await page.keyboard.press("Tab");
    await primary.focus();
    const outline = await primary.evaluate((element) => getComputedStyle(element).outlineColor);
    expect(contrast(outline, expected.page)).toBeGreaterThanOrEqual(3);
    return colors;
  };

  await assertTheme({ page: "rgb(243, 248, 252)", surface: "rgb(255, 255, 255)" });
  await page.screenshot({ path: resolve(artifactDir, "profile-light.png"), fullPage: true });
  await page.locator(".theme-toggle").click();
  await expect.poll(() => page.locator("html").getAttribute("data-theme")).toBe("dark");
  await assertTheme({ page: "rgb(12, 25, 38)", surface: "rgb(19, 42, 59)" });
  await page.screenshot({ path: resolve(artifactDir, "profile-dark.png"), fullPage: true });

  await page.locator('.sidebar a[href="/settings"]').click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("heading", { name: /settings/i })).toBeVisible({ timeout: 10_000 });
  const inspectSettings = async () => page.locator(".settings-page-v14").evaluate((element) => {
    const card = getComputedStyle(element.querySelector(".settings-card")!);
    const control = getComputedStyle(element.querySelector(".settings-select")!);
    const label = getComputedStyle(element.querySelector(".settings-row span")!);
    const primary = getComputedStyle(element.querySelector(".primary-button")!);
    const namedControls = Array.from(element.querySelectorAll<HTMLElement>(".settings-select, .settings-row .secondary-button, .settings-form-row .secondary-button, .settings-form-row input, .settings-form-row select"));
    const colors = getComputedStyle(document.documentElement);
    const resolveBg = (value: string) => {
      const probe = document.createElement("span");
      probe.style.backgroundColor = value;
      document.body.append(probe);
      const result = getComputedStyle(probe).backgroundColor;
      probe.remove();
      return result;
    };
    return {
      card: card.backgroundColor,
      control: control.backgroundColor,
      label: label.color,
      primaryColor: primary.color,
      primaryBackground: primary.backgroundColor,
      surface: resolveBg(colors.getPropertyValue("--app-surface")),
      input: resolveBg(colors.getPropertyValue("--app-input")),
      controls: namedControls.map((item) => ({ fontSize: parseFloat(getComputedStyle(item).fontSize), fontFamily: getComputedStyle(item).fontFamily })),
    };
  });
  const assertSettingsTheme = async (expectedSurface: string) => {
    await expect.poll(() => page.locator(".settings-page-v14 .settings-card").first().evaluate((element) => getComputedStyle(element).backgroundColor)).toBe(expectedSurface);
    const settingsColors = await inspectSettings();
    expect(settingsColors.card).toBe(expectedSurface);
    expect(settingsColors.surface).toBe(expectedSurface);
    expect(settingsColors.control).toBe(settingsColors.input);
    expect(contrast(settingsColors.label, settingsColors.card)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(settingsColors.primaryColor, settingsColors.primaryBackground)).toBeGreaterThanOrEqual(4.5);
    for (const control of settingsColors.controls) {
      expect(control.fontSize).toBeGreaterThanOrEqual(13);
      expect(control.fontFamily).toContain("Helvetica Neue");
    }
    return settingsColors;
  };
  const darkSettings = await assertSettingsTheme("rgb(19, 42, 59)");
  await page.screenshot({ path: resolve(artifactDir, "settings-dark.png"), fullPage: true });
  await page.locator(".theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  const lightSettings = await assertSettingsTheme("rgb(255, 255, 255)");
  await page.screenshot({ path: resolve(artifactDir, "settings-light.png"), fullPage: true });
  expect(darkSettings.controls.length).toBeGreaterThan(0);
  expect(lightSettings.controls.length).toBeGreaterThan(0);

  loginMode = true;
  await page.locator(".theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.goto("/login");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator(".login-form")).toBeVisible({ timeout: 10_000 });
  const loginColors = await page.locator(".login-page").evaluate((element) => {
    const input = getComputedStyle(element.querySelector(".login-input")!);
    const inputText = getComputedStyle(element.querySelector(".login-input input")!);
    const button = getComputedStyle(element.querySelector(".login-submit")!);
    return { inputBackground: input.backgroundColor, inputColor: inputText.color, buttonColor: button.color, buttonBackground: button.backgroundColor };
  });
  expect(loginColors.inputBackground).toBe("rgb(19, 42, 59)");
  expect(contrast(loginColors.inputColor, loginColors.inputBackground)).toBeGreaterThanOrEqual(4.5);
  expect(contrast(loginColors.buttonColor, loginColors.buttonBackground)).toBeGreaterThanOrEqual(4.5);
  const loginSubmit = page.locator(".login-submit");
  await loginSubmit.hover();
  const loginHover = await loginSubmit.evaluate((element) => ({ color: getComputedStyle(element).color, background: getComputedStyle(element).backgroundColor }));
  expect(contrast(loginHover.color, loginHover.background)).toBeGreaterThanOrEqual(4.5);
  await page.keyboard.press("Tab");
  await loginSubmit.focus();
  const loginFocusOutline = await loginSubmit.evaluate((element) => getComputedStyle(element).outlineColor);
  expect(contrast(loginFocusOutline, "rgb(12, 25, 38)")).toBeGreaterThanOrEqual(3);
  await page.screenshot({ path: resolve(artifactDir, "login-dark.png"), fullPage: true });
});
