import pytest
from scripts.acquire_kazhydromet_hydro_history import decode_columns, decode_frame

def test_column_major_rows_keep_zero_missing_and_quality_flag():
    rows=decode_columns([['14002']*3,['2024-01-01','2024-01-02','2024-01-03'],['0',None,'12.3'],['*','','ю']], '14002','water_level')
    assert [r['value'] for r in rows]==[0,None,12.3]
    assert rows[0]['source_flag']=='*' and rows[2]['source_flag']=='ю'
    assert rows[0]['unit']=='cm' and rows[0]['datum']=='local_station_zero'

def test_station_mismatch_or_unequal_columns_refused():
    with pytest.raises(ValueError):decode_columns([['14001'],['2024-01-01'],['2']], '14002','discharge')
    with pytest.raises(ValueError):decode_columns([['14002'],[],['2']], '14002','discharge')

def test_sockjs_transport_decoding():
    assert decode_frame('o')==[]
    assert decode_frame('a["0|m|{\\"values\\":{\\"x\\":1}}"]')==[{'values':{'x':1}}]
