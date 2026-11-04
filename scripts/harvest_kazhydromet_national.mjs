import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import process from "node:process";

import { chromium } from "../frontend/node_modules/@playwright/test/index.mjs";

const ROOT = path.resolve(import.meta.dirname, "..");
const SOURCE_URL = "http://ecodata.kz:3838/app_dg_map_ru/";
const outputArg = process.argv.find((value) => value.startsWith("--output="));
const excelArg = process.argv.find((value) => value.startsWith("--excel="));
const outputPath = path.resolve(ROOT, outputArg?.slice(9)
  || "backend/resources/kazakhstan-national-hydroposts.geojson");
const excelPath = path.resolve(ROOT, excelArg?.slice(8)
  || "AI-For-Energy-parser/storage/bronze/kazhydromet-national/latest.xlsx");
const basinPath = path.resolve(ROOT, "frontend/public/data/kazakhstan-basin-boundaries.geojson");

function pointInRing(lon, lat, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    const intersects = (yi > lat) !== (yj > lat)
      && lon < ((xj - xi) * (lat - yi)) / ((yj - yi) || Number.EPSILON) + xi;
    if (intersects) inside = !inside;
  }
  return inside;
}

function pointInGeometry(lon, lat, geometry) {
  const polygons = geometry.type === "Polygon"
    ? [geometry.coordinates]
    : geometry.type === "MultiPolygon" ? geometry.coordinates : [];
  return polygons.some((polygon) => pointInRing(lon, lat, polygon[0])
    && !polygon.slice(1).some((hole) => pointInRing(lon, lat, hole)));
}

function numberOrNull(value) {
  const normalized = String(value ?? "").trim().replace(",", ".");
  if (!normalized || /^(na|\*|—|-)$/i.test(normalized)) return null;
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

function stableId(name, lat, lon) {
  return createHash("sha256")
    .update(`${name.trim().toLocaleLowerCase("ru-RU")}|${lat.toFixed(6)}|${lon.toFixed(6)}`)
    .digest("hex")
    .slice(0, 20);
}

function boundaryBasinFallback(name) {
  const value = String(name || "").toLocaleLowerCase("ru-RU");
  if (/ассы|маймак/.test(value)) return "SHU_TALAS";
  if (/коргас|каркара/.test(value)) return "BALKHASH_ALAKOL";
  if (/малый узень|волга|кигач|каспий/.test(value)) return "ZHAYIK_CASPIAN";
  return null;
}

const basins = JSON.parse(await readFile(basinPath, "utf8")).features;
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_EXECUTABLE
    || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  headless: true,
});

try {
  const context = await browser.newContext({ acceptDownloads: true });
  const page = await context.newPage();
  await page.goto(SOURCE_URL, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.waitForFunction(() => {
    const widget = window.HTMLWidgets?.find?.("#map");
    let count = 0;
    widget?.getMap?.()?.eachLayer?.((layer) => { if (layer.getLatLng?.()) count += 1; });
    return count >= 400 && document.querySelector("#downloadData")?.getAttribute("href");
  }, null, { timeout: 90_000 });
  await page.waitForTimeout(2_000);

  const analysisDate = await page.evaluate(() => {
    const inputs = [...document.querySelectorAll('input[type="date"], input.shiny-date-input')];
    return inputs.map((input) => input.value).find((value) => /^20\d{2}-\d{2}-\d{2}$/.test(value)) || null;
  });
  const retrievedAt = new Date().toISOString();
  const publicationDate = analysisDate || retrievedAt.slice(0, 10);

  const rawStations = await page.evaluate(() => {
    const widget = window.HTMLWidgets?.find?.("#map");
    const rows = [];
    widget?.getMap?.()?.eachLayer?.((layer) => {
      const coordinate = layer.getLatLng?.();
      const popup = layer.getPopup?.()?.getContent?.();
      if (!coordinate || typeof popup !== "string") return;
      const document_ = new DOMParser().parseFromString(popup, "text/html");
      const caption = document_.querySelector("caption")?.textContent?.replace(/\s+/g, " ").trim() || "";
      const dateMatch = caption.match(/\b(20\d{2}-\d{2}-\d{2})\b/);
      const name = caption.replace(/\b20\d{2}-\d{2}-\d{2}\b.*$/, "").trim();
      const values = {};
      for (const row of document_.querySelectorAll("tbody tr")) {
        const cells = [...row.querySelectorAll("td")].map((cell) => cell.textContent?.replace(/\s+/g, " ").trim() || "");
        if (cells.length >= 2) values[cells[0]] = cells[1];
      }
      rows.push({
        lat: coordinate.lat,
        lon: coordinate.lng,
        name,
        observationDate: dateMatch?.[1] || null,
        values,
        seasonal: /Сезонный пост/i.test(document_.body.textContent || ""),
        rawPopup: popup,
      });
    });
    return rows;
  });

  const features = rawStations.map((station) => {
    const basin = basins.find((feature) => pointInGeometry(
      station.lon, station.lat, feature.geometry,
    ));
    const value = (fragment) => Object.entries(station.values)
      .find(([label]) => label.toLocaleLowerCase("ru-RU").includes(fragment))?.[1];
    return {
      type: "Feature",
      id: `kazhydromet:${stableId(station.name, station.lat, station.lon)}`,
      geometry: { type: "Point", coordinates: [station.lon, station.lat] },
      properties: {
        name: station.name,
        station_type: station.seasonal ? "seasonal_hydrological_station" : "hydrological_station",
        basin_id: basin?.properties?.basin_id || boundaryBasinFallback(station.name),
        observation_date: station.observationDate || publicationDate,
        observation_date_semantics: station.observationDate
          ? "SOURCE_POPUP_DATE"
          : analysisDate ? "SOURCE_MAP_ANALYSIS_DATE" : "PUBLICATION_RETRIEVAL_DATE",
        dangerous_level_cm: numberOrNull(value("опасный уровень")),
        adverse_level_cm: numberOrNull(value("неблагоприятный уровень")),
        water_level_cm: numberOrNull(value("фактический уровень")),
        discharge_m3_s: numberOrNull(value("фактический расход")),
        water_temperature_c: numberOrNull(value("температура воды")),
        water_state_code: numberOrNull(value("код состояние")),
        has_current_measurement: [
          numberOrNull(value("фактический уровень")),
          numberOrNull(value("фактический расход")),
          numberOrNull(value("температура воды")),
        ].some((item) => item !== null),
        source_name: "Kazhydromet national hydrological monitoring map",
        source_url: SOURCE_URL,
      },
    };
  }).sort((left, right) => left.id.localeCompare(right.id));

  if (features.length < 400) {
    throw new Error(`National station harvest is incomplete: ${features.length} features`);
  }

  const publication = {
    type: "FeatureCollection",
    metadata: {
      country_code: "KZ",
      source_name: "Kazhydromet national hydrological monitoring map",
      source_url: SOURCE_URL,
      retrieved_at: retrievedAt,
      analysis_date: publicationDate,
      review_status: "SOURCE_PUBLISHED",
      station_count: features.length,
      basin_count: new Set(features.map((item) => item.properties.basin_id).filter(Boolean)).size,
      observation_semantics: "SOURCE_REPORTED_DAILY_MAP_VALUES",
    },
    features,
  };
  await mkdir(path.dirname(outputPath), { recursive: true });
  await writeFile(outputPath, `${JSON.stringify(publication)}\n`, "utf8");

  const downloadHref = await page.locator("#downloadData").getAttribute("href");
  let excelBytes = 0;
  if (downloadHref) {
    const response = await context.request.get(new URL(downloadHref, SOURCE_URL).href);
    if (response.ok()) {
      const body = await response.body();
      excelBytes = body.length;
      await mkdir(path.dirname(excelPath), { recursive: true });
      await writeFile(excelPath, body);
    }
  }

  process.stdout.write(`${JSON.stringify({
    output: path.relative(ROOT, outputPath),
    stations: features.length,
    basins: publication.metadata.basin_count,
    withMeasurements: features.filter((item) => item.properties.has_current_measurement).length,
    excel: excelBytes ? path.relative(ROOT, excelPath) : null,
    excelBytes,
  }, null, 2)}\n`);
} finally {
  await browser.close();
}
