import pytest
from shapely.geometry import box
from scripts.verify_archive_cleaning_inputs import reconcile_stations, checked_file


def station(code='123', coords=(1, 1)):
    return {'station_id': code, 'canonical_entity_id': 'ent_' + code,
            'canonical_name': 'Station', 'coordinates': list(coords)}


def test_registry_conflict_is_never_silently_overwritten():
    with pytest.raises(ValueError, match='Conflicting station identity'):
        reconcile_stations([[station()], [station(coords=(2, 2))]], box(0, 0, 3, 3))


def test_current_boundary_excludes_legacy_station_and_includes_boundary():
    result = reconcile_stations([[station(), station('outside', (8, 8)), station('edge', (0, 0))]], box(0, 0, 3, 3))
    assert result['123']['within_current_scope']
    assert result['edge']['within_current_scope']
    assert not result['outside']['within_current_scope']


def test_archive_path_may_not_escape_root(tmp_path):
    with pytest.raises(ValueError, match='escapes'):
        checked_file(tmp_path, '../elsewhere', 'fake')


def test_archive_sha_mismatch_is_rejected(tmp_path):
    (tmp_path / 'raw').write_bytes(b'changed')
    with pytest.raises(ValueError, match='SHA mismatch'):
        checked_file(tmp_path, 'raw', '0' * 64)
