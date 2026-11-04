from sqlalchemy import create_engine,text
from backend.analytics.basin_coverage import basin_coverage


def test_exact_membership_excludes_other_basins_and_separates_reference_from_observation():
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE dim_entity(entity_id TEXT,canonical_name TEXT,entity_type TEXT)'))
        c.execute(text("INSERT INTO dim_entity VALUES ('a','Gauge','hydrological_station'),('z','Outside','hydrological_station')"))
        c.execute(text('CREATE TABLE fact_observation(entity_id TEXT,parameter_id TEXT,unit TEXT,observation_date TEXT)'))
        c.execute(text("INSERT INTO fact_observation VALUES ('a','flow','m3/s','2025-01-01'),('z','flow','m3/s','2025-01-01')"))
    scope={'scope_name':'full','status':'REVIEWED','canonical_members':[{'entity_id':'a','membership_basis':'SOURCE_PROOF'}],
        'reference_counts':{'river_reaches':100},'boundary':{'sha256':'a'*64,'path':'C:/private/source.geojson'}}
    result=basin_coverage(db,scope=scope,precipitation={})
    assert result['observations'][0]['records']==1
    assert result['canonical_entity_counts']=={'hydrological_station':1}
    assert result['reference_inventory']=={'river_reaches':100}
    assert result['observational_coverage_complete'] is False
    assert 'path' not in result['boundary']
    assert result['coverage']['optional_unavailable_sections']


def test_missing_reviewed_membership_does_not_fall_back_to_administrative_scope():
    db=create_engine('sqlite://')
    result=basin_coverage(db,scope={},precipitation={})
    assert result['status']=='unavailable'
    assert result['canonical_entity_counts']=={}
    assert result['gaps'][0]['code']=='REVIEWED_BASIN_SCOPE_UNAVAILABLE'


def test_precipitation_summary_preserves_missingness_and_only_full_basin_series():
    db=create_engine('sqlite://')
    scope={'scope_name':'full','status':'REVIEWED','canonical_members':[{'entity_id':'a'}],'boundary':{'sha256':'current'}}
    climate={'schema_version':'ili-balkhash-precipitation/v1','geometry_sha256':'current','sources':[{'month':'2025-01'}],
        'zones':[{'zone_id':'ili-balkhash-full-basin'},{'zone_id':'sub1'}],
        'observations':[{'zone_id':'ili-balkhash-full-basin','month':'2025-01','precipitation_mm':None,'valid_area_fraction':0},
                        {'zone_id':'sub1','month':'2025-01','precipitation_mm':50,'valid_area_fraction':1}]}
    result=basin_coverage(db,scope=scope,precipitation=climate)
    assert len(result['precipitation']['basin_monthly'])==1
    assert result['precipitation']['basin_monthly'][0]['precipitation_mm'] is None
    assert result['precipitation']['zone_count']==2
    climate['geometry_sha256']='old'
    result=basin_coverage(db,scope=scope,precipitation=climate)
    assert result['precipitation']['status']=='geometry_mismatch'
    assert result['precipitation']['basin_monthly']==[]
    climate['geometry_sha256']='current'
    climate['observations']=[]
    assert basin_coverage(db,scope=scope,precipitation=climate)['precipitation']['status']=='incomplete_publication'


def test_route_and_agent_tool_expose_reviewed_coverage(monkeypatch):
    import importlib
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.agent_hub.water_tools import execute_water_tool,water_tool_schemas,WaterToolContext
    routes=importlib.import_module('backend.analytics.assessment_routes')
    module=importlib.import_module('backend.analytics.basin_coverage')
    payload={'status':'ok','observational_coverage_complete':False,'gaps':[{'code':'MISSING'}]}
    monkeypatch.setattr(routes,'basin_coverage',lambda:payload)
    monkeypatch.setattr(module,'basin_coverage',lambda:payload)
    app=FastAPI();app.include_router(routes.router)
    app.dependency_overrides[routes.get_current_user]=lambda:object()
    assert TestClient(app).get('/assessment/basin-coverage').json()['data']==payload
    assert 'get_basin_coverage' in {s['name'] for s in water_tool_schemas()}
    result=execute_water_tool('get_basin_coverage',{},context=WaterToolContext(user_id=1,tenant_id='test'))
    assert result['data']==payload
    assert result['blockers']==['MISSING']


def test_boundary_publication_requires_matching_reviewed_hash(tmp_path,monkeypatch):
    import importlib,json,hashlib,pytest
    module=importlib.import_module('backend.analytics.basin_coverage')
    monkeypatch.setattr(module,'DATA',tmp_path)
    path=tmp_path/'ili_balkhash_connected_basin.geojson'
    path.write_text(json.dumps({'type':'FeatureCollection','features':[]}))
    scope={'boundary':{'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}}
    monkeypatch.setattr(module,'publication',lambda _:scope)
    assert module.basin_boundary()['type']=='FeatureCollection'
    path.write_text('{}')
    with pytest.raises(RuntimeError):module.basin_boundary()


def test_reference_route_enforces_bounded_queries(monkeypatch):
    import importlib
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    routes=importlib.import_module('backend.analytics.assessment_routes')
    monkeypatch.setattr(routes,'basin_reference',lambda **kwargs:kwargs)
    app=FastAPI();app.include_router(routes.router)
    app.dependency_overrides[routes.get_current_user]=lambda:object()
    client=TestClient(app)
    assert client.get('/assessment/basin-reference?feature_type=river_reach&limit=1&offset=5').json()=={
        'feature_type':'river_reach','limit':1,'offset':5}
    for query in ('limit=101','offset=-1','offset=100001','feature_type=unknown'):
        assert client.get('/assessment/basin-reference?'+query).status_code==422


def test_full_selector_preserves_reviewed_country(monkeypatch):
    import importlib
    module=importlib.import_module('backend.analytics.basin_coverage')
    monkeypatch.setattr(module,'basin_coverage',lambda _: {'status':'ok','scope_name':'full','gaps':[],
        'canonical_members':[{'entity_id':'cn','entity_type':'hydropower_plant'}],
        'membership_proof':[{'entity_id':'cn','country':'China'}]})
    assert module.full_basin_hpp_inventory()['entities'][0]['country_code']=='CN'
