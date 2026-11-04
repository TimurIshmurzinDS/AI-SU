"""Idempotent metadata catalogue for weather-model runs and artifacts."""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.forecast.models import ForecastArtifact, ForecastRunManifest
from src.forecast.registry import load_model_registry


_RUN_STATES = frozenset({"discovered", "partial", "complete", "failed", "retired"})
_DEFAULT_STORE = Path(__file__).resolve().parents[2] / "storage" / "forecast"


def _json_value(value: Any) -> Any:
    """Convert immutable domain metadata without confusing extents with mappings."""
    if isinstance(value, tuple):
        is_key_value_metadata = all(
            isinstance(item, tuple)
            and len(item) == 2
            and isinstance(item[0], str)
            for item in value
        )
        if is_key_value_metadata:
            return {str(key): _json_value(item) for key, item in value}
        return [_json_value(item) for item in value]
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return value


def _json(value: Any) -> str:
    return json.dumps(
        _json_value(value), ensure_ascii=False, separators=(",", ":"), default=str
    )


def _store_root(config: object | None) -> Path:
    configured = getattr(config, "forecast_store_root", None)
    return Path(configured or os.getenv("FORECAST_STORE_ROOT", _DEFAULT_STORE)).resolve()


def _validate_manifest(manifest: ForecastRunManifest) -> None:
    if manifest.status not in _RUN_STATES:
        raise ValueError(f"unknown forecast run status: {manifest.status}")
    if not manifest.lead_hours:
        raise ValueError("forecast manifest has no lead hours")
    if any(left >= right for left, right in zip(manifest.lead_hours, manifest.lead_hours[1:])):
        raise ValueError("forecast lead hours must be strictly increasing")
    if any(lead < 0 for lead in manifest.lead_hours):
        raise ValueError("forecast lead hours cannot be negative")
    if len(manifest.variable_ids) != len(set(manifest.variable_ids)):
        raise ValueError("forecast variable IDs must be unique")


def upsert_forecast_manifest(
    manifest: ForecastRunManifest,
    config: DWHConfig | None = None,
) -> dict[str, int]:
    """Publish a discovered manifest exactly as supplied by the provider adapter."""

    _validate_manifest(manifest)
    registry = load_model_registry()
    try:
        model = registry[manifest.model_id]
    except KeyError as exc:
        raise ValueError(f"unregistered forecast model: {manifest.model_id}") from exc
    available_variables = {item.variable_id: item for item in model.variables}
    unknown = sorted(set(manifest.variable_ids) - set(available_variables))
    if unknown:
        raise ValueError(f"unregistered variables for {manifest.model_id}: {', '.join(unknown)}")

    available_from = manifest.available_from or (
        manifest.run_time + timedelta(hours=manifest.lead_hours[0])
    )
    available_to = manifest.available_to or (
        manifest.run_time + timedelta(hours=manifest.lead_hours[-1])
    )
    db_config = config or DWHConfig.from_env()
    with connect(db_config) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO dim_forecast_model (
                        model_id, label, provider, source_url, cycles_utc,
                        spatial_resolution_degrees, licence
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (model_id) DO UPDATE SET
                        label = EXCLUDED.label,
                        provider = EXCLUDED.provider,
                        source_url = EXCLUDED.source_url,
                        cycles_utc = EXCLUDED.cycles_utc,
                        spatial_resolution_degrees = EXCLUDED.spatial_resolution_degrees,
                        licence = EXCLUDED.licence,
                        updated_at = NOW()
                    """,
                    (
                        model.model_id, model.label, model.provider, model.source_url,
                        list(model.cycles_utc), model.spatial_resolution_degrees, model.licence,
                    ),
                )
                for variable_id in manifest.variable_ids:
                    variable = available_variables[variable_id]
                    cur.execute(
                        """
                        INSERT INTO dim_forecast_variable (
                            model_id, variable_id, label, kind, canonical_units,
                            levels, accumulation, explicit_lightning, description
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (model_id, variable_id) DO UPDATE SET
                            label = EXCLUDED.label,
                            kind = EXCLUDED.kind,
                            canonical_units = EXCLUDED.canonical_units,
                            levels = EXCLUDED.levels,
                            accumulation = EXCLUDED.accumulation,
                            explicit_lightning = EXCLUDED.explicit_lightning,
                            description = EXCLUDED.description,
                            updated_at = NOW()
                        """,
                        (
                            model.model_id, variable.variable_id, variable.label,
                            variable.kind, variable.units, list(variable.levels),
                            variable.accumulation, variable.explicit_lightning,
                            variable.description,
                        ),
                    )
                cur.execute(
                    """
                    INSERT INTO fact_forecast_run (
                        run_id, model_id, run_time, discovered_at, status,
                        available_from, available_to, lead_hours, variable_ids,
                        gaps, source_url, metadata
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    ON CONFLICT (run_id) DO UPDATE SET
                        discovered_at = EXCLUDED.discovered_at,
                        status = EXCLUDED.status,
                        available_from = EXCLUDED.available_from,
                        available_to = EXCLUDED.available_to,
                        lead_hours = EXCLUDED.lead_hours,
                        variable_ids = EXCLUDED.variable_ids,
                        gaps = EXCLUDED.gaps,
                        source_url = EXCLUDED.source_url,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                    """,
                    (
                        manifest.run_id, manifest.model_id, manifest.run_time,
                        manifest.discovered_at, manifest.status, available_from,
                        available_to, list(manifest.lead_hours), list(manifest.variable_ids),
                        list(manifest.gaps), manifest.source_url, _json(manifest.metadata),
                    ),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return {
        "models": 1,
        "variables": len(manifest.variable_ids),
        "runs": 1,
        "lead_hours": len(manifest.lead_hours),
    }


def publish_forecast_artifact(
    asset: ForecastArtifact,
    config: DWHConfig | None = None,
) -> str:
    """Register an immutable derived artifact after enforcing its storage boundary."""

    root = _store_root(config)
    candidate = Path(asset.uri)
    resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
    try:
        relative_uri = resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError("forecast artifact must resolve beneath the forecast store") from exc
    if not resolved.is_file():
        raise ValueError(f"forecast artifact does not exist: {relative_uri}")
    if len(asset.sha256) != 64:
        raise ValueError("forecast artifact requires a SHA-256 checksum")

    db_config = config or DWHConfig.from_env()
    with connect(db_config) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO fact_forecast_artifact (
                        artifact_id, asset_id, run_id, model_id, variable_id,
                        level, valid_time, artifact_uri, sha256, artifact_format,
                        processing_profile, canonical_units, source_units,
                        source_url, extent, statistics, metadata
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb
                    )
                    ON CONFLICT (artifact_id) DO UPDATE SET
                        artifact_uri = EXCLUDED.artifact_uri,
                        sha256 = EXCLUDED.sha256,
                        source_url = EXCLUDED.source_url,
                        source_units = EXCLUDED.source_units,
                        extent = EXCLUDED.extent,
                        statistics = EXCLUDED.statistics,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                    """,
                    (
                        asset.artifact_id, asset.asset_id, asset.run_id, asset.model_id,
                        asset.variable_id, asset.level, asset.valid_time, relative_uri,
                        asset.sha256, asset.format, asset.processing_profile, asset.units,
                        asset.source_units, asset.source_url, _json(asset.extent),
                        _json(asset.statistics), _json(asset.metadata),
                    ),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return asset.artifact_id
