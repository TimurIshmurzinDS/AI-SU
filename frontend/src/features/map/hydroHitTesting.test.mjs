import assert from "node:assert/strict";
import test from "node:test";

import { findReferenceRiverAtPoint, findReferenceWaterbodyAtPoint } from "./hydroHitTesting.ts";

const waterbody = (id, geometry, featureType = "lake_polygon") => ({
  type: "Feature",
  id,
  properties: {
    reference_feature_id: id,
    source_feature_id: id,
    feature_type: featureType,
    feature_name: id,
    basin_ids: ["BALKHASH_ALAKOL"],
    canonical_entity_ids: [],
    identity_status: "UNRESOLVED",
    geometry_semantics: "REFERENCE_FEATURE",
    source_asset_id: "hydrolakes",
    source_checksum: "sha256:test",
    source_version: "test",
    hydrology: {},
  },
  geometry,
});

test("a click inside a lake polygon resolves the lake before a nearby river", () => {
  const lake = waterbody("Lake Balkhash", {
    type: "Polygon",
    coordinates: [[[73, 45], [80, 45], [80, 47], [73, 47], [73, 45]]],
  });
  const river = {
    ...waterbody("reach-1", { type: "LineString", coordinates: [[74, 46], [79, 46]] }),
    properties: { ...waterbody("reach-1", null).properties, feature_type: "river_reach" },
  };

  assert.equal(findReferenceWaterbodyAtPoint([river, lake], 46, 76)?.id, "Lake Balkhash");
  assert.equal(findReferenceWaterbodyAtPoint([river, lake], 48, 76), null);
});

test("polygon holes and multipolygons are respected", () => {
  const lake = waterbody("split-lake", {
    type: "MultiPolygon",
    coordinates: [
      [[[70, 40], [72, 40], [72, 42], [70, 42], [70, 40]], [[70.5, 40.5], [71.5, 40.5], [71.5, 41.5], [70.5, 41.5], [70.5, 40.5]]],
      [[[75, 45], [76, 45], [76, 46], [75, 46], [75, 45]]],
    ],
  });

  assert.equal(findReferenceWaterbodyAtPoint([lake], 41, 71), null);
  assert.equal(findReferenceWaterbodyAtPoint([lake], 45.5, 75.5)?.id, "split-lake");
});

test("river selection follows visible line pixels instead of a fixed kilometre-wide search radius", () => {
  const reach = waterbody("visible-river", { type: "LineString", coordinates: [[70, 50], [72, 50]] }, "river_reach");
  const project = (lat, lon) => ({ x: lon * 100, y: lat * 100 });
  assert.equal(findReferenceRiverAtPoint([reach], 50.04, 71, project)?.id, "visible-river");
  assert.equal(findReferenceRiverAtPoint([reach], 50.10, 71, project), null);
  assert.equal(findReferenceRiverAtPoint([], 50, 71, project), null);
  const zoomed = (lat, lon) => ({ x: lon * 1000, y: lat * 1000 });
  assert.equal(findReferenceRiverAtPoint([reach], 50.04, 71, zoomed), null);
});
