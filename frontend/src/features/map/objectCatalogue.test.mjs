import assert from "node:assert/strict";
import test from "node:test";

import { applicationCatalogueResults, featureMatchesBasins } from "./objectCatalogue.ts";

const feature = (id, category, label, basinId) => ({
  id,
  label,
  category,
  category_label: category === "hpp" ? "ГЭС" : "Гидропост",
  type: category === "hpp" ? "hydropower_plant" : "hydrological_station",
  dataset: "fixture",
  dataset_label: "Fixture",
  lat: 50,
  lon: 75,
  source: "fixture",
  source_kind: "publication",
  properties: [{ key: "basin_id", label: "Бассейн", value: basinId }],
});

test("application objects follow the independently selected basin set", () => {
  const irtysh = feature("hpp-1", "hpp", "Шульбинская ГЭС", "IRTYSH");
  assert.equal(featureMatchesBasins(irtysh, new Set(["IRTYSH"]), 8), true);
  assert.equal(featureMatchesBasins(irtysh, new Set(["ISHIM"]), 8), false);
  assert.equal(featureMatchesBasins(irtysh, new Set(), 8), false);
});

test("legacy Ile-Balkhash hydropost basin names resolve to the canonical basin", () => {
  const station = feature(
    "station-ibb", "station", "Тентек — Сапак", "BALHASH-ALAKOL",
  );
  station.properties[0].key = "basin";

  assert.equal(
    featureMatchesBasins(station, new Set(["BALKHASH_ALAKOL"]), 8),
    true,
  );
});

test("catalogue search understands type queries and remains basin scoped", () => {
  const rows = [
    feature("hpp-1", "hpp", "Шульбинская ГЭС", "IRTYSH"),
    feature("hpp-2", "hpp", "Капшагайская ГЭС", "BALKHASH_ALAKOL"),
    feature("station-1", "station", "Ертіс — Павлодар", "IRTYSH"),
  ];
  assert.deepEqual(
    applicationCatalogueResults(rows, "ГЭС", new Set(["IRTYSH"]), 8).map((row) => row.id),
    ["hpp-1"],
  );
  assert.deepEqual(
    applicationCatalogueResults(rows, "павлодар", new Set(["IRTYSH"]), 8).map((row) => row.id),
    ["station-1"],
  );
});

test("catalogue can list a selected object class without requiring a search query", () => {
  const rows = [
    feature("hpp-1", "hpp", "Шульбинская ГЭС", "IRTYSH"),
    feature("station-1", "station", "Ертіс — Павлодар", "IRTYSH"),
  ];

  assert.deepEqual(
    applicationCatalogueResults(
      rows, "", new Set(["IRTYSH"]), 8, new Set(["hpp"]),
    ).map((row) => row.id),
    ["hpp-1"],
  );
});
