from __future__ import annotations

import hashlib
import json

import pytest
from shapely.geometry import shape

from src.core.enums import SourceOrigin
from src.eo.catalog import register_stac_response
from src.ingestion.service import IngestionService
from src.ingestion.raw_store import RawStore


def test_stac_response_uses_raw_manifest_and_deduplicated_bronze(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    basin = {"type": "Polygon", "coordinates": [[[78, 42], [80, 42], [80, 44], [78, 44], [78, 42]]]}
    source = tmp_path / "basin.geojson"
    source.write_text(json.dumps(basin), encoding="utf-8")
    service = IngestionService()
    basin_asset = service.ingest_local_file(source, source_origin=SourceOrigin.LOCAL_FILE, source_name="HydroBASINS")
    basin_asset.metadata.update({"validation_status": "VALIDATED", "geometry_role": "PHYSICAL_GEOMETRY",
                                 "geometry_sha256": hashlib.sha256(shape(basin).wkb).hexdigest()})
    RawStore().write_manifest(basin_asset)
    footprint = {"type": "Polygon", "coordinates": [[[78.5, 42.5], [79, 42.5], [79, 43], [78.5, 43], [78.5, 42.5]]]}
    response = {"stac_version": "1.0.0", "features": [{
        "type": "Feature", "collection": "sentinel-2-l2a", "id": "S2-test-1",
        "geometry": footprint, "properties": {"datetime": "2025-05-01T00:00:00Z", "eo:cloud_cover": 5},
        "assets": {"B03_10m": {"href": "s3://eodata/Sentinel-2/MSI/L2A/2025/B03.jp2"},
                   "B08_10m": {"href": "s3://eodata/Sentinel-2/MSI/L2A/2025/B08.jp2"}},
    }]}
    args = {"response": response, "request_parameters": {"start": "2025-01-01", "end": "2025-12-31"},
            "validated_basin_geometry": basin, "source_geometry_asset_id": basin_asset.asset_id}
    first = register_stac_response(**args)
    second = register_stac_response(**args)
    assert first["scenes_registered"] == 1
    assert second["scenes_registered"] == 0
    assert second["source_asset_id"] == first["source_asset_id"]
    catalog = json.loads((tmp_path / "storage/bronze/eo_scenes/catalog.json").read_text(encoding="utf-8"))
    scene = catalog["scenes"]["S2-test-1"]
    assert scene["geometry_role"] == "SENSOR_COVERAGE"
    assert scene["has_B03"] and scene["has_B08"]
    assert scene["asset_access_status"] == "UNVERIFIED"


def test_stac_catalog_requires_validated_basin_before_writing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    basin = {"type": "Polygon", "coordinates": [[[78, 42], [80, 42], [80, 44], [78, 44], [78, 42]]]}
    with pytest.raises((KeyError, ValueError)):
        register_stac_response({"features": []}, request_parameters={},
                               validated_basin_geometry=basin, source_geometry_asset_id="asset-missing")
    assert not (tmp_path / "storage/bronze/eo_scenes/catalog.json").exists()
