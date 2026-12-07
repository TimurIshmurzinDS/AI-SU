import pytest
from shapely.geometry import box, Polygon, mapping
from scripts.build_basin_buildings import quadkey_bounds, select_tiles, clip_building, size_bytes


def test_quadkey_decode_preserves_leading_zeroes():
    assert quadkey_bounds('0') == pytest.approx((-180,0,0,85.0511287798066))
    assert quadkey_bounds('3') == pytest.approx((0,-85.0511287798066,180,0))
    with pytest.raises(ValueError):
        quadkey_bounds('42')


def test_tile_selection_not_country_filter_and_rejects_bbox_hole():
    rows=[{'QuadKey':'0','Location':'A'},{'QuadKey':'1','Location':'B'},{'QuadKey':'2','Location':'A'}]
    selected=select_tiles(rows,box(-10,10,10,20))
    assert len(selected)==2
    assert {r['Location'] for r in selected}=={'A','B'}


def test_building_clipping_uses_polygon_not_centroid_or_bbox():
    basin=Polygon([(0,0),(4,0),(4,4),(0,4)],holes=[[(1,1),(3,1),(3,3),(1,3)]])
    assert clip_building({'geometry':mapping(box(1.2,1.2,2,2))},basin) is None
    geom=clip_building({'geometry':mapping(box(-1,0,1,1))},basin)
    assert geom.area==1


def test_size_estimates_do_not_parse_mb_as_bytes():
    assert size_bytes('1.5MB')==1500000
    assert size_bytes('2KB')==2000
