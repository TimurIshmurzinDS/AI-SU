import copy,hashlib,json
import pytest
from scripts.normalize_persona_effective_corpus import request_key, validate_fresh, cutoff_date, select_version, resolve_selector, implicit_selectors, station_header, reviewed_physical_spec
from scripts.normalize_persona_closure import reconcile_physical

def sample():
    t={'request':{'draw':2,'length':-1},'response':{'draw':2,'recordsFiltered':1},'before_draw':1,'output_generation_before':1,'output_generation_after':2}
    raw={'source_inputs':{'region_01':'ALL'},'rows':[['X',1]],'info':{'recordsDisplay':1},'transport':t,'freshness_pair':{'first_transport':copy.deepcopy(t),'first_rows_sha256':'x','second_rows_sha256':'x'}}
    digest=hashlib.sha256(json.dumps(raw['rows'],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    raw['freshness_pair'].update(first_rows_sha256=digest,second_rows_sha256=digest)
    return raw,{'inputs':dict(raw['source_inputs']),'table':'01'},{'status':'RAW_ACQUIRED_NOT_NORMALIZED','rows':1}

def test_exact_inputs_not_partial_key():
    assert request_key({'table':'x','inputs':{'a':'1'}})!=request_key({'table':'x','inputs':{'a':'1','station':'2'}})

def test_old_frame_rejected():
    raw,req,p=sample();raw['transport']['response']['draw']=1
    with pytest.raises(ValueError):validate_fresh(raw,req,p)

def test_exact_row_hash_and_full_source_inputs():
    raw,req,p=sample();validate_fresh(raw,req,p)
    raw['rows'][0][1]=2
    with pytest.raises(ValueError,match='hash'):validate_fresh(raw,req,p)
    raw,req,p=sample();raw['source_inputs']['hidden']='new'
    with pytest.raises(ValueError,match='input'):validate_fresh(raw,req,p)

def test_null_widget_not_zero_and_baseline_not_fresh():
    raw={'source_inputs':{},'source_render':{'x_null':True,'server_value':{'x':None},'generation':2},'output_generation_before':1}
    req={'inputs':{}};receipt={'status':'SOURCE_RETURNED_NULL_WIDGET_NOT_ABSENCE_PROOF','rows':None}
    validate_fresh(raw,req,receipt)
    receipt['rows']=0
    with pytest.raises(ValueError,match='zero'):validate_fresh(raw,req,receipt)
    with pytest.raises(ValueError,match='provisional'):validate_fresh({'source_inputs':{}},req,{'status':'old'})

def test_provisional_never_promoted():
    assert select_version({'fresh':False},None)['fresh'] is False
    with pytest.raises(ValueError):select_version({'key':'a'},{'key':'b','fresh':True})

def test_snapshot_cutoff_not_date_shift():
    assert cutoff_date('19',{'syear_19':'2026','smonth_19':'11'},'18','2026-11-18')=='2026-11-18'
    with pytest.raises(ValueError,match='AFTER_SNAPSHOT'):cutoff_date('19',{'syear_19':'2026','smonth_19':'11'},'19','2026-11-18')

def test_selector_exact_identity_no_fuzzy():
    stations={'1':{'canonical_entity_id':'ent_1'}};names={'alpha':{'1'}}
    req={'table':'19','station_id':'1','canonical_entity_id':'ent_1','source_option_label':'Alpha','inputs':{'stations_19':'Alpha'}}
    assert resolve_selector(req,stations,names,{},'Alpha')=='1'
    with pytest.raises(ValueError):resolve_selector(req,stations,names,{},'Alphax')

def test_implicit_default_cannot_mean_all_stations():
    assert implicit_selectors({'controls':[{'id':'stations_19','value':'Alpha'}]}, {'inputs':{'region_19':'ALL'}})
    assert not implicit_selectors({'controls':[{'id':'stations_19','value':'Alpha'}]}, {'inputs':{'region_19':'ALL','stations_19':'Alpha'}})

def test_conflicting_key_all_records_excluded():
    records=[{'key':'same','value_numeric':x,'missing':False}for x in (0,1,0)]
    clean,conflicts=reconcile_physical(records)
    assert not clean and len(conflicts)==3

def test_source_spaced_station_heading():
    assert station_header(['С Т А Н Ц И Я'])
    assert not station_header(['Дата'])

def test_wind_requires_exact_physical_header_not_date_or_frequency():
    assert reviewed_physical_spec('04',['Скорость ветра, м/с','Сред.'],1)['unit']=='m/s'
    assert reviewed_physical_spec('ej_04',['Скорость ветра м/с','Макс.'],2)['parameter_id']=='wind_speed_source_maximum'
    assert reviewed_physical_spec('04',['Скорость ветра, м/с','Дата'],3)is None
    assert reviewed_physical_spec('04',['Число случаев по градациям скоростей','0-1'],4)is None
    assert reviewed_physical_spec('04',['Скорость ветра','Сред.'],1)is None

def test_generic_degrees_not_silently_celsius():
    from scripts.normalize_persona_effective_corpus import typed_cell,temperature_unit_proof
    header=['ТЕМПЕРАТУРА ВОЗДУХА, градусы','Сред.']
    assert typed_cell('3.2',header)['unit']=='degree_unspecified'
    assert reviewed_physical_spec('01',header,1)is None
    assert reviewed_physical_spec('ej_01',header,1)is None
    spec=reviewed_physical_spec('spr_temp_01',['I'],1)
    assert spec['unit']=='degC' and spec['unit_proof']==temperature_unit_proof()
    precip=reviewed_physical_spec('spr_precip_2_1',['I'],1)
    assert precip['unit']=='mm' and '2.1.'in precip['unit_proof']['exact_heading']

def test_frozen_provisional_with_implicit_selector_stays_provisional(tmp_path,monkeypatch):
    import scripts.normalize_persona_effective_corpus as m
    from scripts.normalize_persona_closure import sha
    monkeypatch.setattr(m,'ROOT',tmp_path)
    raw=tmp_path/'raw.json';raw.write_text('{}');receipt=tmp_path/'receipt.json';receipt.write_text('{}')
    entry={'source':{'path':'raw.json','sha256':sha(raw)},'receipt':{'path':'receipt.json','sha256':sha(receipt)},
           'freshness_proven':False,'status':'BASELINE_PROVISIONAL_NOT_REVALIDATED','request':{'id':'x'},'actual_unrequested_station_controls':[{'id':'station_x','value':'A'}]}
    (tmp_path/'manifest.json').write_text(json.dumps({'artifacts':[],'plan_proofs':[],'identity_proofs':[]}))
    (tmp_path/'effective-requests.jsonl').write_text(json.dumps(entry));(tmp_path/'pending-requests.json').write_text('[]')
    monkeypatch.setattr(m,'read_response',lambda folder,request,fresh:{'fresh':fresh})
    selected,_,_=m.frozen_inventory(tmp_path);assert selected==[{'fresh':False}]

@pytest.mark.parametrize('field,value',[('value_numeric',99),('unit','km/h'),('station_id','2'),('freshness_proven',False)])
def test_typed_readback_detects_semantic_tampering(field,value):
    from scripts.verify_persona_effective_corpus import verify_typed_record
    from scripts.normalize_persona_closure import typed_cell,period_metadata,canonical_bytes
    header=['Скорость ветра, м/с','Сред.'];raw={'rows':[['Alpha','3.2']],'source_inputs':{'syear_04':'2024','smonth_04':'6'}}
    req={'table':'04','inputs':raw['source_inputs']};period=period_metadata('04',req['inputs']);spec=reviewed_physical_spec('04',header,1)
    record={**typed_cell('3.2',header),**spec,'row_index':0,'column_index':1,'raw_row':raw['rows'][0],'source_header':header,
        'request_inputs':req['inputs'],'period':period,'table_id':'04','snapshot_cutoff':'2026-11-18','observation_date':None,
        'station_id':'1','entity_id':'ent_1'}
    record['key']=hashlib.sha256(canonical_bytes(['1',spec['parameter_id'],period,spec['aggregation_period']])).hexdigest()
    entry={'freshness_proven':True,'normalization_included':True,'request':req};stations={'1':{'canonical_entity_id':'ent_1'}}
    verify_typed_record(record,raw,[['Station'],header],entry,stations,{'alpha':{'1'}},{},'2026-11-18',True)
    if field=='freshness_proven':entry[field]=value
    else:record[field]=value
    with pytest.raises(AssertionError):verify_typed_record(record,raw,[['Station'],header],entry,stations,{'alpha':{'1'}},{},'2026-11-18',True)

def test_provider_error_requires_repeated_exact_inputs():
    from scripts.reconcile_persona_provider_errors import repeated_provider_errors
    req={'id':'x','inputs':{'station':'A'}}
    item={'request_id':'x','debug':{'source_inputs':req['inputs'],'pane_text':'An error has occurred.'}}
    assert not repeated_provider_errors(req,[item])
    assert len(repeated_provider_errors(req,[item,item]))==2
    assert not repeated_provider_errors({'id':'x','inputs':{'station':'B'}},[item,item])
    assert not repeated_provider_errors(req,[{'request_id':'x','debug':{'source_inputs':req['inputs'],'pane_text':'Timeout'}}]*2)

def test_frozen_provider_blocked_ignores_later_raw(tmp_path,monkeypatch):
    import scripts.normalize_persona_effective_corpus as m
    from scripts.normalize_persona_closure import sha
    from scripts.reconcile_persona_provider_errors import repeated_provider_errors,REASON
    monkeypatch.setattr(m,'ROOT',tmp_path)
    req={'id':'x','table':'19','inputs':{'station':'A'}}
    attempts=[{'request_id':'x','at':str(i),'debug':{'source_inputs':req['inputs'],'pane_text':'An error has occurred.','table_html':'OLD HIDDEN TABLE'}}for i in range(2)]
    plan=tmp_path/'plan.json';plan.write_text(json.dumps({'requests':[req]}))
    log=tmp_path/'failures.jsonl';log.write_text('\n'.join(map(json.dumps,attempts)))
    entry={'request':req,'status':REASON,'fresh_error_event_verified':False,'fresh_data_available':False,'data_absence_proven':False,'rows':None,
           'plan_proof':{'path':'plan.json','sha256':sha(plan)},'failure_log_proof':{'path':'failures.jsonl','sha256':sha(log)},'attempts':repeated_provider_errors(req,attempts)}
    ledger=tmp_path/'ledger.json';ledger.write_text(json.dumps(entry));monkeypatch.setattr(m,'PROVIDER_ERRORS',ledger)
    audit={'source':{'path':'ledger.json','sha256':sha(ledger)},'receipt':{'path':'ledger.json','sha256':sha(ledger)},'freshness_proven':False,'normalization_included':False,'provider_blocked':entry}
    (tmp_path/'manifest.json').write_text(json.dumps({'artifacts':[],'plan_proofs':[],'identity_proofs':[]}))
    (tmp_path/'effective-requests.jsonl').write_text(json.dumps(audit));(tmp_path/'pending-requests.json').write_text('[]')
    monkeypatch.setattr(m,'read_response',lambda *a:pytest.fail('Frozen blocked entry must never reopen raw'))
    first,_,_=m.frozen_inventory(tmp_path)
    (tmp_path/'raw').mkdir();(tmp_path/'raw/x.json').write_text(json.dumps({'rows':[['NEW DATA']]}))
    second,_,_=m.frozen_inventory(tmp_path)
    assert first==second and second[0]['fresh']is False and second[0]['raw']=={}
    invalid=dict(entry,rows=0)
    with pytest.raises(ValueError,match='disposition'):m.validate_blocked(invalid)
    log.write_text('changed')
    with pytest.raises(ValueError,match='SHA'):m.validate_blocked(entry)

def test_versioned_provider_errors_ledger_preserved_across_replay(tmp_path,monkeypatch):
    import scripts.normalize_persona_closure as closure
    import scripts.normalize_persona_effective_corpus as m
    import scripts.reconcile_persona_provider_errors as rec
    from scripts.normalize_persona_closure import canonical_bytes,proof,sha
    monkeypatch.setattr(closure,'ROOT',tmp_path);monkeypatch.setattr(m,'ROOT',tmp_path);monkeypatch.setattr(rec,'ROOT',tmp_path)
    monkeypatch.setattr(rec,'BASE',tmp_path/'climate');(tmp_path/'climate').mkdir()
    monkeypatch.setattr(rec,'FOLDERS',('persona-station-corrections',))
    monkeypatch.setattr(m,'PROVIDER_ERRORS',tmp_path/'climate/provider-errors-final-v1.json')
    (tmp_path/'climate/provider-errors-final-v1.json').write_bytes(b'{"v1":true}')
    folder=tmp_path/'climate/persona-station-corrections';(folder/'raw').mkdir(parents=True)
    req={'id':'x','table':'19','inputs':{'stations_19':'A'}}
    (folder/'request-plan.json').write_bytes(canonical_bytes({'requests':[req]}))
    attempts=[{'request_id':'x','at':str(i),'debug':{'source_inputs':req['inputs'],'pane_text':'An error has occurred.'}}for i in range(2)]
    (folder/'failures.jsonl').write_text('\n'.join(map(json.dumps,attempts)),encoding='utf8')
    v2=tmp_path/'climate/provider-errors-final-v2.json'
    rec.main(v2)
    assert (tmp_path/'climate/provider-errors-final-v1.json').read_bytes()==b'{"v1":true}'
    entry=json.loads(v2.read_text(encoding='utf8'))['blocked_requests'][0]
    audit={'source':{'path':'climate/provider-errors-final-v2.json','sha256':sha(v2)},'receipt':{'path':'climate/provider-errors-final-v2.json','sha256':sha(v2)},'freshness_proven':False,'normalization_included':False,'provider_blocked':entry}
    frozen=tmp_path/'frozen';frozen.mkdir();(frozen/'manifest.json').write_text(json.dumps({'artifacts':[],'plan_proofs':[],'identity_proofs':[]}))
    (frozen/'effective-requests.jsonl').write_text(json.dumps(audit),encoding='utf8');(frozen/'pending-requests.json').write_text('[]')
    selected,_,_=m.frozen_inventory(frozen)
    assert len(selected)==1 and selected[0]['path']==v2 and proof(selected[0]['path'])['path']=='climate/provider-errors-final-v2.json'
