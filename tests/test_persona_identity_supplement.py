import pytest
from scripts.normalize_persona_identity_supplement import validate_candidate


def test_exact_identity_only():
    p = {'station_id': '1', 'source_station_name': 'Station', 'entity_id': 'ent_1', 'coordinates': [1, 2]}
    station = {'canonical_entity_id': 'ent_1', 'coordinates': [1, 2]}
    validate_candidate(p, {'station': {'1'}}, {'1': station})
    with pytest.raises(ValueError):
        validate_candidate(p, {'station': {'1', '2'}}, {'1': station})
    with pytest.raises(ValueError):
        validate_candidate(p, {'station': {'1'}}, {'1': {**station, 'coordinates': [2, 2]}})
