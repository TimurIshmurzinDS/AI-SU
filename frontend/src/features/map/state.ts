import type {
  ForecastCapabilities,
  ForecastRunCapability,
  LayerDefinition,
  MapWorkbenchAction,
  MapWorkbenchState,
} from "./types";


function boundedOpacity(value: number) {
  return Math.max(0, Math.min(1, Number.isFinite(value) ? value : 1));
}

function defaultForecastModel(capabilities: ForecastCapabilities | null) {
  const models = capabilities?.models ?? [];
  return (
    models.find((model) => model.model_id === "ai_su_fusion_v4" && model.runs.length > 0)
    ?? models.find((model) => model.runs.length > 0)
    ?? models[0]
    ?? null
  );
}

function firstForecastSelection(capabilities: ForecastCapabilities | null) {
  const model = defaultForecastModel(capabilities);
  const run = model?.runs[0] ?? null;
  const selectedVariableId = run?.variables[0] ?? null;
  return {
    selectedModelId: model?.model_id ?? null,
    selectedRunId: run?.run_id ?? null,
    selectedVariableId,
    requestedTime: validTimesForVariable(run, selectedVariableId)[0] ?? null,
  };
}

export function createMapWorkbenchState(
  catalogue: LayerDefinition[] = [],
  capabilities: ForecastCapabilities | null = null,
): MapWorkbenchState {
  return {
    catalogue,
    layers: Object.fromEntries(catalogue.map((layer) => [layer.id, {
      enabled: Boolean(layer.available && layer.defaultEnabled),
      desiredEnabled: Boolean(layer.defaultEnabled),
      opacity: boundedOpacity(layer.defaultOpacity ?? 1),
    }])),
    capabilities,
    forecast: firstForecastSelection(capabilities),
    selection: null,
    reducedMotion: false,
    timelinePlaying: false,
  };
}

export function selectedRun(state: MapWorkbenchState): ForecastRunCapability | null {
  const model = state.capabilities?.models.find(
    (candidate) => candidate.model_id === state.forecast.selectedModelId,
  );
  return model?.runs.find((run) => run.run_id === state.forecast.selectedRunId) ?? null;
}

function validTimesForVariable(
  run: ForecastRunCapability | null | undefined,
  variableId: string | null,
): string[] {
  if (!run) return [];
  if (variableId && run.variable_valid_times?.[variableId]?.length) {
    return [...run.variable_valid_times[variableId]];
  }
  return [...run.valid_times];
}

export function availableValidTimes(state: MapWorkbenchState): string[] {
  return validTimesForVariable(selectedRun(state), state.forecast.selectedVariableId);
}

function nearestTime(validTimes: string[], requested: string | null) {
  if (!validTimes.length) return null;
  const target = Date.parse(requested ?? validTimes[0]);
  if (!Number.isFinite(target)) return validTimes[0];
  return [...validTimes].sort((left, right) => {
    const distance = Math.abs(Date.parse(left) - target) - Math.abs(Date.parse(right) - target);
    return distance || Date.parse(left) - Date.parse(right);
  })[0];
}

export function effectiveSelectionTime(state: MapWorkbenchState) {
  return nearestTime(availableValidTimes(state), state.forecast.requestedTime);
}

export function activeRenderableLayers(state: MapWorkbenchState) {
  return state.catalogue.filter(
    (layer) => layer.available && Boolean(state.layers[layer.id]?.enabled),
  );
}

function selectModel(state: MapWorkbenchState, modelId: string): MapWorkbenchState {
  const model = state.capabilities?.models.find((candidate) => candidate.model_id === modelId);
  if (!model) return state;
  const run = model.runs.find(
    (candidate) => candidate.run_id === state.forecast.selectedRunId,
  ) ?? model.runs[0] ?? null;
  const selectedVariableId = run
    ? (run.variables.includes(state.forecast.selectedVariableId ?? "")
      ? state.forecast.selectedVariableId
      : run.variables[0] ?? state.forecast.selectedVariableId)
    : state.forecast.selectedVariableId;
  const requestedTime = nearestTime(
    validTimesForVariable(run, selectedVariableId), state.forecast.requestedTime,
  );
  return {
    ...state,
    timelinePlaying: false,
    forecast: {
      selectedModelId: model.model_id,
      selectedRunId: run?.run_id ?? null,
      selectedVariableId,
      requestedTime,
    },
  };
}

export function mapWorkbenchReducer(
  state: MapWorkbenchState,
  action: MapWorkbenchAction,
): MapWorkbenchState {
  if (action.type === "CATALOGUE_REFRESH") {
    const layers = Object.fromEntries(action.layers.map((layer) => {
      const previous = state.layers[layer.id];
      const desiredEnabled = previous?.desiredEnabled ?? Boolean(layer.defaultEnabled);
      return [layer.id, {
        desiredEnabled,
        enabled: layer.available && desiredEnabled,
        opacity: boundedOpacity(previous?.opacity ?? layer.defaultOpacity ?? 1),
      }];
    }));
    return { ...state, catalogue: action.layers, layers };
  }
  if (action.type === "CAPABILITIES_REFRESH") {
    const next = { ...state, capabilities: action.capabilities };
    const sameModel = action.capabilities.models.some(
      (model) => model.model_id === state.forecast.selectedModelId,
    );
    return selectModel(
      next,
      sameModel ? state.forecast.selectedModelId as string : defaultForecastModel(action.capabilities)?.model_id ?? "",
    );
  }
  if (action.type === "TOGGLE_LAYER") {
    const definition = state.catalogue.find((layer) => layer.id === action.layerId);
    if (!definition) return state;
    const layers = { ...state.layers };
    if (action.enabled && definition.exclusiveGroup) {
      for (const layer of state.catalogue) {
        if (layer.id !== action.layerId && layer.exclusiveGroup === definition.exclusiveGroup) {
          layers[layer.id] = { ...layers[layer.id], enabled: false, desiredEnabled: false };
        }
      }
    }
    layers[action.layerId] = {
      ...layers[action.layerId],
      desiredEnabled: action.enabled,
      enabled: Boolean(action.enabled && definition.available),
    };
    return { ...state, layers };
  }
  if (action.type === "SET_OPACITY") {
    const current = state.layers[action.layerId];
    if (!current) return state;
    return { ...state, layers: { ...state.layers, [action.layerId]: {
      ...current, opacity: boundedOpacity(action.opacity),
    } } };
  }
  if (action.type === "SET_MODEL") return selectModel(state, action.modelId);
  if (action.type === "SET_RUN") {
    const model = state.capabilities?.models.find(
      (candidate) => candidate.model_id === state.forecast.selectedModelId,
    );
    const run = model?.runs.find((candidate) => candidate.run_id === action.runId);
    if (!run) return state;
    const selectedVariableId = run.variables.includes(state.forecast.selectedVariableId ?? "")
      ? state.forecast.selectedVariableId : run.variables[0] ?? null;
    return { ...state, timelinePlaying: false, forecast: {
      ...state.forecast,
      selectedRunId: run.run_id,
      selectedVariableId,
      requestedTime: nearestTime(
        validTimesForVariable(run, selectedVariableId), state.forecast.requestedTime,
      ),
    } };
  }
  if (action.type === "SET_VARIABLE") {
    const run = selectedRun(state);
    return { ...state, forecast: {
      ...state.forecast,
      selectedVariableId: action.variableId,
      requestedTime: nearestTime(
        validTimesForVariable(run, action.variableId), state.forecast.requestedTime,
      ),
    } };
  }
  if (action.type === "SET_TIME") {
    return { ...state, forecast: {
      ...state.forecast,
      requestedTime: nearestTime(availableValidTimes(state), action.validTime),
    } };
  }
  if (action.type === "SET_SELECTION") return { ...state, selection: action.selection };
  if (action.type === "SET_REDUCED_MOTION") {
    return { ...state, reducedMotion: action.reduced, timelinePlaying: action.reduced ? false : state.timelinePlaying };
  }
  if (action.type === "SET_PLAYING") {
    return { ...state, timelinePlaying: state.reducedMotion ? false : action.playing };
  }
  return state;
}
