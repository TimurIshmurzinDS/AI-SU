"""Content-addressed derived GIS files plus existing Raw/Bronze manifest shape."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from backend.agent_hub.adaptive_evidence import ComputationRecord, as_json
from .models import EOScene, WaterExtentResult

ROOT = Path(__file__).resolve().parents[2]
DERIVED_ROOT = ROOT / "data" / "derived_gis"
MANIFEST_ROOT = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests" / "earth_observation"
MAX_CACHE_BYTES = 1_000_000_000


def _check_quota(root: Path, incoming: int) -> None:
    used = sum(path.stat().st_size for path in root.rglob("*") if path.is_file()) if root.exists() else 0
    if used + incoming > MAX_CACHE_BYTES:
        raise RuntimeError("EO_CACHE_QUOTA_EXCEEDED")


def save_mask_raster(result: WaterExtentResult, window, artifact_id: str,
                     *, root: Path = DERIVED_ROOT) -> dict:
    try:
        import numpy as np
        import rasterio
        from rasterio.transform import Affine
    except ImportError as exc:
        raise RuntimeError("RASTERIO_NOT_INSTALLED") from exc
    folder = root / "processed_raster"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{artifact_id}.tif"
    if not path.exists():
        _check_quota(root, int(result.water_mask.size))
        values = np.full(result.water_mask.shape, 255, dtype="uint8")
        values[result.valid_mask] = 0
        values[result.water_mask] = 1
        with rasterio.open(path, "w", driver="GTiff", width=values.shape[1], height=values.shape[0],
                           count=1, dtype="uint8", crs=window.crs, transform=Affine(*window.transform),
                           nodata=255, compress="deflate", tiled=True) as dst:
            dst.write(values, 1)
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"path": str(path), "checksum_sha256": checksum, "crs": window.crs,
            "legend": {"0": "non-water", "1": "water", "255": "excluded/nodata"}}


def save_water_artifact(scene: EOScene, entity_iri: str, result: WaterExtentResult,
                        record: ComputationRecord, *, root: Path = DERIVED_ROOT,
                        manifest_root: Path = MANIFEST_ROOT, raster: dict | None = None) -> dict:
    content = {"type": "FeatureCollection", "features": [{"type": "Feature",
               "geometry": result.water_geometry,
               "properties": {"operation": "WATER_EXTENT_AREA", "area_m2": result.area_m2,
                              "area_km2": result.area_km2, "scene_id": scene.scene_id,
                              "entity_iri": entity_iri, "acquired_at": scene.acquisition_datetime,
                              "threshold": result.threshold, "coverage_fraction": result.coverage_fraction,
                              "quantity": "surface_water_area_not_volume"}}]}
    data = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    checksum = hashlib.sha256(data).hexdigest()
    artifact_id = "eo-" + checksum[:24]
    vector_dir = root / "derived_vectors"
    vector_dir.mkdir(parents=True, exist_ok=True)
    path = vector_dir / f"{artifact_id}.geojson"
    provenance_path = vector_dir / f"{artifact_id}.provenance.json"
    if provenance_path.exists():
        try:
            existing = json.loads(provenance_path.read_text(encoding="utf-8"))
            if raster is None or existing.get("raster") is not None:
                return existing
        except (OSError, ValueError):
            pass
    if not path.exists():
        _check_quota(root, len(data))
        path.write_bytes(data)
    provenance = {"artifact_id": artifact_id, "source_scene_ids": [scene.scene_id],
                  "canonical_entity": entity_iri, "operation": "WATER_EXTENT_AREA",
                  "parameters": as_json(record.parameters), "created_at": datetime.now(timezone.utc).isoformat(),
                  "checksum_sha256": checksum, "crs": "EPSG:4326", "computation": as_json(record),
                  "source_url": scene.source_url, "path": str(path), "raster": raster,
                  "scientific_details": {
                      "scene_id": scene.scene_id, "acquisition_datetime": scene.acquisition_datetime,
                      "cloud_cover_scene_percent": scene.cloud_cover,
                      "threshold": result.threshold, "valid_pixel_ratio": result.valid_pixel_ratio,
                      "excluded_pixel_ratio": result.excluded_pixel_ratio,
                      "cloud_or_shadow_ratio": result.cloud_or_shadow_ratio,
                      "spatial_resolution_m": result.spatial_resolution_m,
                      "surface_area_m2": result.area_m2, "surface_area_km2": result.area_km2,
                      "reference_validation_status": result.reference_validation_status,
                      "validation_metrics": result.validation_metrics,
                      "processing_backend": result.processing_backend,
                      "quantity": "SURFACE_AREA_NOT_VOLUME"}}
    provenance_path.write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_root.mkdir(parents=True, exist_ok=True)
    manifest = {"asset_id": artifact_id, "ingestion_id": artifact_id, "source_origin": "api",
                "original_filename": f"{artifact_id}.geojson", "stored_path": str(path),
                "source_url": scene.source_url, "source_name": "Copernicus Data Space EO derived",
                "detected_format": "geojson", "detected_mime": "application/geo+json",
                "format_confidence": 1.0, "sha256": checksum, "size_bytes": len(data),
                "publication_date": scene.acquisition_datetime[:10],
                "retrieved_at": datetime.now(timezone.utc).isoformat(), "region_hint": "Ile-Balkhash",
                "status": "received", "metadata": provenance}
    (manifest_root / f"{artifact_id}.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return provenance


def list_artifacts(*, root: Path = DERIVED_ROOT) -> list[dict]:
    folder = root / "derived_vectors"
    if not folder.exists():
        return []
    result = []
    for path in sorted(folder.glob("eo-*.provenance.json"))[:200]:
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            public = {key: item.get(key) for key in (
                "artifact_id", "canonical_entity", "source_scene_ids", "operation",
                "created_at", "crs", "checksum_sha256", "parameters",
                "scientific_details", "source_url",
            )}
            try:
                from .catalog import catalog
                rows, _ = catalog.observations(include_history=True, limit=500)
                current = next((row for row in rows
                                if row.get("derived_artifact_id") == item.get("artifact_id")), None)
                if current:
                    public.update({key: current.get(key) for key in (
                        "processing_run_id", "method_version", "quality_status",
                        "scientific_validation_status", "measurement_scope",
                    )})
            except (OSError, ValueError):
                pass
            result.append(public)
        except (OSError, ValueError):
            continue
    return result


def read_artifact(artifact_id: str, *, root: Path = DERIVED_ROOT) -> dict:
    if not artifact_id.startswith("eo-") or len(artifact_id) != 27 or not all(c in "0123456789abcdef" for c in artifact_id[3:]):
        raise ValueError("INVALID_ARTIFACT_ID")
    path = root / "derived_vectors" / f"{artifact_id}.geojson"
    return json.loads(path.read_text(encoding="utf-8"))


def save_comparison(execution: dict, *, root: Path = DERIVED_ROOT) -> dict:
    observations = execution.get("observations") or []
    if len(observations) != 2 or not execution.get("comparison"):
        raise ValueError("TWO_REAL_OBSERVATIONS_REQUIRED")
    ids = [item["computation"]["computation_id"] for item in observations]
    comparison_id = "eo-compare-" + hashlib.sha256("|".join(ids).encode()).hexdigest()[:20]
    payload = {"comparison_id": comparison_id, "entity_iri": execution["entity_iri"],
               "geometry_id": execution["geometry_id"],
               "observations": [{"scene": item["scene"], "area_m2": item["area_m2"],
                                 "area_km2": item["area_km2"], "valid_pixel_ratio": item["valid_pixel_ratio"],
                                 "artifact_id": (item.get("artifact") or {}).get("artifact_id")}
                                for item in observations],
               "comparison": execution["comparison"],
               "scientific_analysis": execution.get("scientific_analysis"),
               "cross_store": execution.get("cross_store"),
               "created_at": datetime.now(timezone.utc).isoformat()}
    folder = root / "comparisons"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{comparison_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def list_comparisons(*, root: Path = DERIVED_ROOT) -> list[dict]:
    folder = root / "comparisons"
    if not folder.exists():
        return []
    result = []
    for path in sorted(folder.glob("eo-compare-*.json"))[:100]:
        try:
            result.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return result
