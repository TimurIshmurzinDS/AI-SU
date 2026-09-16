import json
from pathlib import Path

from scripts.export_basin_boundary import export, read_polygons


def test_local_basin_shape_is_exported_as_wgs84(tmp_path: Path):
    polygons = read_polygons()
    destination = tmp_path / "basin.geojson"

    count = export(destination=destination)
    payload = json.loads(destination.read_text(encoding="utf-8"))

    assert count == len(polygons) == 13
    geometry = payload["features"][0]["geometry"]
    assert geometry["type"] == "MultiPolygon"
    points = [point for polygon in geometry["coordinates"] for ring in polygon for point in ring]
    assert min(point[0] for point in points) > 72
    assert max(point[0] for point in points) < 84
    assert min(point[1] for point in points) > 42
    assert max(point[1] for point in points) < 50
