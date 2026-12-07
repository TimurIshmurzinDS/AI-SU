import sys,json
from pathlib import Path
import pymupdf,pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_shore_temperature import extract_page,section_year
from src.facts.adapters.annual_lake_levels import lake_registry

def test_reviewed_alias_never_changes_site_or_code():
    from src.facts.adapters.annual_shore_temperature import shore_identity,shore_site_status
    aliases=[{'source_token':'Балкаш','canonical_token':'Балхаш'}]
    proof={'station_code':'14910','station_label':'оз. Балкаш - п. Мынarал','source_year':2024,'waterbody_source_code':'123'}
    code,result=shore_identity('О1. оз. Балхаш - п. Мынarал',2024,'2.6',{'1':proof},aliases)
    assert code=='14910' and result['registry']==proof
    provider={'water_object':'оз. Балхаш','station_name':'п. Мынarал'}
    assert shore_site_status(proof,provider,aliases)=='EXACT_CODE_WATERBODY_AND_SITE'
    assert shore_site_status(proof,dict(provider,station_name='г. Балхаш'),aliases)=='IDENTITY_REVIEW_REQUIRED'
    with pytest.raises(ValueError,match='LABEL_MISMATCH'):
        shore_identity('О1. оз. Балхаш - г. Балхаш',2024,'2.6',{'1':dict(proof,station_label='оз. Балкаш - г. Балкаш')},aliases)
    with pytest.raises(ValueError,match='CODE_CONFLICT'):
        shore_identity('О1. 14911. оз. Балхаш - п. Мынarал',2024,'2.6',{'1':proof},aliases)
    assert shore_site_status({'station_code':'14911'}, {},aliases)=='IDENTITY_REVIEW_REQUIRED'

def test_section_year_is_separate_from_publication():
    assert section_year('О1. оз. Балхаш (2000 г.)',2001)==('О1. оз. Балхаш',2000)
    assert section_year('О1. оз. Балхаш',2001)==('О1. оз. Балхаш',2001)
    with pytest.raises(ValueError):section_year('О1. оз. Балхаш 1999-2000 гг.',2001)

@pytest.mark.parametrize('year,page,expected',[(2001,149,48),(2024,372,414)])
def test_native_grids(year,page,expected):
    sources=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records'];source=next(s for s in sources if s['year']==year)
    with pymupdf.open(ROOT/source['raw_path']) as doc:
        registry=lake_registry(doc,year,source['sha256']);blocks,bad=extract_page(doc[page-1],year,registry)
        assert blocks and len(blocks[0]['records'])==expected
        assert blocks[0]['data_year']==year and blocks[0]['publication_year']==year
        if year==2001:
            row=next(r for r in blocks[0]['records'] if r['period_start']=='2001-04-01' and r['temporal_grain']=='monthly');assert row['value']==6.7
        else:
            row=next(r for r in blocks[0]['records'] if r['period_start']=='2024-04-01' and r['temporal_grain']=='daily');assert row['value']==5.0
            assert extract_page(doc[369],year,registry)[1][0]['reason']=='LAKE_EXACT_LABEL_MISMATCH'

def test_negative_source_temperature_and_canonical_site_conflict():
    from src.facts.adapters.annual_water_temperature import temperature_cell
    from src.facts.adapters.annual_lake_levels import canonical_site_status
    assert temperature_cell('-0.2')['value']==-0.2
    assert canonical_site_status({'station_code':'14911'}, {})=='IDENTITY_REVIEW_REQUIRED'

def test_shortened_title_requires_same_book_shore_methodology():
    sources=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))['records'];source=next(s for s in sources if s['year']==2012)
    with pymupdf.open(ROOT/source['raw_path']) as doc:
        registry=lake_registry(doc,2012,source['sha256'])
        with pytest.raises(ValueError,match='NOT_SHORE'):extract_page(doc[320],2012,registry)
        proof={'source_table':'2.6','publication_year':2012,'source_page':320,'source_sha256':source['sha256'],'native_header_text':doc[319].get_text()[:300]}
        blocks,bad=extract_page(doc[320],2012,registry,table_family_proof=proof)
        assert not blocks and bad[0]['reason']=='LAKE_SAME_BOOK_REGISTRY_MISSING'
