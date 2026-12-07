import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";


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
          renderable_candidate_count: 0,
          scope_counts: { river_reach: 62_331, lake_polygon: 12_381, reservoir_polygon: 9 },
          matched_counts: {}, rendered_counts: {} },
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

test("previous map interface has no unsolicited catchment menu or inspector", async ({ page }) => {
  let catchmentRequests = 0;
  page.on("request", request => { if (request.url().includes("/assessment/basin-reference")) catchmentRequests++; });
  await page.goto("/map");
  await expect(page.locator(".operational-layer-rail")).toBeVisible();
  await expect(page.locator(".operational-layer-rail")).not.toContainText("HydroBASINS");
  await expect(page.locator(".ai-su-catchment")).toHaveCount(0);
  await expect(page.getByTestId("catchment-inspector")).toHaveCount(0);
  expect(catchmentRequests).toBe(0);
  await expect.poll(() => page.locator(".leaflet-energy-country-mask-pane").evaluate(el => getComputedStyle(el).zIndex)).toBe("800");
});

test("meteorological DWH station selects its exact source-qualified observations", async ({ page }) => {
  const entity = "ent_kazhydromet_meteo_fixture";
  const paths: string[] = [];
  await page.route("**/api/analytics/map/features?*", route => route.fulfill({ json: { data: {
    features: [{ id: `dwh:meteorology:${entity}`, canonical_entity_id: entity,
      iri: `https://aiforenergy.kz/id/entity/${entity}`, label: "Meteo fixture station",
      type: "meteorological_station", category: "station", category_label: "Метеостанция",
      lat: 44, lon: 78, source_kind: "dwh", source: "Kazhydromet", dataset: "kazhydromet_meteorological_entities",
      dataset_label: "Метеостанции", properties: [{key:"basin_id",value:"BALKHASH_ALAKOL"}] }],
    network_links: [], evidence_relation_inventory: [],
  } } }));
  await page.route(`**/api/analytics/hydro/entities/${entity}/**`, route => {
    paths.push(new URL(route.request().url()).pathname);
    return route.fulfill({ json: { ok:true, data: { entity_id:entity, status:"OK", blockers:[],
      profile:{canonical_name:"Meteo fixture station",entity_type:"meteorological_station"}, relations:[],
      observations:[{canonical_fact_id:"meteo-fact",parameter:"air_temperature",value:12,unit:"degC",
        source_name:"kazhydromet-public-daily-meteorology",observed_at:"2025-01-01"}],
    } } });
  });
  await page.goto("/map");
  await page.locator(".energy-map-search input").fill("Meteo fixture station");
  const result = page.locator(".energy-map-search-results button", {hasText:"Meteo fixture station"});
  await expect(result).toContainText("Метеостанция");
  await result.click();
  await expect.poll(() => paths.length).toBe(3);
  await expect(page.locator(".observation-list")).toContainText("kazhydromet-public-daily-meteorology");
});

for (const waterKind of ["lake_polygon", "reservoir_polygon"]) test(`${waterKind} interior opens only its resolved canonical dossier`, async ({ page }) => {
  const requested: string[] = [];
  await page.route("**/api/analytics/hydro/entities/ent_polygon_exact/**", async route => {
    const path = new URL(route.request().url()).pathname;
    requested.push(path);
    await route.fulfill({ json: { ok: true, data: {
      entity_id: "ent_polygon_exact", status: "OK", blockers: [],
      profile: { canonical_name: "Exact polygon dossier", entity_type: "lake" },
      observations: [], relations: [],
    } } });
  });
  await page.route("**/api/analytics/map/features/v2?*", route => route.fulfill({ json: { ok: true, data: {
    type: "FeatureCollection", count: 1, matched_count: 1, truncated: false,
    features: [{ type: "Feature", id: "reference-polygon",
      geometry: { type: "Polygon", coordinates: [[[45, 39], [89, 39], [89, 57], [45, 57], [45, 39]]] },
      properties: { reference_feature_id: "reference-polygon", source_feature_id: "source-polygon",
        feature_type: waterKind, feature_name: "Reference polygon", basin_ids: [],
        canonical_entity_ids: ["ent_polygon_exact"], identity_status: "RESOLVED",
        geometry_semantics: "REFERENCE_FEATURE", hydrology: {} },
    }], metadata: { query: {}, scope_counts: { lake_polygon: 1 }, matched_counts: { lake_polygon: 1 }, rendered_counts: { lake_polygon: 1 } },
  } } }));
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.locator(".leaflet-energy-reference-hydro-pane canvas")).toHaveCount(1);
  const map = await page.locator(".leaflet-map").boundingBox();
  await page.mouse.click(map!.x + map!.width * .6, map!.y + map!.height * .55);
  await expect.poll(() => requested.length).toBe(3);
  expect(requested.map(path => path.split("/").at(-1)).sort()).toEqual(["network", "observations", "profile"]);
  await expect(page.getByText("Exact polygon dossier", { exact: true }).first()).toBeVisible();
});

test("visible river stroke selects its exact reference and canonical dossier", async ({ page }) => {
  const references: string[] = [];
  await page.route("**/api/analytics/map/river-at-point?*", route => {
    references.push(new URL(route.request().url()).searchParams.get("reference_feature_id") ?? "");
    return route.fulfill({ json: { ok: true, data: { status: "OK", reference_feature_id: "reach-ili-1",
      canonical_entity_id: "river-ili", feature_name: "River fixture", blockers: [], basin_ids: ["BALKHASH_ALAKOL"] } } });
  });
  await page.route("**/api/analytics/map/features/v2?*", route => route.fulfill({ json: { ok: true, data: {
    type: "FeatureCollection", count: 1, matched_count: 1, truncated: false,
    features: [{ type: "Feature", id: "reach-ili-1",
      geometry: { type: "LineString", coordinates: [[50, 48], [85, 48]] },
      properties: { reference_feature_id: "reach-ili-1", source_feature_id: "1", feature_type: "river_reach",
        feature_name: "River fixture", basin_ids: ["BALKHASH_ALAKOL"], hydrology: { discharge_m3_s: 1000 } } }],
    metadata: { query: {}, scope_counts: { river_reach: 1 }, matched_counts: { river_reach: 1 }, rendered_counts: { river_reach: 1 } },
  } } }));
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  const canvas = page.locator(".leaflet-energy-reference-hydro-pane canvas");
  await expect(canvas).toHaveCount(1);
  // Find a genuinely painted stroke pixel, then send a normal pointer click.
  // No synthetic Leaflet event, marker click or forced locator selection.
  const point = await canvas.evaluate((element) => {
    const image = element as HTMLCanvasElement;
    const rect = image.getBoundingClientRect();
    const mapRect = document.querySelector(".leaflet-map")!.getBoundingClientRect();
    const data = image.getContext("2d")!.getImageData(0, 0, image.width, image.height).data;
    for (let y = 0; y < image.height; y++) for (let x = Math.floor(image.width / 2); x < image.width; x++) {
      const i = (y * image.width + x) * 4;
      const px = rect.x + x * rect.width / image.width, py = rect.y + y * rect.height / image.height;
      if (Math.abs(data[i] - 3) < 3 && Math.abs(data[i + 1] - 105) < 3 && Math.abs(data[i + 2] - 161) < 3 && data[i + 3] > 150
        && px > mapRect.x + mapRect.width * .45 && px < mapRect.right - 80 && py > mapRect.top + 80 && py < mapRect.bottom - 80) return { x: px, y: py };
    }
    return null;
  });
  expect(point).not.toBeNull();
  await page.mouse.click(point!.x, point!.y);
  await expect.poll(() => references).toEqual(["reach-ili-1"]);
  await expect(page.getByText("Река Или", { exact: true }).first()).toBeVisible();
});


test("national map owns the stage and keeps point assets out of the overview", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.getByText("AI-SU", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("ENERGY MAP", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Debug / EO diagnostics", { exact: true })).toHaveCount(0);
  await expect(page.locator(".energy-map-canvas")).toBeVisible();
  // All basins is a separate action above the grid; the grid has one button per basin.
  await expect(page.locator(".energy-map-basin-grid button")).toHaveCount(8);
  await expect(page.getByTestId("all-basins-button")).toHaveClass(/active/);
  await expect(page.locator(".ai-su-basin-label")).toHaveCount(8);
  await expect(page.locator(".leaflet-energy-basin-border-pane path")).toHaveCount(8);
  await expect(page.locator(".ai-su-map-symbol")).toHaveCount(0);
  await expect(page.locator(".ai-su-cluster-icon")).toHaveCount(0);
  await expect(page.getByTestId("map-scale-context")).toContainText("Национальный обзор");
  await expect(page.getByTestId("map-scale-context")).toContainText("приблизьте карту");
  await expect(page.locator(".operational-layer-rail")).toContainText("Водные ресурсы");
  await expect(page.locator(".operational-layer-rail")).toContainText("Границы");
  await expect(page.locator(".operational-layer-rail")).not.toContainText("EO");
  const visualAuditDir = resolve(process.cwd(), "../.tmp/monochrome-layout-qa");
  mkdirSync(visualAuditDir, { recursive: true });
  const osmTiles = page.locator('.leaflet-energy-basemap-pane img[src*=".tile.openstreetmap.org/"]');
  await expect(osmTiles.first()).toBeAttached();
  await expect.poll(() => osmTiles.first().evaluate((element) => getComputedStyle(element).filter)).toBe("grayscale(1)");
  const lightChromeBackground = await page.locator(".energy-map-gis-controls").evaluate((element) => getComputedStyle(element).backgroundColor);
  const lightChromeChannels = lightChromeBackground.match(/[\d.]+/g)?.slice(0, 3).map(Number);
  expect(lightChromeChannels).toHaveLength(3);
  expect(Math.max(...lightChromeChannels!) - Math.min(...lightChromeChannels!)).toBeLessThanOrEqual(8);
  await page.screenshot({ path: resolve(visualAuditDir, "map-1440-light.png"), fullPage: true });
  await page.locator(".theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect.poll(() => page.locator(".sidebar").evaluate((element) => getComputedStyle(element).backgroundColor)).toBe("rgb(28, 28, 28)");
  const chromeBackground = await page.locator(".energy-map-gis-controls").evaluate((element) => getComputedStyle(element).backgroundColor);
  const chromeChannels = chromeBackground.match(/[\d.]+/g)?.slice(0, 3).map(Number);
  expect(chromeChannels).toHaveLength(3);
  expect(Math.max(...chromeChannels!) - Math.min(...chromeChannels!)).toBeLessThanOrEqual(8);
  const darkPairs = await page.evaluate(() => {
    const selectors = [
      ".map-workbench__header h1", ".map-workbench__header dt", ".map-workbench__header dd", ".map-workbench__header dl small",
      ".energy-map-gis-title strong", ".operational-layer-rail__header strong", ".operational-layer-rail__header small",
      ".operational-layer-rail__groups details summary", ".operational-layer-rail__groups label strong", ".operational-layer-rail__groups label small",
      ".energy-map-search > input", ".energy-map-basemap-buttons > button.active", ".energy-map-presets button[aria-pressed='true']",
      ".energy-map-basin-option.active", ".energy-map-object-browser > input", ".energy-object-head h2", ".object-inspector h3",
    ];
    const effectiveBackground = (node: Element) => {
      let current: Element | null = node;
      while (current) {
        const value = getComputedStyle(current).backgroundColor;
        const parts = value.match(/[\d.]+/g)?.map(Number) ?? [];
        if (parts.length === 4 ? parts[3] > 0 : parts.length === 3 && value !== "rgba(0, 0, 0, 0)") return value;
        current = current.parentElement;
      }
      return getComputedStyle(document.body).backgroundColor;
    };
    return selectors.flatMap((selector) => {
      const element = document.querySelector(selector);
      if (!element) return [];
      const style = getComputedStyle(element);
      return [{ selector, text: element.textContent?.trim().slice(0, 48), color: style.color, background: effectiveBackground(element), fontSize: style.fontSize }];
    });
  });
  console.log(`DARK_MAP_CONTRAST_PAIRS=${JSON.stringify(darkPairs)}`);
  for (const pair of darkPairs) {
    const rgb = (value: string) => value.match(/[\d.]+/g)?.slice(0, 3).map(Number) ?? [0, 0, 0];
    const luminance = (value: string) => rgb(value).map((channel) => channel / 255).map((channel) => channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4).reduce((total, channel, index) => total + channel * [.2126, .7152, .0722][index], 0);
    const [a, b] = [luminance(pair.color), luminance(pair.background)].sort((x, y) => y - x);
    expect.soft((a + .05) / (b + .05), `${pair.selector}: ${pair.color} on ${pair.background}`).toBeGreaterThanOrEqual(4.5);
  }
  await page.screenshot({ path: resolve(visualAuditDir, "map-1440-dark.png"), fullPage: true });
  await page.locator(".theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect.poll(() => page.locator(".sidebar").evaluate((element) => getComputedStyle(element).backgroundColor)).toBe("rgb(255, 255, 255)");
  await page.locator(".energy-map-basemap-buttons > button").nth(1).click();
  const satelliteTiles = page.locator('.leaflet-energy-basemap-pane img[src*="server.arcgisonline.com"]');
  await expect(satelliteTiles.first()).toBeAttached();
  const satelliteFilter = await satelliteTiles.first().evaluate((element) => getComputedStyle(element).filter);
  expect(satelliteFilter).not.toBe("grayscale(1)");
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

test("dark map controls keep readable text contrast", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.locator(".energy-map-canvas")).toBeVisible();
  await expect(page.locator(".operational-layer-rail__groups label strong").first()).toBeVisible();
  await page.locator(".theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  const pairs = await page.evaluate(() => {
    const selectors = [
      ".energy-map-gis-title strong", ".operational-layer-rail__header strong", ".operational-layer-rail__header small",
      ".operational-layer-rail__groups label strong", ".operational-layer-rail__groups label small",
      ".energy-map-search > input", ".energy-map-basemap-buttons > button.active", ".energy-map-presets button[aria-pressed='true']",
      ".energy-map-basin-option.active",
    ];
    const background = (element: Element) => {
      let current: Element | null = element;
      while (current) {
        const value = getComputedStyle(current).backgroundColor;
        const channels = value.match(/[\d.]+/g)?.map(Number) ?? [];
        if (channels.length === 4 ? channels[3] > 0 : value !== "rgba(0, 0, 0, 0)" && value !== "transparent") return value;
        current = current.parentElement;
      }
      return getComputedStyle(document.documentElement).backgroundColor;
    };
    return selectors.flatMap((selector) => {
      const element = document.querySelector(selector);
      if (!element) return [];
      const style = getComputedStyle(element);
      return [{ selector, color: style.color, background: background(element), text: element.textContent?.trim().slice(0, 32) }];
    });
  });
  console.log(`DARK_MAP_FINAL_PAIRS=${JSON.stringify(pairs)}`);
  const luminance = (color: string) => {
    const parts = color.match(/[\d.]+/g)?.slice(0, 3).map(Number) ?? [0, 0, 0];
    return parts.map((channel) => channel / 255).map((channel) => channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4).reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
  };
  const auditDir = resolve(process.cwd(), "../.tmp/monochrome-layout-qa");
  mkdirSync(auditDir, { recursive: true });
  await page.screenshot({ path: resolve(auditDir, "map-1440-dark-final.png"), fullPage: true });
  for (const pair of pairs) {
    const [lighter, darker] = [luminance(pair.color), luminance(pair.background)].sort((a, b) => b - a);
    expect.soft((lighter + .05) / (darker + .05), `${pair.selector}: ${pair.color} on ${pair.background}`).toBeGreaterThanOrEqual(4.5);
  }
});

test("basin names are centered, bold and independently switchable from boundaries", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.locator(".ai-su-basin-label")).toHaveCount(8);
  await expect(page.locator(".leaflet-energy-basin-border-pane path")).toHaveCount(8);
  await expect(page.locator(".ai-su-basin-label").first()).toHaveCSS("font-weight", "800");
  await expect(page.locator(".ai-su-country-mask")).toHaveCount(1);
  await expect(page.locator(".ai-su-country-outline")).toHaveCount(1);

  const centers = await page.evaluate(() => {
    const boundaries = [...document.querySelectorAll<SVGPathElement>(".leaflet-energy-basin-border-pane path")];
    return [...document.querySelectorAll<HTMLElement>(".ai-su-basin-label")].map((label, index) => {
      const boundary = boundaries[index];
      const a = label.getBoundingClientRect();
      const b = boundary.getBoundingClientRect();
      return {
        dx: Math.abs((a.left + a.width / 2) - (b.left + b.width / 2)),
        dy: Math.abs((a.top + a.height / 2) - (b.top + b.height / 2)),
      };
    });
  });
  expect(centers.every(({ dx, dy }) => dx <= 2 && dy <= 2)).toBe(true);

  const boundaryGroup = page.locator('.operational-layer-rail__groups details[data-group="boundaries"]');
  await boundaryGroup.locator("summary").click();
  const borders = page.locator('[data-layer-id="basins"] input');
  const labels = page.locator('[data-layer-id="basin_labels"] input');
  await labels.uncheck();
  await expect(page.locator(".ai-su-basin-label")).toHaveCount(0);
  await expect(page.locator(".leaflet-energy-basin-border-pane path")).toHaveCount(8);
  await borders.uncheck();
  await expect(page.locator(".leaflet-energy-basin-border-pane path")).toHaveCount(0);
  await labels.check();
  await expect(page.locator(".ai-su-basin-label")).toHaveCount(8);
  await expect(page.locator(".leaflet-energy-basin-border-pane path")).toHaveCount(0);

  const appearance = await page.evaluate(() => {
    const style = (selector: string) => getComputedStyle(document.querySelector(selector)!);
    const pageStyle = style(".energy-map-page");
    const scale = style(".energy-map-scale-context");
    const controls = style(".energy-map-gis-controls");
    const canvas = style(".energy-map-canvas");
    const outsideMask = style(".ai-su-country-mask");
    const countryOutline = style(".ai-su-country-outline");
    return {
      outsideFill: pageStyle.getPropertyValue("--map-outside-fill").trim(),
      canvasBackground: canvas.backgroundColor,
      controlsBackground: controls.backgroundColor,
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
  expect(appearance.scaleBackground).toBe("rgba(0, 0, 0, 0)");
  expect(appearance.scaleBorder).toBe("0px");
  expect(appearance.scaleShadow).toBe("none");
  expect(appearance.outsideMaskOpacity).toBe("0.7");
  expect(appearance.countryOutlineWidth).toBe("2.5px");
  expect(
    await page.locator(".energy-map-view-actions button").allTextContents(),
  ).toEqual(["", "", ""]);
});

test("changing the working mode preserves the analyst's basin selection", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  const basinInputs = page.locator(".energy-map-basin-option input");
  await expect(basinInputs).toHaveCount(8);
  for (let index = 1; index < 8; index += 1) {
    await basinInputs.nth(index).uncheck();
  }
  await expect(page.locator(".energy-map-basin-catalogue")).toContainText("1 из 8 выбрано");

  await page.getByTestId("map-preset-hpp").click();

  await expect(page.getByTestId("map-preset-hpp")).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".energy-map-basin-option input:checked")).toHaveCount(1);
  await expect(page.locator(".energy-map-basin-catalogue")).toContainText("1 из 8 выбрано");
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
        scope_counts: { river_reach: 62_331, lake_polygon: 12_381, reservoir_polygon: 9 },
        matched_counts: { river_reach: 62_331, lake_polygon: 12_381, reservoir_polygon: 9 },
        rendered_counts: { river_reach: 3_761, lake_polygon: 1_230, reservoir_polygon: 9 },
      },
    } },
  }));

  await page.goto("/map");
  const coverage = page.locator(".map-workbench__header dl > div")
    .filter({ hasText: "Гидрография" });
  await expect(coverage.locator("dd")).toHaveText("74721");
});

test("water layers expose national river and waterbody counts independently", async ({ page }) => {
  await page.goto("/map");

  const rivers = page.locator('[data-layer-id="reference_rivers"]');
  const waterbodies = page.locator('[data-layer-id="reference_waterbodies"]');
  await expect(rivers).toBeVisible();
  await expect(rivers.locator("b")).toHaveText("62331");
  await expect(waterbodies).toBeVisible();
  await expect(waterbodies.locator("b")).toHaveText("12390");
  await expect(rivers.locator("input")).toBeChecked();
  await expect(waterbodies.locator("input")).toBeChecked();
});

test("water layer controls stay actionable after a temporary national API failure", async ({ page }) => {
  await page.route("**/api/analytics/map/features/v2?*", (route) => route.fulfill({
    status: 503,
    json: { detail: "SOURCE_UNAVAILABLE" },
  }));
  await page.goto("/map");

  const rivers = page.locator('[data-layer-id="reference_rivers"] input');
  const waterbodies = page.locator('[data-layer-id="reference_waterbodies"] input');
  await expect(rivers).toBeEnabled();
  await expect(waterbodies).toBeEnabled();
  await rivers.uncheck();
  await expect(rivers).not.toBeChecked();
  await rivers.check();
  await expect(rivers).toBeChecked();
});

test("boundary controls stay actionable and retry after temporary publication failures", async ({ page }) => {
  let basinRequests = 0;
  let regionRequests = 0;
  await page.route("**/api/gis/qgis/basins", (route) => {
    basinRequests += 1;
    return route.fulfill({ status: 503, json: { detail: "SOURCE_UNAVAILABLE" } });
  });
  await page.route("**/data/kazakhstan-basin-boundaries.geojson", (route) =>
    route.fulfill({ status: 503, json: { detail: "SOURCE_UNAVAILABLE" } }));
  await page.route("**/api/gis/qgis/regions", (route) => {
    regionRequests += 1;
    return route.fulfill({ status: 503, json: { detail: "SOURCE_UNAVAILABLE" } });
  });
  await page.route("**/data/kazakhstan-administrative-regions.geojson", (route) =>
    route.fulfill({ status: 503, json: { detail: "SOURCE_UNAVAILABLE" } }));
  await page.goto("/map");

  const boundaryGroup = page.locator('.operational-layer-rail__groups details[data-group="boundaries"]');
  await boundaryGroup.locator("summary").click();
  const basins = page.locator('[data-layer-id="basins"] input');
  const labels = page.locator('[data-layer-id="basin_labels"] input');
  const regions = page.locator('[data-layer-id="regions"] input');
  await expect(basins).toBeEnabled();
  await expect(labels).toBeEnabled();
  await expect(regions).toBeEnabled();
  await basins.uncheck();
  await basins.check();
  await regions.uncheck();
  await regions.check();
  await expect.poll(() => basinRequests).toBeGreaterThanOrEqual(2);
  await expect.poll(() => regionRequests).toBeGreaterThanOrEqual(2);
});

test("left workbench searches and selects individual hydrography objects", async ({ page }) => {
  await page.route("**/api/analytics/map/features/v2?*", (route) => route.fulfill({
    json: { ok: true, data: {
      type: "FeatureCollection",
      features: [
        {
          type: "Feature", id: "river-100",
          geometry: { type: "LineString", coordinates: [[71, 50], [72, 50.2]] },
          properties: {
            reference_feature_id: "river-100", source_feature_id: "100",
            feature_type: "river_reach", feature_name: "Есиль",
            basin_ids: ["ISHIM"], canonical_entity_ids: [], identity_status: "UNRESOLVED",
            geometry_semantics: "REFERENCE_FEATURE", source_asset_id: "rivers",
            source_checksum: "a".repeat(64), source_version: "v1", hydrology: {},
          },
        },
        {
          type: "Feature", id: "lake-200",
          geometry: { type: "Polygon", coordinates: [[[73, 49], [74, 49], [74, 50], [73, 50], [73, 49]]] },
          properties: {
            reference_feature_id: "lake-200", source_feature_id: "200",
            feature_type: "lake_polygon", feature_name: "Тенгиз",
            basin_ids: ["NURA_SARYSU"], canonical_entity_ids: [], identity_status: "UNRESOLVED",
            geometry_semantics: "REFERENCE_FEATURE", source_asset_id: "lakes",
            source_checksum: "b".repeat(64), source_version: "v1", hydrology: { surface_area_km2: 1590 },
          },
        },
      ],
      count: 2, matched_count: 2, truncated: false,
      metadata: {
        query: {}, geometry_semantics: "INDIVIDUAL_REFERENCE_FEATURES",
        source_geometry_unchanged: true, selection_strategy: "VIEWPORT_STABLE_ID",
        renderable_candidate_count: 2,
        scope_counts: { river_reach: 1, lake_polygon: 1 },
        matched_counts: { river_reach: 1, lake_polygon: 1 },
        rendered_counts: { river_reach: 1, lake_polygon: 1 },
      },
    } },
  }));
  await page.route("**/api/analytics/map/hydro-search?*", (route) => {
    const query = new URL(route.request().url()).searchParams.get("q") ?? "";
    const allFeatures = [
      {
        type: "Feature", id: "river-100",
        geometry: { type: "LineString", coordinates: [[71, 50], [72, 50.2]] },
        properties: {
          reference_feature_id: "river-100", source_feature_id: "100",
          feature_type: "river_reach", feature_name: "Есиль",
          basin_ids: ["ISHIM"], canonical_entity_ids: [], identity_status: "UNRESOLVED",
          geometry_semantics: "REFERENCE_FEATURE", source_asset_id: "rivers",
          source_checksum: "a".repeat(64), source_version: "v1", hydrology: {},
        },
      },
      {
        type: "Feature", id: "lake-9000",
        geometry: { type: "Polygon", coordinates: [[[73, 49], [74, 49], [74, 50], [73, 50], [73, 49]]] },
        properties: {
          reference_feature_id: "lake-9000", source_feature_id: "9000",
          feature_type: "lake_polygon", feature_name: "Тенгиз",
          basin_ids: ["NURA_SARYSU"], canonical_entity_ids: [], identity_status: "UNRESOLVED",
          geometry_semantics: "REFERENCE_FEATURE", source_asset_id: "lakes",
          source_checksum: "b".repeat(64), source_version: "v1", hydrology: { surface_area_km2: 1590 },
        },
      },
    ];
    const features = query.toLocaleLowerCase("ru-RU").includes("тенгиз")
      ? [allFeatures[1]] : allFeatures;
    return route.fulfill({ json: {
      ok: true,
      data: { type: "FeatureCollection", features, count: features.length,
        total: features.length, offset: 0, limit: 80, has_more: false,
        metadata: { query, categories: ["river_reach", "lake_polygon", "reservoir_polygon"],
          basin_id: null, index_scope: "FULL_NATIONAL_REFERENCE_HYDROGRAPHY",
          stable_sort: "REFERENCE_FEATURE_ID_ASC" } },
    } });
  });
  await page.goto("/map");

  const browser = page.getByTestId("hydro-object-browser");
  await expect(browser).toBeVisible();
  await expect(browser.getByRole("row")).toHaveCount(2);
  await browser.getByRole("searchbox").fill("Тенгиз");
  await expect(browser.getByRole("row")).toHaveCount(1);
  await expect(browser).toContainText("9000");
  await browser.getByRole("row", { name: /Тенгиз/ }).click();
  await expect(browser.getByRole("row", { name: /Тенгиз/ })).toHaveClass(/active/);
});

test("registered forecast models explain that live synchronization is pending", async ({ page }) => {
  await page.route("**/api/weather/capabilities", (route) => route.fulfill({ json: {
    schema_version: 1, generated_at: "2026-10-20T00:00:00Z",
    timeline_contract: "EXACT_DISCOVERED_VALID_TIMES",
    models: [
      { model_id: "gfs", label: "NOAA GFS 0.25°", provider: "NOAA", runs: [],
        configured_max_lead_hours: 384, unavailable_reasons: ["NO_PUBLISHED_RUNS"] },
      { model_id: "ifs", label: "ECMWF IFS Open", provider: "ECMWF", runs: [],
        configured_max_lead_hours: 360, unavailable_reasons: ["NO_PUBLISHED_RUNS"] },
      { model_id: "aifs", label: "ECMWF AIFS Single", provider: "ECMWF", runs: [],
        configured_max_lead_hours: 360, unavailable_reasons: ["NO_PUBLISHED_RUNS"] },
      { model_id: "icon", label: "DWD ICON Global", provider: "DWD", runs: [],
        configured_max_lead_hours: 180, unavailable_reasons: ["NO_PUBLISHED_RUNS"] },
    ],
  } }));
  await page.goto("/map?workspace=forecast");

  await expect(page.getByRole("combobox", { name: "Модель прогноза" }).locator("option")).toHaveCount(4);
  await expect(page.getByTestId("forecast-sync-pending")).toContainText("384");
  await expect(page.getByTestId("forecast-sync-pending")).toContainText("live-data");
  const pendingLayer = page.locator(".map-weather-tools__layers button").first();
  await expect(pendingLayer).toBeEnabled();
  await pendingLayer.click();
  await expect(pendingLayer).toHaveClass(/active/);
});

test("satellite catalogue failure is sanitized and retryable", async ({ page }) => {
  let requests = 0;
  await page.route("**/api/eo/products*", (route) => {
    requests += 1;
    if (requests <= 2) return route.fulfill({ status: 404, json: { detail: "Not Found" } });
    return route.fulfill({ json: {
      schema_version: 1, title: "Satellite products", items: [], total: 0,
      read_only: true, layer_availability: [],
    } });
  });
  await page.goto("/map?workspace=forecast");

  const panel = page.locator(".satellite-products");
  await expect(panel).not.toContainText("Not Found");
  const retry = page.getByTestId("satellite-products-retry");
  await expect(retry).toBeVisible();
  await retry.click();
  await expect(retry).toHaveCount(0);
  expect(requests).toBeGreaterThanOrEqual(2);
});

test("basin filter is visible and can return from a basin to all Kazakhstan", async ({ page }) => {
  const requestedBasins: Array<string | null> = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname === "/api/analytics/map/features/v2") {
      requestedBasins.push(url.searchParams.get("basin_id"));
    }
  });
  await page.goto("/map");

  const catalogue = page.locator(".energy-map-basin-catalogue");
  await expect(catalogue).toBeVisible();
  const balkhash = catalogue.getByRole("button", { name: "BALKHASH ALAKOL" });
  await balkhash.click();
  await expect(balkhash).toHaveClass(/active/);
  await expect.poll(() => requestedBasins.at(-1)).toBe("BALKHASH_ALAKOL");

  const all = page.getByTestId("all-basins-button");
  await all.click();
  await expect(all).toHaveClass(/active/);
  await expect.poll(() => requestedBasins.at(-1)).toBeNull();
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
  await page.getByTestId("map-select-territories").click();
  await page.locator(".ai-su-region-boundary").click({ force: true });
  await expect(page.getByTestId("region-analysis")).toBeVisible();
  await expect(page.getByTestId("region-analysis")).toContainText("KZ-ALA");
  await page.getByTestId("region-tool-forecast").click();
  await expect(page.getByTestId("map-preset-forecast")).toHaveAttribute("aria-pressed", "true");
});

test("object selection ignores region and basin fills and can return from territory mode", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  await expect(page.getByTestId("map-select-objects")).toHaveAttribute("aria-pressed", "true");
  const search = await page.locator(".energy-map-search").boundingBox();
  expect(search!.width).toBeGreaterThanOrEqual(280);
  const region = page.locator(".ai-su-region-boundary");
  await expect(region).toHaveCount(1);
  await expect(region).not.toHaveClass(/leaflet-interactive/);
  await expect(page.locator(".ai-su-basin-boundary.leaflet-interactive")).toHaveCount(0);
  await page.getByTestId("map-select-territories").click();
  await expect(region).toHaveClass(/leaflet-interactive/);
  await region.click({ force: true });
  await expect(page.getByTestId("region-analysis")).toBeVisible();
  await page.getByTestId("map-select-objects").click();
  await expect(page.getByTestId("region-analysis")).toHaveCount(0);
  await expect(region).not.toHaveClass(/leaflet-interactive/);
  await expect(page.locator(".energy-map-basin-option input:checked")).toHaveCount(8);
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

test("forecast controls and legend stay compact and readable in the operational map", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/map?workspace=forecast");
  await page.getByLabel("Слой прогноза").selectOption("air_temperature_2m");
  await page.locator(".map-weather-tools__switch input").check();

  const legend = page.locator(".energy-map-canvas > .forecast-legend");
  await expect(legend).toBeVisible();
  const geometry = await legend.boundingBox();
  expect(geometry?.width).toBeGreaterThanOrEqual(180);
  expect(geometry?.width).toBeLessThanOrEqual(240);
  expect(geometry?.height).toBeLessThan(150);

  const visual = await page.evaluate(() => {
    const legendNode = document.querySelector<HTMLElement>(".energy-map-canvas > .forecast-legend")!;
    const selectNode = document.querySelector<HTMLSelectElement>(".map-weather-tools .forecast-controls select")!;
    const labelNode = document.querySelector<HTMLElement>(".map-weather-tools .forecast-controls label")!;
    return {
      legendBackground: getComputedStyle(legendNode).backgroundColor,
      legendColor: getComputedStyle(legendNode).color,
      selectBackground: getComputedStyle(selectNode).backgroundColor,
      selectColor: getComputedStyle(selectNode).color,
      labelColor: getComputedStyle(labelNode).color,
    };
  });
  expect(visual.legendBackground).toMatch(/rgba?\(249, 252, 251/);
  expect(visual.legendColor).toBe("rgb(23, 56, 63)");
  expect(["rgb(255, 255, 255)", "rgb(250, 249, 245)"]).toContain(visual.selectBackground);
  expect(["rgb(23, 56, 63)", "rgb(16, 24, 32)"]).toContain(visual.selectColor);
  expect(visual.labelColor).toBe("rgb(72, 103, 109)");
});


test("basin boundaries fall back to the portable publication when GIS API is stale", async ({ page }) => {
  await page.route("**/api/gis/qgis/basins", (route) => route.fulfill({
    status: 404,
    json: { detail: "Not Found" },
  }));
  await page.goto("/map");
  await expect(page.locator(".energy-map-basin-grid button")).toHaveCount(9);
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


test("object card separates documented links from spatial neighbours and retains source links", async ({ page }) => {
  await page.route('**/api/analytics/map/object-relations?*', route => route.fulfill({json:{ok:true,data:{
    relations:[
      {id:'document',relation_type:'LOCATED_ON_RIVER',target_label:'Или',provenance:{source_url:'https://example.org/owner'}},
      {id:'shared',relation_type:'SHARED_SOURCE_BACKED_CANONICAL_RIVER',target_label:'Гидропост Капшагай',via_label:'Или',provenance:{source_url:null,evidence_chain:['hpp-registry','hydroposts-ibb'].map(source_name=>({source_name,canonical_relation_id:`relation-${source_name}`,source_locator:{source_row:4},source_documents:[{original_filename:'source.xlsx',sha256:'a'.repeat(64)}]}))}},
      {id:'generic',relation_type:'DOWNSTREAM_PATH',target_label:'Приток выше по течению',provenance:{source_url:'https://example.org/generic'}},
    ],
    spatial_neighbors:[{id:'nearby',label:'Капшагайское водохранилище',relation_type:'SPATIAL_NEARBY',distance_m:450}],
    spatial_query:{radius_m:1500,limit:20,truncated:false},blockers:[],
  }}}));
  await page.goto('/map');
  await page.locator('.energy-map-search input').fill('Капшагайская ГЭС');
  await page.locator('.energy-map-search-results button',{hasText:'Капшагайская ГЭС'}).click();
  const confirmed=page.getByTestId('confirmed-object-relations');
  await expect(confirmed).toContainText('Расположен на реке — документальная связь');
  await expect(confirmed).toContainText('Гидропост на общей реке — не подтверждение притока к ГЭС');
  await expect(confirmed.locator('a').first()).toHaveAttribute('href','https://example.org/owner');
  await expect(confirmed).not.toContainText('Приток выше по течению');
  await confirmed.getByText('Локальный источник: hydroposts-ibb',{exact:true}).click();
  await expect(confirmed).toContainText('SHA-256: '+ 'a'.repeat(64));
  const spatial=page.getByTestId('spatial-object-neighbors');
  await expect(spatial).toContainText('450 м');
  await expect(spatial).toContainText('не подтверждают направление стока');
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


test("an empty map click requires explicit nearby search before opening river evidence", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map");
  const box = await page.locator(".leaflet-map").boundingBox();
  expect(box).toBeTruthy();
  await page.mouse.click(box!.x + box!.width * .48, box!.y + box!.height * .18);
  await expect(page.getByTestId("river-inspector")).toHaveCount(0);
  await expect(page.locator(".energy-map-nearby-popup")).toContainText("нет видимого водного объекта");
  await page.getByRole("button", { name: "Найти ближайший водоток (до 1,5 км)", exact: true }).click();
  await expect(page.getByTestId("river-inspector")).toContainText("Река Или");
  await expect(page.getByTestId("river-inspector")).toContainText("321 cm");
  await page.mouse.click(box!.x + box!.width * .58, box!.y + box!.height * .2);
  await page.getByRole("button", { name: "Найти ближайший водоток (до 1,5 км)", exact: true }).click();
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

test("a failed hydrography catalogue is explained and can be retried without displaying a false zero", async ({ page }) => {
  let failed = true;
  await page.route("**/api/analytics/map/catalog", (route) => failed
    ? route.fulfill({ status: 503, json: { detail: "temporarily unavailable" } })
    : route.fulfill({ json: { ok: true, data: {
      total_features: 74721, country_code: "KZ", bounds: [46, 40, 88, 56],
      max_feature_limit: 5000, feature_counts: { river_reach: 62331, lake_polygon: 12381, reservoir_polygon: 9 },
      basin_counts: {}, layers: [],
    } } }));
  await page.goto("/map");
  const warning = page.getByRole("alert");
  await expect(warning).toContainText("Не удалось загрузить каталог рек и озёр");
  await expect(page.locator(".map-workbench__header dd").first()).toHaveText("—");
  failed = false;
  await warning.getByRole("button", { name: "Повторить", exact: true }).click();
  await expect(page.locator(".map-workbench__header dd").first()).toHaveText(/74\s*721/);
  await expect(warning).toHaveCount(0);
});

test("forecast colour scale exposes intermediate temperature and wind values", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/map?workspace=forecast");
  const ticks = page.locator(".forecast-legend__ticks > span");
  await expect(ticks).toHaveCount(7);
  await expect(ticks).toHaveText(["0", "5", "10", "15", "20", "25", "30"]);
  await expect(page.getByRole("button", { name: "Поле + потоки", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Только потоки", exact: true }).click();
  await expect(page.getByRole("button", { name: "Только потоки", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".ai-su-basin-boundary").first()).toHaveAttribute("fill-opacity", "0");
  await page.getByRole("combobox", { name: "Слой прогноза" }).selectOption("air_temperature_2m");
  await expect(ticks).toHaveCount(18);
  await expect(page.locator(".forecast-legend")).toContainText("°C");
  const positions = await ticks.evaluateAll((elements) => elements.map((element) => {
    const rect = element.getBoundingClientRect();
    return { left: rect.left, right: rect.right, width: rect.width };
  }));
  expect(positions.every((position) => position.width > 0)).toBe(true);
  for (let index = 1; index < positions.length; index += 1) {
    expect(positions[index].left).toBeGreaterThanOrEqual(positions[index - 1].right - 1);
  }
});
