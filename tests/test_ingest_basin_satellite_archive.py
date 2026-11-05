import json
import pytest
from sqlalchemy import create_engine,text,inspect
from scripts.ingest_basin_satellite_archive import validate_reference,store_rows


@pytest.mark.parametrize('tamper',[None,'raw','proof','url','date'])
def test_selected_source_lineage(tamper):
    import hashlib
    from scripts.ingest_basin_satellite_archive import verified_selected_sources
    raw={'id':'scene','collection':'sentinel-2-l2a','properties':{'datetime':'2023-06-01T00:00:00Z'}}
    checksum=hashlib.sha256(json.dumps(raw,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    scene={'scene_id':'scene','raw_metadata':raw,'metadata_sha256':checksum,
           'source_url':'https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/scene',
           'provider':'earth_search_open','acquisition_datetime':raw['properties']['datetime']}
    proof={'scene_id':'scene','metadata_sha256':checksum,'selected_pixels':3}
    if tamper=='raw':raw['properties']['datetime']='2023-06-02T00:00:00Z'
    if tamper=='proof':proof['metadata_sha256']='b'*64
    if tamper=='url':scene['source_url']='https://example.org/other'
    if tamper=='date':scene['acquisition_datetime']='2023-06-02T00:00:00Z'
    if tamper:
        with pytest.raises(ValueError):verified_selected_sources([proof],{'scene':scene})
    else:
        selected=verified_selected_sources([proof],{'scene':scene})
        assert selected==[{k:v for k,v in scene.items() if k not in {'raw_metadata','metadata_sha256'}}|{'selected_pixels':3,'metadata_sha256':checksum}]


@pytest.fixture
def db():
    e=create_engine('sqlite://')
    with e.begin() as c:
        c.execute(text('CREATE TABLE dim_entity(entity_id TEXT PRIMARY KEY)'))
        c.execute(text("INSERT INTO dim_entity VALUES ('entity')"))
        c.execute(text('CREATE TABLE reviewed_basin_reference_feature(scope_id TEXT,reference_feature_id TEXT,source_name TEXT,source_feature_id TEXT,geometry TEXT,boundary_sha256 TEXT,source_sha256 TEXT)'))
        c.execute(text('INSERT INTO reviewed_basin_reference_feature VALUES (:scope,:ref,:name,:id,:geometry,:boundary,:source)'),{'scope':'ili-balkhash-connected-v1','ref':'HydroLAKES:135','name':'HydroLAKES','id':'135','geometry':json.dumps({'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[0,0]]]}),'boundary':'b'*64,'source':'s'*64})
        c.execute(text('CREATE TABLE bridge_reviewed_basin_topology(scope_id TEXT,subject_id TEXT,predicate TEXT,object_id TEXT,evidence_json TEXT,edge_sha256 TEXT)'))
    return e


def test_reference_only_permitted_but_canonical_requires_bridge(db):
    from scripts.build_basin_satellite_plan import geometry_hash
    geometry={'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[0,0]]]}
    p={'source_feature_id':'135','reference_object_id':'hydrolakes:135','source_geometry_sha256':geometry_hash(geometry),'canonical_entity_id':None}
    with db.begin() as c:
        assert validate_reference(c,p,geometry)['reference_feature_id']=='HydroLAKES:135'
        p['canonical_entity_id']='entity'
        with pytest.raises(ValueError,match='bridge'):validate_reference(c,p,geometry)


def test_wrong_reference_geometry_fails(db):
    with db.begin() as c:
        with pytest.raises(ValueError):validate_reference(c,{'source_feature_id':'999','reference_object_id':'hydrolakes:999'}, {})


def test_exact_bridge_allows_canonical_but_changed_seed_is_rejected(db):
    from scripts.build_basin_satellite_plan import geometry_hash
    geometry={'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[0,0]]]}
    proof={'match_method':'STABLE_HYDROLAKES_ID','source_feature_id':'135','boundary_sha256':'b'*64,'source_sha256':'s'*64}
    p={'source_feature_id':'135','reference_object_id':'hydrolakes:135','source_geometry_sha256':geometry_hash(geometry),
       'canonical_entity_id':'entity','entity_crosswalk_evidence':{'edge_sha256':'e'*64}}
    with db.begin() as c:
        c.execute(text('INSERT INTO bridge_reviewed_basin_topology VALUES (:scope,:entity,:predicate,:ref,:proof,:sha)'),
            {'scope':'ili-balkhash-connected-v1','entity':'entity','predicate':'SOURCE_ID_HAS_REFERENCE_GEOMETRY',
             'ref':'HydroLAKES:135','proof':json.dumps(proof),'sha':'e'*64})
        assert validate_reference(c,p,geometry)['source_feature_id']=='135'
        changed={'type':'Polygon','coordinates':[[[5,5],[6,5],[6,6],[5,5]]]}
        p['source_geometry_sha256']=geometry_hash(changed)
        with pytest.raises(ValueError,match='geometry'):validate_reference(c,p,changed)


def test_immutable_month_and_dry_run(db):
    row={'scope_id':'ili-balkhash-connected-v1','reference_feature_id':'HydroLAKES:135','job_id':'job','month':'2026-09','canonical_entity_id':None,'metadata_json':'{"result_sha256":"one"}'}
    assert store_rows([row],db,apply=False)['inserted']==0
    assert 'reviewed_basin_satellite_month' not in inspect(db).get_table_names()
    assert store_rows([row],db,apply=True)['inserted']==1
    assert store_rows([row],db,apply=True)['inserted']==0
    row['metadata_json']='{"result_sha256":"two"}'
    with pytest.raises(ValueError,match='immutable'):store_rows([row],db,apply=True)
