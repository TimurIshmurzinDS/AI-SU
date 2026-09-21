import json

from src.scope.basin_geometry import point_in_ile_balkhash_basin


def _boundary(tmp_path):
    path = tmp_path / "boundary.geojson"
    path.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [70, 40], [90, 40], [90, 50], [70, 50], [70, 40],
                ], [
                    [75, 43], [76, 43], [76, 44], [75, 44], [75, 43],
                ]],
            },
            "properties": {},
        }],
    }), encoding="utf-8")
    return path


def test_point_membership_includes_boundary_and_excludes_holes(tmp_path):
    boundary = _boundary(tmp_path)
    assert point_in_ile_balkhash_basin(45, 80, boundary_path=boundary)
    assert point_in_ile_balkhash_basin(40, 70, boundary_path=boundary)
    assert not point_in_ile_balkhash_basin(43.5, 75.5, boundary_path=boundary)
    assert not point_in_ile_balkhash_basin(55, 80, boundary_path=boundary)
