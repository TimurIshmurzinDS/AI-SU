"""Bounded Wave C command; validated basin provenance is mandatory."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

from shapely.geometry import shape

from src.core.config import settings
from src.eo.catalog import register_stac_response
from src.storage.catalog import AssetCatalog


def validated_basin(asset_id: str) -> dict:
    asset = AssetCatalog().find_asset(asset_id)
    metadata = asset.metadata or {}
    if metadata.get("validation_status") != "VALIDATED" or metadata.get("geometry_role") != "PHYSICAL_GEOMETRY":
        raise ValueError("VALIDATED_BASIN_PROVENANCE_REQUIRED")
    source = Path(str(metadata.get("geometry_path") or "")).resolve()
    allowed = (settings.storage_root / "bronze").resolve()
    if not source.is_relative_to(allowed) or not source.is_file():
        raise ValueError("VALIDATED_BASIN_GEOMETRY_PATH_REQUIRED")
    geometry = json.loads(source.read_text(encoding="utf-8"))
    if geometry.get("type") == "Feature":
        geometry = geometry["geometry"]
    if hashlib.sha256(shape(geometry).wkb).hexdigest() != metadata.get("geometry_sha256"):
        raise ValueError("VALIDATED_BASIN_GEOMETRY_CHECKSUM_MISMATCH")
    return geometry


def main() -> None:
    parser = argparse.ArgumentParser(description="Register bounded CDSE STAC metadata in parser Raw/Bronze")
    parser.add_argument("--basin-source-asset-id", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required for external discovery")
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    if end < start or (end - start).days > 366 or not 1 <= args.limit <= 12:
        parser.error("one bounded year and at most 12 scenes are allowed")
    geometry = validated_basin(args.basin_source_asset_id)  # Fail before network.
    print("Source: Copernicus Data Space; domain: stac.dataspace.copernicus.eu")
    print("Estimated requests: 1 STAC search; raster asset requests: 0")
    print("Estimated download: STAC JSON only, at most 12 items; exact bytes unknown")
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from backend.eo.config import load_eo_config
    from backend.eo.provider import CopernicusDataSpaceAdapter
    config = load_eo_config()
    adapter = CopernicusDataSpaceAdapter(enabled=config.enabled, config=config)
    response = adapter.search_raw_items(geometry, args.start, args.end, args.limit)
    result = register_stac_response(
        response, request_parameters={"start": args.start, "end": args.end,
                                      "limit": args.limit, "collection": "sentinel-2-l2a"},
        validated_basin_geometry=geometry,
        source_geometry_asset_id=args.basin_source_asset_id,
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
