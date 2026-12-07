import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
from src.facts.adapters.annual_header_identity import identify_header

def w(text,x,y):return (x,y,x+20,y+10,text,0,0,0)
def registry():return {'3':{'ordinal':'3','station_label':'р. Или – уроч. Капчагай','station_code':'14005'}}
def test_summary_decimals_not_station_identity():
    rows=[(70,[w('3.',0,70),w('р. Или – уроч. Капчагай',30,70)]),(100,[w('16.0',0,100),w('4.57',30,100)])]
    p=identify_header(rows,registry(),allow_roman_marker=False)
    assert p['registry']['station_code']=='14005' and p['format']=='PLAIN_ORDINAL_EXACT_LABEL'

def test_roman_marker_requires_published_definition_and_label():
    rows=[(70,[w('3.I',0,70),w('р. Или – уроч. Капчагай',30,70)])]
    assert identify_header(rows,registry(),allow_roman_marker=False) is None
    assert identify_header(rows,registry(),allow_roman_marker=True)['format']=='EXPLICIT_ROMAN_I_MARKER'
    rows[0][1][1]=w('р. Или – другой пост',30,70)
    assert identify_header(rows,registry(),allow_roman_marker=True) is None

def test_multiple_headers_and_decimal_suffix_fail_closed():
    row=(70,[w('3.',0,70),w('р. Или – уроч. Капчагай',30,70)])
    assert identify_header([row,row],registry(),allow_roman_marker=True) is None
    assert identify_header([(70,[w('3.1',0,70),w('р. Или – уроч. Капчагай',30,70)])],registry(),allow_roman_marker=True) is None

def test_marker_before_dot_one_or_two_native_tokens():
    for words in [[w('3I.',0,70),w('р. Или – уроч. Капчагай',30,70)],
                  [w('3',0,70),w('I.',21,70),w('р. Или – уроч. Капчагай',45,70)]]:
        assert identify_header([(70,words)],registry(),allow_roman_marker=True)['registry']['ordinal']=='3'
        assert identify_header([(70,words)],registry(),allow_roman_marker=False) is None

def test_real_source_numeric_summary_and_roman_marker():
    import json,pymupdf
    from src.facts.adapters.annual_header_identity import extract_exact_header
    from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
    root=Path(__file__).resolve().parents[1]
    sources=json.loads((root/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']
    definitions=json.loads((root/'output/cleaning-20261119/annual/ordinal-marker-qualification-v1/published-marker-definitions.json').read_text(encoding='utf8'))
    for year,page_no,parameter in [(2001,77,'discharge'),(2002,23,'water_level')]:
        s=next(s for s in sources if s['year']==year)
        with pymupdf.open(root/s['raw_path']) as doc:
            registry=extract_ordinal_registry(doc,year,s['sha256'])
            definition=next(d for d in definitions if d['source_year']==year and d['parameter']==parameter)
            result=extract_exact_header(doc[page_no-1],year,registry,definition)
            assert result['station_code']==registry['3']['station_code']
            assert len(result['records'])==365 and result['records'][0]['value']==(368 if year==2001 else 402)
