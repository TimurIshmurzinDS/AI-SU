import json
import pytest
from sqlalchemy import create_engine,text
from backend.analytics.basin_reference import basin_reference


def test_exact_scope_paging_geometry_and_provenance():
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('''CREATE TABLE reviewed_basin_reference_feature (
            scope_id text,reference_feature_id text,source_name text,source_feature_id text,
            feature_type text,geometry json,properties json,source_asset_id text,source_sha256 text,
            boundary_sha256 text,membership_method text)'''))
        for identifier,scope in [('b','ili-balkhash-connected-v1'),('a','ili-balkhash-connected-v1'),('c','other')]:
            c.execute(text('''INSERT INTO reviewed_basin_reference_feature VALUES
                (:s,:i,'HydroRIVERS',:i,'river_reach',:g,'{}','asset','source-hash','boundary-hash','EXACT_HYBAS_L12')'''),
                {'s':scope,'i':identifier,'g':json.dumps({'type':'LineString','coordinates':[[75,45],[76,45]]})})
    result=basin_reference(db,limit=1)
    assert result['type']=='FeatureCollection' and result['count']==2 and result['has_more']
    assert result['features'][0]['id']=='a'
    assert result['features'][0]['properties']['source_sha256']=='source-hash'
    assert result['features'][0]['geometry']['type']=='LineString'
    assert basin_reference(db,limit=1,offset=1)['features'][0]['id']=='b'
    assert not basin_reference(db,limit=1,offset=1)['has_more']
    assert basin_reference(db,feature_type='lake_polygon')['count']==0
    db.dispose()


@pytest.mark.parametrize('kwargs',[{'limit':101},{'limit':0},{'offset':100001},{'offset':-1},
    {'feature_type':"river_reach' OR 1=1"},{'limit':True}])
def test_invalid_query_rejected_before_database_access(kwargs):
    with pytest.raises(ValueError):basin_reference(**kwargs)
