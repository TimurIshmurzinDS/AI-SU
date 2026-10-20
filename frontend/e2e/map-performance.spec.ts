import { expect, test, type Page } from "@playwright/test";

const basinIds = [
  "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
  "NURA_SARYSU", "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
];

const capabilities = {
  schema_version: 1,
  generated_at: "2026-10-20T01:00:00Z",
  timeline_contract: "EXACT_DISCOVERED_VALID_TIMES",
  models: [{
    model_id: "gfs", label: "NOAA GFS", provider: "NOAA", runs: [{
      run_id: "gfs-20261020T00Z", run_time: "2026-10-20T00:00:00Z", status: "complete",
      available_from: "2026-10-20T00:00:00Z", available_to: "2026-11-05T00:00:00Z",
      lead_hours: [0, 384], valid_times: ["2026-10-20T00:00:00Z", "2026-11-05T00:00:00Z"],
      variables: ["wind_10m", "air_temperature_2m"], gaps: [], artifact_count: 4,
      unavailable_reasons: [], freshness: { age_hours: 1, stale: false, discovered_at: "2026-10-20T01:00:00Z" },
    }],
  }],
};

function feature(index: number, category: "river" | "station") {
  return {
    id: `load-${index}`, label: `Объект ${index}`, type: category, category,
    category_label: category, lat: 40.7 + (index % 110) * .13,
    lon: 46.7 + (index % 300) * .13, source: "fixture", source_kind: "dwh",
    dataset: "load", dataset_label: "Нагрузочный набор", properties: [],
  };
}

function referenceFeature(index: number) {
  const isLake = index >= 4_000;
  const lon = 47 + (index % 300) * .13;
  const lat = 41 + (index % 100) * .13;
  const id = `${isLake ? "lake" : "reach"}-${index}`;
  return {
    type: "Feature", id,
    geometry: isLake
      ? { type: "Polygon", coordinates: [[[lon, lat], [lon + .04, lat], [lon + .04, lat + .03], [lon, lat + .03], [lon, lat]]] }
      : { type: "LineString", coordinates: [[lon, lat], [lon + .08, lat + .03]] },
    properties: {
      reference_feature_id: id, source_feature_id: String(index),
      feature_type: isLake ? "lake_polygon" : "river_reach",
      feature_name: `${isLake ? "Lake" : "River"} ${index}`,
      basin_ids: [basinIds[index % basinIds.length]], canonical_entity_ids: [],
      identity_status: "UNRESOLVED", geometry_semantics: "REFERENCE_FEATURE",
      source_asset_id: isLake ? "hydrolakes" : "hydrorivers",
      source_checksum: "a".repeat(64), source_version: "fixture", hydrology: {},
    },
  };
}

async function mockMap(page: Page, options: { degraded?: boolean; large?: boolean } = {}) {
  const features = options.large ? [
    ...Array.from({ length: 10_000 }, (_, index) => feature(index, "river")),
    ...Array.from({ length: 2_000 }, (_, index) => ({
      ...feature(index + 10_000, "station"),
      lat: 48.2 + (index % 40) * .002,
      lon: 66.9 + (index % 50) * .002,
    })),
  ] : [];
  const referenceFeatures = options.large
    ? Array.from({ length: 5_000 }, (_, index) => referenceFeature(index))
    : [];
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: {
      id: 1, email: "analyst@example.kz", full_name: "Analyst", role: "analyst",
      is_active: true, created_at: "2026-10-20T00:00:00Z",
    } });
    if (path === "/api/analytics/map/features") {
      if (options.degraded) return route.fulfill({ status: 503, json: { detail: "SOURCE_UNAVAILABLE" } });
      return route.fulfill({ json: { data: { features, network_links: [], evidence_relation_inventory: [] } } });
    }
    if (path === "/api/analytics/map/reference-hydrography") {
      return route.fulfill({ json: { type: "FeatureCollection", features: [] } });
    }
    if (path === "/api/analytics/map/features/v2") {
      return route.fulfill({ json: { ok: true, data: {
        type: "FeatureCollection", features: referenceFeatures,
        count: referenceFeatures.length, matched_count: options.large ? 74_721 : 0,
        truncated: Boolean(options.large), metadata: { query: {},
          geometry_semantics: "INDIVIDUAL_REFERENCE_FEATURES",
          source_geometry_unchanged: true, selection_strategy: "HYDROLOGIC_IMPORTANCE",
          renderable_candidate_count: referenceFeatures.length,
          scope_counts: options.large
            ? { river_reach: 62_331, lake_polygon: 12_381, reservoir_polygon: 9 }
            : {},
          matched_counts: options.large
            ? { river_reach: 62_331, lake_polygon: 12_381, reservoir_polygon: 9 }
            : {},
          rendered_counts: options.large ? { river_reach: 4_000, lake_polygon: 1_000 } : {} },
      } } });
    }
    if (path === "/api/analytics/map/hydro-search") {
      const items = referenceFeatures.slice(0, 80);
      return route.fulfill({ json: { ok: true, data: {
        type: "FeatureCollection", features: items, count: items.length,
        total: referenceFeatures.length, offset: 0, limit: 80,
        has_more: referenceFeatures.length > items.length,
        metadata: { query: "", categories: ["river_reach", "lake_polygon"],
          basin_id: null, index_scope: "FULL_NATIONAL_REFERENCE_HYDROGRAPHY",
          stable_sort: "REFERENCE_FEATURE_ID_ASC" },
      } } });
    }
    if (path === "/api/gis/qgis/status") return route.fulfill({ json: { ok: true, available: false, layers: [], error: "NOT_CONFIGURED" } });
    if (path === "/api/gis/qgis/basins") return route.fulfill({ json: {
      type: "FeatureCollection",
      features: basinIds.map((basinId, index) => ({
        type: "Feature", id: basinId, properties: { basin_id: basinId, name: basinId },
        geometry: { type: "Polygon", coordinates: [[[48 + index * 4, 43], [51 + index * 4, 43], [51 + index * 4, 48], [48 + index * 4, 48], [48 + index * 4, 43]]] },
      })),
    } });
    if (path === "/api/gis/qgis/regions") return route.fulfill({ json: {
      type: "FeatureCollection", features: [],
    } });
    if (path === "/api/gis/qgis/basin-boundary") return route.fulfill({ json: { type: "FeatureCollection", features: [] } });
    if (path === "/api/eo/products") return route.fulfill({ json: { schema_version: 1, title: "Satellite products", items: [], total: 0, read_only: true } });
    if (path === "/api/data/snapshot") return route.fulfill({ json: { snapshot_id: null, created_at: null, stores: {} } });
    if (path === "/api/weather/capabilities") return route.fulfill({ json: capabilities });
    if (path.startsWith("/api/weather/vectors/")) return route.fulfill({ json: { schema_version: 1, vectors: [], etag: "fixture" } });
    return route.fulfill({ json: {} });
  });
}

test("12k-object fixture stays within the declared interaction budget", async ({ page }) => {
  await mockMap(page, { large: true });
  await page.setViewportSize({ width: 1440, height: 960 });
  const started = Date.now();
  await page.goto("/map");
  await expect(page.getByRole("heading", { name: "AI-SU", exact: true })).toBeVisible();
  await expect(page.locator(".leaflet-energy-basin-border-pane path")).toHaveCount(8);
  await expect(page.locator(".leaflet-energy-reference-hydro-pane canvas")).toBeVisible();
  await expect(page.locator(".map-workbench__header")).toContainText("74721");
  expect(Date.now() - started).toBeLessThan(8_000);

  const regionalStarted = Date.now();
  await page.getByTestId("map-preset-monitoring").click();
  const zoomIn = page.locator(".leaflet-control-zoom-in");
  for (let step = 0; step < 4; step += 1) {
    await zoomIn.click();
    await page.waitForTimeout(250);
  }
  await expect(page.getByTestId("map-scale-context")).toContainText("Региональный масштаб");
  await expect(page.locator(".ai-su-map-symbol").first()).toBeVisible();
  const renderedSymbols = await page.locator(".ai-su-map-symbol").count();
  expect(renderedSymbols).toBe(1_200);
  expect(Date.now() - regionalStarted).toBeLessThan(4_000);

  const mapBox = await page.locator(".leaflet-map").boundingBox();
  expect(mapBox).toBeTruthy();
  const panStarted = Date.now();
  await page.mouse.move(mapBox!.x + mapBox!.width * .6, mapBox!.y + mapBox!.height * .5);
  await page.mouse.down();
  await page.mouse.move(mapBox!.x + mapBox!.width * .45, mapBox!.y + mapBox!.height * .5, { steps: 4 });
  await page.mouse.up();
  await page.waitForTimeout(350);
  expect(Date.now() - panStarted).toBeLessThan(2_000);

  const firstBasin = page.locator(".energy-map-basin-grid button").nth(1);
  await firstBasin.focus();
  await page.keyboard.press("Enter");
  await expect(firstBasin).toHaveClass(/active/);

  // 1440px display at 200% browser zoom exposes a 720px CSS viewport.
  await page.setViewportSize({ width: 720, height: 480 });
  await expect(page.locator(".energy-map-mobile-layers")).toBeVisible();
  expect((await page.locator(".leaflet-map").boundingBox())?.width).toBeGreaterThan(300);
});

test("degraded data keeps the workbench usable and explains the blocker", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await mockMap(page, { degraded: true });
  await page.goto("/map");
  await page.waitForTimeout(500);
  expect(pageErrors).toEqual([]);
  await expect(page.locator(".leaflet-map")).toBeVisible();
  await expect(page.locator(".energy-map-warning")).toContainText("Каталог ГЭС");
  await expect(page.getByText("SOURCE_UNAVAILABLE", { exact: false })).toHaveCount(0);
});

test("reduced motion refuses timeline animation", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await mockMap(page);
  await page.goto("/map");
  await page.getByTestId("map-preset-forecast").click();
  const play = page.getByRole("button", { name: "Запустить прогноз" });
  await expect(play).toBeVisible();
  await play.click();
  await expect(page.getByRole("button", { name: "Запустить прогноз" })).toBeVisible();
});
