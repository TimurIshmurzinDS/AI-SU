import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";


test("provider diagnostics live in settings and not in the analyst map", () => {
  const component = readFileSync(new URL("./SatelliteProviderStatus.tsx", import.meta.url), "utf8");
  const account = readFileSync(new URL("../../api/account.ts", import.meta.url), "utf8");
  const map = readFileSync(new URL("../../pages/Map.tsx", import.meta.url), "utf8");

  assert.match(component, /SatelliteProviderStatus/);
  assert.match(component, /STAC/);
  assert.match(component, /S3/);
  assert.match(account, /\/api\/eo\/status/);
  assert.doesNotMatch(map, /mapApi\.eoStatus/);
  assert.doesNotMatch(map, /Debug \/ EO diagnostics/);
});
