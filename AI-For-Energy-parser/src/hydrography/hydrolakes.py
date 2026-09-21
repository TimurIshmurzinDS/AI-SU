"""Acquire the official HydroLAKES polygon archive and derive a bounded subset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.core.enums import SourceOrigin
from src.hydrography.hydrosheds_ingest import extract_working_subset
from src.ingestion.service import IngestionService
from src.sources.automatic.downloader import HTTPDownloader
from src.storage.catalog import AssetCatalog


SOURCE_NAME = "HydroLAKES"
SOURCE_URL = "https://data.hydrosheds.org/file/hydrolakes/HydroLAKES_polys_v10_shp.zip"


def _existing_asset():
    assets = [
        asset for asset in AssetCatalog().find_by_source(SOURCE_NAME)
        if asset.source_url == SOURCE_URL and asset.stored_path
    ]
    return max(assets, key=lambda item: item.retrieved_at) if assets else None


def harvest(*, apply: bool) -> dict:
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

    subset = None
    expected_manifest = (
        Path("storage/bronze/derived/hydro_wave1")
        / f"{asset.asset_id}_bbox_subset.json"
    )
    if apply and not expected_manifest.exists():
        subset = extract_working_subset(asset.asset_id)
    elif expected_manifest.exists():
        subset = json.loads(expected_manifest.read_text(encoding="utf-8"))

    return {
        "apply": apply,
        "source": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "status": "READY" if subset else "RAW_READY",
        "downloaded": downloaded,
        "asset_id": asset.asset_id,
        "sha256": asset.sha256,
        "raw_bytes": asset.size_bytes,
        "subset": subset,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(harvest(apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
