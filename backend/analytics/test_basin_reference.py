import json
import pytest
from sqlalchemy import create_engine,text
from backend.analytics.basin_reference import basin_reference
from functools import partial
basin_reference=partial(basin_reference,scope_id='ili-balkhash-connected-v1')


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


def test_unavailable_dwh_uses_verified_local_l7_only(tmp_path,monkeypatch):
    import hashlib
    from backend.analytics import basin_reference as module
    boundary='boundary'
    layer=tmp_path/'zones.geojson'
    layer.write_text(json.dumps({'type':'FeatureCollection','features':[{'type':'Feature','geometry':{'type':'Polygon','coordinates':[[[75,45],[76,45],[76,46],[75,45]]]},'properties':{'HYBAS_ID':4070050230}}]}))
    scope=tmp_path/'data/assessment_context';scope.mkdir(parents=True)
    (scope/'ili-balkhash-full-scope.json').write_text(json.dumps({'boundary':{'sha256':boundary}}))
    (scope/'ili-balkhash-full-reference.json').write_text(json.dumps({'boundary_sha256':boundary,'artifacts':[{'source_name':'HydroBASINS','level':7,'path':'zones.geojson','sha256':hashlib.sha256(layer.read_bytes()).hexdigest(),'count':1,'source_asset_id':'source','source_sha256':'raw','membership_method':'connected'}]}))
    monkeypatch.setattr(module,'ROOT',tmp_path)
    db=create_engine('sqlite://')
    result=module.basin_reference(db,scope_id='ili-balkhash-connected-v1',feature_type='subbasin_l7')
    assert result['status']=='local_verified_publication'
    assert result['storage_origin']=='LOCAL_ARCHIVE_NOT_LIVE_DWH'
    assert result['features'][0]['id']=='HydroBASINS:4070050230'
    assert not result['features'][0]['properties'].get('canonical_entity_id')
    layer.write_text('{}')
    assert module.basin_reference(db,scope_id='ili-balkhash-connected-v1',feature_type='subbasin_l7')['status']=='unavailable'


def test_dwh_connection_has_bounded_timeout(monkeypatch):
    from backend.analytics import service
    calls=[]
    monkeypatch.setenv('DWH_DATABASE_URL','postgresql+psycopg://fixture@localhost/test')
    monkeypatch.setattr(service,'create_engine',lambda *a,**k:calls.append(k))
    service.engine()
    assert calls[0]['connect_args']['connect_timeout']==5
