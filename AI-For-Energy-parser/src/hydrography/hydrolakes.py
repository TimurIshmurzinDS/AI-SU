"""Acquire the official HydroLAKES polygon archive and derive a bounded subset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.core.enums import SourceOrigin
from src.hydrography.hydrosheds_ingest import (
    DEFAULT_COUNTRY_BOUNDARY,
    extract_basin_subset,
    extract_country_subset,
    extract_working_subset,
)
from src.ingestion.service import IngestionService
from src.sources.automatic.downloader import HTTPDownloader
from src.storage.catalog import AssetCatalog
from src.canonical.entity_registry import EntityRegistry, _identity_name_key


SOURCE_NAME = "HydroLAKES"
SOURCE_URL = "https://data.hydrosheds.org/file/hydrolakes/HydroLAKES_polys_v10_shp.zip"


def resolve_named_basin_features() -> dict:
    """Attach uniquely named HydroLAKES features to curated basin waters.

    Unnamed polygons remain in the basin GIS reference layer; they are not
    promoted to thousands of low-value canonical entities.
    """
    root = Path("storage/bronze/derived/hydro_wave1")
    manifests = []
    for path in root.glob("*_basin_subset.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("source_name") == SOURCE_NAME:
            manifests.append((path, payload))
    if not manifests:
        raise RuntimeError("HYDROLAKES_BASIN_SUBSET_MISSING")
    manifest_path, manifest = max(manifests, key=lambda item: item[0].stat().st_mtime)
    geojson_path = manifest_path.with_suffix(".geojson")
    collection = json.loads(geojson_path.read_text(encoding="utf-8"))

    registry = EntityRegistry()
    name_index: dict[tuple[str, str], set[str]] = {}
    for entity in registry.all():
        if entity.entity_type not in {"lake", "reservoir"}:
            continue
        if (entity.metadata or {}).get("human_graph_hidden"):
            continue
        for name in [entity.canonical_name, *entity.aliases]:
            key = (entity.entity_type, _identity_name_key(entity.entity_type, name))
            name_index.setdefault(key, set()).add(entity.entity_id)

    named = matched = ambiguous = unmatched = 0
    records = []
    for feature in collection.get("features", []):
        props = feature.get("properties") or {}
        raw_name = str(props.get("Lake_name") or "").strip()
        if not raw_name or raw_name == "-999":
            continue
        named += 1
        entity_type = "reservoir" if int(props.get("Lake_type") or 1) == 2 else "lake"
        candidates = name_index.get((entity_type, _identity_name_key(entity_type, raw_name)), set())
        if len(candidates) != 1:
            ambiguous += int(len(candidates) > 1)
            unmatched += int(len(candidates) == 0)
            records.append({"name": raw_name, "status": "AMBIGUOUS" if candidates else "UNMATCHED"})
            continue
        existing = registry.entities[next(iter(candidates))]
        entity, _ = registry.get_or_create(
            raw_name=raw_name,
            identity_name=existing.canonical_name,
            entity_type=entity_type,
            region=existing.region,
            asset_id=str(manifest["source_asset_id"]),
            source_name=SOURCE_NAME,
            evidence_ids=[f"Hylak_id:{props.get('Hylak_id')}"] ,
            metadata_updates={
                "hydrolakes_id": props.get("Hylak_id"),
                "hydrolakes_area_km2": props.get("Lake_area"),
                "hydrolakes_volume_mcm": props.get("Vol_total"),
                "hydrolakes_elevation_m": props.get("Elevation"),
            },
        )
        matched += 1
        records.append({"name": raw_name, "entity_id": entity.entity_id, "status": "MATCHED"})

    registry.save()
    report = {
        "source_name": SOURCE_NAME,
        "source_asset_id": manifest["source_asset_id"],
        "basin_features": int(manifest.get("feature_count") or 0),
        "named_features": named,
        "canonical_matches": matched,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
        "unnamed_reference_features": int(manifest.get("feature_count") or 0) - named,
        "records": records,
    }
    output = Path("storage/orchestration/source_closure/hydrolakes_resolution.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _existing_asset():
    assets = [
        asset for asset in AssetCatalog().find_by_source(SOURCE_NAME)
        if asset.source_url == SOURCE_URL and asset.stored_path
    ]
    return max(assets, key=lambda item: item.retrieved_at) if assets else None


def harvest(
    *,
    apply: bool,
    output_root: Path | None = None,
    country_boundary: Path = DEFAULT_COUNTRY_BOUNDARY,
) -> dict:
    asset = _existing_asset()
    downloaded = False
    if asset is None:
        if not apply:
            return {
                "apply": False,
                "source": SOURCE_NAME,
                "source_url": SOURCE_URL,
                "status": "DOWNLOAD_REQUIRED",
            }
        download = HTTPDownloader(timeout=600).download(SOURCE_URL)
        asset = IngestionService().ingest_local_file(
            download.local_path,
            source_origin=SourceOrigin.AUTO_DOWNLOAD,
            source_name=SOURCE_NAME,
            source_url=SOURCE_URL,
            extra_metadata={
                "discovery_metadata": {
                    "dataset_version": "v1.0",
                    "dataset_role": "global_lake_polygon_reference",
                    "license": "CC BY 4.0",
                }
            },
        )
        downloaded = True

    subset_root = output_root or Path("storage/bronze/derived/hydro_wave1")
    country_manifest = subset_root / f"{asset.asset_id}_kazakhstan_subset.json"
    country_subset = None
    if apply and country_boundary.is_file() and not country_manifest.exists():
        country_subset = extract_country_subset(
            asset.asset_id,
            boundary_path=country_boundary,
            output_root=subset_root,
        )
    elif country_manifest.exists():
        country_subset = json.loads(country_manifest.read_text(encoding="utf-8"))

    subset = None
    bbox_manifest = subset_root / f"{asset.asset_id}_bbox_subset.json"
    basin_manifest = bbox_manifest.with_name(f"{asset.asset_id}_basin_subset.json")
    if apply and not bbox_manifest.exists():
        extract_working_subset(asset.asset_id)
    if apply and not basin_manifest.exists():
        extract_basin_subset(bbox_manifest.with_suffix(".geojson"))
    if basin_manifest.exists():
        subset = json.loads(basin_manifest.read_text(encoding="utf-8"))

    return {
        "apply": apply,
        "source": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "status": "READY_KAZAKHSTAN" if country_subset else "READY_EXACT_BASIN" if subset else "RAW_READY",
        "downloaded": downloaded,
        "asset_id": asset.asset_id,
        "sha256": asset.sha256,
        "raw_bytes": asset.size_bytes,
        "subset": subset,
        "country_subset": country_subset,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(harvest(apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
