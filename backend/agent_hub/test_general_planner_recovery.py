import json
import pytest
from pydantic import ValidationError
from backend.agent_hub import semantic_planner as p
from backend.ai_su_local_api import GenerateRequest


def test_service_accepts_bounded_complete_multitask_plan_budget():
    messages=[{'role':'system','content':'JSON'},{'role':'user','content':'query'}]
    assert GenerateRequest(messages=messages,max_new_tokens=2048,adapter_mode='planner').max_new_tokens==2048
    with pytest.raises(ValidationError):
        GenerateRequest(messages=messages,max_new_tokens=2049)


def test_truncated_plan_is_repaired_with_larger_budget_and_constraints(monkeypatch):
    calls=[]
    def invoke(messages,**kwargs):
        calls.append((messages.copy(),kwargs))
        if len(calls)==1:
            return json.dumps({'operations':['LIST'],'subjects':['hydrological_station'],'metrics':[]}),{}
        if len(calls)==2:
            return '{"in_domain":true,"subtasks":[',{'finish_reason':'length'}
        return json.dumps({'in_domain':True,'domain':['hydrological_station'],'entities':[{'surface':'Шарын','type_hint':'river'}],
            'subtasks':[{'id':'S1','operation':'LIST','subject':'hydrological_station','filters':[{'field':'river','operator':'=','value':'Шарын'}]}]}),{}
    monkeypatch.setattr(p,'_invoke',invoke)
    plan,meta=p.plan_with_local_llm('Покажи гидропосты реки Шарын за 2024-06-01 — 2024-06-30')
    assert calls[1][1]['max_new_tokens']>=1024
    assert calls[2][1]['max_new_tokens']>calls[1][1]['max_new_tokens']
    assert plan.entities[0].surface=='Шарын'
    assert plan.subtasks[0].filters[0]['value']=='Шарын'
    assert plan.time_range=={'start':'2024-06-01','end':'2024-06-30'}
    assert meta['repair_used']


def test_bad_filter_is_not_silently_removed_to_broaden_query():
    payload={'in_domain':True,'domain':['hydrological_station'],'subtasks':[{'id':'S1','operation':'LIST','subject':'hydrological_station',
        'filters':[{'field':'unknown_river_field','operator':'=','value':'Иле'}]}]}
    with pytest.raises(p.PlanValidationError,match='INVALID_FILTER'):
        p.validate_plan(p._normalize_payload(payload),raw_output='{}',provider='test')


def test_entity_filter_is_carried_into_frame_when_model_omits_entities():
    payload={'in_domain':True,'domain':['river','hydrology_observation'],'entities':[],
             'subtasks':[{'id':'S1','operation':'SEARCH','subject':'river','filters':[{'field':'name','operator':'=','value':'Шарын'}]},
                         {'id':'S2','operation':'AVG','subject':'hydrology_observation','metric':'discharge'}]}
    plan=p.validate_plan(payload,raw_output='{}',provider='test')
    plan=p._ground_user_constraints('Средний расход реки Шарын',plan)
    assert [entity.surface for entity in plan.entities]==['Шарын']


def test_failed_repair_never_discards_named_filter_for_sketch_fallback(monkeypatch):
    sketch={'operations':['AVG'],'subjects':['hydrology_observation'],'metrics':['discharge']}
    invalid={'in_domain':True,'domain':['hydrology_observation'],'subtasks':[{'id':'S1','operation':'AVG','subject':'hydrology_observation',
             'metric':'invented','filters':[{'field':'river','operator':'=','value':'Шарын'}]}]}
    outputs=iter([sketch,invalid,invalid])
    monkeypatch.setattr(p,'_invoke',lambda *a,**k:(json.dumps(next(outputs)),{}))
    with pytest.raises(p.PlanValidationError):
        p.plan_with_local_llm('Средний расход реки Шарын')


def test_exhausted_invalid_plan_is_explicit_clarification_without_execution(monkeypatch):
    from backend.agent_hub import semantic_query_engine as engine
    monkeypatch.setattr('backend.agent_hub.river_water_statistics.answer_river_water_statistics',lambda q:None)
    def fail(q):
        raise p.PlanValidationError(['SKETCH_FALLBACK_EMPTY'])
    monkeypatch.setattr(p,'plan_with_local_llm',fail)
    monkeypatch.setattr(engine,'execute',lambda *a:pytest.fail('invalid plan executed'))
    result=engine.answer('Сравни показатели выбранных объектов')
    assert result['decision_state']=='CLARIFY'
    assert result['metadata']['retrieval_executed'] is False
    assert result['metadata']['clarification_required'] is True
    assert 'Уточните' in result['report']


def test_ile_general_planner_reproduction_normalizes_and_preserves_river_constraints(monkeypatch):
    sketch = {
        "operations": ["TIME_SERIES", "GROUP_BY", "COMPARE", "STATISTICAL_ASSOCIATION", "SPATIAL_LOOKUP", "DATASET_PROFILE"],
        "subjects": ["river", "hydrology_observation", "water_quality", "hydrological_station", "dataset", "eo"],
        "metrics": ["discharge", "water_level", "water_quality", "observation_count", "pearson_correlation", "spatial_coverage"],
    }
    detailed = {
        "in_domain": True,
        "domain": ["river", "hydrology_observation", "water_quality", "hydrological_station", "dataset", "eo"],
        "entities": [{"Entity": {"surface": "Иле", "type_hint": "river"}}],
        "subtasks": [
            {"id": "S1", "operation": "TIME_SERIES", "subject": "hydrology_observation", "metric": "discharge",
             "time_range": {"start": "2020-01-01", "end": "2023-12-31"},
             "filters": [{"field": "river", "operator": "EQUALS", "value": "Иле"}]},
            {"id": "S2", "operation": "TIME_SERIES", "subject": "water_quality", "metric": "water_quality",
             "time_range": {"start": "2020-01-01", "end": "2023-12-31"},
             "filters": [{"field": "river", "operator": "EQUALS", "value": "Иле"}]},
            {"id": "S3", "operation": "GROUP_BY", "subject": "hydrological_station", "metric": "spatial_coverage",
             "group_by": ["river"], "filters": [{"field": "river", "operator": "EQUALS", "value": "Иле"}]},
            {"id": "S4", "operation": "STATISTICAL_ASSOCIATION", "subject": "hydrology_observation",
             "metric": "pearson_correlation", "group_by": ["river"],
             "filters": [{"field": "river", "operator": "EQUALS", "value": "Иле"}]},
            {"id": "S5", "operation": "DATASET_PROFILE", "subject": "dataset", "metric": "observation_count",
             "filters": [{"field": "river", "operator": "EQUALS", "value": "Иле"}]},
            {"id": "S6", "operation": "COMPARE", "subject": "hydrology_observation", "metric": "discharge",
             "group_by": ["month"], "time_range": {"start": "2020-01-01", "end": "2023-12-31"},
             "filters": [{"field": "river", "operator": "EQUALS", "value": "Иле"}]},
        ],
    }
    outputs = iter([sketch, detailed])
    monkeypatch.setattr(p, "_invoke", lambda *a, **k: (json.dumps(next(outputs), ensure_ascii=False), {}))
    question = "дай оценку водных показателей по реке Иле, дай графики, таблицы, подробную аналатическую информацию"
    plan, meta = p.plan_with_local_llm(question)
    assert plan.in_domain is True
    assert any(e.surface == "Иле" for e in plan.entities)
    assert plan.time_range is None
    by_id = {t.id: t for t in plan.subtasks}
    assert by_id["S3"].operation == "COVERAGE"
    assert by_id["S3"].subject == "hydrological_station"
    assert by_id["S3"].metric == "observation_count"
    assert by_id["S4"].subject == "hpp_hydrology"
    assert by_id["S5"].operation == "DATASET_PROFILE"
    assert by_id["S5"].metric is None
    assert all(any(f["field"] == "river" and f["value"] == "Иле" for f in t.filters) for t in plan.subtasks)
