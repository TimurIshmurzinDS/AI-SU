"""Entity-centric EO read model joining catalog, DWH identity and GIS layers."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text

from backend.analytics.service import engine
from backend.gis.spatial_representations import (
    preferred_analysis_zone,
    preferred_physical_geometry,
)

from .artifacts import list_artifacts
from .catalog import EOCatalog, catalog

ENTITY_ID = re.compile(r"ent_[A-Za-z0-9_-]+\Z")
ENTITY_PREFIX = "https://aiforenergy.kz/id/entity/"


def _entity_identity(entity_id: str) -> dict[str, Any] | None:
    database = engine()
    try:
        with database.connect() as connection:
            row = connection.execute(text("""
                SELECT entity_id, canonical_name, entity_type, status
                FROM dim_entity WHERE entity_id=:entity_id
            """), {"entity_id": entity_id}).mappings().first()
        return dict(row) if row else None
    finally:
        database.dispose()


def entity_bundle(entity_id: str, *, runtime_catalog: EOCatalog = catalog) -> dict[str, Any]:
    if not ENTITY_ID.fullmatch(entity_id):
        raise ValueError("INVALID_CANONICAL_ENTITY_ID")
    iri = ENTITY_PREFIX + entity_id
    identity = _entity_identity(entity_id)
    if identity is None:
        raise LookupError("CANONICAL_ENTITY_NOT_FOUND")

    observations, total = runtime_catalog.observations(entity_id=iri, limit=500)
    all_runs = [item for item in runtime_catalog.list("runs", limit=500)
                if item.get("canonical_entity_id") == iri]
    scene_ids = sorted({str(item.get("scene_id")) for item in all_runs if item.get("scene_id")})
    scenes = [runtime_catalog.get("scenes", item) for item in scene_ids]
    scenes = [item for item in scenes if item is not None]
    artifact_history = [item for item in list_artifacts() if item.get("canonical_entity") == iri]
    artifacts = [
        item for item in artifact_history
        if item.get("quality_status") == "USABLE"
        and item.get("scientific_validation_status") != "INVALIDATED_PROCESSING_PROFILE"
    ]
    analysis_zone = preferred_analysis_zone(iri)
    physical = preferred_physical_geometry(iri)

    blockers: list[str] = []
    if not analysis_zone and not (physical and physical.get("geometry_type") in {"Polygon", "MultiPolygon"}):
        blockers.append("MISSING_VALIDATED_EO_AOI")
    if not scenes:
        blockers.append("NO_REGISTERED_EO_SCENE")
    if not observations:
        blockers.append("NO_CURRENT_EO_OBSERVATIONS")
    if any((run.get("publication") or {}).get("state") == "PARTIAL" for run in all_runs):
        blockers.append("CROSS_STORE_PUBLICATION_PARTIAL")

    latest = max(observations, key=lambda item: str(item.get("acquisition_datetime") or ""), default=None)
    return {
        "canonical_entity_id": entity_id,
        "canonical_entity_iri": iri,
        "entity": identity,
        "coverage": {
            "scene_count": len(scenes),
            "processing_run_count": len(all_runs),
            "observation_count": total,
            "artifact_count": len(artifacts),
            "artifact_history_count": len(artifact_history),
            "latest_acquisition_datetime": latest.get("acquisition_datetime") if latest else None,
            "metrics": sorted({str(item.get("metric")) for item in observations if item.get("metric")}),
        },
        "aoi": {
            "analysis_zone": _spatial_summary(analysis_zone),
            "physical_geometry": _spatial_summary(physical),
        },
        "scenes": [_scene_summary(item) for item in scenes],
        "runs": all_runs,
        "observations": observations,
        "artifacts": artifacts,
        "map_layers": [{
            "artifact_id": item["artifact_id"],
            "href": f"/api/eo/artifacts/{item['artifact_id']}",
            "layer_role": "DERIVED_WATER_EXTENT",
            "canonical_entity_id": entity_id,
            "acquisition_datetime": (item.get("scientific_details") or {}).get("acquisition_datetime"),
        } for item in artifacts],
        "blockers": sorted(set(blockers)),
    }


def _spatial_summary(item: dict[str, Any] | None) -> dict[str, Any] | None:
    if not item:
        return None
    return {key: item.get(key) for key in (
        "spatial_id", "geometry_role", "geometry_type", "validation_status",
        "source_asset_id", "source_checksum", "interpretation",
    )}


def _scene_summary(scene: dict[str, Any]) -> dict[str, Any]:
    return {key: scene.get(key) for key in (
        "scene_id", "provider", "collection", "acquisition_datetime", "cloud_cover",
        "source_url", "source_asset_id", "metadata",
    )} | {"asset_keys": sorted((scene.get("assets") or {}).keys())}
