import pandas as pd
from shapely.geometry import box
from scripts.review_full_basin_scope import connected_selection,contains_coordinate,SINK


def test_virtual_sink_same_main_basin_is_not_connected():
    frame=pd.DataFrame({'MAIN_BAS':[SINK,SINK,999],'NEXT_SINK':[SINK,123,999]})
    assert list(connected_selection(frame).index)==[0]


def test_coordinates_require_geometry_membership_and_valid_values():
    boundary=box(72,42,85,49)
    assert contains_coordinate(boundary,80,45)
    assert not contains_coordinate(boundary,90,45)
    assert not contains_coordinate(boundary,None,45)
