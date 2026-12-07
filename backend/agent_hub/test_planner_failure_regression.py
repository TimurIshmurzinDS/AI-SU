import httpx
import pytest
from backend.agent_hub import semantic_planner as planner
from backend.agent_hub import semantic_query_engine as engine
from backend.agent_hub import decision


@pytest.mark.parametrize('loaded,expected', [(False, 360.0), (True, 180.0)])
def test_generation_budget_accounts_for_reported_cold_start(monkeypatch, loaded, expected):
    monkeypatch.setattr(planner.httpx, 'get', lambda *a, **k: httpx.Response(200, json={'loaded': loaded}))
    calls=[]
    def post(*args, **kwargs):
        calls.append(kwargs)
        return httpx.Response(200, json={'text':'{}'}, request=httpx.Request('POST','http://local/v1/generate'))
    monkeypatch.setattr(planner.httpx, 'post', post)
    planner._invoke([{'role':'user','content':'test'}])
    assert calls[0]['timeout']==expected
    assert len(calls)==1  # No repeated generation after a timed-out request.


def test_planner_timeout_is_failed_not_partial_and_does_not_retrieve(monkeypatch):
    def fail(*a, **k):raise httpx.ReadTimeout('secret transport details')
    monkeypatch.setattr('backend.agent_hub.river_water_statistics.answer_river_water_statistics',lambda q:None)
    monkeypatch.setattr(planner,'plan_with_local_llm',fail)
    monkeypatch.setattr(engine,'execute',lambda *a: pytest.fail('unsafe execution'))
    result=engine.answer('water statistics')
    assert result['decision_state']=='FAILED'
    assert result['metadata']['error_class']=='PLANNER_TIMEOUT'
    assert 'secret' not in result['report']


@pytest.mark.parametrize('state,metadata,status,error', [
    ('FAILED',{'error_class':'PLANNER_TIMEOUT'},'failed','PLANNER_TIMEOUT'),
    ('PARTIAL',{'error_class':'PLANNER_FAILED'},'failed','PLANNER_FAILED'),
    ('PARTIAL',{},'completed',None),  # Honest incomplete evidence is not a technical failure.
])
def test_returned_planner_failure_persists_failed_status(monkeypatch,state,metadata,status,error):
    monkeypatch.setenv('DECISION_AGENT_MODE','legacy_pipeline')
    class Pipeline:
        runtime=type('Runtime',(),{'provider':'local','model':'test'})()
        def __init__(self,**kwargs):pass
        def run(self,q):return {'report':'result','decision_state':state,'metadata':metadata,'evidence':{}}
    monkeypatch.setattr(decision,'DecisionPipeline',Pipeline)
    monkeypatch.setattr(decision,'prepare_surface_area_attachments',lambda *a:[])
    monkeypatch.setattr(decision,'insert_report',lambda **kwargs:kwargs)
    result=decision.create_decision_report(question='test')
    assert result['status']==status
    assert result['error']==error


def test_invalid_plan_cannot_fall_through_to_legacy_inventory(monkeypatch):
    from backend.agent_hub import decision_pipeline
    failure={'decision_state':'FAILED','metadata':{'error_class':'PLANNER_FAILED'},'report':'failed'}
    monkeypatch.setattr(engine,'answer',lambda q:failure)
    monkeypatch.setattr(decision_pipeline,'_dataset_analysis_summary',lambda q:pytest.fail('unvalidated fallback'))
    instance=object.__new__(decision_pipeline.DecisionPipeline)
    instance.synthesis_provider='ai_su_local'
    assert instance.run('water statistics') is failure
