import copy
import json
import shutil
from pathlib import Path
import pytest
from shapely.geometry import shape
from backend.analytics import basin_geometry_revision as revision

ROOT = Path(__file__).resolve().parents[1]


def feature():
    rows = json.loads((ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson').read_text())['features']
    row = next(r for r in rows if r['properties']['HYBAS_ID'] == 4070247130)
    return {'geometry': row['geometry'], 'properties': {
        'feature_type': 'subbasin_l7', 'source_feature_id': '4070247130',
        'boundary_sha256': '7806178b0d8351373359e53dbd7c194eac0df9ebcd1ea7d209ce0a5b1374440b',
        'source_sha256': '3ad218066cc141afe1fceb9bcf64005c1a70ad739c438ef82bebac76f52ea2d7',
        'geoai_context': [{'boundary_sha256': 'original', 'value_numeric': 0.7}]}}


def test_projection_repairs_display_and_preserves_context_provenance():
    f = feature(); before = copy.deepcopy(f['properties'])
    revision.apply_geometry_revision([f])
    assert shape(f['geometry']).is_valid
    assert all(f['properties'][k] == v for k, v in before.items())
    assert f['properties']['geometry_revision']['status'] == 'APPLIED_DISPLAY_ONLY'


@pytest.mark.parametrize('change', ['geometry', 'boundary', 'source'])
def test_mismatched_source_is_never_repaired(change):
    f = feature()
    if change == 'geometry':
        f['geometry']['coordinates'][0][0][0] += 0.01
    else:
        f['properties']['boundary_sha256' if change == 'boundary' else 'source_sha256'] = 'stale'
    original = copy.deepcopy(f['geometry'])
    revision.apply_geometry_revision([f])
    assert f['geometry'] == original
    assert f['properties']['geometry_revision']['status'] == 'NOT_APPLIED_SOURCE_MISMATCH'


def test_stale_proof_fails_closed(tmp_path):
    f = feature(); original = copy.deepcopy(f['geometry'])
    (tmp_path/'ili-balkhash-l7-repaired-v1.proof.json').write_text('{}')
    revision.apply_geometry_revision([f], base=tmp_path)
    assert f['geometry'] == original
    assert f['properties']['geometry_revision']['status'] == 'NOT_APPLIED_INVALID_PROOF'


def test_unreviewed_tiny_coordinate_change_is_not_tolerated():
    f = feature()
    f['geometry']['coordinates'][0][0][0] += 1e-13
    original = copy.deepcopy(f['geometry'])
    revision.apply_geometry_revision([f])
    assert f['geometry'] == original
    assert f['properties']['geometry_revision']['status'] == 'NOT_APPLIED_SOURCE_MISMATCH'


def test_modified_derivative_fails_closed(tmp_path):
    for name in (revision.PROOF_FILE, revision.SERIALIZATION_PROOF):
        shutil.copyfile(revision.BASE/name, tmp_path/name)
    proof = json.loads((tmp_path/revision.PROOF_FILE).read_text())
    (tmp_path/proof['derivative_file']).write_text('{}')
    f = feature(); original = copy.deepcopy(f['geometry'])
    revision.apply_geometry_revision([f], base=tmp_path)
    assert f['geometry'] == original
    assert f['properties']['geometry_revision']['status'] == 'NOT_APPLIED_INVALID_PROOF'
