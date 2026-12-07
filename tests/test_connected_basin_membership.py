import pytest
from sqlalchemy import create_engine,text
from scripts.ingest_connected_basin_membership import ingest_memberships

def database():
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE dim_entity(entity_id TEXT PRIMARY KEY,entity_type TEXT,canonical_name TEXT)'))
        c.execute(text("INSERT INTO dim_entity VALUES('kz','hydrological_station','KZ'),('cn','hydropower_plant','CN'),('out','lake','Outside')"))
        c.execute(text('CREATE TABLE bridge_hydro_scope_entity(entity_id TEXT PRIMARY KEY,scope_name TEXT)'))
        c.execute(text("INSERT INTO bridge_hydro_scope_entity VALUES('kz','Kazakhstan')"))
        c.execute(text('CREATE TABLE fact_observation(observation_id TEXT PRIMARY KEY,entity_id TEXT)'))
        c.execute(text("INSERT INTO fact_observation VALUES('one','kz'),('two','cn'),('three','out')"))
    return db

def member(id):return {'entity_id':id,'membership_basis':'REVIEWED_SOURCE','evidence':{'source_sha256':'b'*64},'metadata':{'country_code':'CN' if id=='cn' else 'KZ'}}

def test_multiple_scopes_preserve_legacy_and_select_facts_once():
    db=database()
    first=ingest_memberships(db,'ili-balkhash-connected-v1','a'*64,[member('kz'),member('cn')],apply=True)
    assert first['inserted_memberships']==2
    assert ingest_memberships(db,'ili-balkhash-connected-v1','a'*64,[member('kz'),member('cn')],apply=True)['inserted_memberships']==0
    ingest_memberships(db,'another-scope','c'*64,[member('cn')],apply=True)
    with db.connect() as c:
        assert c.execute(text('SELECT entity_id FROM bridge_hydro_scope_entity')).scalars().all()==['kz']
        assert c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()==3
        assert set(c.execute(text('SELECT observation_id FROM vw_connected_basin_observations')).scalars())=={'one','two'}

def test_conflicting_membership_or_missing_entity_rolls_back():
    db=database();ingest_memberships(db,'ili-balkhash-connected-v1','a'*64,[member('cn')],apply=True)
    with pytest.raises(ValueError):ingest_memberships(db,'ili-balkhash-connected-v1','d'*64,[member('cn')],apply=True)
    with pytest.raises(ValueError):ingest_memberships(db,'ili-balkhash-connected-v1','a'*64,[member('kz'),member('absent')],apply=True)
    with db.connect() as c:assert c.execute(text('SELECT count(*) FROM bridge_basin_scope_entity')).scalar_one()==1

def test_dry_run_creates_no_schema_and_rejects_duplicate_members():
    from sqlalchemy import inspect
    db=database()
    assert ingest_memberships(db,'ili-balkhash-connected-v1','a'*64,[member('cn')],apply=False)['pending_memberships']==1
    assert 'bridge_basin_scope_entity' not in inspect(db).get_table_names()
    with pytest.raises(ValueError):ingest_memberships(db,'ili-balkhash-connected-v1','a'*64,[member('cn'),member('cn')],apply=True)

def test_api_uses_dwh_membership_and_rejects_stale_boundary():
    from backend.analytics.basin_membership import resolve_scope
    db=database();archive={'scope_name':'Full basin','boundary':{'sha256':'a'*64},'canonical_members':[{'entity_id':'kz'}]}
    fallback=resolve_scope(db,archive)
    assert fallback['membership_storage_origin']=='REVIEWED_ARCHIVE_FALLBACK'
    ingest_memberships(db,'ili-balkhash-connected-v1','a'*64,[member('kz'),member('cn')],apply=True)
    actual=resolve_scope(db,archive)
    assert {m['entity_id'] for m in actual['canonical_members']}=={'kz','cn'}
    assert actual['membership_storage_origin']=='DWH_REVIEWED_MEMBERSHIP'
    stale=resolve_scope(db,{**archive,'boundary':{'sha256':'z'*64}})
    assert stale['canonical_members']==[]
    assert stale['membership_storage_origin']=='DWH_BOUNDARY_MISMATCH_OR_EMPTY'
