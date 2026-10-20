import { expect, test } from "@playwright/test";


const emptyCollection = { type: "FeatureCollection", features: [] };
const basinIds = [
  "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
  "NURA_SARYSU", "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
];
const basinCollection = {
  type: "FeatureCollection",
  features: basinIds.map((basinId, index) => ({
    type: "Feature", id: basinId,
    properties: { basin_id: basinId, name: basinId.replaceAll("_", " ") },
    geometry: { type: "Polygon", coordinates: [[[48 + index * 4, 43], [51 + index * 4, 43], [51 + index * 4, 48], [48 + index * 4, 48], [48 + index * 4, 43]]] },
  })),
};
const regionCollection = {
  type: "FeatureCollection",
  features: [{
    type: "Feature", id: "KZ-ALA",
    properties: { region_id: "KZ-ALA", name: "Алматинская область", boundary_level: "region" },
    geometry: { type: "Polygon", coordinates: [[[74, 43], [80, 43], [80, 47], [74, 47], [74, 43]]] },
  }],
};
const operationalFeatures = [
  {
    id: "hpp-1", label: "Капшагайская ГЭС", type: "HydropowerPlant", category: "hpp",
    category_label: "ГЭС", lat: 43.88, lon: 77.08, source: "fixture", source_kind: "dwh",
    dataset: "hpp", dataset_label: "ГЭС Казахстана", properties: [],
  },
  {
    id: "station-1", label: "Гидропост Капшагай", type: "HydrologicalStation", category: "station",
    category_label: "Гидропост", lat: 43.9, lon: 77.1, source: "fixture", source_kind: "dwh",
    dataset: "gauges", dataset_label: "Гидропосты", properties: [],
  },
];

test.beforeEach(async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") {
      return route.fulfill({ json: {
        id: 1, email: "analyst@example.kz", full_name: "Analyst",
        role: "analyst", is_active: true, created_at: "2026-10-20T00:00:00Z",
      } });
    }
    if (path === "/api/analytics/map/features") {
      return route.fulfill({ json: { data: { features: operationalFeatures, network_links: [], evidence_relation_inventory: [] } } });
    }
    if (path === "/api/analytics/map/reference-hydrography") {
      return route.fulfill({ json: { data: emptyCollection } });
    }
    if (path === "/api/gis/qgis/status") {
      return route.fulfill({ json: { ok: true, available: false, layers: [], error: "NOT_CONFIGURED" } });
    }
    if (path === "/api/gis/qgis/basin-boundary") return route.fulfill({ json: emptyCollection });
    if (path === "/api/gis/qgis/basins") return route.fulfill({ json: basinCollection });
    if (path === "/api/gis/qgis/regions") return route.fulfill({ json: regionCollection });
    if (path === "/api/eo/products") {
      return route.fulfill({ json: { schema_version: 1, title: "Satellite products", items: [], total: 0, read_only: true } });
    }
    if (path === "/api/data/snapshot") {
      return route.fulfill({ json: { snapshot_id: null, created_at: null, stores: {} } });
    }
    if (path === "/api/analytics/map/river-at-point") {
      return route.fulfill({ json: { ok: true, data: {
        status: "OK", reference_feature_id: "reach-ili-1", feature_name: "Или",
        basin_ids: ["BALKHASH_ALAKOL"], canonical_entity_id: "river-ili",
        distance_m: 12, blockers: [],
      } } });
    }
    if (path === "/api/analytics/hydro/entities/river-ili/profile") {
      return route.fulfill({ json: { ok: true, data: {
        status: "OK", entity_id: "river-ili", blockers: [],
        profile: { canonical_name: "Река Или", entity_type: "river", basin_id: "BALKHASH_ALAKOL" },
      } } });
    }
    if (path === "/api/analytics/hydro/entities/river-ili/network") {
      return route.fulfill({ json: { ok: true, data: {
        status: "OK", entity_id: "river-ili", blockers: [],
        relations: [{ relation_type: "DOWNSTREAM", source_name: "Или", target_name: "Балхаш", evidence_type: "DIRECT" }],
      } } });
    }
    if (path === "/api/analytics/hydro/entities/river-ili/observations") {
      return route.fulfill({ json: { ok: true, data: {
        status: "OK", entity_id: "river-ili", blockers: [],
        observations: [{ observation_date: "2026-10-20", parameter: "water_level", value: 321, unit: "cm", station_name: "Капшагай" }],
      } } });
    }
    if (path === "/api/weather/capabilities") {
      const run = (model: string, maxLead: number, variables: string[]) => ({
        run_id: `${model}-20261020T00Z`, run_time: "2026-10-20T00:00:00Z", status: "complete",
        available_from: "2026-10-20T00:00:00Z", available_to: new Date(Date.UTC(2026, 9, 20, maxLead)).toISOString(),
        lead_hours: [0, maxLead],
        valid_times: ["2026-10-20T00:00:00Z", new Date(Date.UTC(2026, 9, 20, maxLead)).toISOString()],
        variables, gaps: [], artifact_count: variables.length * 2, unavailable_reasons: [],
        freshness: { age_hours: 1, stale: false, discovered_at: "2026-10-20T01:00:00Z" },
      });
      return route.fulfill({ json: { schema_version: 1, generated_at: "2026-10-20T01:00:00Z", timeline_contract: "EXACT_DISCOVERED_VALID_TIMES", models: [
        { model_id: "gfs", label: "NOAA GFS", provider: "NOAA", runs: [run("gfs", 384, ["wind_10m", "air_temperature_2m", "precipitation"]) ] },
        { model_id: "icon", label: "DWD ICON", provider: "DWD", runs: [run("icon", 120, ["wind_10m", "soil_temperature_0_10cm"]) ] },
      ] } });
    }
    if (path.startsWith("/api/weather/vectors/")) {
      return route.fulfill({ json: { schema_version: 1, vectors: [], etag: "fixture" } });
    }
    return route.fulfill({ json: {} });
  });
});


test("balanced map shell keeps analyst terminology", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.getByRole("heading", { name: "AI-SU", exact: true })).toBeVisible();
  await expect(page.getByText("ENERGY MAP", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Debug / EO diagnostics", { exact: true })).toHaveCount(0);
  await expect(page.locator(".energy-map-canvas")).toBeVisible();
  await expect(page.locator(".energy-map-basin-grid button")).toHaveCount(8);
  await expect(page.locator(".ai-su-basin-label")).toHaveCount(8);
  await expect(page.locator(".ai-su-map-symbol.hpp")).toHaveCount(1);
  await expect(page.locator(".ai-su-map-symbol.station")).toHaveCount(1);
  await expect(page.locator(".operational-layer-rail")).toContainText("Водные ресурсы");
  await expect(page.locator(".operational-layer-rail")).toContainText("Границы");
  await expect(page.locator(".operational-layer-rail")).not.toContainText("EO");
  const columns = await page.locator(".energy-map-canvas").evaluate((node) => getComputedStyle(node).gridTemplateColumns);
  expect(columns).toMatch(/^330px /);
});

test("regional boundaries are an explicit operational layer", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  const regions = page.getByRole("checkbox", { name: "Области Казахстана" });
  await expect(regions).toBeVisible();
  await regions.check();
  await expect(page.locator(".ai-su-region-boundary")).toHaveCount(1);
});


test("mobile layer catalogue opens as a drawer without shrinking the map", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/map");
  const map = page.locator(".energy-map-canvas");
  await expect(map).toBeVisible();
  expect((await map.boundingBox())?.width).toBeGreaterThan(350);
  const layers = page.locator(".energy-map-mobile-layers");
  await expect(layers).toBeVisible();
  await layers.click();
  await expect(page.locator("#map-layer-catalogue")).toBeVisible();
  await expect(layers).toHaveAttribute("aria-expanded", "true");
});


test("different points resolve to the same linked river and open operational evidence", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  const box = await page.locator(".leaflet-map").boundingBox();
  expect(box).toBeTruthy();
  await page.mouse.click(box!.x + box!.width * .48, box!.y + box!.height * .18);
  await expect(page.getByTestId("river-inspector")).toContainText("Река Или");
  await expect(page.getByTestId("river-inspector")).toContainText("321 cm");
  await page.mouse.click(box!.x + box!.width * .58, box!.y + box!.height * .2);
  await expect(page.getByTestId("river-inspector")).toContainText("Река Или");
  await expect(page.getByTestId("river-inspector")).toContainText("Балхаш");
});


test("forecast horizon and exact timeline change with the selected model", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  const forecast = page.locator(".forecast-controls");
  await expect(forecast).toContainText("+384 ч");
  await forecast.getByLabel("Модель").selectOption("icon");
  await expect(forecast).toContainText("+120 ч");
  await expect(page.locator(".forecast-timeline")).toBeVisible();
  await page.getByRole("button", { name: "Запустить прогноз" }).click();
  await expect(page.getByRole("button", { name: "Остановить прогноз" })).toBeVisible();
});
