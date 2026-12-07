import pytest
from backend.agent_hub import semantic_query_engine as e, entity_resolver as resolver


def frame(entities=()):
    return e.QueryFrame('question','question',('HYDROLOGY',),('AGGREGATE',),(),(),(),entities)


@pytest.mark.parametrize('kind',['HYDROLOGY_TEMPORAL','HYDROLOGY_STATISTICS'])
def test_every_aggregate_retains_station_identity_and_unit(monkeypatch,kind):
    queries=[]
    monkeypatch.setattr(e,'_sql',lambda sql,limit: queries.append(sql) or [])
    e._hydrology(e.Subtask('t',kind,'AGGREGATE','HYDROLOGY'),frame())
    sql=queries[0]
    group=sql.split('GROUP BY')[1].split('ORDER BY')[0]
    assert all(k in group for k in ('entity_id','station_name','parameter_name','unit'))
    assert 'COUNT(DISTINCT entity_id)' not in sql


def test_named_river_filter_uses_unique_exact_identity_and_source_relation(monkeypatch):
    monkeypatch.setattr(resolver,'resolve_surface',lambda *a,**k:[{'entity_id':'river_k','canonical_name':'Каратал','aliases':[]}])
    queries=[];monkeypatch.setattr(e,'_sql',lambda sql,limit:queries.append(sql) or [])
    task=e.Subtask('t','HYDROLOGY_TEMPORAL','TREND','HYDROLOGY',filters=({'field':'river','operator':'=','value':'Каратал'},),time_range={'start':'2020-01-01','end':'2020-12-31'})
    e._hydrology(task,frame())
    assert 'river_k' in queries[0] and 'bridge_energy_relation' in queries[0]
    assert 'source_backed' in queries[0] and '2020-12-31' in queries[0]


@pytest.mark.parametrize('resolved', [[],[{'entity_id':'r','canonical_name':'Other','aliases':[]}],
    [{'entity_id':'r1','canonical_name':'Unknown','aliases':[]},{'entity_id':'r2','canonical_name':'Unknown','aliases':[]}]])
def test_unknown_fuzzy_or_ambiguous_entity_never_expands_to_global(monkeypatch,resolved):
    monkeypatch.setattr(resolver,'resolve_surface',lambda *a,**k:resolved)
    monkeypatch.setattr(e,'_sql',lambda *a:pytest.fail('must not query global observations'))
    result=e._hydrology(e.Subtask('t','HYDROLOGY_STATISTICS','AGGREGATE','HYDROLOGY'),frame(('Unknown',)))
    assert result.status=='EMPTY' and result.coverage['blocker']=='ENTITY_IDENTITY_UNRESOLVED'


def test_unsupported_filter_is_not_silently_discarded(monkeypatch):
    monkeypatch.setattr(e,'_sql',lambda *a:pytest.fail('must not silently broaden filter'))
    result=e._hydrology(e.Subtask('t','HYDROLOGY_STATISTICS','AGGREGATE','HYDROLOGY',filters=({'field':'reservoir','operator':'=','value':'X'},)),frame())
    assert result.status=='EMPTY'


def test_unsupported_metric_does_not_return_all_parameters(monkeypatch):
    monkeypatch.setattr(e,'_sql',lambda *a:pytest.fail('must not broaden unknown metric'))
    result=e._hydrology(e.Subtask('t','HYDROLOGY_STATISTICS','AGGREGATE','HYDROLOGY',metric='invented_metric'),frame())
    assert result.status=='EMPTY' and result.coverage['blocker']=='UNSUPPORTED_HYDROLOGY_METRIC'
