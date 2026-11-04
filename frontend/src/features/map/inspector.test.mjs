import assert from "node:assert/strict";
import test from "node:test";

import {
  buildInspectorSections,
  blockerMessage,
  buildReferenceReachInspector,
  buildReferenceWaterbodyInspector,
  presentRiverProfile,
} from "./inspector.ts";


test("inspector selects latest measurements and preserves station scope and sample metadata", () => {
  const sections = buildInspectorSections({
    profile: { entity_id: "ili", profile: { canonical_name: "Или", entity_type: "river" }, blockers: [] },
    observations: { entity_id: "ili", blockers: [], observations: [
      { observation_date: "2026-10-18", parameter: "water_level", value: 315, unit: "cm", station_name: "Капшагай" },
      { observation_date: "2026-10-20", parameter: "water_level", value: 321, unit: "cm", station_name: "Капшагай" },
      { observation_date: "2026-10-19", parameter: "dissolved_oxygen", value: 8.1, unit: "mg/L", station_name: "Баканас", sample_id: "sample-7", method: "ISO" },
    ] },
    network: { entity_id: "ili", blockers: [], relations: [] },
    now: "2026-10-20T12:00:00Z",
  });
  const measurements = sections.find((section) => section.id === "measurements");
  assert.equal(measurements.items[0].value, 321);
  assert.match(measurements.items[0].label, /Капшагай/);
  assert.equal(measurements.items[0].freshness_days, 0);
  assert.equal(measurements.items[1].sample_id, "sample-7");
});


test("inspector orders topology and publishes explicit missing-data blockers", () => {
  const sections = buildInspectorSections({
    profile: { entity_id: "river", profile: { canonical_name: "River" }, blockers: ["PROFILE_PARTIAL"] },
    observations: { entity_id: "river", observations: [], blockers: ["NO_OBSERVATIONS"] },
    network: { entity_id: "river", blockers: [], relations: [
      { relation_type: "DOWNSTREAM", target_name: "Lake" },
      { relation_type: "UPSTREAM", source_name: "Tributary" },
    ] },
    now: "2026-10-20T00:00:00Z",
  });
  const topology = sections.find((section) => section.id === "topology");
  assert.deepEqual(topology.items.map((item) => item.direction), ["UPSTREAM", "DOWNSTREAM"]);
  assert.deepEqual(sections.find((section) => section.id === "measurements").blockers, ["NO_OBSERVATIONS"]);
});


test("unnamed source reach becomes a human river card instead of a HydroRIVERS id", () => {
  const bundle = buildReferenceReachInspector({
    reference_feature_id: "national:hydrorivers:40108681",
    source_feature_id: "40108681",
    feature_name: null,
    basin_ids: ["NURA_SARYSU"],
    distance_m: 837.735,
    blockers: ["CANONICAL_RIVER_IDENTITY_UNRESOLVED"],
    hydrology: {
      discharge_m3_s: 0.015,
      reach_length_km: 14.54,
      strahler_order: 1,
      distance_to_outlet_km: 148.8,
    },
    topology: {
      downstream: { source_feature_id: "40108102", feature_name: null },
      downstream_path: [
        { source_feature_id: "40108102", feature_name: null, hydrology: { reach_length_km: 8.2 } },
        { source_feature_id: "40107001", feature_name: null, hydrology: { reach_length_km: 10.3 } },
      ],
      covered_downstream_reach_count: 2,
      covered_downstream_length_km: 18.5,
      coverage_end: "SOURCE_CLIP_BOUNDARY",
      upstream: [],
      is_terminal: false,
    },
  });

  assert.equal(bundle.profile.profile.canonical_name, "Название в источниках не установлено");
  assert.equal(bundle.profile.profile.reach_context, "Малый приток / верховье · бассейн Нура — Сарысу");
  assert.equal(bundle.profile.profile.object_class, "Малый приток / верховье");
  assert.equal(bundle.network.relations[0].target_name, "Следующий участок русла");
  assert.equal(bundle.network.relations[1].relation_type, "DOWNSTREAM_PATH");
  assert.equal(bundle.network.relations[1].target_name, "Граница опубликованной сети");
  assert.match(bundle.network.relations[1].evidence_type, /2 участка · 18,5 км/);
  assert.equal(bundle.observations.observations.length, 0);
});


test("reference reach presents nearby official station values with an explicit proximity caveat", () => {
  const bundle = buildReferenceReachInspector({
    reference_feature_id: "national:hydrorivers:40108681",
    source_feature_id: "40108681",
    feature_name: "Есиль",
    basin_ids: ["ISHIM"],
    distance_m: 120,
    blockers: [],
    hydrology: { reach_length_km: 12 },
    topology: { downstream: null, upstream: [], is_terminal: true },
    nearby_monitoring_stations: [{
      entity_id: "station-1",
      name: "р. Есиль — г. Астана",
      distance_to_reach_m: 340,
      observation_date: "2026-10-20",
      water_level_cm: 221,
      discharge_m3_s: 15.2,
      water_temperature_c: 6.4,
      water_state_code: 600,
      relation: "NEAREST_MONITORING_STATION_CANDIDATE",
      evidence_type: "SPATIAL_PROXIMITY_SAME_BASIN",
      identity_confirmed: false,
    }],
  });

  assert.equal(bundle.observations.observations.length, 4);
  assert.equal(bundle.observations.observations[0].value, 221);
  assert.deepEqual(bundle.observations.blockers, [
    "MEASUREMENTS_FROM_NEARBY_UNCONFIRMED_STATION",
  ]);
  assert.ok(bundle.network.relations.some((row) => row.relation_type === "NEARBY_MONITORING_STATION"));
});


test("a station-linked HydroRIVERS name exposes its evidence to the analyst", () => {
  const bundle = buildReferenceReachInspector({
    reference_feature_id: "national:hydrorivers:40172394",
    source_feature_id: "40172394",
    feature_name: "Сарысу",
    basin_ids: ["NURA_SARYSU"],
    hydrology: { strahler_order: 4 },
    reference_identity: {
      name_status: "SOURCE_LINKED",
      name_evidence: "HYDRORIVERS_MAIN_RIVER_SYSTEM_PROPAGATION",
      source_name: "Kazhydromet + HydroRIVERS",
    },
  });

  assert.equal(bundle.profile.profile.canonical_name, "Сарысу");
  assert.equal(
    bundle.profile.profile.name_evidence,
    "Подтверждённое название распространено по системе MAIN_RIV HydroRIVERS",
  );
});


test("river profile hides technical identifiers and formats hydrology for people", () => {
  const fields = presentRiverProfile({
    canonical_name: "Безымянный водоток",
    entity_id: "national:hydrorivers:40108681",
    source_feature_id: "40108681",
    basin_ids: ["NURA_SARYSU"],
    discharge_m3_s: 0.015,
    distance_to_click_m: 837.735,
    reach_length_km: 14.54,
  });

  assert.deepEqual(fields.map((field) => field.label), [
    "Бассейн", "До выбранной точки", "Длина участка", "Расчётный расход",
  ]);
  assert.deepEqual(fields.map((field) => field.value), [
    "Нура — Сарысу", "838 м", "14,5 км", "0,015 м³/с",
  ]);
  assert.ok(fields.every((field) => !field.value.includes("40108681")));
});


test("technical blocker codes have an operational explanation", () => {
  assert.equal(
    blockerMessage("NO_CANONICAL_GAUGE_LINK_FOR_SOURCE_REACH"),
    "К этому участку не привязан гидропост. Текущие измерения уровня и расхода недоступны.",
  );
});


test("a HydroLAKES polygon opens a waterbody profile instead of the nearest river", () => {
  const bundle = buildReferenceWaterbodyInspector({
    reference_feature_id: "national:hydrolakes:140",
    source_feature_id: "140",
    feature_type: "lake_polygon",
    feature_name: "Аралсор",
    basin_ids: ["ZHAYIK_CASPIAN"],
    source_asset_id: "asset-hydrolakes-kazakhstan",
    source_checksum: "sha256:lake",
    source_version: "HydroLAKES 1.0",
    hydrology: {
      surface_area_km2: 112.4,
      volume_million_m3: 86.2,
      average_depth_m: 0.8,
      average_discharge_m3_s: 0.3,
      elevation_m: 11,
      lake_type_code: 1,
    },
  });

  assert.equal(bundle.profile.profile.canonical_name, "Аралсор");
  assert.equal(bundle.profile.profile.object_class, "Озеро");
  assert.equal(bundle.profile.profile.surface_area_km2, 112.4);
  assert.equal(bundle.profile.profile.data_scope, "Справочная морфометрия HydroLAKES; не оперативное измерение");
  assert.equal(bundle.observations.status, "NOT_FOUND");
  assert.deepEqual(bundle.observations.blockers, ["NO_OPERATIONAL_WATERBODY_OBSERVATIONS"]);
  assert.equal(bundle.network.relations.length, 0);
  assert.deepEqual(bundle.network.blockers, ["NO_PUBLISHED_WATERBODY_NETWORK_LINK"]);
  assert.ok(!JSON.stringify(bundle).includes("NO_DOWNSTREAM_SOURCE_REACH"));
});


test("waterbody morphometry is rendered as readable profile fields", () => {
  const fields = presentRiverProfile({
    object_class: "Озеро",
    basin_ids: ["ZHAYIK_CASPIAN"],
    surface_area_km2: 112.4,
    volume_million_m3: 86.2,
    average_depth_m: 0.8,
    elevation_m: 11,
  });

  assert.deepEqual(fields.map((field) => field.label), [
    "Тип объекта", "Бассейн", "Площадь поверхности", "Расчётный объём", "Средняя глубина", "Высота над уровнем моря",
  ]);
});
