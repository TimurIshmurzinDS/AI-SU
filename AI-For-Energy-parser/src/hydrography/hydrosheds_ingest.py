"""Clip source-backed HydroSHEDS Asia archives into Bronze working subsets.

The bbox is a coarse spatial prefilter, not a lake shoreline or a semantic
Ile–Balkhash catchment boundary. No canonical/GDB mutation occurs here.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pyogrio

from src.core.config import settings
from src.storage.catalog import AssetCatalog


# Working region around the Ili–Balkhash/Alakol area. A later basin-ID
# selection must refine this before application publication.
WORKING_BBOX_WGS84 = (73.0, 40.5, 85.0, 47.5)


def source_layer(asset) -> tuple[str, str, int | None]:
    name = asset.source_name or ""
    metadata = (asset.metadata.get("discovery_metadata") or {})
    if name == "HydroRIVERS":
        return "HydroRIVERS_v10_as_shp/HydroRIVERS_v10_as.shp", "HYRIV_ID", None
    if name == "HydroBASINS":
        level = metadata.get("hydrobasins_level")
        if level not in {7, 12}:
            raise ValueError("Only audited Asia HydroBASINS L7/L12 are supported")
        return f"hybas_as_lev{level:02d}_v1c.shp", "HYBAS_ID", level
    if name == "HydroLAKES":
        return "HydroLAKES_polys_v10_shp/HydroLAKES_polys_v10.shp", "Hylak_id", None
    raise ValueError(f"Unsupported HydroSHEDS source: {name}")


def extract_working_subset(
    asset_id: str, *, output_root: Path | None = None,
    bbox: tuple[float, float, float, float] = WORKING_BBOX_WGS84,
) -> dict:
    asset = AssetCatalog().find_asset(asset_id)
    if not asset.stored_path or not asset.sha256 or asset.detected_format.value != "zip":
        raise ValueError("A registered Raw ZIP SourceAsset with checksum is required")
    layer, feature_id_field, level = source_layer(asset)
    archive_path = Path(asset.stored_path)
    if not archive_path.is_file():
        raise FileNotFoundError(archive_path)
    vsi_path = "/vsizip/" + archive_path.as_posix() + "/" + layer
    frame = pyogrio.read_dataframe(vsi_path, bbox=bbox)
    if frame.crs is None or frame.crs.to_epsg() != 4326:
        raise ValueError("Expected source CRS EPSG:4326")
    if feature_id_field not in frame.columns or frame[feature_id_field].duplicated().any():
        raise ValueError("Missing or duplicate stable source feature IDs")
    frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty]
    root = output_root or settings.bronze_dir / "derived" / "hydro_wave1"
    root.mkdir(parents=True, exist_ok=True)
    stem = f"{asset.asset_id}_bbox_subset"
    target = root / f"{stem}.geojson"
    manifest_path = root / f"{stem}.json"
    # Do not overwrite a previously derived artifact. Source snapshots stay immutable.
    if target.exists() or manifest_path.exists():
        raise FileExistsError(f"Derived subset already exists: {stem}")
    pyogrio.write_dataframe(frame, target, driver="GeoJSON")
    geometry_counts = frame.geometry.geom_type.value_counts().to_dict()
    manifest = {
        "source_asset_id": asset.asset_id,
        "source_name": asset.source_name,
        "source_sha256": asset.sha256,
        "source_url": asset.source_url,
        "dataset_version": (asset.metadata.get("discovery_metadata") or {}).get("dataset_version"),
        "hydrobasins_level": level,
        "feature_id_field": feature_id_field,
        "feature_count": len(frame),
        "geometry_counts": geometry_counts,
        "bbox_wgs84": list(bbox),
        "scope_status": "COARSE_BBOX_SCREENING_ONLY",
        "crs": "EPSG:4326",
        "reference_discharge_role": "REFERENCE_DATASET_ESTIMATE" if asset.source_name == "HydroRIVERS" else None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifact_path": str(target.resolve()),
        "artifact_bytes": target.stat().st_size,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
