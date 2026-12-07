import json
import asyncio
from pathlib import Path

import pytest
from src.orchestration import kazhydromet_hydro_refresh as refresh


def frame(code='123',day='2024-06-01'):
    values={name:{'x':{'data':[[code],[day],[1.5],['observed']]}} for name in ('table_1','table_2')}
    return 'a'+json.dumps(['0|m|'+json.dumps({'values':values})])


def test_bounded_period():
    assert refresh.validate_period('2024-01-01','2024-12-31')==('2024-01-01','2024-12-31')
    for start,end in [('2024-02-01','2024-01-01'),('2023-01-01','2024-12-31')]:
        with pytest.raises(ValueError):refresh.validate_period(start,end)
    with pytest.raises(ValueError):refresh.validate_period('2099-01-01','2099-01-02')


def test_session_init_is_local_and_dates_are_always_explicit():
    a=refresh.station_request('123',('2024-06-01','2024-06-30'),True)
    b=refresh.station_request('124',('2024-06-01','2024-06-30'),False)
    c=refresh.station_request('125',('2024-07-01','2024-07-31'),True)
    assert a['method']==c['method']=='init' and b['method']=='update'
    assert b['data']['dates_1:shiny.date']==['2024-06-01','2024-06-30']
    assert c['data']['dates_2:shiny.date']==['2024-07-01','2024-07-31']


def test_raw_station_and_period_guard():
    raw={'station_code':'123','requested_period':['2024-06-01','2024-06-30'],'frames':[frame()]}
    assert len(refresh.validate_response(raw,'123',('2024-06-01','2024-06-30')))==2
    with pytest.raises(ValueError):refresh.validate_response(raw,'124',('2024-06-01','2024-06-30'))
    with pytest.raises(ValueError):refresh.validate_response(raw,'123',('2024-07-01','2024-07-31'))
    raw['frames']=[frame(day='2024-05-31')]
    with pytest.raises(ValueError):refresh.validate_response(raw,'123',('2024-06-01','2024-06-30'))


def test_output_confined_to_new_refresh_namespace(tmp_path):
    good=tmp_path/'AI-For-Energy-parser/storage/orchestration/hydro-refresh-runs/run1'
    assert refresh.safe_output(tmp_path,good)==good
    with pytest.raises(ValueError):refresh.safe_output(tmp_path,tmp_path/'output/basin-coverage/geoai-20261117/kazhydromet-hydro')
    with pytest.raises(ValueError):refresh.safe_output(tmp_path,tmp_path.parent/'external')


def test_changed_plan_cannot_reuse_cache(tmp_path):
    refresh.write_plan(tmp_path,{'requested_period':['2024-06-01','2024-06-30']})
    refresh.write_plan(tmp_path,{'requested_period':['2024-06-01','2024-06-30']})
    with pytest.raises(ValueError):refresh.write_plan(tmp_path,{'requested_period':['2024-07-01','2024-07-31']})


def test_normalize_uses_reviewed_identity_and_keeps_local_datum(tmp_path):
    raw=tmp_path/'raw';raw.mkdir()
    (raw/'123.json').write_text(json.dumps({'station_code':'123','requested_period':['2024-06-01','2024-06-30'],'frames':[frame()]}))
    (raw/'123.source.json').write_text(json.dumps({'sha256':refresh.digest(raw/'123.json')}))
    plan={'requested_period':['2024-06-01','2024-06-30'],'stations':[{'station_code':'123','canonical_entity_id':'ent_reviewed','scope_status':'REVIEWED_CONNECTED_DRAINAGE'}],'boundary_sha256':'a'*64,'reviewed_proofs':[]}
    result=refresh.normalize(tmp_path,plan,project_root=tmp_path)
    assert result['numeric_observations']==2 and result['dwh_applied'] is False
    text=(tmp_path/'normalized/observations.csv').read_text()
    assert 'ent_reviewed' in text and 'local_station_zero' in text


def test_normalize_rejects_modified_cached_response(tmp_path):
    raw=tmp_path/'raw';raw.mkdir()
    (raw/'123.json').write_text(json.dumps({'station_code':'123','requested_period':['2024-06-01','2024-06-30'],'frames':[frame()]}))
    (raw/'123.source.json').write_text(json.dumps({'sha256':'0'*64}))
    plan={'requested_period':['2024-06-01','2024-06-30'],'stations':[{'station_code':'123','canonical_entity_id':'ent_reviewed','scope_status':'REVIEWED_CONNECTED_DRAINAGE'}],'boundary_sha256':'a'*64,'reviewed_proofs':[]}
    with pytest.raises(ValueError,match='SHA'):refresh.normalize(tmp_path,plan,project_root=tmp_path)


def test_immutable_output_preserves_previous_bytes(tmp_path):
    p=tmp_path/'result.csv'
    refresh.immutable_write(p,b'first')
    refresh.immutable_write(p,b'first')
    with pytest.raises(ValueError):refresh.immutable_write(p,b'changed')
    assert p.read_bytes()==b'first'


def test_duplicate_observation_keys_fail_closed():
    values={name:{'x':{'data':[['123','123'],['2024-06-01']*2,[1,2],['','']]}} for name in ('table_1','table_2')}
    raw={'station_code':'123','requested_period':['2024-06-01','2024-06-30'],'frames':['a'+json.dumps(['0|m|'+json.dumps({'values':values})])]}
    with pytest.raises(ValueError,match='Duplicate'):refresh.validate_response(raw,'123',('2024-06-01','2024-06-30'))


def test_invalid_response_retained_in_quarantine(tmp_path):
    raw={'station_code':'123','requested_period':['2024-06-01','2024-06-30'],'frames':[frame(code='WRONG')]}
    with pytest.raises(ValueError):refresh.persist_response(tmp_path,'123',raw,('2024-06-01','2024-06-30'))
    assert len(list((tmp_path/'quarantine').glob('*.json')))==1
    assert not (tmp_path/'raw/123.json').exists()


def test_missing_and_true_zero_keep_source_flags():
    values={name:{'x':{'data':[['123']*4,['2024-06-01','2024-06-02','2024-06-03','2024-06-04'],[None,0,'NA','bad'],['a','b','c','d']]}} for name in ('table_1','table_2')}
    raw={'station_code':'123','requested_period':['2024-06-01','2024-06-30'],'frames':['a'+json.dumps(['0|m|'+json.dumps({'values':values})])]}
    rows=refresh.validate_response(raw,'123',('2024-06-01','2024-06-30'))
    assert [r['value'] for r in rows[:4]]==[None,0,None,None]
    assert [r['source_value'] for r in rows[:4]]==[None,0,'NA','bad']
    assert [r['source_flag'] for r in rows[:4]]==['a','b','c','d']


def test_station_has_total_deadline(monkeypatch):
    async def endless(*args):await asyncio.sleep(1)
    monkeypatch.setattr(refresh.legacy,'receive',endless)
    with pytest.raises(TimeoutError):asyncio.run(refresh.receive_station(None,timeout=.01))


def test_null_widget_is_not_empty_series():
    raw={'station_code':'123','requested_period':['2024-06-01','2024-06-30'],'frames':['a'+json.dumps(['0|m|'+json.dumps({'values':{'table_1':None,'table_2':None}})])]}
    with pytest.raises(ValueError,match='Malformed'):refresh.validate_response(raw,'123',('2024-06-01','2024-06-30'))


def test_cli_defaults_plan_and_requires_explicit_download(monkeypatch):
    import typer
    from typer.testing import CliRunner
    calls=[]
    def fake_run(*args):calls.append(args);return {'status':'PLANNED'}
    monkeypatch.setattr(refresh,'run',fake_run)
    app=typer.Typer();refresh.register_hydro_refresh_command(app);runner=CliRunner()
    args=['--start','2024-06-01','--end','2024-06-30','--output','x']
    assert runner.invoke(app,args).exit_code==0 and calls[-1][-2:]==(False,False)
    assert runner.invoke(app,args+['--allow-download']).exit_code!=0
