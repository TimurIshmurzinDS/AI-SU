import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
from src.facts.adapters.annual_marker_variants import marker_proofs

def span(text,size,y,x,flags=20):return {'text':text,'size':size,'origin':[x,y],'bbox':[x,y-10,x+8,y+2],'flags':flags}
def fixture(marker='1',main='7.'):
    spans=[span(main,14,100,10),span(marker,9,95,20,21),span('р. Турген – с. Таутурген',14,100,30)]
    return {'blocks':[{'lines':[{'spans':spans,'bbox':[10,80,200,105]}]}]},spans
def test_postdot_marker_requires_raise_flag_and_exact_full_label():
    d,s=fixture();reg={'7':{'station_label':'р. Турген – с. Таутурген'}}
    assert len(marker_proofs(d,reg))==1
    s[1]['origin'][1]=100
    assert marker_proofs(d,reg)==[]
    s[1]['origin'][1]=95;reg['7']['station_label']='р. Турген – другой пост'
    assert marker_proofs(d,reg)==[]
def test_greek_i_retained_not_silently_transliterated():
    d,s=fixture('Ι','7');s[2]['text']='. р. Турген – с. Таутурген'
    p=marker_proofs(d,{'7':{'station_label':'р. Турген – с. Таутурген'}})[0]
    assert p['marker_raw']=='Ι' and p['marker_codepoint']=='U+0399'
def test_normal_digit_is_not_accepted_marker():
    d,s=fixture();s[1]['flags']=20
    assert marker_proofs(d,{'7':{'station_label':'р. Турген – с. Таутурген'}})==[]

def test_real_greek_and_postdot_pages_keep_original_cells():
    import json,pymupdf
    from src.facts.adapters.annual_marker_variants import extract_exact_header
    from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
    root=Path(__file__).resolve().parents[1]
    sources=json.loads((root/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']
    definitions=json.loads((root/'output/cleaning-20261119/annual/ordinal-marker-qualification-v1/published-marker-definitions.json').read_text(encoding='utf8'))
    for year,page_no,ordinal,parameter in [(2001,76,'2','discharge'),(2011,34,'9','water_level')]:
        s=next(s for s in sources if s['year']==year)
        with pymupdf.open(root/s['raw_path']) as doc:
            reg=extract_ordinal_registry(doc,year,s['sha256']);definition=next(d for d in definitions if d['source_year']==year and d['parameter']==parameter)
            before=doc[page_no-1].get_text('words');result=extract_exact_header(doc[page_no-1],year,reg,definition)
            assert result['station_code']==reg[ordinal]['station_code'] and len(result['records'])==365
            assert doc[page_no-1].get_text('words')==before

    # A proven glyph does not repair a missing same-book registry identity.
    import pytest
    s=next(s for s in sources if s['year']==2011)
    with pymupdf.open(root/s['raw_path']) as doc:
        reg=extract_ordinal_registry(doc,2011,s['sha256']);definition=next(d for d in definitions if d['source_year']==2011 and d['parameter']=='water_level')
        assert '7' not in reg
        with pytest.raises(ValueError,match='EXACT_LABEL_PROOF'):extract_exact_header(doc[31],2011,reg,definition)
