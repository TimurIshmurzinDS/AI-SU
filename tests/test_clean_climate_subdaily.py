from datetime import datetime
import json
import openpyxl
import pyarrow.parquet as pq
import pytest
from scripts.clean_climate_subdaily import clean_cell, temporal_key, clean_workbook, PARAMETERS


def test_missing_zero_and_invalid_numeric_are_distinct():
    assert clean_cell(None,'n',False)['status']=='MISSING_SOURCE_CELL'
    assert clean_cell(0,'n',False)['numeric_value']==0
    assert clean_cell(' -1,25 ','s',False)['numeric_value']==-1.25
    for value in ('NaN','inf','trace','999*'):
        parsed=clean_cell(value,'s',False)
        assert parsed['numeric_value'] is None and parsed['status']=='QUARANTINED_VALUE'
        assert parsed['raw_value']==value


def test_categories_preserve_codes_without_continuous_numeric_values():
    parsed=clean_cell('00','s',True)
    assert parsed['category_code']=='00' and parsed['numeric_value'] is None
    assert clean_cell('unknown','s',True)['status']=='QUARANTINED_VALUE'


@pytest.mark.parametrize('code,value',[('humidity_3h',999),('humidity_3h',-1),('pressure_3h',-1),('atm_3h_st',-1),('wind_speed',-1),('rrr',-0.1),('wind_dir',361)])
def test_physical_impossibilities_are_quarantined_without_losing_raw(code,value):
    result=clean_cell(value,'n',False,code)
    assert result['numeric_value'] is None and result['raw_value']==str(value)
    assert result['status']=='QUARANTINED_PHYSICAL_RANGE'


@pytest.mark.parametrize('code,value',[('humidity_3h',100),('wind_dir',360),('wind_speed',0),('rrr',0),('temp_3h_air',-20)])
def test_valid_boundaries_and_negative_temperature_remain_source_values(code,value):
    assert clean_cell(value,'n',False,code)['numeric_value']==value


def test_terms_preserve_source_day_without_timezone_conversion():
    assert temporal_key(datetime(2024,6,1),'18')==('2024-06-01',18)
    assert temporal_key(datetime(2024,6,1),'00')==('2024-06-01',0)
    for day,hour in [(datetime(2024,6,1,1),'00'),(datetime(2024,6,1),'24'),('not-date','03')]:
        with pytest.raises(ValueError):temporal_key(day,hour)


def test_changed_source_units_fail_closed(tmp_path):
    source=tmp_path/'changed.xlsx';book=openpyxl.Workbook();sheet=book.active
    headers=['Станция','Дата','Срок']+[p['source_header'] for p in PARAMETERS]
    headers[3]='Температура воздуха, °F';sheet.append(headers);book.save(source)
    with pytest.raises(ValueError,match='headers'):
        clean_workbook(source,tmp_path/'out',{'station_id':'123','archive_name':'Station'},['1900-01-01','2026-11-17'])
    assert not (tmp_path/'out/manifest.json').exists()


def test_excel_formula_is_not_interpreted_as_observation():
    parsed=clean_cell('=1+2','f',False)
    assert parsed['numeric_value'] is None and parsed['status']=='QUARANTINED_VALUE'
    assert parsed['raw_value']=='=1+2'


def test_streaming_conflicts_duplicates_and_invalid_identity_quarantine(tmp_path):
    source=tmp_path/'source.xlsx';book=openpyxl.Workbook();sheet=book.active
    sheet.append(['Станция','Дата','Срок']+[p['source_header'] for p in PARAMETERS])
    def row(hour,value=1,name='Station'):
        return [name,datetime(2024,6,1),hour,value]+[None]*22
    for values in [row('18'),row('18'),row('21'),row('21',2),row('00'),row('03',name='Other')]:sheet.append(values)
    book.save(source)
    result=clean_workbook(source,tmp_path/'clean',{'station_id':'123','archive_name':'Station','canonical_entity_id':'ent_123'},['1900-01-01','2026-11-17'])
    assert result['raw_rows']==6 and result['clean_rows']==2 and result['duplicate_rows']==1
    assert result['quarantine_rows']==3 and result['conflict_keys']==1
    clean=pq.read_table(tmp_path/'clean/clean.parquet').to_pylist()
    assert {r['source_term_hour'] for r in clean}=={0,18}
    assert all(r['time_basis']=='UNKNOWN_SOURCE_TIME_BASIS' for r in clean)
    assert all(r['source_date']=='2024-06-01' for r in clean)
    assert json.loads(clean[0]['raw_cells_json'])[1]['value']=='2024-06-01T00:00:00'
    with pytest.raises(ValueError):clean_workbook(source,tmp_path/'clean',{'station_id':'123'},['1900-01-01','2026-11-17'])
