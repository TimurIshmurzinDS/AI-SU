from scripts.normalize_persona_closure import header_paths, typed_cell, period_metadata, resolve_station, physical_spec, reconcile_physical


def test_nested_header_spans_preserve_dimensions():
    html='<thead><tr><th rowspan="2">Station</th><th colspan="2">Rain, mm</th></tr><tr><th>I</th><th>II</th></tr></thead>'
    assert header_paths(html)==[['Station'],['Rain, mm','I'],['Rain, mm','II']]


def test_missing_zero_and_codes_are_distinct():
    assert typed_cell(' 0 ',['Осадки, мм'])['value_numeric']==0
    assert typed_cell(' — ',['Осадки, мм'])['value_numeric'] is None
    assert typed_cell('99',['Видимость, шифр'])['value_kind']=='categorical_code'
    assert typed_cell('99',['Видимость, шифр'])['value_numeric'] is None
    assert typed_cell('7',['Число наступления максимума'])['value_kind']=='date_component'
    assert typed_cell('7',['Непонятный показатель'])['loader_eligible'] is False


def test_period_not_invented_from_historical_table():
    assert period_metadata('spr_01',{})['period_start'] is None
    assert period_metadata('01',{'syear_01':'2024','smonth_01':'2'})['period_end']=='2024-02-29'


def test_global_homonym_not_assigned_to_basin():
    stations={'a':{'canonical_entity_id':'a'},'b':{'canonical_entity_id':'b'}}
    names={'same':{'a','b'}}
    assert resolve_station('same','ALL',stations,names,{} )[0] is None
    assert resolve_station('same','KZ-ALM',stations,names,{'KZ-ALM':['a']})[0]=='a'


def test_physical_subset_does_not_convert_date_or_threshold_to_measurement():
    assert physical_spec('01',['ТЕМПЕРАТУРА ВОЗДУХА, градусы','Сред.'],1)['unit']=='degC'
    assert physical_spec('01',['ТЕМПЕРАТУРА ВОЗДУХА, градусы','Дата'],5) is None
    assert physical_spec('07',['Число дней с осадками по градациям, не менее мм','0.1'],8) is None
    assert physical_spec('spr_precip_2_1',['I'],1)['aggregation_period']=='month_01'


def test_conflict_excludes_entire_key_and_identical_replays_deduplicate():
    records=[{'key':'a','value_numeric':1,'missing':False,'source_cell_id':'s1'},
             {'key':'a','value_numeric':2,'missing':False,'source_cell_id':'s2'},
             {'key':'b','value_numeric':0,'missing':False,'source_cell_id':'s3'},
             {'key':'b','value_numeric':0,'missing':False,'source_cell_id':'s4'}]
    clean,conflicts=reconcile_physical(records)
    assert len(clean)==1 and clean[0]['key']=='b' and len(clean[0]['source_cells'])==2
    assert len(conflicts)==2 and all(x['key']=='a' for x in conflicts)
