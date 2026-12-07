import sys
from types import SimpleNamespace
import pytest
from backend.agent_hub import semantic_query_engine as engine
from backend.agent_hub import semantic_planner as planner


def install_helper(monkeypatch, helper):
    monkeypatch.setitem(sys.modules,'backend.agent_hub.river_water_statistics',
                        SimpleNamespace(answer_river_water_statistics=helper))


def test_grounded_river_statistics_cannot_be_replaced_by_global_inventory(monkeypatch):
    question='дай оценку по водной статистике реки Иле'
    expected={'report':'observed river statistics','decision_state':'PARTIAL',
              'evidence':{'river_entity_id':'verified-id'},'metadata':{}}
    seen=[]
    def helper(q):seen.append(q);return expected
    install_helper(monkeypatch,helper)
    monkeypatch.setattr(planner,'plan_with_local_llm',lambda q:pytest.fail('global planner must not replace grounded statistics'))
    assert engine.answer(question) is expected
    assert seen==[question]


def test_non_statistics_query_still_uses_validated_planner(monkeypatch):
    install_helper(monkeypatch,lambda q:None)
    seen=[]
    def plan(q):seen.append(q);return SimpleNamespace(in_domain=False),{}
    monkeypatch.setattr(planner,'plan_with_local_llm',plan)
    assert engine.answer('list rivers') is None
    assert seen==['list rivers']


def test_scoped_retrieval_failure_does_not_expand_to_global_catalog(monkeypatch):
    def helper(q):raise RuntimeError('secret database details')
    install_helper(monkeypatch,helper)
    monkeypatch.setattr(planner,'plan_with_local_llm',lambda q:pytest.fail('unscoped fallback'))
    result=engine.answer('water statistics river Ile')
    assert result['decision_state']=='FAILED'
    assert result['metadata']['error_class']=='SCOPED_RETRIEVAL_FAILED'
    assert 'secret' not in result['report']


@pytest.mark.parametrize('accepted',[True,False])
def test_analysis_uses_local_synthesis_but_preserves_authoritative_statistics(monkeypatch,accepted):
    row={'entity_id':'station1','parameter_name':'discharge','unit':'m3/s','year':2024,
         'average_value':12.0,'valid_days':366,'calendar_coverage_fraction':1.0}
    result={'report':'authoritative table','decision_state':'PARTIAL',
            'evidence':{'annual_statistics':[row],'stations':[{'station_entity_id':'station1','station_name':'Verified station'}]},'metadata':{}}
    install_helper(monkeypatch,lambda q:result)
    def synth(q,findings):
        assert 'Verified station' in findings[0]['statement']
        assert '12,00' in findings[0]['statement']
        return ('Validated summary' if accepted else None),{'validated':accepted,'validated_refs':['F1'] if accepted else []}
    monkeypatch.setattr(planner,'select_river_findings',synth)
    monkeypatch.setattr(planner,'plan_with_local_llm',lambda q:pytest.fail('global inventory'))
    answer=engine.answer('water statistics river Ile')
    assert 'authoritative table' in answer['report']
    assert answer['report'].startswith('authoritative table')
    if accepted:assert 'Ключевые показатели' in answer['report']
    assert answer['evidence']['annual_statistics']==[row]
    assert answer['metadata']['synthesis']['provider_effective']=='ai_su_local'
    assert answer['metadata']['synthesis']['presented']==accepted


def test_explicit_database_inventory_delegates_to_data_digest(monkeypatch):
    from backend.agent_hub import decision,digest
    calls=[]
    def create(**kwargs):calls.append(kwargs);return {'agent_name':'Data Digest Agent'}
    monkeypatch.setattr(digest,'create_data_digest_report',create)
    monkeypatch.setattr(decision,'DecisionPipeline',lambda **kwargs:pytest.fail('inventory must not use decision model'))
    result=decision.create_decision_report(question='Сделай инвентаризацию БД',user_id=2,thread_id=3)
    assert result['agent_name']=='Data Digest Agent'
    assert calls==[{'user_id':2,'thread_id':3}]


def test_water_statistics_from_database_is_not_inventory():
    from backend.agent_hub.decision_routing import is_database_inventory
    assert not is_database_inventory('дай оценку по водной статистике реки Иле')
    assert not is_database_inventory('покажи динамику расхода Иле из БД и список источников')
    assert is_database_inventory('Какие таблицы есть в базе данных?')


@pytest.mark.parametrize('annual_claim,valid',[(False,True),(True,False)])
def test_river_synthesis_budget_and_incomplete_annual_claim_guard(monkeypatch,annual_claim,valid):
    import json
    def invoke(messages,**kwargs):
        assert kwargs['max_new_tokens']==512
        text='Среднегодовой расход 12 m3/s.' if annual_claim else 'Среднее по доступным наблюдениям 12 m3/s.'
        return json.dumps({'answer':text,'evidence_refs':['E1'],'unsupported_claims':[]}),{}
    monkeypatch.setattr(planner,'_invoke',invoke)
    lead,meta=planner.synthesize_from_facts('water statistics',[
        {'semantic_type':'RIVER_WATER_STATISTICS','row_count':1,'facts':[{'average_value':12,'unit':'m3/s','calendar_coverage_fraction':0.5}]}],'PARTIAL')
    assert meta['validated']==valid
    assert bool(lead)==valid
