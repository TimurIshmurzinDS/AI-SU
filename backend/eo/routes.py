from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.auth.dependencies import get_current_user, require_platform_admin
from backend.auth.models import User
from .artifacts import list_artifacts, list_comparisons, read_artifact
from .models import ActionType
from .service import configured_provider, execute_water_extent, plan_for_entity, preview_execution
from .provider_status import status_with_probe
from .geometry_registry import load_validated_geometry
from backend.gis.spatial_representations import preferred_physical_geometry

router = APIRouter(prefix="/api/eo", tags=["earth-observation"],
                   dependencies=[Depends(get_current_user)])


class EORequest(BaseModel):
    entity_iri: str
    action: ActionType = ActionType.SHOW_WATER_MASK
    periods: list[date] = Field(default_factory=list, max_length=2)
    threshold: float = Field(default=0.0, ge=-1, le=1)
    preview_id: str | None = None


@router.get("/status")
def status():
    return {"provider": status_with_probe(configured_provider().healthcheck()),
            "dynamic_qgis_publication": False,
            "runtime_layer_transport": "authenticated GeoJSON / Leaflet"}


@router.get("/geometry")
def physical_geometry(entity_iri: str = Query(...)):
    try:
        representation = preferred_physical_geometry(entity_iri)
        if representation is not None:
            return representation
        aoi = load_validated_geometry(entity_iri)
    except ValueError as exc:
        if str(exc) == "MULTIPLE_APPROVED_GEOMETRIES_REQUIRE_VERSION_SELECTION":
            raise HTTPException(409, "AMBIGUOUS_GEOMETRY") from None
        if str(exc) in {"SOURCE_ASSET_CHECKSUM_MISMATCH", "SPATIAL_GEOMETRY_CHECKSUM_MISMATCH",
                        "SPATIAL_SOURCE_VERSION_MISMATCH", "GEOMETRY_CHECKSUM_MISMATCH",
                        "GEOMETRY_SOURCE_CHECKSUM_MISMATCH"}:
            raise HTTPException(422, "GEOMETRY_PROVENANCE_INVALID") from None
        raise HTTPException(400, "INVALID_CANONICAL_ENTITY") from None
    if aoi is None:
        raise HTTPException(404, "MISSING_GEOMETRY")
    return {"spatial_id": aoi.geometry_id, "canonical_entity_iri": entity_iri,
            "geometry_role": "PHYSICAL_GEOMETRY", "geometry_type": aoi.geometry["type"],
            "geometry": aoi.geometry, "crs": "EPSG:4326", "validation_status": "VALIDATED",
            "provenance": aoi.provenance}


@router.post("/plan")
def plan(request: EORequest):
    try:
        return plan_for_entity(request.entity_iri, request.action,
                               tuple(str(p) for p in request.periods))
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/execute")
def execute(
    request: EORequest,
    current_user: User = Depends(require_platform_admin),
):
    try:
        return execute_water_extent(request.entity_iri, request.action,
                                    tuple(str(p) for p in request.periods),
                                    threshold=request.threshold, preview_id=request.preview_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/preview")
def preview(
    request: EORequest,
    current_user: User = Depends(require_platform_admin),
):
    try:
        return preview_execution(request.entity_iri, request.action,
                                 tuple(str(p) for p in request.periods), threshold=request.threshold)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/artifacts")
def artifacts():
    return {"artifacts": list_artifacts()}


@router.get("/comparisons")
def comparisons():
    return {"comparisons": list_comparisons()}


@router.get("/artifacts/{artifact_id}")
def artifact(artifact_id: str):
    try:
        return read_artifact(artifact_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(404, "Artifact not found") from exc
