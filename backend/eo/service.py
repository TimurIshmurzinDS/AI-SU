"""EO orchestration, explicit partial states, and typed evidence outputs."""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path

from backend.agent_hub.adaptive_evidence import (
    EpistemicType, EvidenceItem, EvidenceType, StoreType, TimeRange, as_json,
)
from .actions import plan_action
from .artifacts import save_comparison, save_mask_raster, save_water_artifact
from .geometry import resolve_canonical_aoi
from .models import ActionType
from .models import ScientificAnalysisResult
from .processing import area_record, compute_water_extent
from .provider import CopernicusDataSpaceAdapter, EOProviderAdapter, STAC_URL
from .config import load_eo_config

ROOT = Path(__file__).resolve().parents[2]
AUDIT_ROOT = ROOT / "data" / "derived_gis" / "network_audit"


def preview_execution(entity_iri: str, action: ActionType | str, periods: tuple[str, ...],
                      *, threshold: float = 0.0) -> dict:
    action = ActionType(action)
    aoi = resolve_canonical_aoi(entity_iri)
    plan_action(entity_iri, action, periods, geometry_id=aoi.geometry_id)
    if len(periods) > 2 or action not in {ActionType.SHOW_WATER_MASK, ActionType.COMPARE_WATER_EXTENT}:
        raise ValueError("SMOKE_SCOPE_LIMIT")
    identity = f"{entity_iri}|{aoi.geometry_id}|{action.value}|{periods}|{threshold}"
    preview_id = "eo-preview-" + hashlib.sha256(identity.encode()).hexdigest()[:24]
    return {"preview_id": preview_id, "provider": "copernicus_dataspace",
            "endpoint": f"{STAC_URL}/search", "aoi": aoi.geometry,
            "geometry_id": aoi.geometry_id, "aoi_area_km2": aoi.area_km2,
            "requested_time_windows": [
                {"start": (date.fromisoformat(value)-timedelta(days=7)).isoformat(),
                 "end": (date.fromisoformat(value)+timedelta(days=7)).isoformat()}
                for value in periods],
            "expected_stac_calls": len(periods), "maximum_scenes_used": len(periods),
            "expected_logical_asset_opens": {"minimum": 2*len(periods), "maximum": 3*len(periods)},
            "http_range_request_count": "unknown until execution; one COG may require multiple HEAD/GET ranges",
            "bands": ["B03_10m", "B08_10m", "SCL_20m if available"],
            "credentials": "STAC search public; S3 assets require separately configured credentials; no secrets included"}


def configured_provider() -> EOProviderAdapter:
    config = load_eo_config()
    return CopernicusDataSpaceAdapter(enabled=config.enabled, config=config)


def _provider_block_reason(provider: EOProviderAdapter) -> str | None:
    status = provider.healthcheck()
    if not status.get("configured"):
        return "EO_PROVIDER_DISABLED"
    if status.get("credentials_configured") is False:
        return "CDSE_S3_CREDENTIALS_MISSING"
    return None


def plan_for_entity(entity_iri: str, action: ActionType | str, periods: tuple[str, ...],
                    *, provider: EOProviderAdapter | None = None) -> dict:
    provider = provider or configured_provider()
    try:
        aoi = resolve_canonical_aoi(entity_iri)
    except ValueError as exc:
        return as_json(plan_action(entity_iri, action, periods, geometry_id=None,
                                   blocked_reason=str(exc)))
    except Exception:
        return as_json(plan_action(entity_iri, action, periods, geometry_id=None,
                                   blocked_reason="GRAPH_UNAVAILABLE"))
    reason = _provider_block_reason(provider)
    result = as_json(plan_action(entity_iri, action, periods, geometry_id=aoi.geometry_id,
                                 blocked_reason=reason))
    result["aoi"] = {"geometry_id": aoi.geometry_id, "geometry_type": aoi.geometry["type"],
                     "area_km2": aoi.area_km2, "provenance": aoi.provenance,
                     "aoi_role": aoi.aoi_role, "limitations": list(aoi.limitations)}
    return result


def execute_water_extent(entity_iri: str, action: ActionType | str, periods: tuple[str, ...],
                         *, threshold: float = 0.0, provider: EOProviderAdapter | None = None,
                         persist: bool = True, preview_id: str | None = None) -> dict:
    action = ActionType(action)
    if action not in {ActionType.SHOW_WATER_MASK, ActionType.COMPARE_WATER_EXTENT}:
        raise ValueError("UNSUPPORTED_EO_EXECUTION_ACTION")
    provider = provider or configured_provider()
    aoi = resolve_canonical_aoi(entity_iri)
    plan = plan_action(entity_iri, action, periods, geometry_id=aoi.geometry_id,
                       blocked_reason=_provider_block_reason(provider))
    if plan.state != "READY":
        return {"state": "PARTIAL", "reason": plan.reason, "plan": as_json(plan)}
    preview = preview_execution(entity_iri, action, periods, threshold=threshold)
    if preview_id != preview["preview_id"]:
        return {"state": "PARTIAL", "reason": "LIVE_EXECUTION_REQUIRES_OPERATOR_PREVIEW", "plan": as_json(plan)}
    if len(periods) > 2:
        raise ValueError("MAX_TWO_STAC_CALLS")
    audit = {"preview_id": preview_id, "provider": "copernicus_dataspace",
             "endpoint": f"{STAC_URL}/search", "geometry_id": aoi.geometry_id,
             "requested_windows": preview["requested_time_windows"], "events": [],
             "stac_call_count": 0, "scene_count": 0, "asset_band_reads": 0}
    outputs = []
    for period in periods:
        target = date.fromisoformat(period)
        start, end = (target - timedelta(days=7)).isoformat(), (target + timedelta(days=7)).isoformat()
        started = time.monotonic()
        audit["stac_call_count"] += 1
        try:
            scenes = provider.search_scenes(aoi.geometry, start, end, limit=2)
            audit["events"].append({"type": "STAC_SEARCH", "period": period,
                                     "status": "OK", "returned_scenes": len(scenes),
                                     "latency_ms": round((time.monotonic()-started)*1000)})
            _write_audit(audit, persist)
        except Exception as exc:
            audit["events"].append({"type": "STAC_SEARCH", "period": period,
                                     "status": type(exc).__name__,
                                     "latency_ms": round((time.monotonic()-started)*1000)})
            _write_audit(audit, persist)
            raise
        if not scenes:
            _write_audit(audit, persist)
            return {"state": "PARTIAL", "reason": "NO_SCENE_IN_WINDOW", "plan": as_json(plan),
                    "completed_periods": outputs}
        scene = scenes[0]
        audit["scene_count"] += 1
        started = time.monotonic()
        try:
            window = provider.fetch_aoi_window(scene, aoi.geometry)
            audit["asset_band_reads"] += 2 + int(window.scl is not None)
            audit["events"].append({"type": "AOI_WINDOW", "scene_id": scene.scene_id,
                                     "bands": ["B03_10m", "B08_10m"] + (["SCL_20m"] if window.scl is not None else []),
                                     "status": "OK", "latency_ms": round((time.monotonic()-started)*1000)})
            _write_audit(audit, persist)
        except Exception as exc:
            audit["events"].append({"type": "AOI_WINDOW", "scene_id": scene.scene_id,
                                     "status": type(exc).__name__,
                                     "latency_ms": round((time.monotonic()-started)*1000)})
            _write_audit(audit, persist)
            raise
        if window.backend != "RASTERIO":
            raise RuntimeError("TEST_FALLBACK_FORBIDDEN_FOR_SCIENTIFIC_RESULT")
        started = time.monotonic()
        try:
            result = compute_water_extent(window, aoi.geometry, threshold=threshold)
            audit["events"].append({"type": "NDWI_MASK_AREA", "scene_id": scene.scene_id,
                                     "status": "OK", "latency_ms": round((time.monotonic()-started)*1000)})
        except Exception as exc:
            audit["events"].append({"type": "NDWI_MASK_AREA", "scene_id": scene.scene_id,
                                     "status": type(exc).__name__,
                                     "latency_ms": round((time.monotonic()-started)*1000)})
            _write_audit(audit, persist)
            raise
        _write_audit(audit, persist)
        record = area_record(result, scene_id=scene.scene_id, aoi_id=aoi.geometry_id,
                             acquired_at=scene.acquisition_datetime, scl_used=window.scl is not None)
        artifact = None
        if persist:
            artifact = save_water_artifact(scene, entity_iri, result, record)
            raster = save_mask_raster(result, window, artifact["artifact_id"])
            artifact = save_water_artifact(scene, entity_iri, result, record, raster=raster)
        outputs.append({"requested_date": period, "scene": provider.get_scene_metadata(scene),
                        "area_m2": result.area_m2, "area_km2": result.area_km2,
                        "valid_pixels": result.valid_pixels, "excluded_pixels": result.excluded_pixels,
                        "coverage_fraction": result.coverage_fraction,
                        "valid_pixel_ratio": result.valid_pixel_ratio,
                        "excluded_pixel_ratio": result.excluded_pixel_ratio,
                        "cloud_or_shadow_ratio": result.cloud_or_shadow_ratio,
                        "spatial_resolution_m": result.spatial_resolution_m,
                        "reference_validation_status": result.reference_validation_status,
                        "validation_metrics": result.validation_metrics,
                        "processing_backend": result.processing_backend,
                        "scl_used": window.scl is not None,
                        "computation": as_json(record), "artifact": artifact,
                        "water_geometry": result.water_geometry})
    comparison = None
    if len(outputs) == 2:
        a, b = outputs
        delta = b["area_m2"] - a["area_m2"]
        comparison = {"delta_area_m2": delta,
                      "relative_change": delta / a["area_m2"] if a["area_m2"] else None,
                      "quantity": "surface_water_area_not_volume"}
    scientific = _scientific_result(entity_iri, aoi.geometry_id, outputs, comparison,
                                    aoi_limitations=aoi.limitations)
    cross_store = None
    if len(outputs) == 2:
        from .cross_store import cross_store_package
        try:
            cross_store = cross_store_package({"state": "COMPLETED", "entity_iri": entity_iri,
                                               "observations": outputs})
        except Exception:
            cross_store = {"state": "PARTIAL", "reason": "DWH_OR_KG_UNAVAILABLE"}
    _write_audit(audit, persist)
    execution = {"state": "COMPLETED", "plan": as_json(plan), "entity_iri": entity_iri,
            "geometry_id": aoi.geometry_id, "observations": outputs, "comparison": comparison,
            "scientific_analysis": as_json(scientific), "cross_store": cross_store,
            "network_audit": audit}
    if persist and comparison:
        execution["comparison_artifact"] = save_comparison(execution)
    return execution


def _write_audit(audit: dict, persist: bool) -> None:
    if not persist:
        return
    AUDIT_ROOT.mkdir(parents=True, exist_ok=True)
    (AUDIT_ROOT / f'{audit["preview_id"]}.json').write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")


def _scientific_result(entity_iri: str, geometry_id: str, outputs: list[dict],
                       comparison: dict | None,
                       aoi_limitations: tuple[str, ...] = ()) -> ScientificAnalysisResult:
    dates = [item["scene"]["datetime"] for item in outputs]
    computation_ids = tuple(item["computation"]["computation_id"] for item in outputs)
    analysis_id = "eo-analysis-" + hashlib.sha256("|".join(computation_ids).encode()).hexdigest()[:20]
    metrics = {"areas_m2": [item["area_m2"] for item in outputs],
               "comparison": comparison, "quantity": "surface_water_area_not_volume"}
    limitations = ["NDWI threshold is methodological, not universally optimal",
                   "reference accuracy not yet validated", "surface area is not reservoir volume"]
    limitations.extend(aoi_limitations)
    if any(item["coverage_fraction"] < 1 or not item["scl_used"] for item in outputs):
        limitations.append("cloud/nodata or missing SCL reduces certainty")
    return ScientificAnalysisResult(
        analysis_id, "WATER_EXTENT_CHANGE" if comparison else "WATER_EXTENT",
        (entity_iri,), tuple([geometry_id] + [item["scene"]["scene_id"] for item in outputs]),
        computation_ids, (min(dates), max(dates)), len(outputs), metrics,
        "COMPUTED_UNVALIDATED", tuple(limitations),
        {"geometry_id": geometry_id, "scene_ids": [item["scene"]["scene_id"] for item in outputs]})


def evidence_for_result(requirement_id: str, execution: dict) -> EvidenceItem | None:
    if execution.get("state") != "COMPLETED":
        return None
    observations = execution["observations"]
    dates = [item["scene"]["datetime"] for item in observations]
    return EvidenceItem(
        evidence_id="ev-eo-" + execution["geometry_id"], requirement_id=requirement_id,
        store=StoreType.EO, evidence_type=EvidenceType.EARTH_OBSERVATION,
        epistemic_type=EpistemicType.COMPUTED, canonical_entity_id=execution["entity_iri"],
        value={"observations": [{k: v for k, v in item.items() if k != "water_geometry"}
                                for item in observations], "comparison": execution["comparison"]},
        unit="m2", time_range=TimeRange(min(dates), max(dates)),
        source_id="copernicus_dataspace", source_record_id=observations[0]["scene"]["scene_id"],
        retrieval_step_id="step-eo",
        metadata={"derived": True, "quantity": "surface_water_area_not_volume",
                  "geometry_id": execution["geometry_id"],
                  "partial": any(item["coverage_fraction"] < 1 or not item["scl_used"] for item in observations),
                  "partial_reason": "cloud/nodata reduced usable AOI or SCL cloud mask unavailable"},
        observed_at=dates[-1])
