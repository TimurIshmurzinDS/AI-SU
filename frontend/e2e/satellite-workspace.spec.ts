import { expect, test } from "@playwright/test";


test("satellite workspace uses a compact scene browser and opens the selected date on the map", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  const scenes = Array.from({ length: 30 }, (_, index) => {
    const day = index < 18 ? "2026-09-28" : "2026-07-30";
    return {
      scene_id: `S2-SCENE-${String(index).padStart(3, "0")}`,
      provider: "copernicus_dataspace",
      collection: "sentinel-2-l2a",
      acquisition_datetime: `${day}T05:36:39.024Z`,
      cloud_cover: index,
      asset_keys: ["B03_10m", "B08_10m", "SCL_20m", "thumbnail"],
    };
  });
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: {
      id: 1, email: "analyst@example.kz", full_name: "Analyst", role: "analyst",
      is_active: true, created_at: "2026-10-20T00:00:00Z",
    } });
    if (path === "/api/analytics/map/features") return route.fulfill({ json: { data: { features: [
      { id: "lake-balkhash", label: "Озеро Балхаш", category: "lake",
        iri: "https://aiforenergy.kz/id/entity/lake-balkhash", lat: 46, lon: 75,
        source: "fixture", source_kind: "dwh", dataset: "water", dataset_label: "Водные объекты", properties: [] },
    ], network_links: [], evidence_relation_inventory: [] } } });
    if (path === "/api/eo/imports/scenes") return route.fulfill({ json: { items: scenes } });
    if (path === "/api/eo/observations") return route.fulfill({ json: { items: [], total: 0 } });
    return route.fulfill({ status: 503, json: { detail: "TEST_SERVICE_UNAVAILABLE" } });
  });

  await page.goto("/data-lake");
  await page.waitForTimeout(500);
  expect(pageErrors).toEqual([]);
  expect(page.url()).toContain("/data-lake");
  await expect(page.locator(".lake-tabs button")).toHaveCount(3);
  await page.locator(".lake-tabs button").nth(2).click();

  await expect(page.getByRole("button", { name: "Copernicus", exact: true })).toHaveClass(/active/);
  const browser = page.getByTestId("eo-scene-browser");
  await expect(browser.getByRole("button")).toHaveCount(12);
  await page.getByLabel("Дата спутниковой съёмки").fill("2026-07-30");
  await expect(browser.getByRole("button")).toHaveCount(12);
  await expect(browser).toContainText("30.07.2026");

  await page.getByRole("button", { name: "Озеро Балхаш", exact: true }).click();
  await expect(page.getByLabel("Канонический объект")).toHaveValue(
    "https://aiforenergy.kz/id/entity/lake-balkhash",
  );
  const mapLink = page.getByRole("link", { name: "Открыть дату на карте" });
  await expect(mapLink).toHaveAttribute(
    "href",
    "/map?workspace=satellite&satellite_date=2026-07-30",
  );
  await expect(page.getByText("B03_10m", { exact: false })).toBeHidden();
});
