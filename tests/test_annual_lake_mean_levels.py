import sys,json
from pathlib import Path
import pytest
ROOT=Path(__file__).parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_lake_mean_levels import extract_page
def test_published_monthly_and_instant_levels_are_distinct():
    import pymupdf
    source=next(s for s in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if s['year']==2023)
    with pymupdf.open(ROOT/source['raw_path'])as doc:
        rows=extract_page(doc[362],2023)
        assert len(rows)==150
        whole=[r for r in rows if r['sector_label']=='Весь водоем' and r['source_waterbody_label']=='Оз. Балкаш']
        assert next(r for r in whole if r['statistic']=='MONTHLY_MEAN' and r['period_start']=='2023-01-01')['value']==341.77
        assert next(r for r in whole if r['statistic']=='MONTH_START' and r['date']=='2023-01-01')['value']==341.75
        assert next(r for r in whole if r['statistic']=='YEAR_END')['value']==341.50
        assert all(r['unit']=='m' and r['vertical_datum']=='SOURCE_BALTIC_SYSTEM' for r in rows)
        with pytest.raises(ValueError,match='YEAR_CONFLICT'):extract_page(doc[362],2024)

def test_2001_title_disambiguates_renumbered_mean_and_shore_temperature():
    import pymupdf
    source=next(s for s in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if s['year']==2001)
    with pymupdf.open(ROOT/source['raw_path'])as doc:
        rows=extract_page(doc[146],2001)
        assert len(rows)==75 and all(r['source_table']=='2.4'for r in rows)
        assert next(r for r in rows if r['sector_label']=='Весь водоем' and r['statistic']=='MONTHLY_MEAN' and r['period_start']=='2001-01-01')['value']==341.57
        with pytest.raises(ValueError,match='NOT_PUBLISHED_MEAN_LEVEL'):extract_page(doc[148],2001)

def test_2012_section_unit_and_2006_unused_null_column():
    import pymupdf
    sources=json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']
    for year,page in [(2012,319),(2006,172)]:
        source=next(s for s in sources if s['year']==year)
        with pymupdf.open(ROOT/source['raw_path'])as doc:
            rows=extract_page(doc[page-1],year)
            assert len(rows)==150
            assert all(r['unit']=='m' and r['vertical_datum']=='SOURCE_BALTIC_SYSTEM' for r in rows)

def test_retrospective_section_year_is_not_publication_year():
    import pymupdf
    source=next(s for s in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if s['year']==2011)
    with pymupdf.open(ROOT/source['raw_path'])as doc:
        rows=extract_page(doc[197],2011)
        retrospective=[r for r in rows if '(2010' in r['source_waterbody_label']]
        assert len(retrospective)==75
        assert all((r['date']or r['period_start']).startswith('2010-')for r in retrospective)
