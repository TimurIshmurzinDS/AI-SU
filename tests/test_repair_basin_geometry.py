import pytest
from shapely.geometry import Polygon, box
from scripts import repair_basin_geometry as repair


def test_valid_geometry_is_not_reencoded():
    g = box(0, 0, 2, 2)
    assert repair.repair_polygon(g) is g


def test_self_touch_repaired_without_moving_boundary():
    g = Polygon([(0,0),(1,1),(0,2),(2,2),(1,1),(2,0),(0,0)])
    assert not g.is_valid
    fixed = repair.repair_polygon(g)
    assert fixed.is_valid
    assert fixed.area == g.area
    assert fixed.hausdorff_distance(g) == 0


def test_collapsed_nonpolygon_is_rejected():
    with pytest.raises(ValueError, match='polygon'):
        repair.repair_polygon(Polygon([(0,0),(1,0),(2,0),(0,0)]))
