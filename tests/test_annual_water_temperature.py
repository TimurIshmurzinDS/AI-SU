import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
from src.facts.adapters.annual_water_temperature import resolve_identity, temperature_cell

def test_exact_registry_and_year():
    registry={'1':{'station_code':'14002','station_label':'р. Иле – Добын','source_year':2001}}
    assert resolve_identity('1. р. Иле – Добын',2001,registry)[0]=='14002'
    assert resolve_identity("1'. р. Иле – Добын",2001,registry)[1]['original_header_with_note_markers'].startswith("1'")
    with pytest.raises(ValueError,match='LABEL'):resolve_identity('1. р. Иле – другой',2001,registry)
    with pytest.raises(ValueError,match='YEAR'):resolve_identity('1. р. Иле – Добын, 2000 г.',2001,registry)

def test_explicit_code_and_flags():
    assert resolve_identity('2. 14002. р. Иле',2024,{})[0]=='14002'
    assert temperature_cell('0.0')['value']==0
    assert temperature_cell('-')['value'] is None
    assert temperature_cell('прсх')['value'] is None
    assert temperature_cell('2.3*')['flags']=='*'
    assert temperature_cell('151')['value']==151
    assert temperature_cell('151')['status']=='REVIEW_SURFACE_WATER_RANGE'
    assert temperature_cell('151')['raw_value']=='151'

def test_ambiguous_identity():
    with pytest.raises(ValueError):resolve_identity('1. р. Иле',2001,{})
    with pytest.raises(ValueError):resolve_identity('1. 14002. 14004. р. Иле',2001,{})

def test_real_daily_leap_year_and_old_decades():
    import json,pymupdf
    from src.facts.adapters.annual_water_temperature import extract_page
    from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
    root=Path(__file__).resolve().parents[1]
    sources=json.loads((root/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records']
    source=next(s for s in sources if s['year']==2024)
    with pymupdf.open(root/source['raw_path']) as doc:
        blocks,bad=extract_page(doc[259],2024,{})
        assert not bad and blocks[0]['station_code']=='14002'
        rows=blocks[0]['records'];assert len(rows)==414
        assert rows[0]['value']==1.7
        assert next(r for r in rows if r['period_start']=='2024-01-01' and r['temporal_grain']=='monthly')['value']==2.2
        assert next(r for r in rows if r['period_start']=='2024-02-29')['temporal_grain']=='daily'
        with pytest.raises(ValueError,match='YEAR'):extract_page(doc[259],2023,{})
    source=next(s for s in sources if s['year']==2001)
    with pymupdf.open(root/source['raw_path']) as doc:
        registry=extract_ordinal_registry(doc,2001,source['sha256'])
        blocks,bad=extract_page(doc[113],2001,registry)
        assert any(b['reason']=='BLOCK_YEAR_DIFFERS_FROM_BOOK_REQUIRES_REVIEW' for b in bad)
        block=next(b for b in blocks if b['station_code']=='14002')
        assert len(block['records'])==48
        row=next(r for r in block['records'] if r['period_start']=='2001-02-21')
        assert row['period_end']=='2001-02-28' and row['temporal_grain']=='decadal'
        assert row['value'] is None
