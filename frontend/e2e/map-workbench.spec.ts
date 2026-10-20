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
const operationalLinks = [{
  id: "hpp-to-river-1",
  source_iri: "urn:hpp:kapshagay", target_iri: "urn:river:ili",
  source_label: "Капшагайская ГЭС", target_label: "Река Или",
  predicate: "feeds", relation_type: "HPP_RIVER", evidence_type: "DIRECT",
  source_lat: 43.88, source_lon: 77.08, target_lat: 43.88, target_lon: 77.58,
  geometry: { type: "LineString", coordinates: [[77.08, 43.88], [77.33, 43.88], [77.58, 43.88]] },
  geometry_semantics: "SEMANTIC_RELATION", map_status: "RENDERED",
}];
const blockedSatelliteProduct = {
  product_id: "blocked-water", product_type: "SATELLITE_WATER_MASK",
  display_name: "Blocked water mask", acquisition_datetime: "2026-10-20T06:00:00Z",
  enabled_by_default: true, blockers: ["PRODUCT_UNUSABLE"], warnings: [],
  entity: { entity_id: "river-ili", canonical_name: "Или", status: "ACTIVE" },
  quality: { processing: "USABLE", scientific_validation: "VALIDATED_REFERENCE",
    scene_cloud_percent: 4, scene_coverage_fraction: .9, valid_pixel_fraction: .9 },
  processing: { method: "NDWI", method_version: "2" },
  roles: { water_mask: { role: "DERIVED_WATER_MASK", href: "/api/eo/artifacts/blocked" } },
  artifact: { artifact_id: "blocked" }, provenance: { provider: "fixture", collection: "fixture" },
};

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
      return route.fulfill({ json: { data: { features: operationalFeatures, network_links: operationalLinks, evidence_relation_inventory: operationalLinks } } });
    }
    if (path === "/api/analytics/map/reference-hydrography") {
      return route.fulfill({ json: { data: emptyCollection } });
    }
    if (path === "/api/analytics/map/features/v2") {
      return route.fulfill({ json: { ok: true, data: {
        ...emptyCollection, count: 0, matched_count: 0, truncated: false,
        metadata: { query: {}, geometry_semantics: "INDIVIDUAL_REFERENCE_FEATURES",
          source_geometry_unchanged: true, selection_strategy: "HYDROLOGIC_IMPORTANCE",
          renderable_candidate_count: 0 },
      } } });
    }
    if (path === "/api/gis/qgis/status") {
      return route.fulfill({ json: { ok: true, available: false, layers: [], error: "NOT_CONFIGURED" } });
    }
    if (path === "/api/gis/qgis/basin-boundary") return route.fulfill({ json: emptyCollection });
    if (path === "/api/gis/qgis/basins") return route.fulfill({ json: basinCollection });
    if (path === "/api/gis/qgis/regions") return route.fulfill({ json: regionCollection });
    if (path === "/api/eo/products") {
      return route.fulfill({ json: { schema_version: 1, title: "Satellite products",
        items: [blockedSatelliteProduct], total: 1, read_only: true } });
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


test("national map owns the stage and keeps point assets out of the overview", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.getByRole("heading", { name: "AI-SU", exact: true })).toBeVisible();
  await expect(page.getByText("ENERGY MAP", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Debug / EO diagnostics", { exact: true })).toHaveCount(0);
  await expect(page.locator(".energy-map-canvas")).toBeVisible();
  await expect(page.locator(".energy-map-basin-grid button")).toHaveCount(8);
  await expect(page.locator(".ai-su-basin-label")).toHaveCount(8);
  await expect(page.locator(".ai-su-map-symbol")).toHaveCount(0);
  await expect(page.locator(".ai-su-cluster-icon")).toHaveCount(0);
  await expect(page.getByTestId("map-scale-context")).toContainText("Национальный обзор");
  await expect(page.getByTestId("map-scale-context")).toContainText("приблизьте карту");
  await expect(page.locator(".operational-layer-rail")).toContainText("Водные ресурсы");
  await expect(page.locator(".operational-layer-rail")).toContainText("Границы");
  await expect(page.locator(".operational-layer-rail")).not.toContainText("EO");
  const geometry = await page.locator(".energy-map-workspace").evaluate((workspace) => {
    const map = workspace.querySelector(".leaflet-map")!.getBoundingClientRect();
    const railNode = workspace.querySelector(".energy-map-gis-controls")!;
    const rail = railNode.getBoundingClientRect();
    const stage = workspace.getBoundingClientRect();
    return {
      mapWidth: map.width,
      stageWidth: stage.width,
      railWidth: rail.width,
      mapLeft: map.left,
      railLeft: rail.left,
    };
  });
  expect(geometry.mapWidth / geometry.stageWidth).toBeGreaterThan(.95);
  expect(geometry.railWidth).toBeLessThanOrEqual(340);
  expect(Math.abs(geometry.railLeft - geometry.mapLeft)).toBeLessThan(24);
  const layerPanelToggle = page.getByTestId("map-layer-panel-toggle");
  await expect(layerPanelToggle).toHaveAttribute("aria-expanded", "true");
  expect((await layerPanelToggle.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await expect(page.locator('.operational-layer-rail__groups details[data-group="water"]')).toHaveAttribute("open", "");
  await expect(page.locator('.operational-layer-rail__groups details[data-group="observations"]')).not.toHaveAttribute("open", "");
  await expect(page.getByTestId("map-preset-water")).toBeVisible();
  await expect(page.getByTestId("map-preset-hpp")).toBeVisible();
  expect((await page.getByTestId("map-preset-water").boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await expect(page.getByTestId("map-preset-satellite")).toBeDisabled();
  await expect(page.getByTestId("map-preset-water")).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator('[data-layer-id="hpp"] input')).not.toBeChecked();
  await expect(page.locator('[data-layer-id="gauges"] input')).not.toBeChecked();
  await expect(page.locator('[data-layer-id="relations"] input')).not.toBeChecked();
  await page.getByTestId("map-preset-hpp").click();
  await expect(page.getByTestId("map-preset-hpp")).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator('[data-layer-id="hpp"] input')).toBeChecked();
  await expect(page.locator('[data-layer-id="gauges"] input')).not.toBeChecked();
  await expect(page.locator('[data-layer-id="relations"] input')).toBeChecked();
  await expect(page.locator(".ai-su-flow-arrow")).toHaveCount(1);
  await expect(page.locator(".ai-su-flow-arrow")).toHaveCSS("--flow-angle", "0deg");
  await layerPanelToggle.click();
  await expect(layerPanelToggle).toHaveAttribute("aria-expanded", "false");
  const collapsedRailWidth = await page.locator(".energy-map-gis-controls").evaluate((node) => node.getBoundingClientRect().width);
  expect(collapsedRailWidth).toBeLessThan(180);
  await layerPanelToggle.click();
  await expect(layerPanelToggle).toHaveAttribute("aria-expanded", "true");
  if (process.env.AI_SU_VISUAL_AUDIT_PATH) {
    await page.screenshot({ path: process.env.AI_SU_VISUAL_AUDIT_PATH, fullPage: true });
  }
});

test("map annotations stay unboxed on a light operational surface", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.locator(".ai-su-basin-label")).toHaveCount(8);
  await expect(page.locator(".ai-su-country-mask")).toHaveCount(1);
  await expect(page.locator(".ai-su-country-outline")).toHaveCount(1);

  const appearance = await page.evaluate(() => {
    const style = (selector: string) => getComputedStyle(document.querySelector(selector)!);
    const pageStyle = style(".energy-map-page");
    const label = style(".ai-su-basin-label");
    const scale = style(".energy-map-scale-context");
    const controls = style(".energy-map-gis-controls");
    const canvas = style(".energy-map-canvas");
    const outsideMask = style(".ai-su-country-mask");
    const countryOutline = style(".ai-su-country-outline");
    return {
      outsideFill: pageStyle.getPropertyValue("--map-outside-fill").trim(),
      canvasBackground: canvas.backgroundColor,
      controlsBackground: controls.backgroundColor,
      labelBackground: label.backgroundColor,
      labelBorder: label.borderTopWidth,
      labelShadow: label.boxShadow,
      scaleBackground: scale.backgroundColor,
      scaleBorder: scale.borderTopWidth,
      scaleShadow: scale.boxShadow,
      outsideMaskOpacity: outsideMask.fillOpacity,
      countryOutlineWidth: countryOutline.strokeWidth,
    };
  });

  expect(appearance.outsideFill).toBe("#eef3f2");
  expect(appearance.canvasBackground).toBe("rgb(238, 243, 242)");
  expect(appearance.controlsBackground).toBe("rgba(247, 250, 249, 0.96)");
  expect(appearance.labelBackground).toBe("rgba(0, 0, 0, 0)");
  expect(appearance.labelBorder).toBe("0px");
  expect(appearance.labelShadow).toBe("none");
  expect(appearance.scaleBackground).toBe("rgba(0, 0, 0, 0)");
  expect(appearance.scaleBorder).toBe("0px");
  expect(appearance.scaleShadow).toBe("none");
  expect(appearance.outsideMaskOpacity).toBe("0.7");
  expect(appearance.countryOutlineWidth).toBe("2.5px");
  expect(
    await page.locator(".energy-map-view-actions button").allTextContents(),
  ).toEqual(["", "", ""]);
});

test("national summary reports complete hydrology coverage instead of the curated catalogue", async ({ page }) => {
  await page.route("**/api/analytics/map/features/v2?*", (route) => route.fulfill({
    json: { ok: true, data: {
      ...emptyCollection,
      count: 5_000,
      matched_count: 74_721,
      truncated: true,
      metadata: {
        query: {},
        geometry_semantics: "INDIVIDUAL_REFERENCE_FEATURES",
        source_geometry_unchanged: true,
        selection_strategy: "HYDROLOGIC_IMPORTANCE",
        renderable_candidate_count: 20_254,
      },
    } },
  }));

  await page.goto("/map");
  const coverage = page.locator(".map-workbench__header dl > div")
    .filter({ hasText: "Гидрография" });
  await expect(coverage.locator("dd")).toHaveText("74721");
});

test("stale object endpoint does not print raw API errors over the map", async ({ page }) => {
  await page.route("**/api/analytics/map/features?*", (route) => route.fulfill({
    status: 404,
    json: { detail: "Not Found" },
  }));
  await page.goto("/map");

  await expect(page.locator(".ai-su-basin-label")).toHaveCount(8);
  await expect(page.locator(".energy-map-error")).toHaveCount(0);
  await expect(page.getByText("Not Found", { exact: true })).toHaveCount(0);
});

test("regional boundaries are an explicit operational layer", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await page.locator('.operational-layer-rail__groups details[data-group="boundaries"] summary').click();
  const regions = page.getByRole("checkbox", { name: "Области Казахстана" });
  await expect(regions).toBeVisible();
  await expect(regions).toBeChecked();
  await expect(page.locator(".ai-su-region-boundary")).toHaveCount(1);
  await page.locator(".ai-su-region-boundary").click({ force: true });
  await expect(page.getByTestId("region-analysis")).toBeVisible();
  await expect(page.getByTestId("region-analysis")).toContainText("KZ-ALA");
  await page.getByTestId("region-tool-forecast").click();
  await expect(page.getByTestId("map-preset-forecast")).toHaveAttribute("aria-pressed", "true");
});


test("weather route opens the unified map forecast workspace", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/weather");
  await expect(page).toHaveURL(/\/map\?workspace=forecast$/);
  await expect(page.locator('a[href="/weather"]')).toHaveCount(0);
  await expect(page.getByTestId("map-preset-forecast")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("weather-toolbox")).toBeVisible();
  await expect(page.getByTestId("weather-theme-weather")).toBeVisible();
  await expect(page.locator(".forecast-timeline")).toBeVisible();
});


test("basin boundaries fall back to the portable publication when GIS API is stale", async ({ page }) => {
  await page.route("**/api/gis/qgis/basins", (route) => route.fulfill({
    status: 404,
    json: { detail: "Not Found" },
  }));
  await page.goto("/map");
  await expect(page.locator(".energy-map-basin-grid button")).toHaveCount(8);
  await expect(page.getByText("The basin boundary is unavailable.", { exact: true })).toHaveCount(0);
});


test("mobile layer catalogue opens as a drawer without shrinking the map", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/map");
  const map = page.locator(".energy-map-canvas");
  await expect(map).toBeVisible();
  expect((await map.boundingBox())?.width).toBeGreaterThan(350);
  const layers = page.locator(".energy-map-mobile-layers");
  await expect(layers).toBeVisible();
  expect((await layers.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  await expect(page.getByTestId("map-scale-context")).toBeHidden();
  await layers.click();
  await expect(page.locator("#map-layer-catalogue")).toBeVisible();
  await expect(layers).toHaveAttribute("aria-expanded", "true");
  expect((await page.locator('.operational-layer-rail__groups details[data-group="water"] summary').boundingBox())?.height)
    .toBeGreaterThanOrEqual(44);
});


test("search covers the full catalogue and reveals a hidden asset layer", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.locator('[data-layer-id="hpp"] input')).not.toBeChecked();
  await page.locator(".energy-map-search input").fill("Капшагайская ГЭС");
  const result = page.locator(".energy-map-search-results button", { hasText: "Капшагайская ГЭС" });
  await expect(result).toBeVisible();
  await result.click();
  await expect(page.locator('[data-layer-id="hpp"] input')).toBeChecked();
  await expect(page.locator('.energy-map-presets button[aria-pressed="true"]')).toHaveCount(0);
  await expect(page.locator(".ai-su-map-symbol.is-selected")).toHaveCount(1);

  await page.reload();
  await page.getByTestId("map-preset-hpp").click();
  await page.locator(".energy-map-search input").fill("Капшагайская ГЭС");
  await page.locator(".energy-map-search-results button", { hasText: "Капшагайская ГЭС" }).click();
  await expect(page.getByTestId("map-preset-hpp")).toHaveAttribute("aria-pressed", "true");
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
  await page.getByTestId("map-preset-forecast").click();
  const forecast = page.locator(".forecast-controls");
  await expect(forecast).toContainText("+384 ч");
  await forecast.getByLabel("Модель").selectOption("icon");
  await expect(forecast).toContainText("+120 ч");
  await expect(page.locator(".forecast-timeline")).toBeVisible();
  await page.getByRole("button", { name: "Запустить прогноз" }).click();
  await expect(page.getByRole("button", { name: "Остановить прогноз" })).toBeVisible();
});
