import hashlib
import pytest
from scripts.build_basin_geoai_bundle import verified_file, verified_zone_records


def test_bundle_rejects_modified_artifact(tmp_path):
    path = tmp_path / 'test.json'
    path.write_bytes(b'original')
    expected = hashlib.sha256(b'original').hexdigest()
    assert verified_file(tmp_path, 'test.json', expected) == path
    path.write_bytes(b'modified')
    with pytest.raises(ValueError, match='checksum'):
        verified_file(tmp_path, 'test.json', expected)


def test_bundle_rejects_missing_duplicate_and_foreign_zones():
    rows = [{'zone_id': 'a'}, {'zone_id': 'b'}, {'zone_id': 'ili-balkhash-full-basin'}]
    assert len(verified_zone_records(rows, {'a','b'})) == 2
    for wrong in [rows[:1], rows + [rows[0]], rows + [{'zone_id':'outside'}]]:
        with pytest.raises(ValueError, match='zone'):
            verified_zone_records(wrong, {'a','b'})
