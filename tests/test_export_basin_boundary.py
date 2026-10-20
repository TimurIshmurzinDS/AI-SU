import json
import struct
from pathlib import Path

from scripts.export_basin_boundary import (
    export,
    export_validated_basin_publication,
    read_polygons,
    write_geometry_dbf,
)


def test_local_basin_shape_is_exported_as_wgs84(tmp_path: Path):
    polygons = read_polygons()
    destination = tmp_path / "basin.geojson"

    count = export(destination=destination)
    payload = json.loads(destination.read_text(encoding="utf-8"))

    assert count == len(polygons) == 13
    geometry = payload["features"][0]["geometry"]
    assert geometry["type"] == "MultiPolygon"
    assert payload["features"][0]["properties"]["label"] == "Иле–Балхашский бассейн"
    points = [point for polygon in geometry["coordinates"] for ring in polygon for point in ring]
    assert min(point[0] for point in points) > 72
    assert max(point[0] for point in points) < 84
    assert min(point[1] for point in points) > 42
    assert max(point[1] for point in points) < 50


def test_geometry_only_dbf_is_aligned_with_shape_records(tmp_path: Path):
    destination = tmp_path / "basin_data.dbf"
    count = write_geometry_dbf(destination=destination)
    payload = destination.read_bytes()

    assert count == 6
    assert struct.unpack("<I", payload[4:8])[0] == count
    assert struct.unpack("<H", payload[8:10])[0] == 65
    assert b"SOURCE_ID" in payload[:65]


def test_validated_national_publication_export_preserves_provenance(tmp_path: Path):
    source = tmp_path / "reviewed.geojson"
    destination = tmp_path / "published.geojson"
    basin_ids = [
        "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
        "NURA_SARYSU", "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
    ]
    source.write_text(json.dumps({
        "type": "FeatureCollection",
        "metadata": {
            "source_asset_id": "order-1-od",
            "source_checksum": "a" * 64,
            "source_url": "https://www.gov.kz/org/maidd/documents/details/744463",
            "source_version": "Order No. 1-OD/2024-07-23",
            "derivation_method": "OFFICIAL_TEXT_DERIVED_GEOMETRY",
            "review_status": "VALIDATED",
            "reviewers": ["one", "two"],
            "crs": "EPSG:4326",
        },
        "features": [{
            "type": "Feature", "id": basin_id,
            "properties": {"basin_id": basin_id, "aliases": [basin_id], "source_locator": basin_id},
            "geometry": {"type": "Polygon", "coordinates": [[[70, 45], [71, 45], [71, 46], [70, 46], [70, 45]]]},
        } for basin_id in basin_ids],
    }), encoding="utf-8")

    result = export_validated_basin_publication(source, destination)
    published = json.loads(destination.read_text(encoding="utf-8"))

    assert result["feature_count"] == 8
    assert result["source_checksum"] == "a" * 64
    assert published["metadata"]["review_status"] == "VALIDATED"
