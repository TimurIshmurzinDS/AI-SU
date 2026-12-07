import hashlib
import json
import pytest
from sqlalchemy import create_engine, text, event
from scripts.ingest_basin_geoai_context import ingest


def fixture(tmp_path):
    p=tmp_path/'grid.tif';p.write_bytes(b'verified-grid')
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE dim_source(source_id TEXT PRIMARY KEY,source_name TEXT UNIQUE,source_type TEXT,base_url TEXT,metadata JSON)'))
        c.execute(text('CREATE TABLE dim_document(asset_id TEXT PRIMARY KEY,source_id TEXT,original_filename TEXT,source_url TEXT,detected_format TEXT,sha256 TEXT,bronze_path TEXT,metadata JSON)'))
        c.execute(text('CREATE TABLE reviewed_basin_reference_feature(scope_id TEXT,reference_feature_id TEXT,boundary_sha256 TEXT,PRIMARY KEY(scope_id,reference_feature_id))'))
        c.execute(text("INSERT INTO reviewed_basin_reference_feature VALUES('scope','HydroBASINS:1','boundary')"))
    payload={'scope_id':'scope','boundary_sha256':'boundary','assets':[{'asset_id':'asset','path':'grid.tif','sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'source_url':'https://example.org/grid','metadata':{'resolution_m':300}}],
      'records':[{'reference_feature_id':'HydroBASINS:1','asset_id':'asset','metric':'dem_mean_elevation','value_numeric':321.,'unit':'m','metadata':{'measurement_basis':'GRID_DERIVED_CONTEXT'}}]}
    return db,payload


def test_dryrun_apply_repeat_and_conflict(tmp_path):
    db,payload=fixture(tmp_path)
    assert not ingest(payload,db,root=tmp_path)['applied']
    assert ingest(payload,db,root=tmp_path,apply=True)['inserted_context']==1
    assert ingest(payload,db,root=tmp_path,apply=True)['inserted_context']==0
    payload['records'][0]['value_numeric']=999
    with pytest.raises(ValueError,match='immutable'):
        ingest(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:assert c.execute(text('SELECT value_numeric FROM fact_basin_geoai_context')).scalar()==321


def test_new_kazakhstan_scope_uses_own_source_and_exact_replay(tmp_path):
    db,payload=fixture(tmp_path)
    payload['scope_id']='balkhash-alakol-kz-v1'
    with db.begin() as c:c.execute(text("UPDATE reviewed_basin_reference_feature SET scope_id='balkhash-alakol-kz-v1'"))
    assert ingest(payload,db,root=tmp_path,apply=True)['inserted_context']==1
    assert ingest(payload,db,root=tmp_path,apply=True)['inserted_context']==0
    with db.connect() as c:
        assert c.execute(text('SELECT source_id FROM dim_document')).scalar_one()=='balkhash-alakol-kz-geoai-context-v1'


def test_unknown_zone_and_modified_archive_rejected(tmp_path):
    db,payload=fixture(tmp_path)
    payload['records'][0]['reference_feature_id']='HydroBASINS:outside'
    with pytest.raises(ValueError,match='reference'):
        ingest(payload,db,root=tmp_path,apply=True)
    payload['records'][0]['reference_feature_id']='HydroBASINS:1'
    (tmp_path/'grid.tif').write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum'):
        ingest(payload,db,root=tmp_path,apply=True)


def test_missing_is_not_zero_and_wrong_boundary_rejected(tmp_path):
    db,payload=fixture(tmp_path)
    payload['records'][0]['value_numeric']=None
    ingest(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:assert c.execute(text('SELECT value_numeric FROM fact_basin_geoai_context')).scalar() is None
    payload['boundary_sha256']='wrong'
    with pytest.raises(ValueError,match='boundary'):
        ingest(payload,db,root=tmp_path,apply=True)


def test_fraction_cannot_exceed_one(tmp_path):
    db,payload=fixture(tmp_path)
    payload['records'][0].update(metric='dem_valid_fraction',unit='fraction',value_numeric=1.01)
    with pytest.raises(ValueError,match='fraction'):
        ingest(payload,db,root=tmp_path,apply=True)


def test_large_replay_checks_existing_context_in_one_scoped_query(tmp_path):
    db,payload=fixture(tmp_path)
    payload['records']=[{**payload['records'][0],'metric':f'metric_{i}'} for i in range(25)]
    ingest(payload,db,root=tmp_path,apply=True)
    queries=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        if statement.lstrip().upper().startswith('SELECT') and 'FROM fact_basin_geoai_context' in statement:queries.append(statement)
    event.listen(db,'before_cursor_execute',capture)
    assert ingest(payload,db,root=tmp_path,apply=True)['inserted_context']==0
    assert len(queries)==1
    assert 'scope_id' in queries[0] and 'asset_id IN' in queries[0]
