"""Register bounded STAC metadata through SourceAsset Raw and Bronze stores."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from shapely.geometry import shape

from src.core.config import settings
from src.core.enums import SourceOrigin
from src.ingestion.service import IngestionService
from src.storage.catalog import AssetCatalog

STAC_ENDPOINT = "https://stac.dataspace.copernicus.eu/v1"
COLLECTION = "sentinel-2-l2a"


def _safe_assets(item: dict) -> dict:
    assets = {}
    for name, value in (item.get("assets") or {}).items():
        if not isinstance(value, dict) or not isinstance(value.get("href"), str):
            continue
        href = value["href"]
        parsed = urlparse(href)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            continue
        if parsed.scheme == "s3":
            trusted = parsed.netloc == "eodata" and parsed.path.startswith("/Sentinel-2/MSI/L2A/")
        else:
            trusted = parsed.scheme == "https" and parsed.hostname in {
                "eodata.dataspace.copernicus.eu", "zipper.dataspace.copernicus.eu"}
        if not trusted:
            continue
        assets[name] = {key: value[key] for key in ("href", "type", "roles", "eo:bands", "proj:epsg") if key in value}
    return assets


def normalize_stac_item(item: dict, *, source_asset_id: str, raw_checksum: str,
                        retrieved_at: str) -> dict:
    if item.get("collection") != COLLECTION or not item.get("id"):
        raise ValueError("INVALID_STAC_ITEM")
    properties = item.get("properties") or {}
    if not isinstance(properties.get("datetime"), str):
        raise ValueError("STAC_DATETIME_REQUIRED")
    geometry = shape(item.get("geometry"))
    if geometry.is_empty or not geometry.is_valid or geometry.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("INVALID_SCENE_FOOTPRINT")
    assets = _safe_assets(item)
    result = {
        "scene_id": item["id"], "source_asset_id": source_asset_id,
        "provider": "copernicus_dataspace", "collection": COLLECTION,
        "datetime": properties["datetime"], "geometry": item["geometry"],
        "geometry_role": "SENSOR_COVERAGE", "bbox": list(item.get("bbox") or geometry.bounds),
        "assets": assets, "available_bands": list(assets),
        "has_B03": "B03_10m" in assets, "has_B08": "B08_10m" in assets,
        "has_SCL": "SCL_20m" in assets, "asset_access_status": "UNVERIFIED",
        "source_stac_endpoint": STAC_ENDPOINT, "retrieved_at": retrieved_at,
        "raw_metadata_checksum": raw_checksum,
    }
    fields = {"platform": "platform", "instruments": "instrument", "eo:cloud_cover": "cloud_cover",
              "processing:level": "processing_level", "s2:mgrs_tile": "tile_id", "proj:epsg": "proj_epsg"}
    result.update({target: properties[key] for key, target in fields.items() if key in properties})
    return result


def register_stac_response(response: dict, *, request_parameters: dict,
                           validated_basin_geometry: dict, source_geometry_asset_id: str,
                           catalog_path: Path | None = None,
                           ingestion_service: IngestionService | None = None) -> dict:
    """Only scene footprints intersecting a validated, source-backed basin enter Bronze."""
    if not source_geometry_asset_id:
        raise ValueError("VALIDATED_BASIN_SOURCE_ASSET_REQUIRED")
    basin = shape(validated_basin_geometry)
    if basin.is_empty or not basin.is_valid or basin.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("VALIDATED_BASIN_POLYGON_REQUIRED")
    basin_asset = AssetCatalog().find_asset(source_geometry_asset_id)
    basin_metadata = basin_asset.metadata or {}
    basin_checksum = hashlib.sha256(basin.wkb).hexdigest()
    if (basin_metadata.get("validation_status") != "VALIDATED"
            or basin_metadata.get("geometry_role") != "PHYSICAL_GEOMETRY"
            or basin_metadata.get("geometry_sha256") != basin_checksum):
        raise ValueError("VALIDATED_BASIN_PROVENANCE_REQUIRED")
    if not isinstance(response.get("features"), list) or len(response["features"]) > 12:
        raise ValueError("BOUNDED_STAC_RESPONSE_REQUIRED")
    raw_bytes = json.dumps(response, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    checksum = hashlib.sha256(raw_bytes).hexdigest()
    source_url = STAC_ENDPOINT + "/search"
    existing = next((asset for asset in AssetCatalog().find_by_source("Copernicus Data Space")
                     if asset.sha256 == checksum and asset.source_url == source_url), None)
    if existing:
        asset = existing
    else:
        settings.temp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix="stac_", suffix=".json", dir=settings.temp_dir,
                                         delete=False) as stream:
            stream.write(raw_bytes)
            staging = Path(stream.name)
        try:
            asset = (ingestion_service or IngestionService()).ingest_local_file(
                staging, source_origin=SourceOrigin.API, source_name="Copernicus Data Space",
                source_url=source_url, region_hint="Ile-Balkhash",
                extra_metadata={"source_type": "EARTH_OBSERVATION_CATALOG",
                                "collection": COLLECTION, "request_parameters": request_parameters,
                                "basin_source_asset_id": source_geometry_asset_id,
                                "provider_version_context": response.get("stac_version")},
            )
        finally:
            staging.unlink(missing_ok=True)
    destination = catalog_path or settings.bronze_dir / "eo_scenes" / "catalog.json"
    try:
        catalog = json.loads(destination.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        catalog = {"scenes": {}}
    before = len(catalog["scenes"])
    retrieved_at = asset.retrieved_at.isoformat()
    found = 0
    for item in response["features"]:
        try:
            record = normalize_stac_item(item, source_asset_id=asset.asset_id,
                                         raw_checksum=checksum, retrieved_at=retrieved_at)
            if not shape(record["geometry"]).intersects(basin):
                continue
            found += 1
            catalog["scenes"].setdefault(record["scene_id"], record)
        except (ValueError, TypeError, KeyError):
            continue
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, destination)
    return {"source_asset_id": asset.asset_id, "raw_checksum": checksum,
            "scenes_found": found, "scenes_registered": len(catalog["scenes"]) - before,
            "scenes_total": len(catalog["scenes"]), "retrieved_at": datetime.now(timezone.utc).isoformat()}
