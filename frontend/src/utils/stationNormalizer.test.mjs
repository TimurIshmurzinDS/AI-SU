import assert from "node:assert/strict";
import test from "node:test";

import {
  findDuplicateStationNames,
  normalizeStationDisplay,
} from "./stationNormalizer.ts";

test("normalizes corrupted UTF-8, Soviet WMO names, and Latin typos cleanly", () => {
  const cases = [
    [{ station_id: "MS_35106", station_name: "R?bezh?nskoe" }, "Рубежинское"],
    [{ station_id: "MS_36177", station_name: "Semipalatinsk" }, "Семей"],
    [{ station_id: "MS_36498", station_name: "Barshatas / Imeni Stalina" }, "Баршатас"],
    [{ station_id: "MS_28867", station_name: "Uricky" }, "Сарыколь"],
    [{ station_id: "MS_28766", station_name: "Blacoveschenka" }, "Благовещенка"],
    [{ station_id: "MS_28984", station_name: "Sucinsk" }, "Щучинск"],
    [{ station_id: "MS_28873", station_name: "Krasnoarmejsk / Taiynsha" }, "Тайынша"],
    [{ station_id: "4687510", station_name: "Балкаш" }, "Балхаш"],
    [{ station_id: "MS_35229", station_name: "Aktjubinsk" }, "Актобе"],
    [{ station_id: "MS_28952", station_name: "Kustanai" }, "Костанай"],
    [{ station_id: "MS_36428", station_name: "Bol'Soe Narymskoe" }, "Улкен Нарын"],
    [{ station_id: "MS_28676", station_name: "Petropavlovsk / Bishkul'" }, "Петропавловск (Бишкуль)"],
    [{ station_id: "MS_28679", station_name: "Petropavlovsk" }, "Петропавловск"],
    [{ station_id: "MS_36535", station_name: "Kokpekty" }, "Кокпекты"],
    [{ station_id: "MS_28978", station_name: "Balkasino" }, "Балкашино"],
    [{ station_id: "MS_28879", station_name: "Kokshetay" }, "Кокшетау"],
  ];

  for (const [input, expectedRu] of cases) {
    const out = normalizeStationDisplay(input, "ru");
    assert.equal(out.name, expectedRu);
    assert.ok(!out.name.includes("?"), `Unexpected '?' in ${out.name}`);
    assert.ok(!/stalina/i.test(out.name), `Unexpected Soviet suffix in ${out.name}`);
    assert.ok(!out.name.includes("'"), `Unexpected apostrophe in ${out.name}`);
  }
});

test("disambiguates duplicate Aktogay stations and strips unknown fallback artifacts", () => {
  const stations = [
    { station_id: "4697960", station_name: "Актогай", region_ru: "Балхаш-Алакольский бассейн (Казгидромет)" },
    { station_id: "4827510", station_name: "Актогай", region_ru: "Балхаш-Алакольский бассейн (Казгидромет)" },
  ];
  const dupes = findDuplicateStationNames(stations, "ru");
  assert.ok(dupes.has("актогай"));

  const first = normalizeStationDisplay(stations[0], "ru", dupes);
  const second = normalizeStationDisplay(stations[1], "ru", dupes);
  assert.notEqual(first.subtitle, second.subtitle);
  assert.ok(first.subtitle.includes("4697960"));
  assert.ok(second.subtitle.includes("4827510"));

  const fallback = normalizeStationDisplay({ station_name: "Test' / Imeni Stalina / X?Y" }, "ru");
  assert.equal(fallback.name, "Test");
});
