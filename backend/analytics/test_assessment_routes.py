"""Integration boundaries: authentication, validation and evidence labels."""
import importlib

from fastapi import FastAPI
from fastapi.testclient import TestClient


def client():
    routes = importlib.import_module('backend.analytics.assessment_routes')
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_current_user] = lambda: object()
    return TestClient(app), routes


def test_inventory_and_entity_preserve_evidence(monkeypatch):
    api, routes = client()
    monkeypatch.setattr(routes, 'assessment_inventory', lambda: {'status': 'partial', 'counts': {}})
    monkeypatch.setattr(routes, 'entity_evidence', lambda entity_id: {
        'status': 'ok', 'entity': {'entity_id': entity_id}, 'causal_inference_allowed': False})
    assert api.get('/assessment/inventory').json()['data']['status'] == 'partial'
    response = api.get('/assessment/entities/hpp-1')
    assert response.json()['data']['causal_inference_allowed'] is False
    assert api.get('/assessment/entities/bad%20id').status_code == 400


def test_inventory_scope_routes_to_exact_pilot_projection(monkeypatch):
    api,routes=client()
    monkeypatch.setattr(routes,'pilot_inventory',lambda:{'scope':'pilot','entities':[]})
    monkeypatch.setattr(routes,'assessment_inventory',lambda:{'scope':'national','entities':[]})
    assert api.get('/assessment/inventory?scope=ili-balkhash').json()['data']['scope']=='pilot'
    assert api.get('/assessment/inventory').json()['data']['scope']=='national'
    assert api.get('/assessment/inventory?scope=other').status_code==422


def test_scenario_is_explicit_and_context_does_not_supply_missing_inputs(monkeypatch):
    api, routes = client()
    monkeypatch.setattr(routes, 'entity_evidence', lambda entity_id: {'status': 'ok', 'entity': {'entity_id': entity_id}})
    received = []
    monkeypatch.setattr(routes, 'assess_hydropower', lambda payload: received.append(payload) or {'status': 'BLOCKED'})
    result = api.post('/assessment/hydropower', json={'entity_id': 'hpp-1', 'inputs': {}})
    assert result.status_code == 200
    assert received == [{}]
    assert result.json()['data']['evidence_context']['entity']['entity_id'] == 'hpp-1'
    assert result.json()['data']['context_used_as_calculation_input'] is False
    assert api.post('/assessment/hydropower', json={'unknown': 1}).status_code == 422
    assert api.post('/assessment/hydropower', json={
        'entity_id': 'hpp-1', 'inputs': {'entity_id': 'hpp-2'}}).status_code == 400


def test_invalid_scenario_and_unknown_entity(monkeypatch):
    api, routes = client()
    def invalid(payload):
        raise ValueError('invalid units')
    monkeypatch.setattr(routes, 'assess_impacts', invalid)
    assert api.post('/assessment/impacts', json={'inputs': {}}).status_code == 400
    monkeypatch.setattr(routes, 'entity_evidence', lambda entity_id: {'status': 'not_found'})
    assert api.get('/assessment/entities/missing').status_code == 404
    monkeypatch.setattr(routes, 'entity_evidence', lambda entity_id: {'status': 'unavailable', 'entity': None})
    assert api.post('/assessment/hydropower', json={'entity_id': 'hpp-1', 'inputs': {}}).status_code == 503


def test_assessment_tool_is_discoverable_and_retains_gaps(monkeypatch):
    from backend.agent_hub.water_tools import execute_water_tool, water_tool_schemas, WaterToolContext
    assert 'get_assessment_evidence' in {item['name'] for item in water_tool_schemas()}
    module = importlib.import_module('backend.analytics.assessment_evidence')
    monkeypatch.setattr(module, 'entity_evidence', lambda entity_id: {
        'status': 'partial', 'gaps': [{'code': 'MISSING_HEAD'}], 'causal_inference_allowed': False})
    result = execute_water_tool('get_assessment_evidence', {'canonical_entity_id': 'hpp-1'},
                                context=WaterToolContext(user_id=1, tenant_id='test'))
    assert result['blockers'] == ['MISSING_HEAD']
    assert result['data']['causal_inference_allowed'] is False
