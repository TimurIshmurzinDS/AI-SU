import json,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from src.facts.adapters.annual_flood_events import extract_page
def test_source_flood_and_absence_are_distinct_not_zero():
    s=next(x for x in json.loads((ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf8'))['records']if x['year']==2023)
    with pymupdf.open(ROOT/s['raw_path'])as d:
        rows=extract_page(d[335],2023,{})
        r=next(x for x in rows if x['station_code']=='14033'and x['event_type']=='SOURCE_SEASONAL_HIGH_WATER')
        assert r['peak_discharge']['value']==49.8 and r['start_date_raw']=='05.06'
        r=next(x for x in rows if x['station_code']=='14033'and x['event_type']=='RAIN_FLOOD')
        assert r['peak_discharge']['value']is None and r['start_date_raw']=='нб'
