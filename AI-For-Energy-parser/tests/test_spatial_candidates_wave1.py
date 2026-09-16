from shapely.geometry import Point, Polygon

from src.hydrography.spatial_candidates import evaluate_polygon_candidate


def candidate(geometry, point=None):
    return evaluate_polygon_candidate(
        geometry, source_asset_id="asset_1", source_dataset="HydroLAKES",
        source_feature_id="123", crs="EPSG:4326",
        canonical_entity_id="ent_1", canonical_point=point,
    )


def test_point_cannot_become_reservoir_polygon():
    result = candidate(Point(78.9, 43.0))
    assert result.validation_status == "REJECTED"
    assert result.rejection_reason == "NOT_POLYGON"


def test_polygon_inside_only_remains_candidate_not_canonical():
    result = candidate(Polygon([(78.8, 42.9), (79, 42.9), (79, 43.1), (78.8, 43.1)]), (78.9, 43))
    assert result.point_inside is True
    assert result.validation_status == "CANDIDATE"


def test_invalid_polygon_is_not_silently_repaired():
    result = candidate(Polygon([(0, 0), (1, 1), (0, 1), (1, 0)]))
    assert result.validation_status == "REJECTED"
    assert result.rejection_reason == "INVALID_OGC_GEOMETRY"
