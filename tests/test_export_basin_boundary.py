import json
import struct
from pathlib import Path

from scripts.export_basin_boundary import export, read_polygons, write_geometry_dbf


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
