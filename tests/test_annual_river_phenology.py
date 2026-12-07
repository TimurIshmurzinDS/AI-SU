import json,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_river_phenology import extract_page
def test_form_a_dates_and_multiple_events_remain_distinct():
    s=next(x for x in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if x['year']==2023)
    with pymupdf.open(ROOT/s['raw_path'])as d:
        rows=extract_page(d[327],2023)
        r=next(r for r in rows if r['station_code']=='14005')
        assert r['fields']['autumn_ice_onset']['raw_value']=='11.12'
        assert r['fields']['ice_cover_duration']['value']==38
        assert r['fields']['all_ice_duration']['value']==87
        r=next(r for r in rows if r['station_code']=='14017')
        assert r['fields']['ice_jam_max_level']['value']is None
        assert r['fields']['ice_jam_max_level']['raw_value']=='119 112'

def test_forms_b_c_have_distinct_columns_and_year_only_c_is_not_season():
    s=next(x for x in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if x['year']==2023)
    with pymupdf.open(ROOT/s['raw_path'])as d:
        r=next(r for r in extract_page(d[331],2023)if r['station_code']=='14252')
        assert r['fields']['ice_onset_level']['value']==268 and r['fields']['ice_cover_duration']['value']==38
        r=extract_page(d[333],2023)[0]
        assert r['station_code']=='14011' and r['source_season']is None
        assert r['fields']['frazil_max_level_date']['raw_value']=='11.01 21.01'
        assert r['fields']['all_ice_duration']['value']==91
