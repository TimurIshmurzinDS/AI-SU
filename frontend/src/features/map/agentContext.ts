export const WATER_AGENT_CONTEXT_KEY = "ai-su:water-context:v1";

const SAFE_ID = /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$/;
const BASINS = new Set([
  "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM", "NURA_SARYSU",
  "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
]);

export interface WaterAgentContext {
  version: 1;
  selection: {
    kind: "river" | "reach" | "hpp" | "reservoir" | "station" | "lake" | "other";
    id: string;
    canonical_entity_id?: string;
    reference_feature_id?: string;
    label?: string;
  };
  basin_id?: string;
  region_id?: string;
  forecast?: {
    model_id: string;
    run_id: string;
    variable_id: string;
    valid_time: string;
  };
  satellite_product_id?: string;
  active_layer_ids: string[];
}

interface AgentContextInput {
  selection: Record<string, unknown> | null;
  basinId?: string | null;
  regionId?: string | null;
  forecast?: { modelId?: string | null; runId?: string | null; variableId?: string | null; validTime?: string | null } | null;
  satelliteProductId?: string | null;
  activeLayerIds: string[];
  [key: string]: unknown;
}

function safeId(value: unknown) {
  const normalized = String(value ?? "").trim();
  return SAFE_ID.test(normalized) ? normalized : undefined;
}

export function buildWaterAgentContext(input: AgentContextInput): WaterAgentContext | null {
  if (!input.selection) return null;
  const id = safeId(input.selection.id);
  const rawKind = String(input.selection.kind ?? "other");
  const kind = (["river", "reach", "hpp", "reservoir", "station", "lake", "other"] as const)
    .includes(rawKind as never) ? rawKind as WaterAgentContext["selection"]["kind"] : "other";
  if (!id) return null;

  const canonical = safeId(input.selection.canonicalEntityId);
  const reference = safeId(input.selection.referenceFeatureId);
  const label = String(input.selection.label ?? "").trim().slice(0, 300) || undefined;
  const basin = safeId(input.basinId);
  const region = safeId(input.regionId);
  const satellite = safeId(input.satelliteProductId);
  const forecast = input.forecast;
  const modelId = safeId(forecast?.modelId);
  const runId = safeId(forecast?.runId);
  const variableId = safeId(forecast?.variableId);
  const validTime = forecast?.validTime && Number.isFinite(Date.parse(forecast.validTime))
    ? forecast.validTime.trim() : undefined;

  return {
    version: 1,
    selection: {
      kind, id,
      ...(canonical ? { canonical_entity_id: canonical } : {}),
      ...(reference ? { reference_feature_id: reference } : {}),
      ...(label ? { label } : {}),
    },
    ...(basin && BASINS.has(basin) ? { basin_id: basin } : {}),
    ...(region ? { region_id: region } : {}),
    ...(modelId && runId && variableId && validTime ? {
      forecast: { model_id: modelId, run_id: runId, variable_id: variableId, valid_time: validTime },
    } : {}),
    ...(satellite ? { satellite_product_id: satellite } : {}),
    active_layer_ids: [...new Set(input.activeLayerIds.map(safeId).filter((value): value is string => Boolean(value)))].slice(0, 32),
  };
}

export function suggestedWaterQuestion(context: WaterAgentContext) {
  const name = context.selection.label ?? context.selection.id;
  if (context.selection.kind === "hpp") return `Покажи водный путь, связанные посты и актуальные ограничения для ${name}.`;
  if (context.selection.kind === "reservoir") return `Сопоставь наблюдения, спутниковую площадь воды и прогноз для ${name}.`;
  if (!context.selection.canonical_entity_id) return `Что подтверждено об участке ${name} и какие связи пока нельзя установить?`;
  return `Покажи последние наблюдения, течение, связанные ГЭС и прогноз для ${name}.`;
}

export function saveWaterAgentContext(context: WaterAgentContext) {
  sessionStorage.setItem(WATER_AGENT_CONTEXT_KEY, JSON.stringify(context));
}

export function takeWaterAgentContext(): WaterAgentContext | null {
  const raw = sessionStorage.getItem(WATER_AGENT_CONTEXT_KEY);
  if (!raw) return null;
  sessionStorage.removeItem(WATER_AGENT_CONTEXT_KEY);
  try {
    const parsed = JSON.parse(raw) as WaterAgentContext;
    return parsed?.version === 1 && safeId(parsed.selection?.id) ? parsed : null;
  } catch {
    return null;
  }
}
