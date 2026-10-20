"""Clip source-backed HydroSHEDS Asia archives into Bronze working subsets.

The bbox is a coarse spatial prefilter, not a lake shoreline or a semantic
Ile–Balkhash catchment boundary. No canonical/GDB mutation occurs here.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pyogrio
from shapely.geometry import shape
from shapely.ops import unary_union
from shapely.validation import make_valid

from src.core.config import settings
from src.storage.catalog import AssetCatalog


# Working region around the Ili–Balkhash/Alakol area. A later basin-ID
# selection must refine this before application publication.
WORKING_BBOX_WGS84 = (73.0, 40.5, 85.0, 47.5)
WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BASIN_BOUNDARY = (
    WORKSPACE_ROOT / "qgis" / "data" / "generated" / "basin_boundary.geojson"
)
DEFAULT_COUNTRY_BOUNDARY = (
    WORKSPACE_ROOT / "frontend" / "public" / "data" / "kazakhstan-map-mask.geojson"
)


def _country_boundary(payload: dict) -> tuple[object, str]:
    """Select the Kazakhstan polygon from either an admin file or display mask."""

    features = list(payload.get("features") or [])
    selected = [
        feature
        for feature in features
        if (
            (feature.get("properties") or {}).get("role") == "KAZAKHSTAN_BOUNDARY"
            or (
                (feature.get("properties") or {}).get("boundary_level") == "country"
                and (feature.get("properties") or {}).get("country_code") == "KZ"
            )
        )
    ]
    selection = "KAZAKHSTAN_BOUNDARY"
    if not selected and len(features) == 1:
        selected = features
        selection = "SINGLE_BOUNDARY_FEATURE"
    if not selected:
        raise ValueError("Kazakhstan country feature is missing from boundary publication")
    boundary = unary_union([shape(feature["geometry"]) for feature in selected])
    if boundary.is_empty or not boundary.is_valid:
        raise ValueError("Validated Kazakhstan boundary is empty or invalid")
    return boundary, selection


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


def extract_basin_subset(
    coarse_subset: str | Path,
    *,
    boundary_path: str | Path = DEFAULT_BASIN_BOUNDARY,
) -> dict:
    """Intersect a coarse reference subset with the validated basin polygon."""

    source = Path(coarse_subset)
    if not source.is_file() or not source.name.endswith("_bbox_subset.geojson"):
        raise ValueError("A derived *_bbox_subset.geojson is required")
    source_manifest_path = source.with_suffix(".json")
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    boundary_document = json.loads(Path(boundary_path).read_text(encoding="utf-8"))
    boundary = unary_union([
        shape(feature["geometry"])
        for feature in boundary_document.get("features", [])
    ])
    if boundary.is_empty or not boundary.is_valid:
        raise ValueError("Validated basin boundary is empty or invalid")

    frame = pyogrio.read_dataframe(source)
    if frame.crs is None or frame.crs.to_epsg() != 4326:
        raise ValueError("Expected coarse subset CRS EPSG:4326")
    invalid_source = ~frame.geometry.is_valid
    repaired_source_geometries = int(invalid_source.sum())
    if repaired_source_geometries:
        frame.loc[invalid_source, "geometry"] = frame.loc[invalid_source, "geometry"].apply(make_valid)
    selected = frame[frame.geometry.intersects(boundary)].copy()
    invalid_selected = ~selected.geometry.is_valid
    repaired_selected_geometries = int(invalid_selected.sum())
    if repaired_selected_geometries:
        selected.loc[invalid_selected, "geometry"] = selected.loc[invalid_selected, "geometry"].apply(make_valid)
    if not selected.geometry.is_valid.all():
        raise ValueError("Basin subset contains invalid geometries after make_valid")
    target = source.with_name(source.name.replace("_bbox_subset", "_basin_subset"))
    manifest_path = target.with_suffix(".json")
    pyogrio.write_dataframe(selected, target, driver="GeoJSON")
    geometry_counts = selected.geometry.geom_type.value_counts().to_dict()
    manifest = {
        **source_manifest,
        "parent_artifact_path": str(source.resolve()),
        "feature_count_before_basin_filter": len(frame),
        "feature_count": len(selected),
        "geometry_counts": geometry_counts,
        "scope_status": "ILE_BALKHASH_POLYGON_INTERSECTION",
        "spatial_predicate": "intersects",
        "geometry_validation": "shapely.make_valid",
        "repaired_source_geometries": repaired_source_geometries,
        "repaired_selected_geometries": repaired_selected_geometries,
        "boundary_source": "mapshape/basin_data.shp",
        "boundary_crs_source": "EPSG:3857",
        "boundary_crs_filter": "EPSG:4326",
        "artifact_path": str(target.resolve()),
        "artifact_bytes": target.stat().st_size,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest.pop("bbox_wgs84", None)
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def extract_country_subset(
    asset_id: str,
    *,
    boundary_path: str | Path = DEFAULT_COUNTRY_BOUNDARY,
    output_root: Path | None = None,
) -> dict:
    """Clip one immutable HydroSHEDS archive to validated Kazakhstan geometry."""

    asset = AssetCatalog().find_asset(asset_id)
    if not asset.stored_path or not asset.sha256 or asset.detected_format.value != "zip":
        raise ValueError("A registered Raw ZIP SourceAsset with checksum is required")
    layer, feature_id_field, level = source_layer(asset)
    archive_path = Path(asset.stored_path)
    if not archive_path.is_file():
        raise FileNotFoundError(archive_path)

    boundary_document = json.loads(Path(boundary_path).read_text(encoding="utf-8"))
    boundary, boundary_selection = _country_boundary(boundary_document)

    vsi_path = "/vsizip/" + archive_path.as_posix() + "/" + layer
    frame = pyogrio.read_dataframe(vsi_path, bbox=boundary.bounds)
    if frame.crs is None or frame.crs.to_epsg() != 4326:
        raise ValueError("Expected source CRS EPSG:4326")
    if feature_id_field not in frame.columns or frame[feature_id_field].duplicated().any():
        raise ValueError("Missing or duplicate stable source feature IDs")

    frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty].copy()
    invalid_source = ~frame.geometry.is_valid
    repaired_source_geometries = int(invalid_source.sum())
    if repaired_source_geometries:
        frame.loc[invalid_source, "geometry"] = frame.loc[invalid_source, "geometry"].apply(make_valid)
    selected = frame[frame.geometry.intersects(boundary)].copy()
    selected["geometry"] = selected.geometry.intersection(boundary)
    selected = selected[selected.geometry.notna() & ~selected.geometry.is_empty]
    if not selected.geometry.is_valid.all():
        raise ValueError("Kazakhstan subset contains invalid geometries after clipping")

    root = output_root or settings.bronze_dir / "derived" / "hydro_kazakhstan"
    root.mkdir(parents=True, exist_ok=True)
    stem = f"{asset.asset_id}_kazakhstan_subset"
    target = root / f"{stem}.geojson"
    manifest_path = root / f"{stem}.json"
    if target.exists() or manifest_path.exists():
        raise FileExistsError(f"Derived subset already exists: {stem}")
    pyogrio.write_dataframe(selected, target, driver="GeoJSON")
    manifest = {
        "source_asset_id": asset.asset_id,
        "source_name": asset.source_name,
        "source_sha256": asset.sha256,
        "source_url": asset.source_url,
        "dataset_version": (asset.metadata.get("discovery_metadata") or {}).get("dataset_version"),
        "hydrobasins_level": level,
        "feature_id_field": feature_id_field,
        "feature_count_before_country_filter": len(frame),
        "feature_count": len(selected),
        "geometry_counts": selected.geometry.geom_type.value_counts().to_dict(),
        "scope_status": "KAZAKHSTAN_BOUNDARY_INTERSECTION",
        "spatial_predicate": "intersection",
        "geometry_validation": "shapely.make_valid_then_clip",
        "repaired_source_geometries": repaired_source_geometries,
        "boundary_source": str(Path(boundary_path)),
        "boundary_selection": boundary_selection,
        "boundary_crs_filter": "EPSG:4326",
        "artifact_path": str(target.resolve()),
        "artifact_bytes": target.stat().st_size,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--basin-subset", type=Path, nargs="+")
    args = parser.parse_args()
    if not args.basin_subset:
        parser.error("--basin-subset is required")
    results = [extract_basin_subset(path) for path in args.basin_subset]
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
