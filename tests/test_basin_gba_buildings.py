import pytest
from scripts.build_basin_gba_buildings import tile_bounds, to_wgs84
from shapely.geometry import box, mapping
from shapely.ops import transform
from pyproj import Transformer


def test_gba_filename_uses_north_before_south():
    assert tile_bounds('asiawest/e080_n45_e085_n40.geojson')==(80,40,85,45)
    assert tile_bounds('README.md') is None


def test_provider_crs_override_reprojects_metres_not_geojson_label():
    projected=transform(Transformer.from_crs(4326,3857,always_xy=True).transform,box(80,43,81,44))
    assert to_wgs84(mapping(projected)).bounds==pytest.approx((80,43,81,44))


def test_transformed_invalid_polygon_is_reported_not_published(monkeypatch):
    import scripts.build_basin_gba_buildings as mod
    from shapely.geometry import Polygon
    monkeypatch.setattr(mod,'to_wgs84',lambda geometry: Polygon([(0,0),(2,2),(2,0),(0,2),(0,0)]))
    geom,error=mod.reproject_and_clip({'geometry':mapping(box(0,0,1,1))},box(0,0,3,3))
    assert geom is None
    assert 'Invalid' in error
