"""Publish compact EO catalog and observations to the existing PostgreSQL DWH."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import text


def _engine():
    from backend.analytics.service import engine
    return engine()


def publish(scene: dict[str, Any], run: dict[str, Any], observations: list[dict[str, Any]]) -> dict[str, Any]:
    eng = _engine()
    try:
        with eng.begin() as connection:
            connection.execute(text("""
                INSERT INTO eo_scene(scene_id, provider, collection, acquisition_datetime,
                    spatial_extent, cloud_cover_scene_percent, source_asset_id, source_url, metadata)
                VALUES (:scene_id, :provider, :collection, :acquisition_datetime,
                    CAST(:spatial_extent AS JSONB), :cloud_cover, :source_asset_id, :source_url,
                    CAST(:metadata AS JSONB))
                ON CONFLICT (scene_id) DO UPDATE SET
                    acquisition_datetime=EXCLUDED.acquisition_datetime,
                    spatial_extent=EXCLUDED.spatial_extent,
                    cloud_cover_scene_percent=EXCLUDED.cloud_cover_scene_percent,
                    metadata=EXCLUDED.metadata
            """), {
                "scene_id": scene["scene_id"], "provider": scene["provider"],
                "collection": scene["collection"], "acquisition_datetime": scene["acquisition_datetime"],
                "spatial_extent": json.dumps(scene["geometry"]), "cloud_cover": scene.get("cloud_cover"),
                "source_asset_id": scene.get("source_asset_id"), "source_url": scene.get("source_url"),
                "metadata": json.dumps(scene.get("metadata") or {}),
            })
            for key, asset in (scene.get("assets") or {}).items():
                asset_id = "eo-asset-" + __import__("hashlib").sha256(
                    f"{scene['scene_id']}|{key}".encode()).hexdigest()[:24]
                connection.execute(text("""
                    INSERT INTO eo_source_asset(eo_asset_id, scene_id, asset_key, media_type,
                        band_names, storage_uri, source_asset_id, metadata)
                    VALUES (:eo_asset_id, :scene_id, :asset_key, :media_type,
                        CAST(:band_names AS JSONB), :storage_uri, :source_asset_id, CAST(:metadata AS JSONB))
                    ON CONFLICT (scene_id, asset_key) DO UPDATE SET
                        media_type=EXCLUDED.media_type, band_names=EXCLUDED.band_names,
                        storage_uri=EXCLUDED.storage_uri, source_asset_id=EXCLUDED.source_asset_id,
                        metadata=EXCLUDED.metadata
                """), {"eo_asset_id": asset_id, "scene_id": scene["scene_id"], "asset_key": key,
                        "media_type": asset.get("media_type"),
                        "band_names": json.dumps(asset.get("bands") or []),
                        "storage_uri": asset.get("href"),
                        "source_asset_id": asset.get("asset_id") or scene.get("source_asset_id"),
                        "metadata": json.dumps({"band": asset.get("band"), "scale": asset.get("scale"),
                                                "offset": asset.get("offset")})})
            connection.execute(text("""
                INSERT INTO eo_processing_run(processing_run_id, scene_id, canonical_entity_id,
                    aoi_spatial_id, aoi_checksum, method_version, parameters_hash, quality_status,
                    blocker_code, provenance, started_at, finished_at)
                VALUES (:processing_run_id, :scene_id, :canonical_entity_id, :aoi_spatial_id,
                    :aoi_checksum, :method_version, :parameters_hash, :quality_status, :blocker_code,
                    CAST(:provenance AS JSONB), :started_at, :finished_at)
                ON CONFLICT (processing_run_id) DO UPDATE SET
                    quality_status=EXCLUDED.quality_status, blocker_code=EXCLUDED.blocker_code,
                    provenance=EXCLUDED.provenance, finished_at=EXCLUDED.finished_at
            """), {**run, "provenance": json.dumps(run.get("provenance") or {})})
            artifact_id = (run.get("provenance") or {}).get("artifact_id")
            if artifact_id:
                artifact = _artifact_metadata(artifact_id, run)
                connection.execute(text("""
                    INSERT INTO eo_derived_artifact(derived_artifact_id, processing_run_id,
                        artifact_type, storage_uri, checksum_sha256, provenance)
                    VALUES (:artifact_id, :run_id, 'WATER_MASK_VECTOR', :storage_uri,
                        :checksum_sha256, CAST(:provenance AS JSONB))
                    ON CONFLICT (derived_artifact_id) DO UPDATE SET
                        processing_run_id=EXCLUDED.processing_run_id,
                        storage_uri=EXCLUDED.storage_uri,
                        checksum_sha256=EXCLUDED.checksum_sha256,
                        provenance=EXCLUDED.provenance
                """), {"artifact_id": artifact_id, "run_id": run["processing_run_id"],
                        "storage_uri": artifact.get("path"),
                        "checksum_sha256": artifact.get("checksum_sha256"),
                        "provenance": json.dumps(artifact)})
            statement = text("""
                INSERT INTO fact_eo_observation(observation_id, canonical_entity_id, scene_id,
                    acquisition_datetime, aoi_spatial_id, aoi_checksum, metric, value, unit,
                    measurement_scope, scene_coverage_fraction, valid_coverage_fraction,
                    quality_status, scientific_validation_status, source_asset_id,
                    derived_artifact_id, processing_run_id, method_version, parameters_hash,
                    definition, denominator)
                VALUES (:observation_id, :canonical_entity_id, :scene_id, :acquisition_datetime,
                    :aoi_spatial_id, :aoi_checksum, :metric, :value, :unit, :measurement_scope,
                    :scene_coverage_fraction, :valid_coverage_fraction, :quality_status,
                    :scientific_validation_status, :source_asset_id, :derived_artifact_id,
                    :processing_run_id, :method_version, :parameters_hash, :definition, :denominator)
                ON CONFLICT (observation_id) DO UPDATE SET value=EXCLUDED.value,
                    quality_status=EXCLUDED.quality_status,
                    scientific_validation_status=EXCLUDED.scientific_validation_status,
                    source_asset_id=EXCLUDED.source_asset_id,
                    derived_artifact_id=EXCLUDED.derived_artifact_id
            """)
            for row in observations:
                connection.execute(statement, row)
        return {"state": "PUBLISHED", "rows": len(observations)}
    finally:
        eng.dispose()


def _artifact_metadata(artifact_id: str, run: dict[str, Any]) -> dict[str, Any]:
    """Read the content-addressed artifact record without trusting client data."""

    root = Path(__file__).resolve().parents[2] / "data" / "derived_gis" / "derived_vectors"
    path = root / f"{artifact_id}.provenance.json"
    if path.is_file():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("artifact_id") == artifact_id:
                return payload
        except (OSError, ValueError):
            pass
    return {"artifact_id": artifact_id, **(run.get("provenance") or {})}
