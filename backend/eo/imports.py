"""Unified local/STAC scene registration and bounded EO processing."""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import Geod
from shapely.geometry import shape

from backend.agent_hub.adaptive_evidence import as_json
from .artifacts import save_mask_raster, save_water_artifact
from .catalog import catalog, parameters_hash, stable_id, utc_now
from .dwh import publish
from .geometry import resolve_canonical_aoi
from .models import EOAsset, EOScene
from .processing import area_record, compute_water_extent
from .provider import CopernicusDataSpaceAdapter, _safe_asset_href
from .raster_backend import read_aoi_window


METHOD_VERSION = "ndwi-b03-b08-v3"
QUALITY_POLICY = "s2-scl-invalid-0-1-3-8-9-10-11-v1"
MAX_FILES = 8
MAX_FILE_BYTES = 512 * 1024 * 1024


def _supersede_uncalibrated_v2(scene: dict[str, Any], current_run: dict[str, Any]) -> int:
    """Retain the integration-proof V2 records but prevent scientific reuse."""
    changed = 0
    for previous in catalog.list("runs", limit=500):
        if not (
            previous.get("scene_id") == current_run.get("scene_id")
            and previous.get("canonical_entity_id") == current_run.get("canonical_entity_id")
            and previous.get("aoi_spatial_id") == current_run.get("aoi_spatial_id")
            and previous.get("method_version") == "ndwi-b03-b08-v2"
            and previous.get("status") != "SUPERSEDED"
        ):
            continue
        previous = {
            **previous,
            "status": "SUPERSEDED",
            "quality_status": "SUPERSEDED_UNCALIBRATED",
            "blocker_code": "RADIOMETRY_PROFILE_MISSING",
        }
        rows, _ = catalog.observations(entity_id=previous["canonical_entity_id"],
                                       include_history=True, limit=500)
        previous_rows = []
        for row in rows:
            if row.get("processing_run_id") != previous.get("processing_run_id"):
                continue
            previous_rows.append({
                **row,
                "quality_status": "SUPERSEDED_UNCALIBRATED",
                "scientific_validation_status": "INVALIDATED_PROCESSING_PROFILE",
            })
        catalog.save_run(previous)
        catalog.save_observations(previous_rows)
        try:
            publish(scene, previous, previous_rows)
        except Exception:
            # The file catalog remains the retry source when the DWH is offline.
            pass
        changed += 1
    return changed


def _scene_coverage_fraction(scene_geometry: dict, aoi_geometry: dict) -> float:
    aoi = shape(aoi_geometry)
    intersection = aoi.intersection(shape(scene_geometry))
    if aoi.is_empty or intersection.is_empty:
        return 0.0
    geod = Geod(ellps="WGS84")
    whole = abs(geod.geometry_area_perimeter(aoi)[0])
    covered = abs(geod.geometry_area_perimeter(intersection)[0])
    return min(1.0, covered / whole) if whole else 0.0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inspect_raster(path: Path) -> dict[str, Any]:
    try:
        import rasterio
        from rasterio.warp import transform_bounds
    except ModuleNotFoundError as exc:
        raise RuntimeError("EO_RASTER_RUNTIME_UNAVAILABLE") from exc
    with rasterio.open(path) as src:
        if src.crs is None:
            extent = None
        else:
            extent = list(transform_bounds(src.crs, "EPSG:4326", *src.bounds, densify_pts=21))
        return {
            "driver": src.driver, "crs": str(src.crs) if src.crs else None,
            "width": src.width, "height": src.height, "band_count": src.count,
            "dtype": list(src.dtypes), "nodata": src.nodata,
            "spatial_extent_wgs84": extent,
            "band_descriptions": [value or None for value in src.descriptions],
            "scales": [float(value) for value in src.scales],
            "offsets": [float(value) for value in src.offsets],
        }


def create_source_manifest(path: Path, *, original_filename: str, user_id: int) -> dict[str, Any]:
    checksum = _sha256(path)
    asset_id = "asset-eo-" + checksum[:24]
    manifest = {
        "asset_id": asset_id, "ingestion_id": stable_id("ing", checksum, user_id),
        "source_origin": "manual", "original_filename": original_filename,
        "stored_path": str(path), "source_name": "Manual satellite import",
        "detected_format": path.suffix.lower().lstrip("."),
        "detected_mime": "application/json" if path.suffix.lower() == ".json" else "image/tiff",
        "format_confidence": 1.0, "sha256": checksum, "size_bytes": path.stat().st_size,
        "retrieved_at": utc_now(), "status": "raw_saved",
        "metadata": {"uploader_user_id": user_id, "data_class": "earth_observation"},
    }
    manifest_root = Path(__file__).resolve().parents[2] / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests" / "earth_observation_source"
    manifest_root.mkdir(parents=True, exist_ok=True)
    target = manifest_root / f"{asset_id}.json"
    if not target.exists():
        target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def build_local_preview(files: list[dict[str, Any]]) -> dict[str, Any]:
    if not files or len(files) > MAX_FILES:
        raise ValueError("SATELLITE_FILE_COUNT_LIMIT")
    preview_files = []
    stac_scene = None
    for item in files:
        path = Path(item["internal_path"])
        suffix = path.suffix.lower()
        info = {key: value for key, value in item.items() if key != "internal_path"}
        if suffix in {".tif", ".tiff", ".jp2"}:
            info["raster"] = inspect_raster(path)
        elif suffix == ".json":
            payload = json.loads(path.read_text(encoding="utf-8"))
            if payload.get("type") != "Feature" or not payload.get("stac_version"):
                raise ValueError("JSON_IS_NOT_STAC_ITEM")
            from .provider import normalize_item
            scene = normalize_item(payload)
            for asset in scene.assets.values():
                if not _safe_asset_href(asset.href):
                    raise ValueError("UNTRUSTED_STAC_ASSET_URL")
            stac_scene = scene_to_dict(scene, source_asset_id=item["asset_id"])
            info["stac"] = {"scene_id": scene.scene_id, "collection": scene.collection,
                            "datetime": scene.acquisition_datetime, "asset_keys": sorted(scene.assets)}
        else:
            raise ValueError("UNSUPPORTED_SATELLITE_FORMAT")
        preview_files.append(info)
    blockers = [] if stac_scene else [
        "ACQUISITION_DATETIME_REQUIRED", "EXPLICIT_GREEN_NIR_MAPPING_REQUIRED",
        "RADIOMETRY_SCALE_OFFSET_CONFIRMATION_REQUIRED",
    ]
    preview = {
        "preview_id": stable_id("eo-preview", [(item["asset_id"], item["sha256"]) for item in files]),
        "input_type": "stac_item" if stac_scene else "local_raster_set",
        "files": preview_files, "internal_files": files, "normalized_scene": stac_scene,
        "blockers": blockers, "ready_for_processing": bool(stac_scene),
        "created_at": utc_now(),
        "warnings": ["File names and band order are not treated as scientific band identity."],
    }
    catalog.save_preview(preview)
    if stac_scene:
        catalog.save_scene(stac_scene)
        write_scene_manifest(stac_scene)
    return public_preview(preview)


def public_preview(preview: dict[str, Any]) -> dict[str, Any]:
    result = {key: value for key, value in preview.items() if key != "internal_files"}
    scene = result.get("normalized_scene")
    if isinstance(scene, dict):
        result["normalized_scene"] = {
            key: value for key, value in scene.items() if key not in {"assets", "source_url"}
        } | {"asset_keys": sorted((scene.get("assets") or {}).keys())}
    return result


def scene_to_dict(scene: EOScene, *, source_asset_id: str | None = None) -> dict[str, Any]:
    source_asset_id = source_asset_id or stable_id("asset-eo-scene", scene.provider, scene.scene_id)
    return {
        "scene_id": scene.scene_id, "provider": scene.provider, "collection": scene.collection,
        "acquisition_datetime": scene.acquisition_datetime, "bbox": list(scene.bbox),
        "geometry": scene.geometry, "cloud_cover": scene.cloud_cover,
        "assets": {key: {"key": value.key, "href": value.href,
                          "media_type": value.media_type, "bands": list(value.bands)}
                   for key, value in scene.assets.items()},
        "source_url": scene.source_url, "source_asset_id": source_asset_id,
        "metadata": scene.metadata, "registered_at": utc_now(),
    }


def write_scene_manifest(scene: dict[str, Any]) -> None:
    root = Path(__file__).resolve().parents[2] / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests" / "earth_observation_source"
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "asset_id": scene["source_asset_id"], "ingestion_id": stable_id("ing", scene["scene_id"]),
        "source_origin": "api", "original_filename": f"{scene['scene_id']}.stac-item.json",
        "source_url": scene.get("source_url"), "source_name": scene["provider"],
        "detected_format": "json", "detected_mime": "application/geo+json",
        "format_confidence": 1.0, "publication_date": scene["acquisition_datetime"][:10],
        "retrieved_at": utc_now(), "status": "raw_saved",
        "metadata": {"collection": scene["collection"], "scene_id": scene["scene_id"],
                     "asset_keys": sorted((scene.get("assets") or {}).keys()),
                     "spatial_extent": scene["geometry"]},
    }
    target = root / f"{scene['source_asset_id']}.json"
    if not target.exists():
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def discover_copernicus(*, entity_iri: str, start: str, end: str, limit: int,
                        provider: CopernicusDataSpaceAdapter) -> list[dict[str, Any]]:
    if limit < 1 or limit > 2:
        raise ValueError("MAX_TWO_SCENES_PER_DISCOVERY")
    aoi = resolve_canonical_aoi(entity_iri)
    scenes = provider.search_scenes(aoi.geometry, start, end, limit=limit)
    result = []
    for scene in scenes:
        normalized = scene_to_dict(scene)
        normalized["metadata"] = {**normalized["metadata"], "discovery_aoi": aoi.geometry_id}
        catalog.save_scene(normalized)
        write_scene_manifest(normalized)
        result.append({key: value for key, value in normalized.items() if key != "assets"} | {
            "asset_keys": sorted(normalized["assets"])
        })
    return result


def _local_scene(preview: dict[str, Any], config: dict[str, Any]) -> tuple[dict, dict]:
    acquisition = str(config.get("acquisition_datetime") or "")
    try:
        parsed_acquisition = datetime.fromisoformat(acquisition.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("VALID_ACQUISITION_DATETIME_REQUIRED") from exc
    if parsed_acquisition.tzinfo is None:
        parsed_acquisition = parsed_acquisition.replace(tzinfo=timezone.utc)
    acquisition = parsed_acquisition.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    mapping = config.get("band_mapping") or {}
    if not {"green", "nir"} <= mapping.keys():
        raise ValueError("EXPLICIT_GREEN_NIR_MAPPING_REQUIRED")
    by_id = {item["asset_id"]: item for item in preview["internal_files"]}
    raster_assets: dict[str, dict[str, Any]] = {}
    for source_key, target_key in (("green", "B03_10m"), ("nir", "B08_10m"), ("quality", "SCL_20m")):
        spec = mapping.get(source_key)
        if not spec:
            continue
        source = by_id.get(spec.get("asset_id"))
        if source is None:
            raise ValueError("BAND_MAPPING_ASSET_NOT_IN_PREVIEW")
        if source_key != "quality" and not bool(spec.get("radiometry_confirmed")):
            raise ValueError("RADIOMETRY_SCALE_OFFSET_CONFIRMATION_REQUIRED")
        raster_assets[target_key] = {
            "href": source["internal_path"], "band": int(spec.get("band", 1)),
            "scale": float(spec.get("scale", 1.0)), "offset": float(spec.get("offset", 0.0)),
        }
    green_info = inspect_raster(Path(raster_assets["B03_10m"]["href"]))
    if not green_info["crs"] or not green_info["spatial_extent_wgs84"]:
        raise ValueError("RASTER_CRS_REQUIRED")
    west, south, east, north = green_info["spatial_extent_wgs84"]
    geometry = {"type": "Polygon", "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]]}
    source_ids = sorted({value["asset_id"] for value in mapping.values() if isinstance(value, dict) and value.get("asset_id")})
    scene_id = config.get("scene_id") or stable_id("local-scene", source_ids, acquisition)
    scene = {
        "scene_id": scene_id, "provider": "manual_upload", "collection": str(config.get("collection") or "user_supplied"),
        "acquisition_datetime": acquisition, "bbox": [west, south, east, north], "geometry": geometry,
        "cloud_cover": None, "assets": mapping, "source_url": "manual-upload",
        "source_asset_id": ",".join(source_ids), "metadata": {
            "user_asserted_band_mapping": True, "radiometry_source": "user_confirmed",
            "processing_baseline": config.get("processing_baseline"),
        }, "registered_at": utc_now(),
    }
    return scene, raster_assets


def _remote_scene(scene: dict[str, Any], provider: CopernicusDataSpaceAdapter) -> tuple[dict, Any]:
    eo_scene = EOScene(
        provider=scene["provider"], collection=scene["collection"], scene_id=scene["scene_id"],
        acquisition_datetime=scene["acquisition_datetime"], bbox=tuple(scene["bbox"]),
        geometry=scene["geometry"], cloud_cover=scene.get("cloud_cover"),
        assets={key: EOAsset(key=value["key"], href=value["href"], media_type=value.get("media_type"),
                             bands=tuple(value.get("bands") or ())) for key, value in scene["assets"].items()},
        source_url=scene["source_url"], metadata=scene.get("metadata") or {},
    )
    radiometry = provider.radiometry_profile(eo_scene)
    scene = {**scene, "metadata": {**(scene.get("metadata") or {}), **radiometry}}
    eo_scene = replace(eo_scene, metadata=scene["metadata"])
    return scene, eo_scene


def process_import(*, preview_id: str | None, scene_id: str | None, config: dict[str, Any],
                   provider: CopernicusDataSpaceAdapter | None = None,
                   progress=lambda _stage, _percent, _details=None: None) -> dict[str, Any]:
    entity_iri = str(config.get("entity_iri") or "")
    progress("validating", 10)
    aoi = resolve_canonical_aoi(entity_iri)
    threshold = float(config.get("threshold", 0.0))
    if not -1 <= threshold <= 1:
        raise ValueError("NDWI_THRESHOLD_OUT_OF_RANGE")
    preview = catalog.get("previews", preview_id) if preview_id else None
    raster_assets = None
    eo_scene = None
    if preview and preview.get("input_type") == "local_raster_set":
        scene, raster_assets = _local_scene(preview, config)
    else:
        scene = (preview or {}).get("normalized_scene") or catalog.get("scenes", str(scene_id))
        if scene is None:
            raise ValueError("SCENE_NOT_REGISTERED")
        if provider is None:
            from .config import load_eo_config
            provider_config = load_eo_config()
            provider = CopernicusDataSpaceAdapter(enabled=provider_config.enabled, config=provider_config)
        scene, eo_scene = _remote_scene(scene, provider)
    catalog.save_scene(scene)
    parameters = {"threshold": threshold, "method_version": METHOD_VERSION,
                  "quality_policy": QUALITY_POLICY, "band_mapping": config.get("band_mapping"),
                  "processing_baseline": scene.get("metadata", {}).get("processing_baseline"),
                  "radiometry_profile": ("user_confirmed_scale_offset" if raster_assets is not None
                                         else "sentinel-2-l2a-boa-baseline-v1")}
    param_hash = parameters_hash(parameters)
    run_id = stable_id("eo-run", scene["scene_id"], entity_iri, aoi.geometry_id, param_hash)
    existing = catalog.get("runs", run_id)
    if existing and existing.get("status") == "COMPLETED":
        rows, _ = catalog.observations(entity_id=entity_iri, limit=500)
        cached_rows = [row for row in rows if row.get("processing_run_id") == run_id]
        superseded = _supersede_uncalibrated_v2(scene, existing)
        try:
            dwh_state = publish(scene, existing, cached_rows)
        except Exception as exc:
            dwh_state = {"state": "PARTIAL", "reason": "DWH_RECONCILIATION_FAILED",
                         "safe_detail": type(exc).__name__}
        try:
            from .graph import publish_provenance
            graph_state = publish_provenance(scene, existing, cached_rows)
        except Exception as exc:
            graph_state = {"state": "PARTIAL", "reason": "GRAPH_RECONCILIATION_FAILED",
                           "safe_detail": type(exc).__name__}
        return {"state": "COMPLETED", "cache": "HIT", "run": existing,
                "superseded_runs": superseded,
                "observations": cached_rows, "dwh": dwh_state, "graph": graph_state}
    progress("reading_aoi_window", 35, {"scene_id": scene["scene_id"]})
    if raster_assets is not None:
        window = read_aoi_window(raster_assets, aoi.geometry)
    else:
        window = provider.fetch_aoi_window(eo_scene, aoi.geometry)
    started_at = utc_now()
    progress("computing_ndwi", 55)
    result = compute_water_extent(window, aoi.geometry, threshold=threshold)
    scene_coverage = _scene_coverage_fraction(scene["geometry"], aoi.geometry)
    result = replace(
        result,
        scene_coverage_fraction=scene_coverage,
        coverage_fraction=result.valid_pixel_ratio * scene_coverage,
        excluded_pixel_ratio=1.0 - (result.valid_pixel_ratio * scene_coverage),
    )
    eo_scene = EOScene(
        provider=scene["provider"], collection=scene["collection"], scene_id=scene["scene_id"],
        acquisition_datetime=scene["acquisition_datetime"], bbox=tuple(scene["bbox"]), geometry=scene["geometry"],
        cloud_cover=scene.get("cloud_cover"), assets={}, source_url=scene["source_url"], metadata=scene.get("metadata") or {},
    )
    record = area_record(result, scene_id=scene["scene_id"], aoi_id=aoi.geometry_id,
                         acquired_at=scene["acquisition_datetime"], scl_used=window.scl is not None)
    progress("saving_artifacts", 70)
    artifact = save_water_artifact(eo_scene, entity_iri, result, record)
    raster = save_mask_raster(result, window, artifact["artifact_id"])
    artifact = save_water_artifact(eo_scene, entity_iri, result, record, raster=raster)
    definitions = {
        "ndwi_mean": (result.ndwi_mean, "1", "Mean NDWI over valid AOI pixels", "valid AOI pixels"),
        "water_area_valid_aoi_km2": (result.area_km2, "km2", "Detected water area within the valid observed AOI", "valid observed AOI"),
        "water_fraction_valid": (result.water_fraction_valid, "1", "Water pixels divided by valid AOI pixels", "valid AOI pixels"),
        "valid_coverage_fraction": (result.coverage_fraction, "1", "Valid pixels divided by scene-covered AOI pixels", "scene-covered AOI pixels"),
        "scene_coverage_fraction": (result.scene_coverage_fraction, "1", "AOI covered by the source scene", "canonical AOI"),
    }
    rows = []
    for metric, (value, unit, definition, denominator) in definitions.items():
        observation_id = stable_id("eo-obs", scene["scene_id"], entity_iri, aoi.geometry_id, metric, METHOD_VERSION, param_hash)
        rows.append({
            "observation_id": observation_id, "canonical_entity_id": entity_iri,
            "scene_id": scene["scene_id"], "acquisition_datetime": scene["acquisition_datetime"],
            "aoi_spatial_id": aoi.geometry_id,
            "aoi_checksum": aoi.geometry_id.removeprefix("geom-"), "metric": metric,
            "value": value, "unit": unit, "measurement_scope": aoi.aoi_role,
            "scene_coverage_fraction": result.scene_coverage_fraction,
            "valid_coverage_fraction": result.coverage_fraction,
            "quality_status": result.quality_status,
            "scientific_validation_status": "COMPUTED_UNVALIDATED",
            "source_asset_id": scene.get("source_asset_id"),
            "derived_artifact_id": artifact["artifact_id"], "processing_run_id": run_id,
            "method_version": METHOD_VERSION, "parameters_hash": param_hash,
            "definition": definition, "denominator": denominator,
        })
    run = {
        "processing_run_id": run_id, "scene_id": scene["scene_id"],
        "canonical_entity_id": entity_iri, "aoi_spatial_id": aoi.geometry_id,
        "aoi_checksum": aoi.geometry_id.removeprefix("geom-"), "method_version": METHOD_VERSION,
        "parameters_hash": param_hash, "quality_status": result.quality_status,
        "blocker_code": result.blocker_code, "status": "COMPLETED", "started_at": started_at,
        "finished_at": utc_now(), "provenance": {"parameters": parameters,
            "computation": as_json(record), "source_scene": scene["scene_id"],
            "aoi_provenance": aoi.provenance, "artifact_id": artifact["artifact_id"]},
    }
    catalog.save_run(run)
    catalog.save_observations(rows)
    superseded = _supersede_uncalibrated_v2(scene, run)
    progress("publishing_dwh", 88)
    try:
        publication = publish(scene, run, rows)
    except Exception as exc:
        publication = {"state": "PARTIAL", "reason": "DWH_PUBLICATION_FAILED",
                       "safe_detail": type(exc).__name__}
    try:
        from .graph import publish_provenance
        graph_publication = publish_provenance(scene, run, rows)
    except Exception as exc:
        graph_publication = {"state": "PARTIAL", "reason": "GRAPH_PUBLICATION_FAILED",
                             "safe_detail": type(exc).__name__}
    progress("completed", 100)
    return {"state": "COMPLETED", "cache": "MISS", "run": run,
            "superseded_runs": superseded,
            "scene": {key: value for key, value in scene.items() if key != "assets"},
            "artifact": artifact, "observations": rows, "dwh": publication,
            "graph": graph_publication}
