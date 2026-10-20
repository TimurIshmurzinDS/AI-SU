import { expect, test } from "@playwright/test";

const run = (model: string, horizon: number, variables: string[]) => ({
  run_id: `${model}-20261020T00Z`,
  run_time: "2026-10-20T00:00:00Z",
  status: "complete",
  available_from: "2026-10-20T00:00:00Z",
  available_to: new Date(Date.parse("2026-10-20T00:00:00Z") + horizon * 3_600_000).toISOString(),
  lead_hours: [0, horizon],
  valid_times: [
    "2026-10-20T00:00:00Z",
    new Date(Date.parse("2026-10-20T00:00:00Z") + horizon * 3_600_000).toISOString(),
  ],
  variables,
  gaps: [],
  artifact_count: variables.length * 2,
  unavailable_reasons: [],
  freshness: { age_hours: 1, stale: false, discovered_at: "2026-10-20T01:00:00Z" },
});

const capabilities = {
  schema_version: 1,
  generated_at: "2026-10-20T01:00:00Z",
  timeline_contract: "EXACT_DISCOVERED_VALID_TIMES",
  models: [
    { model_id: "gfs", label: "NOAA GFS 0.25°", provider: "NOAA", runs: [run("gfs", 384, [
      "wind_10m", "precipitation_rate", "precipitation_accumulation", "air_temperature_2m",
      "soil_temperature", "cloud_total", "mean_sea_level_pressure", "relative_humidity",
      "snow_depth", "snow_accumulation", "cape", "lightning",
    ])] },
    { model_id: "aifs", label: "ECMWF AIFS Single", provider: "ECMWF", runs: [run("aifs", 360, [
      "wind_10m", "precipitation_accumulation", "air_temperature_2m", "cloud_total",
      "mean_sea_level_pressure", "relative_humidity", "snow_depth", "cape",
    ])] },
  ],
};

test.beforeEach(async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: {
      id: 1, email: "analyst@example.kz", full_name: "Analyst", role: "analyst",
      is_active: true, created_at: "2026-10-20T00:00:00Z",
    } });
    if (path === "/api/weather/capabilities") return route.fulfill({ json: capabilities });
    if (path.startsWith("/api/weather/vectors/")) return route.fulfill({ json: {
      schema_version: 1,
      vectors: [{ lat: 48, lon: 68, u: 3, v: 1, speed: 3.16 }],
      etag: "fixture",
    } });
    if (path === "/api/gis/qgis/basins") return route.fulfill({ json: { type: "FeatureCollection", features: [] } });
    if (path === "/api/gis/qgis/regions") return route.fulfill({ json: { type: "FeatureCollection", features: [] } });
    if (path === "/api/gis/qgis/status") return route.fulfill({ json: { ok: true, available: false, layers: [] } });
    if (path === "/api/analytics/map/features") return route.fulfill({ json: { data: { features: [], network_links: [], evidence_relation_inventory: [] } } });
    if (path === "/api/analytics/map/features/v2") return route.fulfill({ json: { ok: true, data: {
      type: "FeatureCollection", features: [], count: 0, matched_count: 0, truncated: false,
      metadata: { query: {}, geometry_semantics: "INDIVIDUAL_REFERENCE_FEATURES",
        source_geometry_unchanged: true, selection_strategy: "HYDROLOGIC_IMPORTANCE",
        renderable_candidate_count: 0 },
    } } });
    if (path === "/api/data/snapshot") return route.fulfill({ json: { snapshot_id: null, stores: {} } });
    if (path === "/api/eo/products") return route.fulfill({ json: {
      schema_version: 1, title: "Satellite products", items: [], total: 0, read_only: true,
    } });
    return route.fulfill({ json: {} });
  });
});

test("weather forecast is part of the unified Kazakhstan map workspace", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/weather");
  await page.waitForTimeout(500);
  expect(pageErrors).toEqual([]);
  await expect(page).toHaveURL(/\/map\?workspace=forecast$/);
  await expect(page.getByRole("heading", { name: "AI-SU" })).toBeVisible();
  await expect(page.locator('a[href="/weather"]')).toHaveCount(0);
  for (const theme of ["Погода", "Почва", "Пожары", "Снег и лёд", "Гидрометеорология"]) {
    await expect(page.getByRole("button", { name: new RegExp(theme) }).first()).toBeVisible();
  }
  await expect(page.locator(".leaflet-map")).toBeVisible();
  await expect(page.locator(".forecast-timeline")).toBeVisible();
  await expect(page.locator(".wind-particle-layer")).toHaveCount(1);
  await expect(page.locator(".forecast-controls")).toContainText("+384 ч");

  await page.getByRole("combobox", { name: "Модель прогноза" }).selectOption("aifs");
  await expect(page.locator(".forecast-controls")).toContainText("+360 ч");

  await page.getByRole("button", { name: /Почва/ }).first().click();
  const pendingSoilLayer = page.getByRole("button", { name: /Температура почвы/ });
  await expect(pendingSoilLayer).toBeEnabled();
  await pendingSoilLayer.click();
  await expect(pendingSoilLayer).toHaveClass(/active/);
  await expect(pendingSoilLayer.locator("em")).toContainText("выбранном запуске модели");
  await page.getByRole("button", { name: /Пожары/ }).first().click();
  await expect(page.getByRole("button", { name: /Активные очаги/ })).toBeDisabled();
  await expect(page.locator(".map-weather-tools__layers em").last()).toContainText("спутникового продукта");
});

test("published active-fire observations are selectable and rendered separately from forecasts", async ({ page }) => {
  await page.route("**/api/eo/products", (route) => route.fulfill({ json: {
    schema_version: 2,
    title: "Satellite products",
    total: 1,
    read_only: true,
    layer_availability: [{
      layer_id: "active_fire_observations", state: "AVAILABLE", product_count: 1,
      latest_acquisition_datetime: "2026-10-20T07:15:00Z", blockers: [], quality: null,
      provenance: [{ provider: "NASA FIRMS", collection: "VIIRS_NOAA20_NRT" }],
    }],
    items: [{
      product_id: "sat_fire", product_type: "SATELLITE_ACTIVE_FIRE",
      display_name: "Observed active fires", acquisition_datetime: "2026-10-20T07:15:00Z",
      enabled_by_default: true, blockers: [], warnings: [],
      entity: { entity_id: null, canonical_name: "Kazakhstan", status: "ACTIVE" },
      quality: { processing: "USABLE", scientific_validation: "VALIDATED_PROVIDER_OBSERVATION",
        scene_cloud_percent: null, scene_coverage_fraction: null, valid_pixel_fraction: null },
      processing: { method: "PUBLISHED_PROVIDER_OBSERVATION", method_version: "1" },
      roles: { analysis_zone: { role: "NATIONAL_OBSERVATION_LAYER" },
        active_fire_observations: { role: "OBSERVED_ACTIVE_FIRE", href: "/api/eo/observations/active-fires", feature_count: 1 } },
      artifact: { artifact_id: "active-fire-fixture" },
      provenance: { provider: "NASA FIRMS", collection: "VIIRS_NOAA20_NRT" },
    }],
  } }));
  await page.route("**/api/eo/observations/active-fires", (route) => route.fulfill({ json: {
    type: "FeatureCollection",
    properties: { provider: "NASA FIRMS" },
    features: [{ type: "Feature", properties: { observed_at: "2026-10-20T07:15:00Z", confidence: "nominal" },
      geometry: { type: "Point", coordinates: [76.9, 43.2] } }],
  } }));

  await page.goto("/weather");
  await page.getByRole("button", { name: /Пожары/ }).first().click();
  const observed = page.getByRole("button", { name: /Активные очаги/ });
  await expect(observed).toBeEnabled();
  await observed.click();
  await expect(page.locator(".weather-fire-observation")).toHaveCount(1);
  await expect(page.locator(".wind-particle-layer")).toHaveCount(0);
  await expect(page.getByTestId("weather-toolbox")).toBeVisible();
});
