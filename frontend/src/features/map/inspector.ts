export interface InspectorEndpoint {
  entity_id: string;
  status?: string;
  blockers?: string[];
  profile?: Record<string, unknown> | null;
  observations?: Record<string, unknown>[];
  relations?: Record<string, unknown>[];
}

export interface InspectorBundle {
  profile: InspectorEndpoint;
  observations: InspectorEndpoint;
  network: InspectorEndpoint;
  now?: string;
}

export interface InspectorSection {
  id: "overview" | "measurements" | "topology" | "provenance";
  title: string;
  items: Record<string, unknown>[];
  blockers: string[];
}

export interface PresentedProfileField {
  key: string;
  label: string;
  value: string;
}

interface ReferenceReachNode {
  source_feature_id?: string;
  feature_name?: string | null;
  basin_ids?: string[];
  hydrology?: Record<string, unknown>;
}

interface ReferenceReachSelection extends ReferenceReachNode {
  reference_feature_id?: string | null;
  distance_m?: number | null;
  blockers?: string[];
  reference_identity?: {
    name_status?: string;
    name_evidence?: string | null;
    source_name?: string;
  };
  nearby_monitoring_stations?: Array<{
    entity_id?: string | null;
    name?: string | null;
    distance_to_reach_m: number;
    observation_date?: string | null;
    water_level_cm?: number | null;
    discharge_m3_s?: number | null;
    water_temperature_c?: number | null;
    water_state_code?: number | null;
    relation: string;
    evidence_type: string;
    identity_confirmed: boolean;
  }>;
  topology?: {
    downstream?: ReferenceReachNode | null;
    downstream_path?: ReferenceReachNode[];
    covered_downstream_reach_count?: number;
    covered_downstream_length_km?: number;
    coverage_end?: string;
    next_source_feature_id_outside_coverage?: string | null;
    upstream?: ReferenceReachNode[];
    is_terminal?: boolean;
  };
}

export interface ReferenceWaterbodySelection {
  name_evidence?: string | null;
  name_source_url?: string | null;
  reference_feature_id?: string | null;
  source_feature_id?: string | null;
  feature_type: "lake_polygon" | "reservoir_polygon";
  feature_name?: string | null;
  basin_ids?: string[];
  source_asset_id?: string | null;
  source_checksum?: string | null;
  source_version?: string | null;
  hydrology?: Record<string, unknown>;
}

const BASIN_NAMES: Record<string, string> = {
  ARAL_SYRDARYA: "Арал — Сырдарья",
  BALKHASH_ALAKOL: "Балхаш — Алаколь",
  IRTYSH: "Иртыш",
  ISHIM: "Ишим",
  NURA_SARYSU: "Нура — Сарысу",
  TOBOL_TORGAI: "Тобол — Торгай",
  ZHAYIK_CASPIAN: "Жайык — Каспий",
  SHU_TALAS: "Шу — Талас",
};

const BLOCKER_MESSAGES: Record<string, string> = {
  NO_CANONICAL_GAUGE_LINK_FOR_SOURCE_REACH:
    "К этому участку не привязан гидропост. Текущие измерения уровня и расхода недоступны.",
  CANONICAL_RIVER_IDENTITY_UNRESOLVED:
    "Название реки пока не подтверждено источником. Показаны характеристики выбранного участка русла.",
  CANONICAL_RIVER_ENTITY_UNRESOLVED:
    "Название подтверждено источниками, но участок ещё не связан с отдельной канонической карточкой реки.",
  CANONICAL_RIVER_IDENTITY_AMBIGUOUS:
    "Участок связан с несколькими объектами; требуется проверка названия.",
  NO_DOWNSTREAM_SOURCE_REACH:
    "Следующий участок русла не найден в опубликованной сети.",
  NO_OBSERVATIONS:
    "Для объекта пока нет опубликованных измерений.",
  DWH_UNAVAILABLE:
    "Хранилище измерений временно недоступно.",
  MEASUREMENTS_FROM_NEARBY_UNCONFIRMED_STATION:
    "Показаны измерения ближайшего поста в том же бассейне. Принадлежность к выбранному участку реки требует подтверждения.",
  NO_OPERATIONAL_WATERBODY_OBSERVATIONS:
    "Для этого водоёма пока не опубликован ряд оперативных измерений. Морфометрия ниже взята из справочного каталога HydroLAKES.",
  NO_PUBLISHED_WATERBODY_NETWORK_LINK:
    "В опубликованном каталоге HydroLAKES нет подтверждённой связи водоёма с входящими и выходящими участками речной сети.",
};

function decimal(value: unknown, maximumFractionDigits = 1) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return new Intl.NumberFormat("ru-RU", { maximumFractionDigits }).format(number);
}

function basinNames(value: unknown) {
  const values = Array.isArray(value) ? value : value ? [value] : [];
  return values.map((item) => BASIN_NAMES[String(item)] ?? String(item).replaceAll("_", " ")).join(", ") || "—";
}

export function blockerMessage(code: string) {
  return BLOCKER_MESSAGES[code] ?? "Часть данных для этого объекта пока недоступна.";
}

export function presentRiverProfile(profile: Record<string, unknown>): PresentedProfileField[] {
  const definitions: Array<[string, string, (value: unknown) => string]> = [
    ["object_class", "Тип объекта", (value) => String(value)],
    ["basin_ids", "Бассейн", basinNames],
    ["reach_context", "Контекст участка", (value) => String(value)],
    ["name_evidence", "Основание названия", (value) => String(value)],
    ["surface_area_km2", "Площадь поверхности", (value) => `${decimal(value, 1)} км²`],
    ["volume_million_m3", "Расчётный объём", (value) => `${decimal(value, 1)} млн м³`],
    ["average_depth_m", "Средняя глубина", (value) => `${decimal(value, 1)} м`],
    ["average_discharge_m3_s", "Средний сток", (value) => `${decimal(value, 2)} м³/с`],
    ["elevation_m", "Высота над уровнем моря", (value) => `${decimal(value, 0)} м`],
    ["lake_type", "Класс водоёма", (value) => String(value)],
    ["distance_to_click_m", "До выбранной точки", (value) => `${decimal(value, 0)} м`],
    ["reach_length_km", "Длина участка", (value) => `${decimal(value, 1)} км`],
    ["discharge_m3_s", "Расчётный расход", (value) => `${decimal(value, 3)} м³/с`],
    ["upstream_area_km2", "Площадь водосбора выше", (value) => `${decimal(value, 1)} км²`],
    ["local_catchment_area_km2", "Локальный водосбор", (value) => `${decimal(value, 1)} км²`],
    ["distance_to_outlet_km", "До устья по сети", (value) => `${decimal(value, 1)} км`],
    ["upstream_path_length_km", "Протяжённость вверх по сети", (value) => `${decimal(value, 1)} км`],
    ["strahler_order", "Порядок водотока", (value) => decimal(value, 0)],
    ["endorheic", "Сток", (value) => value ? "Внутренний бассейн" : "Внешний сток"],
    ["data_scope", "Статус данных", (value) => String(value)],
  ];
  return definitions
    .filter(([key]) => profile[key] !== undefined && profile[key] !== null && profile[key] !== "")
    .map(([key, label, format]) => ({ key, label, value: format(profile[key]) }));
}

function lakeTypeLabel(featureType: ReferenceWaterbodySelection["feature_type"], value: unknown) {
  if (featureType === "reservoir_polygon") return "Водохранилище";
  const code = Number(value);
  if (code === 2) return "Водохранилище";
  if (code === 3) return "Регулируемое озеро";
  return "Естественное озеро";
}

export function buildReferenceWaterbodyInspector(
  selected: ReferenceWaterbodySelection,
): InspectorBundle {
  const referenceId = selected.reference_feature_id
    ?? selected.source_feature_id
    ?? "source-waterbody";
  const hydrology = selected.hydrology ?? {};
  const isReservoir = selected.feature_type === "reservoir_polygon"
    || Number(hydrology.lake_type_code) === 2;
  return {
    profile: {
      entity_id: referenceId,
      status: "PARTIAL",
      blockers: [],
      profile: {
        canonical_name: selected.feature_name
          || (isReservoir ? "Водохранилище — название уточняется" : "Озеро — название уточняется"),
        object_class: isReservoir ? "Водохранилище" : "Озеро",
        name_evidence: selected.name_evidence === "OPENSTREETMAP_POLYGON_OVERLAP"
          ? "Название OpenStreetMap подтверждено совпадением полигона с HydroLAKES"
          : selected.feature_name ? "Название опубликовано в каталоге HydroLAKES"
            : "В HydroLAKES название не заполнено; это не означает, что у озера нет названия",
        name_source_url: selected.name_source_url,
        basin_ids: selected.basin_ids ?? [],
        ...hydrology,
        lake_type: lakeTypeLabel(selected.feature_type, hydrology.lake_type_code),
        source_feature_id: selected.source_feature_id,
        source_asset_id: selected.source_asset_id,
        source_checksum: selected.source_checksum,
        source_version: selected.source_version,
        data_scope: "Справочная морфометрия HydroLAKES; не оперативное измерение",
      },
    },
    observations: {
      entity_id: referenceId,
      status: "NOT_FOUND",
      blockers: ["NO_OPERATIONAL_WATERBODY_OBSERVATIONS"],
      observations: [],
    },
    network: {
      entity_id: referenceId,
      status: "NOT_FOUND",
      blockers: ["NO_PUBLISHED_WATERBODY_NETWORK_LINK"],
      relations: [],
    },
  };
}

function reachClass(hydrology: Record<string, unknown>) {
  const order = Number(hydrology.strahler_order ?? 0);
  if (order > 0 && order <= 2) return "Малый приток / верховье";
  if (order >= 5) return "Магистральное русло";
  return "Участок речной сети";
}

function reachDisplayName(resolved: ReferenceReachSelection) {
  if (resolved.feature_name) return resolved.feature_name;
  return "Название в источниках не установлено";
}

function reachContext(resolved: ReferenceReachSelection, hydrology: Record<string, unknown>) {
  return `${reachClass(hydrology)} · бассейн ${basinNames(resolved.basin_ids)}`;
}

function nameEvidenceLabel(value: unknown) {
  if (value === "KAZHYDROMET_STATION_SPATIAL_MATCH") {
    return "Название Казгидромета сопоставлено с участком HydroRIVERS";
  }
  if (value === "OPENSTREETMAP_GEOMETRY_MATCH") {
    return "Название OpenStreetMap совпало с геометрией участка HydroRIVERS";
  }
  if (value === "HYDRORIVERS_MAIN_RIVER_SYSTEM_PROPAGATION") {
    return "Подтверждённое название распространено по системе MAIN_RIV HydroRIVERS";
  }
  return value ? String(value) : "Название в источнике не опубликовано";
}

function nodeName(node: ReferenceReachNode | null | undefined, fallback: string) {
  return String(node?.feature_name || fallback);
}

function reachWord(count: number) {
  const modulo100 = count % 100;
  const modulo10 = count % 10;
  if (modulo100 >= 11 && modulo100 <= 14) return "участков";
  if (modulo10 === 1) return "участок";
  if (modulo10 >= 2 && modulo10 <= 4) return "участка";
  return "участков";
}

function coverageEndLabel(value: string | undefined) {
  if (value === "SOURCE_CLIP_BOUNDARY") return "Граница опубликованной сети";
  if (value === "NETWORK_TERMINUS") return "Конечный участок речной сети";
  if (value === "PATH_LIMIT") return "Продолжение сети";
  if (value === "TOPOLOGY_LOOP") return "Участок с ошибкой исходной топологии";
  return "Нижняя часть речной сети";
}

export function buildReferenceReachInspector(resolved: ReferenceReachSelection): InspectorBundle {
  const referenceId = resolved.reference_feature_id ?? resolved.source_feature_id ?? "source-river-reach";
  const hydrology = resolved.hydrology ?? {};
  const downstream = resolved.topology?.downstream;
  const upstream = resolved.topology?.upstream ?? [];
  const coveredReachCount = Number(resolved.topology?.covered_downstream_reach_count ?? 0);
  const coveredLengthKm = Number(resolved.topology?.covered_downstream_length_km ?? 0);
  const pathSummary = coveredReachCount > 0 ? [{
    relation_type: "DOWNSTREAM_PATH",
    source_name: resolved.feature_name || "Выбранный участок",
    target_name: coverageEndLabel(resolved.topology?.coverage_end),
    evidence_type: `Топология HydroRIVERS · ${coveredReachCount} ${reachWord(coveredReachCount)} · ${decimal(coveredLengthKm, 1)} км`,
    covered_reach_count: coveredReachCount,
    covered_length_km: coveredLengthKm,
    coverage_end: resolved.topology?.coverage_end,
  }] : [];
  const nearbyStations = resolved.nearby_monitoring_stations ?? [];
  const nearbyRelations = nearbyStations.map((station) => ({
    relation_type: "NEARBY_MONITORING_STATION",
    source_name: resolved.feature_name || "Выбранный участок",
    target_name: station.name || "Гидропост",
    target_entity_id: station.entity_id,
    distance_m: station.distance_to_reach_m,
    evidence_type: `Пространственный кандидат · ${decimal(station.distance_to_reach_m, 0)} м · связь с руслом не подтверждена`,
  }));
  const observations = nearbyStations.flatMap((station) => ([
    ["water_level", station.water_level_cm, "cm"],
    ["discharge", station.discharge_m3_s, "m³/s"],
    ["water_temperature", station.water_temperature_c, "°C"],
    ["water_state_code", station.water_state_code, ""],
  ] as const).filter(([, value]) => value !== null && value !== undefined).map(([parameter, value, unit]) => ({
    parameter,
    value,
    unit,
    station_name: station.name || "Ближайший гидропост",
    station_entity_id: station.entity_id,
    observation_date: station.observation_date,
    association: "SPATIAL_PROXIMITY_SAME_BASIN",
    applies_to_entire_river: false,
  })));
  const relations: Record<string, unknown>[] = [
    ...upstream.map((node) => ({
      relation_type: "UPSTREAM",
      source_name: nodeName(node, "Приток выше по течению"),
      target_name: resolved.feature_name || "Выбранный участок",
      source_feature_id: node.source_feature_id,
      target_source_feature_id: resolved.source_feature_id,
      evidence_type: "Топология HydroRIVERS",
    })),
    ...(downstream ? [{
      relation_type: "DOWNSTREAM",
      source_name: resolved.feature_name || "Выбранный участок",
      target_name: nodeName(downstream, "Следующий участок русла"),
      source_feature_id: resolved.source_feature_id,
      target_source_feature_id: downstream.source_feature_id,
      evidence_type: "Топология HydroRIVERS",
    }] : []),
    ...pathSummary,
    ...nearbyRelations,
  ];
  return {
    profile: {
      entity_id: referenceId,
      status: "PARTIAL",
      blockers: resolved.blockers ?? [],
      profile: {
        canonical_name: reachDisplayName(resolved),
        object_class: reachClass(hydrology),
        basin_ids: resolved.basin_ids ?? [],
        reach_context: reachContext(resolved, hydrology),
        name_evidence: nameEvidenceLabel(resolved.reference_identity?.name_evidence),
        distance_to_click_m: resolved.distance_m,
        ...hydrology,
        source_feature_id: resolved.source_feature_id,
        data_scope: "Расчётный участок сети; не оперативное измерение",
      },
    },
    observations: {
      entity_id: referenceId,
      status: observations.length ? "PARTIAL" : "NOT_FOUND",
      blockers: observations.length
        ? ["MEASUREMENTS_FROM_NEARBY_UNCONFIRMED_STATION"]
        : ["NO_CANONICAL_GAUGE_LINK_FOR_SOURCE_REACH"],
      observations,
    },
    network: {
      entity_id: referenceId,
      status: relations.length ? "PARTIAL" : "NOT_FOUND",
      blockers: relations.length ? [] : ["NO_DOWNSTREAM_SOURCE_REACH"],
      relations,
    },
  };
}

function timestamp(row: Record<string, unknown>) {
  return String(row.observed_at ?? row.observation_date ?? row.datetime ?? "");
}

function latestMeasurements(rows: Record<string, unknown>[], now: string) {
  const sorted = [...rows].sort((left, right) => Date.parse(timestamp(right)) - Date.parse(timestamp(left)));
  const seen = new Set<string>();
  const result: Record<string, unknown>[] = [];
  for (const row of sorted) {
    const key = `${row.parameter ?? "unknown"}|${row.station_entity_id ?? row.station_name ?? "entity"}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const observed = Date.parse(timestamp(row));
    const reference = Date.parse(now);
    const freshness = Number.isFinite(observed) && Number.isFinite(reference)
      ? Math.max(0, Math.floor((reference - observed) / 86_400_000)) : null;
    result.push({
      ...row,
      label: `${row.parameter ?? "Показатель"} · ${row.station_name ?? "объект"}`,
      observed_at: timestamp(row),
      freshness_days: freshness,
    });
  }
  return result;
}

function topologyRelations(rows: Record<string, unknown>[]) {
  const priority = { UPSTREAM: 0, DOWNSTREAM: 1 } as Record<string, number>;
  return rows.map((row) => {
    const relation = String(row.direction ?? row.relation_type ?? "RELATED").toUpperCase();
    const direction = relation.includes("UPSTREAM") || relation.includes("TRIBUTARY")
      ? "UPSTREAM" : relation.includes("DOWNSTREAM") || relation.includes("FLOWS_INTO")
        ? "DOWNSTREAM" : "RELATED";
    return { ...row, direction };
  }).sort((left, right) => (priority[String(left.direction)] ?? 2) - (priority[String(right.direction)] ?? 2));
}

export function buildInspectorSections(bundle: InspectorBundle): InspectorSection[] {
  const now = bundle.now ?? new Date().toISOString();
  const profile = bundle.profile.profile ?? {};
  return [
    {
      id: "overview",
      title: "Обзор",
      items: [{ entity_id: bundle.profile.entity_id, ...profile }],
      blockers: [...(bundle.profile.blockers ?? [])],
    },
    {
      id: "measurements",
      title: "Измерения",
      items: latestMeasurements(bundle.observations.observations ?? [], now),
      blockers: [...(bundle.observations.blockers ?? [])],
    },
    {
      id: "topology",
      title: "Связи и течение",
      items: topologyRelations(bundle.network.relations ?? []),
      blockers: [...(bundle.network.blockers ?? [])],
    },
    {
      id: "provenance",
      title: "Источники",
      items: [{
        profile_status: bundle.profile.status ?? "UNKNOWN",
        observation_status: bundle.observations.status ?? "UNKNOWN",
        network_status: bundle.network.status ?? "UNKNOWN",
      }],
      blockers: [],
    },
  ];
}
