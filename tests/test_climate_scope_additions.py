from scripts import build_basin_climate as climate


def test_additions_use_provider_identity_not_station_name():
    features = [{'properties': {'station_id': '1', 'archive_name': 'same'}},
                {'properties': {'station_id': '2', 'archive_name': 'same'}}]
    assert climate.additional_stations(features, {'1'}) == [features[1]]


def test_duplicate_provider_identity_rejected():
    import pytest
    with pytest.raises(ValueError, match='Duplicate'):
        climate.additional_stations([{'properties': {'station_id': '1'}}] * 2, set())
