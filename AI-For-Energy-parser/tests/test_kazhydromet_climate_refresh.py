from datetime import datetime
import pytest
from src.orchestration.kazhydromet_climate_refresh import validate_rows,validate_period

def test_new_scope_groups_preserve_existing_canonical_boundaries():
    from src.orchestration.kazhydromet_climate_refresh import scope_station_groups,prepare
    groups=scope_station_groups('data/assessment_context/balkhash-alakol-kz-scope.json',None)
    assert sorted(len(g) for g in groups)==[4,38]
    assert any('4568210' in g and len(g)==4 for g in groups)
    old=prepare('2024-06-01','2024-06-30',['4278020'],'data/assessment_context/balkhash-alakol-kz-scope.json')
    new=prepare('2024-06-01','2024-06-30',['4568210'],'data/assessment_context/balkhash-alakol-kz-scope.json')
    assert old['boundary_sha256']!=new['boundary_sha256']
    assert 'canonical_scope_manifest' not in old
    assert new['scope_id']=='balkhash-alakol-kz-v1'
    with pytest.raises(ValueError):scope_station_groups('data/assessment_context/balkhash-alakol-kz-scope.json',['9999999'])


def test_values_preserve_null_zero_tokens():
    result=validate_rows([['Station',datetime(2024,6,1),None,0,'*','bad']],['Station','Date','a','b','c','d'],
                         ['Station','Date','a','b','c','d'],'Station',('2024-06-01','2024-06-30'))
    assert result[0][2:]==[None,0,'*','bad']


@pytest.mark.parametrize('row', [['Other','2024-06-01',0],['Station','2024-07-01',0],['Station','invalid',0]])
def test_wrong_identity_date_rejected(row):
    with pytest.raises(ValueError):validate_rows([row],['Station','Date','a'],['Station','Date','a'],'Station',('2024-06-01','2024-06-30'))


def test_duplicate_and_header_rejected():
    row=['Station','2024-06-01',0]
    with pytest.raises(ValueError):validate_rows([row,row],['Station','Date','a'],['Station','Date','a'],'Station',('2024-06-01','2024-06-30'))
    with pytest.raises(ValueError):validate_rows([row],['Station','Date','b'],['Station','Date','a'],'Station',('2024-06-01','2024-06-30'))


@pytest.mark.parametrize('period',[('2024-02-02','2024-02-01'),('2020-01-01','2024-01-01'),('2099-01-01','2099-01-02')])
def test_invalid_period(period):
    with pytest.raises(ValueError):validate_period(*period)


def test_normalized_missing_values_and_immutable_replay(tmp_path,monkeypatch):
    import json,csv
    from openpyxl import Workbook
    from src.orchestration import kazhydromet_climate_refresh as module
    monkeypatch.setattr(module,'PROJECT',tmp_path)
    folder=tmp_path/'version';raw=folder/'raw';raw.mkdir(parents=True)
    headers=['Station','Date']+[p[0] for p in module.PARAMETERS]
    wb=Workbook();ws=wb.active;ws.title='Data';ws.append(headers)
    ws.append(['Station',datetime(2024,6,1),None,0,'*','bad']+[None]*19)
    path=raw/'1.xlsx';wb.save(path)
    proof={'station_id':'1','source_url':'official','local_path':path.relative_to(tmp_path).as_posix(),'sha256':module.digest(path),
           'requested_inputs':{'station':['1'],'dates':['2024-06-01','2024-06-30'],'type':'dd','parameters':['a']}}
    (raw/'1.source.json').write_text(json.dumps(proof),encoding='utf8')
    plan={'stations':[{'station_id':'1','archive_name':'Station','zone_id':'zone'}],'expected_headers':headers,
          'requested_start':'2024-06-01','requested_end':'2024-06-30','request_parameters':['a'],'source_url':'official',
          'features':[],'parameters':[],'boundary_sha256':'boundary','reviewed_proofs':[]}
    result=module.normalize(folder,plan)
    assert result['numeric_measurements']==1
    csv_path=folder/'normalized/daily-measurements.csv';before=csv_path.read_bytes()
    rows=list(csv.DictReader(csv_path.open(encoding='utf-8-sig')))
    assert rows[0]['value']=='0.0' and rows[0]['raw_value']=='0'
    assert module.normalize(folder,plan)==result and csv_path.read_bytes()==before
    assert result['station_coverage'][0]['non_numeric_source_tokens']=={'*':1,'bad':1}


def test_refresh_preserves_old_raw_token_only_for_whitespace():
    from scripts.ingest_kazhydromet_climate import reconcile_whitespace
    old={'value_numeric':1.5,'unit':'degC','canonical_metadata':{'source_value':' 1.5 ','flag':'original'},'value_text':None,'value_json':None}
    fresh={'value_numeric':1.5,'unit':'degC','canonical_metadata':{'source_value':'1.5','flag':'original'}}
    assert reconcile_whitespace(fresh,old)['canonical_metadata']==old['canonical_metadata']
    decimal_old=dict(old,value_numeric=7,canonical_metadata={'source_value':' 7.0 ','flag':'original'})
    decimal_new=dict(fresh,value_numeric=7,canonical_metadata={'source_value':'7','flag':'original'})
    assert reconcile_whitespace(decimal_new,decimal_old)['canonical_metadata']==decimal_old['canonical_metadata']
    for altered in [dict(fresh,value_numeric=2),dict(fresh,unit='m'),dict(fresh,canonical_metadata={'source_value':'1.5*','flag':'original'}),dict(fresh,canonical_metadata={'source_value':'1.5','flag':'changed'})]:
        with pytest.raises(ValueError):reconcile_whitespace(altered,old)
    for token in ['NaN','NA','1.5e0','1,5','1.5 flag']:
        with pytest.raises(ValueError):reconcile_whitespace(dict(fresh,canonical_metadata={'source_value':token,'flag':'original'}),old)
    exact_old=dict(old,canonical_metadata={'source_value':'1,5','flag':'original'})
    exact_new=dict(fresh,canonical_metadata={'source_value':'1,5','flag':'original'})
    assert reconcile_whitespace(exact_new,exact_old)==exact_new
