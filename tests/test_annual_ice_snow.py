import sys,json
from pathlib import Path
import pytest,pymupdf
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_ice_snow import extract_page,ice_cell
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry

def test_cells_keep_zero_and_source_conditions():
    assert ice_cell('0','snow_depth_on_ice')['value']==0
    assert ice_cell('0','snow_depth_on_ice')['interpretation']=='SOURCE_REPORTED_ZERO_NOT_PROOF_OF_NO_SNOW'
    assert ice_cell('-','ice_thickness')['value'] is None
    assert ice_cell('прмз','ice_thickness')['value'] is None
    assert ice_cell('22ю','ice_thickness')['flags']=='ю'
    assert ice_cell('-2','ice_thickness')['value']==-2
    assert ice_cell('-2','ice_thickness')['status']=='REVIEW_NEGATIVE_THICKNESS'

def test_real_nominal_slots_not_dates():
    ss=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records']
    s=next(x for x in ss if x['year']==2001)
    with pymupdf.open(ROOT/s['raw_path']) as doc:
        registry=extract_ordinal_registry(doc,2001,s['sha256'])
        blocks,bad=extract_page(doc[123],2001,registry,{})
        b=next(b for b in blocks if b['station_code']=='14002')
        assert len(b['records'])==120
        r=next(r for r in b['records'] if r['source_month']==1 and r['source_nominal_day']=='25' and r['parameter']=='ice_thickness')
        assert r['value']==28 and r['observation_date'] is None
        assert any(r['source_nominal_day']=='LAST_DAY' for r in b['records'])

def test_lake_separate_sections_and_identity_guard():
    from src.facts.adapters.annual_lake_levels import lake_registry,canonical_site_status
    ss=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records']
    s=next(x for x in ss if x['year']==2024)
    with pymupdf.open(ROOT/s['raw_path']) as doc:
        river,bad=extract_page(doc[328],2024,{}, {})
        b=next(b for b in river if b['station_code']=='14014')
        cells=[r for r in b['records'] if r['source_month']==2 and r['source_nominal_day']=='5']
        assert {r['parameter']:r['value'] for r in cells}=={'snow_depth_on_ice':10,'ice_thickness':26}
        registry=lake_registry(doc,2024,s['sha256'])
        blocks,bad=extract_page(doc[384],2024,{},registry)
        assert len(blocks)>=3
        sections=[b for b in blocks if 'Мынарал' in b['source_section_label']]
        assert len(sections)==2 and sections[0]['source_section_label']!=sections[1]['source_section_label']
        b=blocks[0]
        cell=next(r for r in b['records'] if r['source_month']==2 and r['source_nominal_day']=='20' and r['parameter']=='ice_thickness')
        assert cell['value']==38 and cell['observation_date'] is None
        assert canonical_site_status({'station_code':'14911'}, {})=='IDENTITY_REVIEW_REQUIRED'

def test_unsupported_page_fails_without_synthesized_values():
    class Page:
        def get_text(self,mode=None):return [] if mode=='words' else 'unrelated table'
    with pytest.raises(ValueError,match='NOT_ICE'):extract_page(Page(),2024,{},{})

def test_eight_month_source_does_not_fabricate_may_june():
    ss=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records']
    s=next(x for x in ss if x['year']==2012)
    with pymupdf.open(ROOT/s['raw_path']) as doc:
        blocks,bad=extract_page(doc[279],2012,{},{})
        assert blocks and len(blocks[0]['records'])==96
        assert {r['source_month'] for r in blocks[0]['records']}=={9,10,11,12,1,2,3,4}

def test_actual_printed_alternative_table_number_retained():
    ss=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records']
    s=next(x for x in ss if x['year']==2015)
    with pymupdf.open(ROOT/s['raw_path']) as doc:
        blocks,bad=extract_page(doc[295],2015,{},{})
        assert blocks and blocks[0]['source_table']=='1.13'
        assert all(r['observation_date'] is None for b in blocks for r in b['records'])
