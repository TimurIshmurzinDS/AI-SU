import assert from "node:assert/strict";
import test from "node:test";

import { BASIN_IDS, basinVisual } from "./basinVisuals.ts";

test("all eight national basins have stable distinct visible styles", () => {
  assert.equal(BASIN_IDS.length, 8);
  const visuals = BASIN_IDS.map((id) => basinVisual(id, false));

  assert.equal(new Set(visuals.map(({ fillColor }) => fillColor)).size, 8);
  assert.ok(visuals.every(({ fillOpacity }) => fillOpacity >= 0.13));
  assert.ok(visuals.every(({ label }) => label.length > 4));
});

test("selected basin receives emphasis without changing its identity colour", () => {
  const normal = basinVisual("IRTYSH", false);
  const selected = basinVisual("IRTYSH", true);

  assert.equal(selected.fillColor, normal.fillColor);
  assert.ok(selected.weight > normal.weight);
  assert.ok(selected.fillOpacity > normal.fillOpacity);
  assert.equal(selected.selected, true);
});

test("unknown basin is explicit instead of borrowing another basin identity", () => {
  const unknown = basinVisual("UNKNOWN", false);
  assert.equal(unknown.id, "UNKNOWN");
  assert.equal(unknown.label, "Неизвестный бассейн");
  assert.equal(unknown.known, false);
});

test("basin catalogue always uses localized analyst-facing names", () => {
  assert.equal(basinVisual("ARAL_SYRDARYA", false).label, "Арал — Сырдарья");
  assert.equal(basinVisual("BALKHASH_ALAKOL", false).label, "Балхаш — Алаколь");
  assert.equal(basinVisual("ZHAYIK_CASPIAN", false).label, "Жайык — Каспий");
});

test("basin labels follow Kazakh and English interface language", () => {
  assert.equal(basinVisual("BALKHASH_ALAKOL", false, "kk").label, "Балқаш — Алакөл");
  assert.equal(basinVisual("BALKHASH_ALAKOL", false, "en").label, "Balkhash — Alakol");
  assert.equal(basinVisual("UNKNOWN", false, "kk").label, "Белгісіз алап");
});

