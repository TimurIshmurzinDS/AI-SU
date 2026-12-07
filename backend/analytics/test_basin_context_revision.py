"""A map revision hides only its own matching archived product."""
import json

import pytest
from sqlalchemy import create_engine, text

from backend.analytics.basin_reference import SCOPE_ID, basin_reference


@pytest.mark.parametrize('change,replaces', [
    ({}, True),
    ({'scope_id': 'foreign'}, False),
    ({'reference_feature_id': 'HydroBASINS:2'}, False),
    ({'boundary_sha256': 'stale'}, False),
    ({'metric': 'other_metric'}, False),
    ({'unit': 'other_unit'}, False),
    ({'period_end': '2023-09-30'}, False),
    ({'display_on_map': False}, False),
    ({'missing_document': True}, False),
])
def test_revision_keeps_archive_and_respects_evidence_identity(change, replaces):
    db = create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('''CREATE TABLE reviewed_basin_reference_feature (
            scope_id TEXT,reference_feature_id TEXT,source_name TEXT,source_feature_id TEXT,
            feature_type TEXT,geometry JSON,properties JSON,source_asset_id TEXT,
            source_sha256 TEXT,boundary_sha256 TEXT,membership_method TEXT)'''))
        c.execute(text('''INSERT INTO reviewed_basin_reference_feature VALUES
            (:scope,'HydroBASINS:1','HydroBASINS','1','subbasin_l7',
             '{"type":"Point","coordinates":[80,44]}','{}','raw','sha','current','connected')'''), {'scope': SCOPE_ID})
        c.execute(text('CREATE TABLE dim_document(asset_id TEXT,source_url TEXT,sha256 TEXT)'))
        for asset in ['old', 'independent'] + ([] if change.get('missing_document') else ['new']):
            c.execute(text('INSERT INTO dim_document VALUES(:a,NULL,:a)'), {'a':asset})
        c.execute(text('''CREATE TABLE fact_basin_geoai_context (
            scope_id TEXT,reference_feature_id TEXT,metric TEXT,value_numeric REAL,unit TEXT,
            boundary_sha256 TEXT,metadata JSON,asset_id TEXT)'''))
        for asset in ['old', 'independent', 'new']:
            row = dict(scope_id=SCOPE_ID,reference_feature_id='HydroBASINS:1',metric='mndwi_mean',
                       unit='dimensionless',boundary_sha256='current',asset_id=asset)
            metadata = dict(period_start='2024-06-01',period_end='2024-09-30',display_on_map=True)
            if asset == 'new':
                metadata['supersedes_asset_id'] = 'old'
                row.update({k:v for k,v in change.items() if k in row})
                metadata.update({k:v for k,v in change.items() if k in metadata})
            c.execute(text('''INSERT INTO fact_basin_geoai_context VALUES
                (:scope_id,:reference_feature_id,:metric,0.2,:unit,:boundary_sha256,:metadata,:asset_id)'''),
                {**row,'metadata':json.dumps(metadata)})
    result = basin_reference(db, scope_id=SCOPE_ID, feature_type='subbasin_l7')
    assert result['optional_unavailable_sections'] == []
    assets = [r['asset_id'] for r in result['features'][0]['properties']['geoai_context']]
    assert ('old' not in assets) == replaces
    assert 'independent' in assets
    with db.connect() as c:
        assert c.execute(text('SELECT count(*) FROM fact_basin_geoai_context')).scalar_one() == 3
    db.dispose()
