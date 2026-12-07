import importlib.util,json
from pathlib import Path
import pytest
ROOT=Path(__file__).parents[1]
spec=importlib.util.spec_from_file_location('annual_daily',ROOT/'AI-For-Energy-parser/src/facts/adapters/kazhydromet_annual_daily.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_native_reviewed_2023_pages():
    import pymupdf
    receipt=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))
    source=next(r for r in receipt['records']if r['year']==2023)
    with pymupdf.open(ROOT/source['raw_path']) as doc:
        q=m.extract_page(doc[103],2023)
        assert q['station_code']=='14002' and q['parameter']=='discharge'
        assert len(q['records'])==365
        assert q['invalid_calendar_blank_cells']==7
        assert q['records'][0]['value']==284 and q['records'][0]['raw_value']=='284^'
        assert next(r for r in q['records']if r['date']=='2023-02-23')['value']==176
        h=m.extract_page(doc[30],2023)
        assert h['station_code']=='14005' and h['unit']=='cm'
        assert h['records'][0]['value']==1142
        assert h['records'][0]['flags']
        with pytest.raises(ValueError,match='YEAR_CONFLICT'):m.extract_page(doc[103],2024)

def test_missing_flags_and_unrecognized_tokens():
    assert m.parse_cell('-')['value'] is None
    assert m.parse_cell('')['value'] is None
    assert m.parse_cell('нб')['value'] is None
    assert m.parse_cell('нб')['status']=='SOURCE_SYMBOL_UNINTERPRETED'
    assert m.parse_cell('0,000')['value']==0
    assert m.parse_cell('1159 &')['value']==1159
    assert m.parse_cell('12/13')['value'] is None
    assert m.parse_cell('12/13')['status']=='UNPARSED_TOKEN'

def test_old_printed_year_conflict_is_not_silently_relabelled():
    import pymupdf
    receipt=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))
    source=next(r for r in receipt['records']if r['year']==2006)
    with pymupdf.open(ROOT/source['raw_path']) as doc:
        with pytest.raises(ValueError,match='YEAR_CONFLICT_OR_MISSING:2004'):
            m.extract_page(doc[40],2006)

def test_nonempty_impossible_calendar_cell_rejects_entire_grid():
    import pymupdf
    receipt=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))
    source=next(r for r in receipt['records']if r['year']==2023)
    with pymupdf.open(ROOT/source['raw_path']) as doc:
        page=doc[103]; original=page.get_text('words')
        decoded=m.extract_page(page,2023)
        january31=next(r for r in decoded['records']if r['date']=='2023-01-31')
        february1=next(r for r in decoded['records']if r['date']=='2023-02-01')
        x=sum(february1['cell_bbox'][::2])/2
        y=next(w[1]for w in original if w[4]=='31' and abs(w[1]-january31['cell_bbox'][1])<4)
        class AlteredPage:
            def get_text(self,mode=None):
                if mode=='words':return original+[(x,y,x+4,y+10,'9',999,0,0)]
                return page.get_text()
        with pytest.raises(ValueError,match='NONEMPTY_IMPOSSIBLE_DATE'):
            m.extract_page(AlteredPage(),2023)

def test_exact_same_book_ordinal_registry_and_label_guard():
    import pymupdf
    receipt=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))
    source=next(r for r in receipt['records']if r['year']==2001)
    with pymupdf.open(ROOT/source['raw_path']) as doc:
        mapping=m.extract_ordinal_registry(doc,2001,source['sha256'])
        assert mapping['1']['station_code']=='14002'
        assert mapping['1']['source_page']==14
        result=m.extract_page(doc[25],2001,ordinal_registry=mapping)
        assert result['station_code']=='14002'
        assert result['station_identity_basis']=='SAME_PDF_TABLE_1_1_ORDINAL_AND_EXACT_LABEL'
        assert len(result['records'])==365
        assert result['records'][0]['value']==58
        assert next(r for r in result['records']if r['date']=='2001-02-01')['value']==133
        assert next(r for r in result['records']if r['date']=='2001-12-31')['value']==155
        broken={**mapping,'1':{**mapping['1'],'station_label':'different river and station'}}
        with pytest.raises(ValueError,match='ORDINAL_STATION_LABEL_MISMATCH'):
            m.extract_page(doc[25],2001,ordinal_registry=broken)

@pytest.mark.parametrize('year,page,date,value',[(2018,113,'2018-05-19',0.79),(2021,134,'2021-07-22',1.20),(2023,75,'2023-12-01',201)])
def test_visually_reviewed_source_conflicts_are_not_changed_to_dwh(year,page,date,value):
    import pymupdf
    receipt=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))
    source=next(r for r in receipt['records']if r['year']==year)
    with pymupdf.open(ROOT/source['raw_path'])as doc:
        result=m.extract_page(doc[page-1],year)
        assert next(r for r in result['records']if r['date']==date)['value']==value
