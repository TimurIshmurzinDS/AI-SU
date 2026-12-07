from shapely.geometry import box,Polygon,MultiPolygon
import pytest
from scripts.package_balkhash_alakol_scope import coordinate_equal,member_point

def test_geometry_readback_allows_only_lossless_container_promotion():
    p=box(1,1,2,2)
    assert coordinate_equal(p,MultiPolygon([p]))
    assert not coordinate_equal(p,box(1,1,2,2.0001))

def test_point_requires_reviewed_coordinates_inside_boundary():
    basin=box(70,40,80,50)
    assert member_point({'evidence':{}},basin)is None
    assert member_point({'evidence':{'coordinates':[81,45]}},basin)is None
    assert member_point({'evidence':{'original_point_evidence':{'longitude':75,'latitude':45}}},basin).x==75

@pytest.mark.parametrize('coords',[[75,float('nan')],[True,45],[75,100],[181,45]])
def test_invalid_point_coordinates_never_enter_package(coords):
    with pytest.raises(ValueError):member_point({'evidence':{'coordinates':coords}},box(70,40,80,50))
