import { test, expect } from "@playwright/test";

// Synthetic values are restricted to this browser fixture.
test("evidence selection and explicit scenario do not invent default inputs", async ({ page }) => {
  test.setTimeout(30000);
  await page.addInitScript(() => localStorage.setItem("language", "en"));
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 1, role: "analyst", email: "test@example.org", is_active: true } });
    if (path.endsWith("/assessment/inventory")) return route.fulfill({ json: { ok: true, data: { status: "ok", entities: [{ entity_id: "hpp-fixture", canonical_name: "Fixture HPP", entity_type: "hydropower_plant" }], counts: {} } } });
    if (path.endsWith("/assessment/entities/hpp-fixture")) return route.fulfill({ json: { ok: true, data: { status: "ok", entity: { entity_id: "hpp-fixture", canonical_name: "Fixture HPP" }, related_entities: [], relations: [], records: [{ evidence_id: "fixture-record", metric: "generation_quarterly", value: 0, unit: null, period: { start: "2026-01-01", end: "2026-03-31" }, provenance: [{ source_name: "Fixture source" }], limitations: ["UNIT_UNSPECIFIED"] }, { evidence_id: "fixture-energy", metric: "generation_annual", value: 1, unit: "GWh", normalized_quantity: { value: 1000, unit: "MWh" }, provenance: [{ source_name: "Fixture source" }] }], sources: [], coverage: {}, gaps: [{ code: "UNIT_UNSPECIFIED", message: "Unit unspecified" }] } } });
    if (path.endsWith("/assessment/normalization")) return route.fulfill({ json: { ok: true, data: { examples: [{ canonical_name: "Fixture HPP", year: 2026, quarter: 1, generation_value: 60000, generation_value_normalized: 60, generation_normalization_factor: 0.001, generation_reference_unit: "SOURCE_REFERENCE_SCALE_UNSPECIFIED" }], periods: [], limitations: [] } } });
    if (path.endsWith("/assessment/hydropower")) {
      expect(route.request().postDataJSON()).toEqual({ entity_id: "hpp-fixture", inputs: { turbine_flow_m3_s: 10, net_head_m: 20, efficiency: 0.9, duration_hours: 24, flow_basis: "TURBINE_FLOW" } });
      return route.fulfill({ json: { ok: true, data: { status: "SCENARIO_ONLY", power_mw: 1.765197, energy_mwh: 42.364728, assumptions: [], gaps: [] } } });
    }
    if (path.endsWith("/catalog")) return route.fulfill({ json: { ok: true, data: { datasets: [] } } });
    if (path.endsWith("/dashboard")) return route.fulfill({ json: { version: 1, initialized: true, visuals: [] } });
    return route.fulfill({ json: { ok: true, data: {} } });
  });
  await page.goto("/analytics");
  const panel = page.getByTestId("assessment-panel");
  await expect(panel).toBeVisible({ timeout: 5000 });
  await panel.locator("summary").first().click();
  await panel.getByRole("combobox", { name: "Hydropower plant", exact: true }).selectOption("hpp-fixture");
  await expect(panel).toContainText("UNIT_UNSPECIFIED");
  await panel.locator("summary").filter({ hasText: /^Records \(/ }).click();
  await expect(panel.getByRole("cell", { name: "1000 MWh", exact: true })).toBeVisible();
  await panel.locator("summary").filter({ hasText: "Generation scale reconciliation" }).click();
  await expect(panel).toContainText("Adjusted values are not MW or MWh");
  await expect(panel.getByRole("cell", { name: "60000", exact: true })).toBeVisible();
  await expect(panel.getByLabel("Turbine flow, m³/s")).toHaveValue("");
  await panel.getByLabel("Turbine flow, m³/s").fill("10");
  await panel.getByLabel("Net head, m").fill("20");
  await panel.getByLabel("Efficiency, 0–1").fill("0.9");
  await panel.getByLabel("Duration, hours (optional)").fill("24");
  await panel.getByRole("button", { name: "Calculate scenario" }).click();
  await expect(panel.getByTestId("hydropower-scenario-result")).toContainText("1.765197");
  await expect(panel.getByTestId("hydropower-scenario-result")).toContainText("42.364728");
  await panel.screenshot({ path: "../.test-tmp/assessment-panel-desktop.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(panel.getByRole("button", { name: "Calculate scenario" })).toBeVisible();
  const overflow = await panel.evaluate(element => element.scrollWidth > element.clientWidth + 2);
  expect(overflow).toBe(false);
  await panel.screenshot({ path: "../.test-tmp/assessment-panel-mobile.png" });
  await panel.getByLabel("Net head, m").fill("25");
  await expect(panel.getByTestId("hydropower-scenario-result")).toHaveCount(0);
});

test("economic scenario carries explicit units, shared tariff dates and assumptions", async ({ page }) => {
  test.setTimeout(30000);
  await page.addInitScript(() => localStorage.setItem("language", "en"));
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { id: 1, role: "analyst", email: "test@example.org", is_active: true } });
    if (path.endsWith("/assessment/impacts")) {
      const { inputs } = route.request().postDataJSON();
      expect(inputs.generation_unit).toBe("MWh");
      expect(inputs.tariff_unit).toBe("KZT/kWh");
      expect(inputs.tariff_period_start).toBe("2026-01-01");
      expect(inputs.tariff_period_end).toBe("2026-03-31");
      expect(inputs.evidence.tariff_value.assumption).toBeTruthy();
      expect(inputs.evidence.recorded_workplaces.assumption).toBeTruthy();
      return route.fulfill({ json: { ok: true, data: { status: "SUPPORTED_SCENARIO", outcomes: { generation_change: { value: 10, unit: "MWh" }, gross_energy_value: { baseline: 100000, scenario: 120000, change: 20000, unit: "KZT" }, recorded_workplaces: { value: 5, unit: "recorded_workplaces" } }, gaps: [] } } });
    }
    if (path.endsWith("/dashboard")) return route.fulfill({ json: { version: 1, initialized: true, visuals: [] } });
    return route.fulfill({ json: { ok: true, data: { datasets: [], entities: [], status: "ok" } } });
  });
  await page.goto("/analytics");
  const panel = page.getByTestId("assessment-panel");
  await panel.locator("summary").first().click();
  const form = page.getByTestId("impact-scenario-form");
  await expect(form).toBeVisible({ timeout: 5000 });
  await form.getByLabel("Baseline energy, MWh").fill("50");
  await form.getByLabel("Scenario energy, MWh").fill("60");
  await form.getByLabel("Period start").fill("2026-01-01");
  await form.getByLabel("Period end").fill("2026-03-31");
  await form.getByLabel("Price, KZT/kWh (optional)").fill("2");
  await form.getByLabel("Recorded workplaces (optional)").fill("5");
  await form.getByRole("button", { name: "Calculate economic scenario" }).click();
  await expect(form.getByTestId("impact-scenario-result")).toContainText("20000");
  await expect(form).toContainText("not profit");
  await form.getByLabel("Scenario energy, MWh").fill("70");
  await expect(form.getByTestId("impact-scenario-result")).toHaveCount(0);
});
