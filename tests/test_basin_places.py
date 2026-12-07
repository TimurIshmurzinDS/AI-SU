from shapely.geometry import box,Point,mapping
from scripts.build_basin_places import assign_zone


def test_point_is_assigned_only_inside_full_basin():
    zones=[('b',box(1,0,2,1)),('a',box(0,0,1,1))]
    assert assign_zone(Point(.5,.5),zones)=='a'
    assert assign_zone(Point(4,4),zones) is None


def test_boundary_point_has_one_deterministic_zone():
    zones=[('b',box(1,0,2,1)),('a',box(0,0,1,1))]
    assert assign_zone(Point(1,.5),zones)=='a'
