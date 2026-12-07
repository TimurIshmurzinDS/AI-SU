import json
import pytest
from backend.agent_hub import semantic_planner as planner
from backend.agent_hub.river_findings import build_findings


@pytest.mark.parametrize('parameter,unit,label', [('discharge','m3/s','м³/с'),('water_level','cm','см')])
def test_complete_year_findings_are_readable_without_partial_year_disclaimer(parameter,unit,label):
    row={'entity_id':'s','parameter_name':parameter,'unit':unit,'year':2024,'average_value':12.5,
         'valid_days':366,'expected_days':366,'period_start':'2024-01-01','period_end':'2024-12-31'}
    statement=build_findings({'annual_statistics':[row],'stations':[{'station_entity_id':'s','station_name':'Пост'}]}, {})[0]['statement']
    assert 'за 2024 год' in statement and '12,50 '+label in statement
    assert '366 дней' in statement and 'экстраполяция' not in statement
    if parameter=='water_level':assert 'местного нуля' in statement


def test_partial_findings_do_not_claim_annual_mean():
    row={'entity_id':'s','parameter_name':'discharge','unit':'m3/s','year':2024,'average_value':12.5,
         'valid_days':20,'expected_days':366,'period_start':'2024-06-01','period_end':'2024-06-20'}
    statement=build_findings({'annual_statistics':[row]}, {})[0]['statement']
    assert '20 из 366' in statement and 'за доступные дни' in statement
    assert 'за 2024 год' not in statement


@pytest.mark.parametrize('ids', [['F1','F2'],['F2']])
def test_local_model_selects_exact_canonical_findings(monkeypatch,ids):
    monkeypatch.setattr(planner,'_invoke',lambda *a,**k:(json.dumps({'evidence_refs':ids,'answer':'untrusted altered dates'}),{'model':'local'}))
    findings=[{'id':'F1','statement':'Station A discharge2024=12 m3/s','source_refs':['station:A']},
              {'id':'F2','statement':'Station B level2023=8 cm','source_refs':['station:B']}]
    lead,meta=planner.select_river_findings('question',findings)
    assert lead=='\n'.join('- '+next(f['statement'] for f in findings if f['id']==i) for i in ids)
    assert 'untrusted' not in lead
    assert meta['synthesis_mode']=='validated_finding_selection'
    assert meta['validated']


@pytest.mark.parametrize('ids',[[],['F99'],['F1','F1'],['F1']*6,'F1',[1]])
def test_invalid_local_selection_is_rejected_without_fabrication(monkeypatch,ids):
    monkeypatch.setattr(planner,'_invoke',lambda *a,**k:(json.dumps({'evidence_refs':ids}),{}))
    lead,meta=planner.select_river_findings('question',[{'id':'F1','statement':'proof','source_refs':['station:A']}])
    assert lead is None
    assert not meta['validated']
