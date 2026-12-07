import sys,json
from pathlib import Path
import pytest
ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters import annual_lake_levels as m

def test_reviewed_2023_balkhash_grid_and_register():
    import pymupdf
    source=next(s for s in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if s['year']==2023)
    with pymupdf.open(ROOT/source['raw_path'])as doc:
        registry=m.lake_registry(doc,2023,source['sha256'])
        assert registry['1']['station_code']=='14904'
        result=m.extract_page(doc[350],2023,registry)
        assert result['station_code']=='14904' and result['unit']=='cm'
        assert result['datum_zero_m']==340 and result['datum_system']=='БС'
        assert len(result['records'])==365 and result['invalid_calendar_blank_cells']==7
        assert result['records'][0]['value']==174
        assert next(r for r in result['records']if r['date']=='2023-12-31')['value']==169
        with pytest.raises(ValueError,match='YEAR_CONFLICT'):m.extract_page(doc[350],2024,registry)
        bad={**registry,'1':{**registry['1'],'station_label':'wrong lake'}}
        with pytest.raises(ValueError,match='LABEL_MISMATCH'):m.extract_page(doc[350],2023,bad)

def test_old_zero_prefix_and_source_site_review():
    import pymupdf
    source=next(s for s in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if s['year']==2001)
    with pymupdf.open(ROOT/source['raw_path'])as doc:
        registry=m.lake_registry(doc,2001,source['sha256'])
        assert registry['1']['station_code']=='14904'
        result=m.extract_page(doc[137],2001,registry)
        assert result['records'][0]['value']==160 and result['datum_zero_m']==340
        mountain=m.extract_page(doc[142],2001,registry)
        assert mountain['station_code']=='14914' and mountain['datum_zero_m']==2500.67
        assert next(r for r in mountain['records']if r['date']=='2001-05-01')['value']==-148
    proof={'station_code':'14911','station_label':'Оз. Балкаш – а. Каракум','waterbody_source_code':'213200001'}
    provider={'station_code':'14911','station_name':'о.Алгазы','water_object_code':'213200001'}
    assert m.canonical_site_status(proof,provider)=='IDENTITY_REVIEW_REQUIRED'
    proof={'station_code':'14902','station_label':'Оз. Балкаш – ж.-д. ст. Мынарал','waterbody_source_code':'213200001'}
    provider={'station_code':'14902','station_name':'ж.-д.ст.Мынарал','water_object_code':'213200001'}
    assert m.canonical_site_status(proof,provider)=='EXACT_CODE_WATERBODY_AND_SITE'
    provider['water_object_code']='';provider['water_object']='Оз. Балкаш'
    assert m.canonical_site_status(proof,provider)=='EXACT_CODE_WATERBODY_AND_SITE'

def test_2024_header_provider_code_must_agree_with_same_book_register():
    import pymupdf
    source=next(s for s in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if s['year']==2024)
    with pymupdf.open(ROOT/source['raw_path'])as doc:
        registry=m.lake_registry(doc,2024,source['sha256'])
        result=m.extract_page(doc[355],2024,registry)
        assert result['station_code']=='14904' and result['records'][0]['value']==171
        bad={**registry,'1':{**registry['1'],'station_code':'14903'}}
        with pytest.raises(ValueError,match='PROVIDER_CODE_CONFLICT'):m.extract_page(doc[355],2024,bad)
