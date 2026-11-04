import assert from "node:assert/strict";
import test from "node:test";

import { hydroObjectBrowserMetrics } from "./hydroObjectBrowser.ts";


test("object browser never shows zero coverage while catalogue rows are present", () => {
  assert.deepEqual(
    hydroObjectBrowserMetrics({ mapCount: 0, scopeCount: 0, searchTotal: 74_721, rowCount: 80 }),
    { visibleOnMap: 0, catalogueTotal: 74_721, listedRows: 80 },
  );
});


test("object browser keeps viewport and national catalogue counts distinct", () => {
  assert.deepEqual(
    hydroObjectBrowserMetrics({ mapCount: 1_820, scopeCount: 6_240, searchTotal: 74_721, rowCount: 80 }),
    { visibleOnMap: 1_820, catalogueTotal: 74_721, listedRows: 80 },
  );
});
