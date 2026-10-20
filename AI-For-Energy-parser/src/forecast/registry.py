from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .models import ForecastModel, ForecastVariable, LeadRule


DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parents[2] / "config" / "forecast_models.json"
)

ALLOWED_UNITS = frozenset(
    {
        "%",
        "1",
        "J kg-1",
        "K",
        "Pa",
        "count m-2 s-1",
        "kg m-2",
        "kg m-2 s-1",
        "m",
        "m s-1",
    }
)
ALLOWED_LEVELS = frozenset(
    {
        "surface",
        "2_m_above_ground",
        "10_m_above_ground",
        "mean_sea_level",
        "entire_atmosphere",
        "low_cloud_layer",
        "middle_cloud_layer",
        "high_cloud_layer",
        "soil_0_10_cm",
        "soil_10_40_cm",
        "soil_40_100_cm",
        "soil_100_200_cm",
        "pressure_500_hpa",
        "pressure_700_hpa",
        "pressure_850_hpa",
    }
)
ALLOWED_KINDS = frozenset({"scalar", "vector", "categorical", "derived"})


def _required_text(payload: dict[str, Any], field: str, context: str) -> str:
    value = str(payload.get(field, "")).strip()
    if not value:
        raise ValueError(f"missing {field} for {context}")
    return value


def _load_variables(rows: list[dict[str, Any]]) -> dict[str, ForecastVariable]:
    result: dict[str, ForecastVariable] = {}
    for row in rows:
        variable_id = _required_text(row, "variable_id", "forecast variable")
        if variable_id in result:
            raise ValueError(f"duplicate forecast variable id: {variable_id}")
        units = _required_text(row, "units", variable_id)
        if units not in ALLOWED_UNITS:
            raise ValueError(f"unknown units for {variable_id}: {units}")
        levels = tuple(str(level) for level in row.get("levels", ()))
        if not levels:
            raise ValueError(f"missing levels for {variable_id}")
        unknown_levels = sorted(set(levels) - ALLOWED_LEVELS)
        if unknown_levels:
            raise ValueError(
                f"unknown level for {variable_id}: {', '.join(unknown_levels)}"
            )
        kind = _required_text(row, "kind", variable_id)
        if kind not in ALLOWED_KINDS:
            raise ValueError(f"unknown kind for {variable_id}: {kind}")
        result[variable_id] = ForecastVariable(
            variable_id=variable_id,
            label=_required_text(row, "label", variable_id),
            kind=kind,  # type: ignore[arg-type]
            units=units,
            levels=levels,
            description=str(row.get("description", "")).strip(),
            accumulation=bool(row.get("accumulation", False)),
            explicit_lightning=bool(row.get("explicit_lightning", False)),
        )
    return result


def _parse_rules(
    model_id: str, cycles: tuple[int, ...], payload: dict[str, Any]
) -> tuple[tuple[int, tuple[LeadRule, ...]], ...]:
    result: list[tuple[int, tuple[LeadRule, ...]]] = []
    for cycle in cycles:
        raw_rules = payload.get(str(cycle))
        if not isinstance(raw_rules, list) or not raw_rules:
            raise ValueError(f"missing lead rules for {model_id} cycle {cycle}")
        rules: list[LeadRule] = []
        previous_end = -1
        for raw in raw_rules:
            rule = LeadRule(
                start=int(raw["start"]),
                end=int(raw["end"]),
                step=int(raw["step"]),
            )
            if rule.start < 0 or rule.end < rule.start or rule.step <= 0:
                raise ValueError(f"invalid lead rule for {model_id} cycle {cycle}")
            if rule.start <= previous_end:
                raise ValueError(f"overlapping lead rules for {model_id} cycle {cycle}")
            previous_end = rule.end
            rules.append(rule)
        result.append((cycle, tuple(rules)))
    return tuple(result)


def load_model_registry(path: str | Path | None = None) -> dict[str, ForecastModel]:
    """Load the immutable fallback registry without performing network access."""

    registry_path = Path(path) if path is not None else DEFAULT_REGISTRY_PATH
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("unsupported forecast registry schema_version")
    variables = _load_variables(payload.get("variables", []))
    models: dict[str, ForecastModel] = {}
    for row in payload.get("models", []):
        model_id = _required_text(row, "model_id", "forecast model")
        if model_id in models:
            raise ValueError(f"duplicate forecast model id: {model_id}")
        cycles = tuple(int(cycle) for cycle in row.get("cycles_utc", ()))
        if not cycles or len(set(cycles)) != len(cycles):
            raise ValueError(f"invalid cycles for {model_id}")
        if any(cycle not in (0, 6, 12, 18) for cycle in cycles):
            raise ValueError(f"unsupported cycle for {model_id}")
        source_url = _required_text(row, "source_url", model_id)
        if urlparse(source_url).scheme != "https":
            raise ValueError(f"source_url for {model_id} must use https")
        variable_ids = tuple(str(item) for item in row.get("variables", ()))
        unknown_variables = sorted(set(variable_ids) - set(variables))
        if unknown_variables:
            raise ValueError(
                f"unknown variables for {model_id}: {', '.join(unknown_variables)}"
            )
        if len(variable_ids) != len(set(variable_ids)):
            raise ValueError(f"duplicate forecast variable id in {model_id}")
        models[model_id] = ForecastModel(
            model_id=model_id,
            label=_required_text(row, "label", model_id),
            provider=_required_text(row, "provider", model_id),
            source_url=source_url,
            cycles_utc=cycles,
            spatial_resolution_degrees=float(row["spatial_resolution_degrees"]),
            lead_rules=_parse_rules(model_id, cycles, row.get("lead_rules", {})),
            variables=tuple(variables[item] for item in variable_ids),
            licence=str(row.get("licence", "")).strip()
            or "Refer to the official provider distribution terms",
        )
    return models


def expected_lead_hours(model_id: str, cycle_hour: int) -> tuple[int, ...]:
    """Return fallback leads; a discovered provider manifest always supersedes this."""

    registry = load_model_registry()
    try:
        model = registry[model_id]
    except KeyError as exc:
        raise KeyError(f"unknown forecast model: {model_id}") from exc
    values = tuple(
        value
        for rule in model.rules_for_cycle(cycle_hour)
        for value in rule.values()
    )
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate lead hour in registry for {model_id}")
    return values
