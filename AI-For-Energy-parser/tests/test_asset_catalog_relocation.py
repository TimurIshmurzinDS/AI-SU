import json
from datetime import datetime, timezone

from src.storage.catalog import AssetCatalog


def test_catalog_relocates_stale_absolute_stored_path(tmp_path):
    bronze = tmp_path / "bronze"
    manifests = bronze / "manifests" / "2026" / "01" / "01"
    object_dir = bronze / "objects" / "ab" / ("ab" + "1" * 62)
    manifests.mkdir(parents=True)
    object_dir.mkdir(parents=True)
    current_object = object_dir / "original.docx"
    current_object.write_bytes(b"local object")

    payload = {
        "asset_id": "asset_relocated",
        "ingestion_id": "ing_relocated",
        "source_origin": "auto_download",
        "original_filename": "bulletin.docx",
        "stored_path": r"C:\old-workspace\storage\bronze\objects\ab\original.docx",
        "source_name": "kazhydromet",
        "detected_format": "zip",
        "sha256": "ab" + "1" * 62,
        "retrieved_at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
        "status": "extracted",
    }
    (manifests / "ing_relocated.json").write_text(json.dumps(payload), encoding="utf-8")

    asset = AssetCatalog(manifests_root=bronze / "manifests").find_asset("asset_relocated")

    assert asset.stored_path == str(current_object.resolve())
