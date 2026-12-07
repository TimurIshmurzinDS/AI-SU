import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
from src.facts.adapters.annual_invalid_calendar_placeholders import is_placeholder

def test_only_unambiguous_missing_dash_is_discardable():
    assert all(is_placeholder(x)for x in ['-','–','—',' - '])
    assert not any(is_placeholder(x)for x in ['0','нб','- )','- -','1','*',''])

def test_native_invalid_dash_vs_numeric_fail_closed():
    import json,pymupdf,pytest
    from src.facts.adapters.annual_invalid_calendar_placeholders import extract_exact_header,invalid_slots
    from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
    root=Path(__file__).resolve().parents[1]
    s=next(s for s in json.loads((root/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records'] if s['year']==2002)
    with pymupdf.open(root/s['raw_path']) as doc:
        reg=extract_ordinal_registry(doc,2002,s['sha256']);before=doc[21].get_text('words')
        out=extract_exact_header(doc[21],2002,reg)
        assert len(out['records'])==365 and doc[21].get_text('words')==before
        assert any(x['matrix_month']==6 and x['matrix_day']==31 and x['raw_value']=='-' and x['date']is None for x in out['station_identity_proof']['invalid_calendar_slots'])
        assert any(x['raw_value']=='175 )' for x in invalid_slots(doc[37],2002))
        with pytest.raises(ValueError,match='NON_MISSING'):extract_exact_header(doc[37],2002,reg)
