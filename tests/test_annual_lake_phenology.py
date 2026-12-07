import sys,json
from pathlib import Path
import pymupdf
ROOT=Path(__file__).parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_lake_phenology import extract_page
from src.facts.adapters.annual_lake_levels import lake_registry
def test_explicit_season_not_calendar_year_and_no_invented_dates():
    s=next(x for x in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if x['year']==2023)
    with pymupdf.open(ROOT/s['raw_path'])as doc:
        rows=extract_page(doc[376],2023,lake_registry(doc,2023,s['sha256']))
        r=next(r for r in rows if r['station_code']=='14904')
        assert r['source_season']=='2022-2023' and r['ice_formation_date_raw']=='27.11'
        assert r['ice_cover_duration_days']['value']==98 and r['date']is None

def test_old_unnumbered_grid_does_not_invent_two_year_season():
    s=next(x for x in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if x['year']==2001)
    with pymupdf.open(ROOT/s['raw_path'])as doc:
        rows=extract_page(doc[153],2001,lake_registry(doc,2001,s['sha256']))
        r=next(r for r in rows if r['source_registry_candidate_code']=='14914')
        assert r['source_season']is None and r['ice_cover_duration_days']['value']==181
        assert r['ice_cover_start_date_raw']=='11.11' and r['ice_cover_end_date_raw']=='10.05'
