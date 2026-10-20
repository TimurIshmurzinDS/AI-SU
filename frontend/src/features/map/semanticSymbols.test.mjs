import assert from "node:assert/strict";
import test from "node:test";

import {
  SEMANTIC_SYMBOL_KINDS,
  semanticFeatureSymbol,
} from "./semanticSymbols.ts";

const categories = ["hpp", "station", "reservoir", "river", "river_point", "lake", "other"];

test("every operational category uses a semantic non-circle symbol", () => {
  for (const category of categories) {
    const symbol = semanticFeatureSymbol({ category, geometry_type: "Point" }, false);
    assert.ok(SEMANTIC_SYMBOL_KINDS.includes(symbol.kind));
    assert.notEqual(symbol.kind, "circle");
    assert.match(symbol.svg, /^<svg/);
    assert.match(symbol.className, new RegExp(`\\b${category.replace("_", "-")}\\b`));
  }
});

test("selected semantic symbols change state without changing category glyph", () => {
  const normal = semanticFeatureSymbol({ category: "hpp", geometry_type: "Point" }, false);
  const selected = semanticFeatureSymbol({ category: "hpp", geometry_type: "Point" }, true);

  assert.equal(selected.kind, "dam");
  assert.equal(selected.svg, normal.svg);
  assert.notEqual(selected.className, normal.className);
  assert.match(selected.className, /is-selected/);
});

test("river and waterbody geometry are represented as geometry, not pins", () => {
  assert.equal(semanticFeatureSymbol({ category: "river", geometry_type: "LineString" }, false).kind, "river-line");
  assert.equal(semanticFeatureSymbol({ category: "reservoir", geometry_type: "Polygon" }, false).kind, "waterbody");
  assert.equal(semanticFeatureSymbol({ category: "lake", geometry_type: "MultiPolygon" }, false).kind, "waterbody");
});

