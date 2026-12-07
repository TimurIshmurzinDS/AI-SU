import pytest
from shapely.geometry import box, shape, Polygon
from scripts.build_basin_osm_context import element_geometry, select_features, validate_response


def way(ref, points, tags=None):
    return {'type': 'way', 'id': ref, 'tags': tags or {'waterway': 'dam'},
            'geometry': [{'lon': x, 'lat': y} for x, y in points]}


def test_clip_crossing_way_and_reject_bbox_hole():
    basin = Polygon([(0,0),(4,0),(4,4),(0,4)], holes=[[(1,1),(3,1),(3,3),(1,3)]])
    rows = [way(1,[(-1,.5),(5,.5)]), {'type':'node','id':2,'lon':2,'lat':2,'tags':{'place':'town'}}]
    features, skipped = select_features(rows, basin)
    assert len(features) == 1
    assert shape(features[0]['geometry']).bounds == (0,.5,4,.5)
    assert features[0]['properties']['geometry_clipped']
    assert skipped == []


def test_relation_assembles_split_outer_and_subtracts_inner():
    relation = {'type':'relation','id':3,'tags':{'type':'multipolygon','water':'reservoir'}, 'members':[
        {**way(1,[(0,0),(4,0),(4,4)]),'role':'outer'},
        {**way(2,[(4,4),(0,4),(0,0)]),'role':'outer'},
        {**way(3,[(1,1),(3,1),(3,3),(1,3),(1,1)]),'role':'inner'}]}
    assert element_geometry(relation).area == 12


def test_partial_relation_is_rejected_instead_of_synthetic_center():
    bad = {'type':'relation','id':5,'tags':{'type':'multipolygon'},'members':[{'type':'way','ref':1,'role':'outer'}]}
    features, skipped = select_features([bad], box(0,0,4,4))
    assert features == []
    assert len(skipped) == 1


def test_overpass_runtime_remark_is_failure_even_with_elements():
    with pytest.raises(ValueError):
        validate_response({'elements': [], 'remark': 'runtime error: Query timed out'})


def test_open_reservoir_way_is_not_closed_by_inventing_segment():
    with pytest.raises(ValueError):
        element_geometry(way(9,[(0,0),(4,0),(4,4)],{'water':'reservoir'}))


def test_closed_settlement_way_is_area_unless_explicit_no():
    points = [(0,0),(4,0),(4,4),(0,4),(0,0)]
    assert element_geometry(way(8, points, {'place':'village'})).area == 16
    assert element_geometry(way(8, points, {'place':'village','area':'no'})).geom_type == 'LineString'
