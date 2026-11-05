import importlib
from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_authenticated_route_and_agent_retain_exact_reference_ids(monkeypatch):
    routes=importlib.import_module('backend.analytics.assessment_routes')
    module=importlib.import_module('backend.analytics.basin_linkage')
    payload={'status':'ok','total_edges':41999,'edges':[],'limitations':['Not measured flow']}
    def read(node_id=None,limit=50,offset=0,engine=None):
        assert node_id=='HydroLAKES:135'
        return payload
    monkeypatch.setattr(routes,'basin_linkage',read,raising=False)
    monkeypatch.setattr(module,'basin_linkage',read)
    app=FastAPI();app.include_router(routes.router)
    app.dependency_overrides[routes.get_current_user]=lambda:object()
    client=TestClient(app)
    response=client.get('/assessment/basin-linkage?node_id=HydroLAKES:135')
    assert response.status_code==200
    assert response.json()['data']==payload
    for query in ('limit=101','offset=-1'):
        assert client.get('/assessment/basin-linkage?'+query).status_code==422
    from backend.agent_hub.water_tools import execute_water_tool,WaterToolContext
    result=execute_water_tool('get_basin_linkage',{'node_id':'HydroLAKES:135'},
        context=WaterToolContext(user_id=1,tenant_id='test'))
    assert result['data']==payload and result['evidence_kind']=='SOURCE_TOPOLOGY'


def test_satellite_and_pair_routes_tools_expose_public_projections(monkeypatch):
    routes=importlib.import_module('backend.analytics.assessment_routes')
    satellite=importlib.import_module('backend.analytics.basin_satellite')
    pairs=importlib.import_module('backend.analytics.basin_water_satellite_pairs')
    payload={'status':'ok','months':[{'canonical_entity_id':None}],'limitations':['COMPUTED_UNVALIDATED']}
    paired={'entity_id':'ent_a','pairs':[],'causal_inference_allowed':False}
    monkeypatch.setattr(routes,'basin_satellite',lambda *a,**kw:payload)
    monkeypatch.setattr(satellite,'basin_satellite',lambda **kw:payload)
    monkeypatch.setattr(routes,'water_satellite_pairs',lambda _:paired)
    monkeypatch.setattr(pairs,'water_satellite_pairs',lambda _:paired)
    app=FastAPI();app.include_router(routes.router)
    app.dependency_overrides[routes.get_current_user]=lambda:object()
    client=TestClient(app)
    assert client.get('/assessment/basin-satellite').json()['data']==payload
    assert client.get('/assessment/water-satellite-pairs/ent_a').json()['data']==paired
    from backend.agent_hub.water_tools import execute_water_tool,WaterToolContext
    context=WaterToolContext(user_id=1,tenant_id='test')
    assert execute_water_tool('get_basin_satellite',{},context=context)['data']==payload
    assert execute_water_tool('get_water_satellite_pairs',{'canonical_entity_id':'ent_a'},context=context)['data']==paired
