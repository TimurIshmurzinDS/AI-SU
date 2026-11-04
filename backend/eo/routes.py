from __future__ import annotations

from datetime import date

import csv
import io
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.auth.dependencies import get_current_user, require_platform_admin
from backend.auth.models import User
from backend.ingestion.jobs.schemas import IngestionJobCreate, IngestionMode, IngestionJobStatus
from backend.ingestion.routes import jobs
from .artifacts import list_artifacts, list_comparisons, read_artifact
from .models import ActionType
from .service import configured_provider, execute_water_extent, plan_for_entity, preview_execution
from .provider_status import status_with_probe
from .geometry_registry import load_validated_geometry
from backend.gis.spatial_representations import preferred_physical_geometry
from .catalog import catalog
from .entity_bundle import entity_bundle
from .products import active_fire_observations, satellite_product, satellite_product_catalog
from .comparison_service import compare_satellite_product
from .imports import (
    MAX_FILE_BYTES, build_local_preview, create_source_manifest,
    discover_copernicus, process_import, public_preview,
)

router = APIRouter(prefix="/api/eo", tags=["earth-observation"],
                   dependencies=[Depends(get_current_user)])


class EORequest(BaseModel):
    entity_iri: str
    action: ActionType = ActionType.SHOW_WATER_MASK
    periods: list[date] = Field(default_factory=list, max_length=2)
    threshold: float = Field(default=0.0, ge=-1, le=1)
    preview_id: str | None = None


class EOImportJobRequest(BaseModel):
    preview_id: str | None = None
    scene_id: str | None = None
    entity_iri: str
    acquisition_datetime: str | None = None
    collection: str | None = None
    processing_baseline: str | None = None
    threshold: float = Field(default=0.0, ge=-1, le=1)
    band_mapping: dict = Field(default_factory=dict)


class EODiscoveryRequest(BaseModel):
    entity_iri: str
    start: date
    end: date
    limit: int = Field(default=2, ge=1, le=2)


def _run_import_job(job_id: str) -> None:
    job = jobs.get(job_id)
    if job is None:
        return
    jobs.update_status(job_id, IngestionJobStatus.PROCESSING)
    try:
        from backend.data_snapshot import collect_counts, publish_snapshot, read_snapshot
        before = (read_snapshot().get("stores") or collect_counts(include_map=False))
        result = process_import(
            preview_id=job.metadata.get("preview_id"), scene_id=job.metadata.get("scene_id"),
            config=job.metadata["config"],
            progress=lambda stage, percent, details=None: jobs.progress(
                job_id, stage=stage, percent=percent, details=details),
        )
        try:
            publish_snapshot(job_id, before, collect_counts(include_map=False))
        except Exception:
            result.setdefault("warnings", []).append("APPLICATION_SNAPSHOT_REFRESH_FAILED")
        jobs.complete(job_id, result)
    except Exception as exc:
        jobs.fail(job_id, str(exc))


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


def _product_bbox(value: str | None):
    if value is None:
        return None
    try:
        result = tuple(float(item.strip()) for item in value.split(","))
    except ValueError as exc:
        raise HTTPException(400, "INVALID_SATELLITE_BBOX") from exc
    if len(result) != 4:
        raise HTTPException(400, "INVALID_SATELLITE_BBOX")
    return result


@router.get("/products")
def products(
    entity_id: str | None = Query(None),
    bbox: str | None = Query(None),
    start: str | None = Query(None),
    end: str | None = Query(None),
):
    try:
        return satellite_product_catalog(entity_id, _product_bbox(bbox), start, end)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/surface-area-analysis")
def surface_area_analysis(entity_id: str, start: date, end: date):
    from .surface_area import analyze_surface_area
    try:
        return analyze_surface_area(entity_id, start.isoformat(), end.isoformat())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception:
        raise HTTPException(503, "SURFACE_AREA_SOURCE_UNAVAILABLE") from None


@router.get("/surface-area-analysis/geometry")
def surface_area_geometry(entity_id: str, spatial_id: str, checksum: str):
    from .surface_area import ENTITY, PREFIX
    from .geometry import validate_aoi
    from .aoi_registry import load_registry
    from .archive_analysis import ENTITY_SCOPES
    from .national_registry import load_configured_registry, registered_geometry
    from backend.gis.spatial_representations import preferred_analysis_zone
    try:
        if not ENTITY.fullmatch(entity_id):
            raise ValueError("INVALID_CANONICAL_ENTITY_ID")
        if entity_id in ENTITY_SCOPES:
            registry = load_registry()
            matching_ids = [item for item in registry["components"]
                            if item["component_id"] == spatial_id]
            if matching_ids:
                component = matching_ids[0]
                if (component["geometry_sha256"] != checksum
                        or component["object_scope"] not in ENTITY_SCOPES[entity_id]):
                    raise HTTPException(404, "MATCHING_ANALYSIS_ZONE_NOT_AVAILABLE")
                return {
                    "spatial_id": component["component_id"],
                    "geometry": component["geometry"],
                    "geometry_role": component["geometry_role"],
                    "object_scope": component["object_scope"],
                    "checksum": component["geometry_sha256"],
                    "interpretation": component.get("method"),
                    "limitations": component.get("limitations") or [],
                    "source": component.get("source") or {},
                }
        else:
            national_registry = load_configured_registry()
            if national_registry is not None:
                try:
                    component = registered_geometry(national_registry, entity_id, spatial_id, checksum)
                except LookupError:
                    raise HTTPException(404, "MATCHING_ANALYSIS_ZONE_NOT_AVAILABLE") from None
                return {key: component.get(key) for key in (
                    "component_id", "geometry", "geometry_role", "object_scope", "geometry_sha256",
                    "method", "limitations", "source", "canonical_entity_id",
                )}
        zone = preferred_analysis_zone(PREFIX + entity_id)
        if not zone:
            raise HTTPException(404, "MATCHING_ANALYSIS_ZONE_NOT_AVAILABLE")
        # Existing imports persist the WKB-derived geom-* ID and its digest,
        # while the verified spatial registry uses a separate spatial-* ID.
        # Accept exactly these two proven identifier/checksum pairs, never an
        # arbitrary current geometry for a historical or unrelated product.
        aoi = validate_aoi(PREFIX + entity_id, zone["geometry"], zone["spatial_id"])
        identities = {(zone["spatial_id"], zone["checksum"]),
                      (aoi.geometry_id, aoi.geometry_id.removeprefix("geom-"))}
        if (spatial_id, checksum) not in identities:
            raise HTTPException(404, "MATCHING_ANALYSIS_ZONE_NOT_AVAILABLE")
        return {key: zone.get(key) for key in ("spatial_id", "geometry", "interpretation", "source_asset_id", "checksum")}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/full-extent/aois")
def full_extent_aois():
    from .aoi_registry import load_registry
    registry = load_registry()
    return {
        "schema": registry["schema"], "registry_version": registry["registry_version"],
        "analysis_contract": registry["analysis_contract"],
        "components_sha256": registry["components_sha256"],
        "components": [{key: value for key, value in item.items() if key != "geometry"}
                       for item in registry["components"]],
    }


@router.get("/full-extent/jobs")
def full_extent_jobs():
    from .archive_analysis import list_job_overviews
    return {"items": list_job_overviews(), "read_only": True}


@router.get("/full-extent/jobs/{job_id}/months/{month}/tiles/{tile_id}.png")
def full_extent_target_mask(job_id: str, month: str, tile_id: str, request: Request,
                            palette: str = Query("cyan", pattern="^(cyan|orange)$"),
                            sha256: str | None = Query(None, pattern="^[0-9a-f]{64}$")):
    from .archive_analysis import render_target_mask_png
    if len(request.query_params.getlist("sha256")) > 1:
        raise HTTPException(422, "FULL_EXTENT_MASK_REVISION_PIN_AMBIGUOUS",
                            headers={"Cache-Control": "no-store"})
    try:
        payload = render_target_mask_png(job_id, month, tile_id, palette=palette, expected_sha256=sha256)
    except ValueError as exc:
        if str(exc) == "FULL_EXTENT_MASK_REVISION_MISMATCH":
            raise HTTPException(409, "FULL_EXTENT_MASK_REVISION_MISMATCH",
                                headers={"Cache-Control": "no-store"}) from None
        raise HTTPException(404, "FULL_EXTENT_MASK_NOT_AVAILABLE") from None
    except (FileNotFoundError, OSError):
        raise HTTPException(404, "FULL_EXTENT_MASK_NOT_AVAILABLE") from None
    return Response(content=payload, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600" if sha256 else "no-store",
                             "X-Content-Type-Options": "nosniff"})


@router.get("/products/{product_id}")
def product(product_id: str):
    try:
        return satellite_product(product_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/products/{product_id}/comparison")
def product_comparison(
    product_id: str,
    parameter: str | None = Query(None, max_length=128),
    tolerance_hours: int = Query(72, ge=1, le=720),
):
    try:
        return compare_satellite_product(
            product_id,
            parameter=parameter,
            tolerance_hours=tolerance_hours,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/comparisons")
def comparisons():
    return {"comparisons": list_comparisons()}


@router.get("/observations/active-fires")
def observed_active_fires():
    try:
        return active_fire_observations()
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/artifacts/{artifact_id}")
def artifact(artifact_id: str):
    try:
        return read_artifact(artifact_id)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(404, "Artifact not found") from exc


@router.get("/entities/{entity_id}")
def canonical_entity_eo_bundle(entity_id: str):
    """Return the joined DWH/GIS/EO view used by map and research clients."""
    try:
        return entity_bundle(entity_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/imports/reconcile")
def reconcile_publications(current_user: User = Depends(require_platform_admin)):
    from .publication import reconcile_catalog

    return reconcile_catalog()


@router.post("/imports/upload")
async def upload_satellite_files(
    files: list[UploadFile] = File(...),
    current_user: User = Depends(require_platform_admin),
):
    if not files or len(files) > 8:
        raise HTTPException(400, "SATELLITE_FILE_COUNT_LIMIT")
    target_root = Path(__file__).resolve().parents[1] / "data" / "incoming" / str(current_user.id) / "eo"
    target_root.mkdir(parents=True, exist_ok=True)
    records = []
    try:
        for upload in files:
            original_name = Path(upload.filename or "").name
            suffix = Path(original_name).suffix.lower()
            if suffix not in {".tif", ".tiff", ".jp2", ".json"}:
                raise ValueError("UNSUPPORTED_SATELLITE_FORMAT")
            destination = target_root / f"{uuid4().hex}_{original_name}"
            size = 0
            with destination.open("wb") as output:
                while chunk := await upload.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_FILE_BYTES or (suffix == ".json" and size > 5 * 1024 * 1024):
                        destination.unlink(missing_ok=True)
                        raise ValueError("SATELLITE_FILE_SIZE_LIMIT")
                    output.write(chunk)
            manifest = create_source_manifest(destination, original_filename=original_name, user_id=current_user.id)
            records.append({**manifest, "internal_path": str(destination)})
        return build_local_preview(records)
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/imports/previews/{preview_id}")
def import_preview(preview_id: str):
    preview = catalog.get("previews", preview_id)
    if preview is None:
        raise HTTPException(404, "IMPORT_PREVIEW_NOT_FOUND")
    return public_preview(preview)


@router.post("/imports/discover")
def discover_scenes(
    request: EODiscoveryRequest,
    current_user: User = Depends(require_platform_admin),
):
    if request.start > request.end:
        raise HTTPException(400, "INVALID_DISCOVERY_PERIOD")
    try:
        return {"scenes": discover_copernicus(
            entity_iri=request.entity_iri, start=str(request.start), end=str(request.end),
            limit=request.limit, provider=configured_provider(),
        )}
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/imports/scenes")
def registered_scenes(limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    scenes = catalog.list("scenes", limit=limit, offset=offset)
    return {"items": [
        {key: value for key, value in scene.items() if key != "assets"} | {"asset_keys": sorted((scene.get("assets") or {}).keys())}
        for scene in scenes
    ], "limit": limit, "offset": offset}


@router.post("/imports/plan")
def import_plan(request: EOImportJobRequest):
    if bool(request.preview_id) == bool(request.scene_id):
        raise HTTPException(400, "EXACTLY_ONE_INPUT_REQUIRED")
    try:
        from .geometry import resolve_canonical_aoi
        aoi = resolve_canonical_aoi(request.entity_iri)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    blockers = []
    if request.preview_id:
        preview = catalog.get("previews", request.preview_id)
        if preview is None:
            raise HTTPException(404, "IMPORT_PREVIEW_NOT_FOUND")
        if preview.get("input_type") == "local_raster_set":
            if not request.acquisition_datetime:
                blockers.append("ACQUISITION_DATETIME_REQUIRED")
            if not {"green", "nir"} <= request.band_mapping.keys():
                blockers.append("EXPLICIT_GREEN_NIR_MAPPING_REQUIRED")
            for name in ("green", "nir"):
                if request.band_mapping.get(name) and not request.band_mapping[name].get("radiometry_confirmed"):
                    blockers.append("RADIOMETRY_SCALE_OFFSET_CONFIRMATION_REQUIRED")
    elif catalog.get("scenes", str(request.scene_id)) is None:
        raise HTTPException(404, "SCENE_NOT_REGISTERED")
    return {"state": "BLOCKED" if blockers else "READY", "blockers": sorted(set(blockers)),
            "aoi": {"spatial_id": aoi.geometry_id, "area_km2": aoi.area_km2,
                    "role": aoi.aoi_role, "limitations": list(aoi.limitations)},
            "profile": {"method": "NDWI", "version": "ndwi-b03-b08-v3",
                        "quality_policy": "s2-scl-invalid-0-1-3-8-9-10-11-v1",
                        "threshold": request.threshold},
            "limits": {"max_pixels_per_band": 4_000_000, "max_scenes_per_job": 1}}


@router.post("/imports/jobs")
def start_import_job(
    request: EOImportJobRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_platform_admin),
):
    plan = import_plan(request)
    if plan["state"] != "READY":
        raise HTTPException(422, {"code": "IMPORT_PLAN_BLOCKED", "blockers": plan["blockers"]})
    config = request.model_dump(exclude={"preview_id", "scene_id"})
    job = jobs.create(IngestionJobCreate(
        user_id=current_user.id, source_type="satellite", mode=IngestionMode.MANUAL,
        source_id=request.scene_id or request.preview_id,
        metadata={"preview_id": request.preview_id, "scene_id": request.scene_id,
                  "config": config, "stage": "queued", "progress_percent": 0},
    ))
    background_tasks.add_task(_run_import_job, job.id)
    return job


@router.post("/imports/jobs/{job_id}/retry")
def retry_import_job(
    job_id: str, background_tasks: BackgroundTasks,
    current_user: User = Depends(require_platform_admin),
):
    job = jobs.get(job_id, user_id=current_user.id)
    if job is None or job.source_type != "satellite":
        raise HTTPException(404, "SATELLITE_JOB_NOT_FOUND")
    if job.status not in {IngestionJobStatus.FAILED, IngestionJobStatus.READY}:
        raise HTTPException(409, "SATELLITE_JOB_NOT_RETRYABLE")
    job.result = None
    job.error = None
    jobs.update_status(job.id, IngestionJobStatus.PENDING)
    background_tasks.add_task(_run_import_job, job.id)
    return job


@router.get("/observations")
def observations(
    entity_id: str | None = Query(None), metric: str | None = Query(None),
    quality: str | None = Query(None), start: str | None = Query(None), end: str | None = Query(None),
    include_history: bool = Query(False),
    limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
):
    rows, total = catalog.observations(entity_id=entity_id, metric=metric, quality=quality,
                                       start=start, end=end, include_history=include_history,
                                       limit=limit, offset=offset)
    return {"items": rows, "total": total, "limit": limit, "offset": offset,
            "include_history": include_history}


def _csv_safe(value):
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value


@router.get("/observations.csv")
def observations_csv(
    entity_id: str | None = Query(None), metric: str | None = Query(None),
    quality: str | None = Query(None), start: str | None = Query(None), end: str | None = Query(None),
    include_history: bool = Query(False),
):
    rows, _ = catalog.observations(entity_id=entity_id, metric=metric, quality=quality,
                                   start=start, end=end, include_history=include_history,
                                   limit=5000, offset=0)
    columns = ["observation_id", "canonical_entity_id", "scene_id", "acquisition_datetime",
               "aoi_spatial_id", "aoi_checksum", "metric", "value", "unit", "measurement_scope",
               "scene_coverage_fraction", "valid_coverage_fraction", "quality_status",
               "scientific_validation_status", "source_asset_id", "derived_artifact_id",
               "processing_run_id", "method_version", "parameters_hash", "definition", "denominator"]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: _csv_safe(row.get(key)) for key in columns})
    return Response(content="\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=eo_water_observations.csv"})
