import { expect, test, type Page } from "@playwright/test";

const profile = {
  id: 41, email: "qa@example.test", full_name: "QA Analyst", organization: "Water Lab",
  position: "Analyst", phone: "+7 700 000 00 00", role: "analyst", is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

const scene = {
  scene_id: "S2-TEST-20261030", provider: "copernicus_dataspace", collection: "sentinel-2-l2a",
  acquisition_datetime: "2026-10-30T05:36:39.024Z", cloud_cover: 5, asset_keys: ["B03_10m", "B08_10m"],
};

async function installApiFixtures(page: Page, scenes: unknown[] = []) {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: profile });
    if (path === "/api/profile") return route.fulfill({ json: profile });
    if (path === "/api/settings") return route.fulfill({ json: { language: "en", theme: "light", critical_alerts: true, ai_agent_events: true } });
    if (path === "/api/credentials") return route.fulfill({ json: [] });
    if (path === "/api/llm/preference") return route.fulfill({ json: null });
    if (path === "/api/llm/health") return route.fulfill({ json: { configured: false, available: false, status: "DISABLED" } });
    if (path === "/api/llm/catalog") return route.fulfill({ json: { provider: "anthropic", credential_id: null, models: [], error: null } });
    if (path === "/api/eo/status") return route.fulfill({ json: {
      provider: { configured: false, enabled: false, state: "DISABLED", provider: "Copernicus Data Space",
        credentials_configured: false, stac_reachable: false, asset_access_ready: false, raster_backend: "not configured" },
      dynamic_qgis_publication: false,
    } });
    if (path === "/api/analytics/map/features") return route.fulfill({ json: { data: { features: [
      { id: "fixture-lake", label: "Fixture Lake", category: "lake", iri: "https://example.test/id/fixture-lake",
        lat: 46, lon: 75, source: "fixture", source_kind: "dwh", dataset: "water", dataset_label: "Water", properties: [] },
    ], network_links: [], evidence_relation_inventory: [] } } });
    if (path === "/api/eo/imports/scenes") return route.fulfill({ json: { items: scenes } });
    if (path === "/api/eo/observations") return route.fulfill({ json: { items: [], total: 0 } });
    return route.fulfill({ status: 503, json: { detail: "TEST_SERVICE_UNAVAILABLE" } });
  });
  await page.addInitScript(() => {
    localStorage.setItem("i18nextLng", "en");
    localStorage.setItem("language", "en");
    localStorage.setItem("theme", "light");
  });
}

const neutral = (value: string) => {
  const components = value.match(/[\d.]+/g)?.slice(0, 3).map(Number);
  return !!components && Math.max(...components) - Math.min(...components) <= 2;
};

function luminance(value: string) {
  const channels = value.match(/[\d.]+/g)?.slice(0, 3).map(Number);
  if (!channels || channels.length !== 3) throw new Error(`Unexpected color ${value}`);
  const [r, g, b] = channels.map((part) => {
    const v = part / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(foreground: string, background: string) {
  const [high, low] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (high + 0.05) / (low + 0.05);
}

async function setTheme(page: Page, theme: "light" | "dark") {
  await page.evaluate((next) => {
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("theme", next);
    document.getAnimations().forEach((animation) => animation.finish());
  }, theme);
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
}

test("Settings provider badge, icons, switches and controls stay neutral/readable in both themes", async ({ page }) => {
  await installApiFixtures(page);
  await page.goto("/settings");
  await expect(page.locator(".settings-page-v14")).toBeVisible();
  await expect(page.locator(".satellite-provider[data-state=DISABLED]")).toBeVisible();

  for (const theme of ["light", "dark"] as const) {
    await setTheme(page, theme);
    const result = await page.evaluate(() => {
      const provider = document.querySelector<HTMLElement>(".satellite-provider[data-state=DISABLED]")!;
      const badge = provider.querySelector<HTMLElement>(".satellite-provider__head b")!;
      const icon = document.querySelector<HTMLElement>(".settings-page-v14 .settings-icon")!;
      const checked = document.querySelector<HTMLInputElement>(".settings-page-v14 .settings-checkbox:checked")!;
      const select = document.querySelector<HTMLSelectElement>(".settings-page-v14 .settings-select")!;
      const action = document.querySelector<HTMLElement>(".settings-page-v14 .primary-button")!;
      const css = (element: Element) => getComputedStyle(element);
      const matchedRules: Array<{ selector: string; color: string; background: string; important: boolean; source: string }> = [];
      const inspectRules = (rules: CSSRuleList, source: string) => {
        for (const rule of Array.from(rules)) {
          if (rule instanceof CSSStyleRule) {
            try {
              if (!action.matches(rule.selectorText)) continue;
              const colorIndex = rule.style.getPropertyValue("color");
              const backgroundIndex = rule.style.getPropertyValue("background-color") || rule.style.getPropertyValue("background");
              if (colorIndex || backgroundIndex) matchedRules.push({
                selector: rule.selectorText, color: colorIndex, background: backgroundIndex,
                important: rule.style.getPropertyPriority("color") === "important" || rule.style.getPropertyPriority("background") === "important" || rule.style.getPropertyPriority("background-color") === "important",
                source,
              });
            } catch { /* Ignore selectors unsupported by Element.matches. */ }
          } else if ("cssRules" in rule) {
            try { inspectRules((rule as CSSGroupingRule).cssRules, source); } catch { /* Cross-origin stylesheet. */ }
          }
        }
      };
      for (const sheet of Array.from(document.styleSheets)) {
        try { inspectRules(sheet.cssRules, sheet.href || (sheet.ownerNode as HTMLElement | null)?.id || "injected style"); } catch { /* Cross-origin stylesheet. */ }
      }
      return {
        provider: { color: css(provider).color, background: css(provider).backgroundColor },
        badge: { color: css(badge).color, background: css(badge).backgroundColor },
        icon: { color: css(icon).color, svgStroke: css(icon.querySelector("svg")!).stroke, background: css(icon).backgroundColor },
        checkbox: { accent: css(checked).accentColor, checked: checked.checked },
        select: { color: css(select).color, background: css(select).backgroundColor, border: css(select).borderColor },
        action: { color: css(action).color, background: css(action).backgroundColor, disabled: (action as HTMLButtonElement).disabled,
          actionBg: css(action).getPropertyValue("--action-bg"), actionFg: css(action).getPropertyValue("--action-fg"), matchedRules },
        focus: (() => { select.focus(); const style = css(select); return { outline: style.outlineColor, width: style.outlineWidth }; })(),
      };
    });
    expect(result.checkbox.checked).toBe(true);
    for (const [name, pair] of Object.entries({ provider: result.provider, badge: result.badge, icon: result.icon })) {
      expect(neutral(pair.color), `${theme} ${name} foreground ${JSON.stringify(result)}`).toBe(true);
      expect(neutral(pair.background), `${theme} ${name} background ${JSON.stringify(result)}`).toBe(true);
    }
    expect(neutral(result.checkbox.accent), `${theme} checkbox accent ${JSON.stringify(result)}`).toBe(true);
    expect(neutral(result.select.color)).toBe(true);
    expect(neutral(result.select.background)).toBe(true);
    expect(neutral(result.select.border)).toBe(true);
    expect(contrast(result.select.color, result.select.background)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(result.provider.color, result.provider.background)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(result.badge.color, result.badge.background)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(result.action.color, result.action.background), `${theme} Settings primary button ${JSON.stringify(result)}`).toBeGreaterThanOrEqual(4.5);
    expect(result.focus.width).not.toBe("0px");
    expect(neutral(result.focus.outline)).toBe(true);
    expect(contrast(result.focus.outline, result.select.background)).toBeGreaterThanOrEqual(3);
  }
});

test("Satellite import active controls, links and native checkbox accents are neutral in both themes", async ({ page }) => {
  await installApiFixtures(page, [scene]);
  await page.goto("/data-lake");
  await expect(page.locator(".lake-tabs button")).toHaveCount(3);
  await page.locator(".lake-tabs button").nth(2).click();
  await expect(page.locator(".eo-import")).toBeVisible();
  await expect(page.locator(".eo-history-toggle input[type=checkbox]")).toBeAttached();
  await page.getByRole("button", { name: "Copernicus", exact: true }).click();
  const selectedScene = page.locator(".eo-scene-browser button.active");
  await expect(selectedScene).toHaveCount(1);
  await page.locator(".eo-history-toggle input").check();
  await expect(page.locator(".eo-history-toggle input")).toBeChecked();

  for (const theme of ["light", "dark"] as const) {
    await setTheme(page, theme);
    const result = await page.evaluate(() => {
      const mode = document.querySelector<HTMLElement>(".eo-mode button.active")!;
      const scene = document.querySelector<HTMLElement>(".eo-scene-browser button.active")!;
      const link = document.querySelector<HTMLElement>(".eo-scene-details a")!;
      const nativeCheckbox = document.querySelector<HTMLInputElement>(".eo-history-toggle input[type=checkbox]")!;
      const primary = document.querySelector<HTMLElement>(".eo-actions button.primary")!;
      const get = (el: Element) => getComputedStyle(el);
      return {
        mode: { fg: get(mode).color, bg: get(mode).backgroundColor, border: get(mode).borderColor },
        scene: { fg: get(scene).color, bg: get(scene).backgroundColor, border: get(scene).borderColor },
        link: { fg: get(link).color, bg: get(link).backgroundColor },
        checkboxAccent: get(nativeCheckbox).accentColor,
        primary: { fg: get(primary).color, bg: get(primary).backgroundColor },
        focus: (() => { link.focus(); const style = get(link); return { outline: style.outlineColor, width: style.outlineWidth, background: get(document.querySelector(".eo-card")!).backgroundColor }; })(),
      };
    });
    for (const [name, pair] of Object.entries({ mode: result.mode, scene: result.scene, link: result.link, primary: result.primary })) {
      expect(neutral(pair.fg), `${theme} ${name} foreground ${JSON.stringify(result)}`).toBe(true);
    }
    for (const [name, color] of Object.entries({ mode: result.mode.bg, scene: result.scene.bg, link: result.link.bg, checkbox: result.checkboxAccent, primary: result.primary.bg })) {
      expect(neutral(color), `${theme} ${name} color ${JSON.stringify(result)}`).toBe(true);
    }
    expect(contrast(result.mode.fg, result.mode.bg)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(result.scene.fg, result.scene.bg)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(result.primary.fg, result.primary.bg)).toBeGreaterThanOrEqual(4.5);
    expect(result.focus.width).not.toBe("0px");
    expect(neutral(result.focus.outline)).toBe(true);
    expect(contrast(result.focus.outline, result.focus.background)).toBeGreaterThanOrEqual(3);
  }
  await page.locator(".eo-scene-filters input[type=search]").fill("no matching scene");
  await expect(page.locator(".eo-scene-browser button")).toHaveCount(0);
  await expect(page.locator(".eo-scene-browser")).toContainText("No published observations yet.");
});
